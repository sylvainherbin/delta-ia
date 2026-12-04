#!/usr/bin/env python3
"""Produit et publie la génération commune (lot L2 des deux couches), sous le verrou de la chaîne nocturne.

Appelé par delta-ia-commun.service depuis le dépôt principal après fusion, une fois par jour après la chaîne :
1. import dans les racines de l'installation historique (magasin personnel et génération commune hors du dépôt) ;
   extraction de la base sans filtre de système depuis `raw/kb/`, traductions dans `kb-traductions/fr.json` au plus
   `production.budget_traduction` textes nouveaux (0 par défaut : cache seul) ;
2. publication dans la route versionnée `docs/commun/v1/` (génération active et précédente, `index.json`) ;
3. validation de la route, commit des seuls chemins `docs/commun/v1/` et `kb-traductions/fr.json`, push ;
4. pour le dépôt de l’équipe seulement, le même import alimente ensuite son miroir et ses seuls conseils, impacts et
   versions. Son échec ne retient pas la publication commune : il est rendu après elle, nommé, code 3.
Les routes actuelles (`docs/data`) ne sont ni lues autrement qu'en entrée ni modifiées. Une erreur laisse les fichiers
en place, sans reset ni rebase automatique. Sans distant, commit local seulement.
`--diagnostic` lit seulement la route locale et l'état systemd utilisateur : aucun verrou, import, Git ni réseau.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import organisation
from deltalib import masquage_etat
from deltalib import profil as mod_profil
from deltalib.couches import config as mod_config
from deltalib.couches import publication
from deltalib.couches import racines as mod_racines
from deltalib.couches.projection import alimenter_equipe, importer
from deltalib.couches.traduction import RedacteurClaude
from deltalib.sentinelle import est_sentinelle_codex

RACINE = Path(__file__).resolve().parent.parent
ROUTE = Path("docs/commun/v1")
CACHE = Path("kb-traductions/fr.json")


CODE_MIROIR = 3  # couche commune publiée, miroir de l'équipe en échec


class MiroirEquipeEnEchec(RuntimeError):
    """La couche commune est publiée (`bilan`) ; le miroir de l'équipe, étape suivante, a échoué (`cause`)."""

    def __init__(self, bilan: str, cause: BaseException):
        super().__init__(f"miroir de l’équipe en échec : {type(cause).__name__}: {cause}")
        self.bilan = bilan


def git(racine: Path, *args: str, brut: bool = False) -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    res = subprocess.run(["git", *args], cwd=racine, env=env, capture_output=True, text=True, timeout=300)
    if res.returncode:
        raise RuntimeError(f"git {' '.join(args)} : {res.stderr.strip() or res.stdout.strip()}")
    return res.stdout if brut else res.stdout.strip()


def est_publie(chemin: str) -> bool:
    """Seuls chemins que ce service écrit : la route versionnée et le cache de traductions."""
    return chemin == CACHE.as_posix() or chemin.startswith(ROUTE.as_posix() + "/")


