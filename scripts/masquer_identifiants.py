#!/usr/bin/env python3
"""Masque les identifiants locaux d'un dossier, par la règle `identifiants-locaux` (deltalib.identifiants).

Usage :
  masquer_identifiants.py --racine DOSSIER [--depot DEPOT] [--dry-run] [--json]

Chaque fichier texte (UTF-8) du dossier, sous-dossiers compris, est relu : un chemin personnel devient `~` ou un gabarit
pour un exemple, un jeton formé sur l'utilisateur local (lu à l'exécution) devient son rôle (`<nom>-mint` → `session-mint`,
`<nom>` → `utilisateur`). La
substitution se fait sur le texte, et pour un fichier JSON sur chacune de ses chaînes décodées : la mise en forme est
conservée. Un fichier servi (`identifiants.servi_par` : chemin relatif à la racine du dépôt, `--depot`, qui commence par
`docs/`) a aussi ses numéros de mission masqués (`mission interne`). Un fichier `.json`
doit rester du JSON valide après masquage, sinon il n'est pas écrit et le code vaut 1. L'écriture est atomique et n'a
lieu que si le texte change :
deux lancements de suite donnent le même résultat (idempotent).

Sert au passage (fichiers du jour de `docs/data/<périmètre>`, avant `valider.py`) et au chef, sur le magasin `raw/kb/` de
l'instance de production. Jamais sur `docs/commun/v1` : ses fichiers sont des copies à empreintes, régénérées par
`publication.py` depuis des données déjà masquées ; le script le refuse comme racine et le saute dedans.

Aucune donnée n'est recopiée : la sortie donne des fichiers et des comptes, jamais les identifiants eux-mêmes.
Codes : 0 = fait (ou rien à faire) ; 1 = un fichier JSON deviendrait invalide (non écrit) ; 2 = argument invalide.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from deltalib import identifiants  # noqa: E402

IGNORES = {".git", "__pycache__", ".venv", "node_modules"}
PROTEGE = ("docs", "commun")  # route commune : copies à empreintes, jamais masquées à la main


def protege(chemin: Path) -> bool:
    """Vrai pour `docs/commun` et tout ce qu'il contient."""
    parties = chemin.parts
    return any(parties[i:i + 2] == PROTEGE for i in range(len(parties) - 1))


def fichiers(racine: Path):
    for dossier, sous, noms in os.walk(racine, followlinks=False):
        sous[:] = sorted(d for d in sous if d not in IGNORES and not (Path(dossier) / d).is_symlink()
                         and not protege(Path(dossier) / d))
        for nom in sorted(noms):
            f = Path(dossier) / nom
            if f.is_file() and not f.is_symlink() and not nom.endswith(".tmp"):
                yield f


def depot_de(dossier: Path) -> Path | None:
    """Racine du dépôt de `dossier` : le plus proche dossier, `dossier` compris, qui contient `.git` ; None sinon."""
    return next((d for d in (dossier, *dossier.parents) if (d / ".git").exists()), None)


def _masquage(f: Path, utilisateurs, servi: bool) -> tuple[str, int, int, str | None]:
    """Le calcul de `masquer_fichier`, sans aucune écriture : (issue, avant, après, texte à écrire) ; le texte vaut None
    hors de l'issue `masque`. Une suite que la règle ne sait pas masquer lève `identifiants.MasquageIncomplet` (dont
    `DecodageIncoherent`)."""
    try:
        texte = f.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return "binaire", 0, 0, None
    json_ = identifiants.est_json(f)
    avant = compter(texte, utilisateurs, servi=servi, json_=json_)
    if not avant:
        return "inchange", 0, 0, None
    masquer = identifiants.masquer_json if json_ else identifiants.masquer_texte
    nouveau = masquer(texte, utilisateurs, servi=servi)
    apres = compter(nouveau, utilisateurs, servi=servi, json_=json_)
    if nouveau == texte:
        return "inchange", avant, apres, None
    if json_ and identifiants.json_lisible(texte, f) and not identifiants.json_lisible(nouveau, f):
        return "json-invalide", avant, avant, None
    return "masque", avant, apres, nouveau


def _ecrire_fichier(f: Path, nouveau: str) -> None:
    """L'écriture d'un fichier masqué : temporaire `<nom>.masque.tmp` aux droits de `f`, puis remplacement."""
    tmp = f.with_name(f.name + ".masque.tmp")
    tmp.write_text(nouveau, encoding="utf-8")
    os.chmod(tmp, f.stat().st_mode & 0o7777)
    tmp.replace(f)


def masquer_fichier(f: Path, utilisateurs, ecrire: bool, servi: bool = False) -> tuple[str, int, int]:
    """(issue, occurrences avant, occurrences après) ; issue : `inchange`, `masque`, `binaire`, `json-invalide`.
    Même lecture que la garde : un fichier JSON sur ses chaînes décodées (`masquer_json`) ; `servi` (fichier servi sous
    `docs/`) : les numéros de mission sont aussi masqués, en `mission interne`."""
    issue, avant, apres, nouveau = _masquage(f, utilisateurs, servi)
    if ecrire and nouveau is not None:
        _ecrire_fichier(f, nouveau)
    return issue, avant, apres