def changements(racine: Path) -> set[str]:
    sortie = set(filter(None, git(racine, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all", brut=True).split("\0")))
    return {ligne[3:] for ligne in sortie if len(ligne) > 3 and not est_sentinelle_codex(racine, ligne)}


def verifier_arbre(racine: Path) -> None:
    hors = sorted(c for c in changements(racine) if not est_publie(c))
    if hors:
        raise RuntimeError(f"arbre modifié hors de la route commune ({len(hors)} chemin(s)) ; aucune publication")


def publier(racine: Path, maintenant: datetime) -> str:
    if git(racine, "branch", "--show-current") != "main":
        raise RuntimeError("publication réservée à main après fusion")
    verifier_arbre(racine)
    distant = bool(git(racine, "remote"))
    if distant:
        git(racine, "fetch", "origin", "main")
        if git(racine, "rev-list", "--count", "origin/main..HEAD") != "0":
            raise RuntimeError("commit local non publié ; intervention requise")
        git(racine, "merge", "--ff-only", "origin/main")
    racines = mod_racines.resoudre(historique=True)
    conf = mod_config.charger(racines)
    budget = conf["production"]["budget_traduction"]
    redacteur = RedacteurClaude(conf["production"]["modele_traduction"]) if budget > 0 else None
    res = importer(racine, racines, traductions=racine / CACHE, redacteur=redacteur, budget=budget)
    pub = publication.publier(racines, racine / ROUTE, maintenant, conf["production"]["cycle_attendu_h"])
    erreurs = publication.valider_route(racine / ROUTE)
    if erreurs:
        raise RuntimeError(f"route commune invalide : {erreurs[0]}")
    verifier_arbre(racine)
    git(racine, "add", "--", ROUTE.as_posix(), *([CACHE.as_posix()] if (racine / CACHE).exists() else []))
    indexes = set(filter(None, git(racine, "diff", "--cached", "--name-only", "-z").split("\0")))
    if any(not est_publie(c) for c in indexes):
        raise RuntimeError("index modifié hors de la route commune ; aucun commit")
    if indexes:
        jour = maintenant.astimezone(ZoneInfo("Europe/Paris")).date().isoformat()
        git(racine, "commit", "-m", f"delta(commun): {jour} — génération {pub['generation']}", "--",
            ROUTE.as_posix(), *([CACHE.as_posix()] if (racine / CACHE).exists() else []))
        if distant:
            git(racine, "push", "origin", f"{git(racine, 'rev-parse', 'HEAD')}:refs/heads/main")
    trad = res.traduction or {}
    bilan = (f"commun-auto : {pub['generation']} ({'nouvelle' if pub['nouvelle'] else 'inchangée'}), "
             f"{res.textes['traduits_fr']}/{res.textes['textes']} textes en français, "
             f"{trad.get('acceptees', 0)} traduits ce jour")
    try:
        miroir = alimenter_miroir_equipe(racine, racines, res)
    except Exception as err:  # la couche commune est publiée : l'échec du miroir est rendu, nommé, jamais avalé
        raise MiroirEquipeEnEchec(bilan, err) from err
    return f"{bilan}, miroir de l’équipe {miroir}" if miroir else bilan


def alimenter_miroir_equipe(racine: Path, racines, res) -> str | None:
    """Miroir de l'équipe, seulement pour son dépôt et à partir du premier quotidien sous contrat (`debut_equipe`,
    SPEC §7.7). Rend la génération miroir, ou None quand ce dépôt n'est pas celui de l'équipe ou sans quotidien sous
    contrat."""
    installation = organisation.INSTANCE_EQUIPE
    if (installation / "projets/delta-ia").resolve() != racine.resolve():
        return None
    debut = mod_profil.debut_equipe(racine)
    if not debut:
        return None
    equipe = mod_racines.depuis_profil(installation / "configuration/instance.json")
    return alimenter_equipe(racine, racines, res, equipe, debut).name


def executer(racine: Path, maintenant: datetime) -> str:
    commun = Path(git(racine, "rev-parse", "--git-common-dir"))
    if not commun.is_absolute():
        commun = racine / commun
    # Même verrou que la chaîne de 04:00 et la sélection du lundi : attente bornée par TimeoutStartSec du service.
    with (commun / "delta-passage.lock").open("a") as verrou:
        fcntl.flock(verrou, fcntl.LOCK_EX)
        # c2 E3 : contrôle partagé avec la chaîne, sous le verrou et avant toute opération git qui écrit.
        refus = masquage_etat.controle(racine, "publication commune", "la publication s'arrête")
        if refus:
            raise RuntimeError(refus)
        return publier(racine, maintenant)


def diagnostiquer(racine: Path, maintenant: datetime) -> dict:
    """Distingue une route en retard d'un producteur absent, désactivé ou en échec, sans publier."""
    try:
        index = json.loads((racine / ROUTE / publication.INDEX).read_text(encoding="utf-8"))
        bilan = publication.surveiller(index, maintenant)
    except (OSError, ValueError) as err:
        bilan = {"ok": False, "alertes": [f"index_illisible: {type(err).__name__}"], "age_h": None}
    alertes = bilan["alertes"]
    unites = {}
    for nom in ("delta-ia-commun.timer", "delta-ia-commun.service"):
        try:
            res = subprocess.run(["systemctl", "--user", "show", nom,
                                  "--property=LoadState,ActiveState,UnitFileState,Result"],
                                 capture_output=True, text=True, timeout=10)
            if res.returncode:
                raise RuntimeError("état systemd indisponible")
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            unites[nom] = None
            alertes.append(f"systemd_indisponible: {nom} (commande ou bus utilisateur inaccessible)")
            continue
        etat = dict(ligne.split("=", 1) for ligne in res.stdout.splitlines() if "=" in ligne)
        unites[nom] = etat
        if etat.get("LoadState") != "loaded":
            alertes.append(f"systemd_absent: {nom} (LoadState={etat.get('LoadState', 'inconnu')})")
        elif nom.endswith(".timer"):
            if etat.get("UnitFileState") != "enabled" or etat.get("ActiveState") != "active":
                alertes.append(f"systemd_minuteur_inactif: {nom} (activation permanente et état actif requis)")
        elif etat.get("ActiveState") == "failed" or etat.get("Result") not in (None, "", "success"):
            alertes.append(f"systemd_echec: {nom} (Result={etat.get('Result', 'inconnu')})")
    return {**bilan, "ok": not alertes, "unites": unites}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--racine", type=Path, default=RACINE, help=argparse.SUPPRESS)
    parser.add_argument("--diagnostic", action="store_true", help="état local de la route et du producteur, sans publication")
    args = parser.parse_args(argv)
    if args.diagnostic:
        bilan = diagnostiquer(args.racine.resolve(), datetime.now(ZoneInfo("Europe/Paris")))
        print(json.dumps(bilan, ensure_ascii=False, indent=2))
        return 0 if bilan["ok"] else 1
    try:
        print(executer(args.racine.resolve(), datetime.now(ZoneInfo("Europe/Paris"))))
    except MiroirEquipeEnEchec as err:
        print(err.bilan)
        print(f"commun-auto : {err}", file=sys.stderr)
        return CODE_MIROIR
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as err:
        print(f"commun-auto : {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