def compter(texte: str, utilisateurs, *, servi: bool = False, json_: bool = False) -> int:
    """Lignes de `texte` à masquer, chemins d'exemple compris. Un JSON se lit aussi sur ses chaînes décodées."""
    lire = identifiants.motifs_json if json_ else identifiants.motifs
    return sum(1 for ligne in identifiants.lignes(texte, json_) if lire(ligne, utilisateurs, servi=servi, exemples=True))


def masquer_chemins(racine: Path, chemins, utilisateurs=None) -> tuple[list[str], list[str]]:
    """Étape de code du passage (orchestrateur.Chaine.masquer_passage) : masque chaque fichier des `chemins` (relatifs à
    `racine`, fichiers ou dossiers) qui se trouve sous `docs/data/`, hors `docs/commun`. Rend (fichiers masqués, JSON qui
    deviendraient invalides et restent non écrits), chemins relatifs à `racine`, jamais leur contenu. Tous les textes
    masqués du lot sont calculés en mémoire avant la première écriture : une suite que la règle ne sait pas masquer
    (`identifiants.MasquageIncomplet`, dont `DecodageIncoherent`) remonte avant qu'aucun fichier du lot ait changé.
    L'écriture elle-même (`_ecrire_fichier`) n'est pas rétablie en cas d'échec."""
    racine = Path(racine).resolve()
    utilisateurs = identifiants.utilisateurs_locaux() if utilisateurs is None else tuple(utilisateurs)
    masques, invalides, vus = [], [], set()
    a_ecrire: list[tuple[Path, str]] = []
    for c in chemins:
        base = (racine / c).resolve()
        if not base.is_relative_to(racine / "docs" / "data") or protege(base.relative_to(racine)):
            continue
        for f in ([base] if base.is_file() and not base.is_symlink() else fichiers(base) if base.is_dir() else []):
            rel = f.relative_to(racine).as_posix()
            if rel in vus or f.name.endswith(".tmp"):
                continue
            vus.add(rel)
            issue, _, _, nouveau = _masquage(f, utilisateurs, servi=identifiants.servi_par(rel))  # K2, R4
            if issue == "masque":
                masques.append(rel)
                a_ecrire.append((f, nouveau))
            elif issue == "json-invalide":
                invalides.append(rel)
    for f, nouveau in a_ecrire:  # rien n'est écrit avant que tout le lot soit masqué en mémoire
        _ecrire_fichier(f, nouveau)
    return masques, invalides


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--racine", type=Path, required=True, help="dossier à masquer (récursif)")
    p.add_argument("--depot", type=Path, default=None,
                   help="racine du dépôt (défaut : le plus proche dossier, --racine compris, qui contient .git)")
    p.add_argument("--dry-run", action="store_true", help="compte sans écrire")
    p.add_argument("--json", action="store_true", help="bilan en JSON sur la sortie standard")
    a = p.parse_args(argv)
    racine = a.racine.resolve()
    if not racine.is_dir():
        print(f"masquer_identifiants : dossier introuvable : {a.racine}", file=sys.stderr)
        return 2
    if protege(racine):
        print("masquer_identifiants : docs/commun est une route à empreintes, régénérée par publication.py : refusé",
              file=sys.stderr)
        return 2
    depot = depot_de(racine) if a.depot is None else a.depot.resolve()
    if depot is None or not racine.is_relative_to(depot):
        print("masquer_identifiants : racine du dépôt inconnue ou ne contenant pas --racine (« servi » se juge sur le chemin "
              "relatif à elle) : donner --depot", file=sys.stderr)
        return 2
    utilisateurs = identifiants.utilisateurs_locaux()
    bilan = {"regle": identifiants.REGLE, "racine": a.racine.as_posix(), "utilisateur_local": bool(utilisateurs),
             "fichiers": [], "masques": 0, "json_invalides": 0}
    for f in fichiers(racine):
        issue, avant, apres = masquer_fichier(f, utilisateurs, ecrire=not a.dry_run,
                                              servi=identifiants.servi_par(f, depot))  # R4
        if issue in ("masque", "json-invalide"):
            bilan["fichiers"].append({"fichier": f.relative_to(racine).as_posix(), "issue": issue,
                                      "lignes_avant": avant, "lignes_apres": apres})
            bilan["masques" if issue == "masque" else "json_invalides"] += 1
    if a.json:
        print(json.dumps(bilan, ensure_ascii=False, indent=1))
    else:
        for x in bilan["fichiers"]:
            print(f"{x['issue']:<13} {x['fichier']} : {x['lignes_avant']} ligne(s) → {x['lignes_apres']}")
        print(f"{bilan['masques']} fichier(s) masqué(s){' (essai à blanc)' if a.dry_run else ''}, "
              f"{bilan['json_invalides']} JSON invalide(s)"
              + ("" if utilisateurs else " ; aucun utilisateur local : chemins seuls"))
    return 1 if bilan["json_invalides"] else 0


if __name__ == "__main__":
    sys.exit(main())
