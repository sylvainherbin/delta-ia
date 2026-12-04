#!/usr/bin/env python3
"""Masque les identifiants locaux d'un dossier, par la règle `identifiants-locaux` (deltalib.identifiants).

Usage :
  masquer_identifiants.py --racine DOSSIER [--depot DEPOT] [--dry-run] [--json]

Chaque fichier texte (UTF-8) du dossier, sous-dossiers compris, est relu : un chemin personnel devient `~`, un jeton formé
sur l'utilisateur local (lu à l'exécution) devient son rôle (`<nom>-mint` → `session-mint`, `<nom>` → `utilisateur`). La
substitution se fait sur le texte, et pour un fichier JSON sur chacune de ses chaînes décodées : la mise en forme est
conservée. Un fichier servi (`identifiants.servi_par` : chemin relatif à la racine du dépôt, `--depot`, qui commence par
`docs/`) a aussi ses numéros de mission masqués (`mission interne`). Un fichier `.json`
doit rester du JSON valide après masquage, sinon il n'est pas écrit et le code vaut 1. L'écriture d'un fichier passe par
un temporaire renommé (atomique par fichier ; la commande, sans fsync ni marqueur ; l'étape de la chaîne,
`masquer_chemins`, sous journal d'intention) et n'a lieu que si le texte change :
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
from deltalib import masquage_etat  # noqa: E402

IGNORES = {".git", "__pycache__", ".venv", "node_modules"}
PROTEGE = ("docs", "commun")  # route commune : copies à empreintes, jamais masquées à la main
SUFFIXE_TEMPORAIRE = masquage_etat.SUFFIXE_TEMPORAIRE  # un temporaire restant signale un masquage interrompu
MarqueurNonEcrit, MarqueurNonRetire = masquage_etat.MarqueurNonEcrit, masquage_etat.MarqueurNonRetire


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


def _masquage(f: Path, utilisateurs, servi: bool) -> tuple[str, int, int, str | None, str | None]:
    """Le calcul de `masquer_fichier`, sans aucune écriture : (issue, avant, après, texte lu, texte à écrire) ; les deux
    textes valent None hors de l'issue `masque`. Une suite que la règle ne sait pas masquer lève
    (`identifiants.MasquageIncomplet`, dont `DecodageIncoherent`)."""
    try:
        texte = f.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return "binaire", 0, 0, None, None
    json_ = identifiants.est_json(f)
    avant = compter(texte, utilisateurs, servi=servi, json_=json_)
    if not avant:
        return "inchange", 0, 0, None, None
    masquer = identifiants.masquer_json if json_ else identifiants.masquer_texte
    nouveau = masquer(texte, utilisateurs, servi=servi)
    apres = compter(nouveau, utilisateurs, servi=servi, json_=json_)
    if nouveau == texte:
        return "inchange", avant, apres, None, None
    if json_ and identifiants.json_lisible(texte, f) and not identifiants.json_lisible(nouveau, f):
        return "json-invalide", avant, avant, None, None
    return "masque", avant, apres, texte, nouveau


def _preparer(f: Path, texte: str) -> Path:
    """Écrit `texte` dans le fichier temporaire de `f` (mêmes droits), sans toucher `f` ; rend ce temporaire. Un échec
    d'écriture ne laisse pas de temporaire."""
    tmp = f.with_name(f.name + SUFFIXE_TEMPORAIRE)
    try:
        tmp.write_text(texte, encoding="utf-8")
        os.chmod(tmp, f.stat().st_mode & 0o7777)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
    return tmp


def masquer_fichier(f: Path, utilisateurs, ecrire: bool, servi: bool = False) -> tuple[str, int, int]:
    """(issue, occurrences avant, occurrences après) ; issue : `inchange`, `masque`, `binaire`, `json-invalide`.
    Même lecture que la garde : un fichier JSON sur ses chaînes décodées (`masquer_json`) ; `servi` (fichier servi sous
    `docs/`) : les numéros de mission sont aussi masqués, en `mission interne`."""
    issue, avant, apres, _, nouveau = _masquage(f, utilisateurs, servi)
    if ecrire and nouveau is not None:
        _preparer(f, nouveau).replace(f)
    return issue, avant, apres


class RetablissementIncomplet(OSError):
    """Double échec d'E/S de `_ecrire_tout` : un remplacement a échoué, puis le rétablissement d'un fichier déjà remplacé
    ou le retrait d'un temporaire. L'arbre peut mêler fichiers masqués et non masqués. `restes` donne les chemins
    concernés, jamais dans le message."""

    def __init__(self, restes: list[Path]):
        super().__init__(f"{len(restes)} fichier(s) ou temporaire(s) non rétabli(s) après un échec d'écriture du masquage : "
                         "arbre possiblement mélangé, laissé tel quel")
        self.restes = restes


def _retirer(tmp: Path) -> bool:
    """Retire un temporaire ; False si le retrait lui-même échoue."""
    try:
        tmp.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _ecrire_tout(a_ecrire: list[tuple[Path, str, str]]) -> None:
    """Chaque (fichier, texte lu, texte masqué) est d'abord écrit en temporaire, puis tous les temporaires remplacent leur
    fichier.

    Garantie exacte (le journal d'intention qui encadre cet appel est posé par `masquer_chemins`) :
    - Erreur de la règle : tout ou rien. Elle est levée par `_masquage` avant l'appel, et rien n'est écrit.
    - Erreur d'E/S (OSError) : meilleur effort. Les temporaires sont retirés et les fichiers déjà remplacés sont rétablis
      (texte lu) par une seconde série de renommages, puis l'erreur remonte. Un arrêt brutal entre deux remplacements
      peut laisser un mélange de fichiers masqués et non masqués, et des `*.masque.tmp` : le marqueur de
      `masquer_chemins`, posé avant, reste et le signale.
    - Si un rétablissement ou un retrait échoue aussi, `RetablissementIncomplet` est levée (cause : la première erreur) :
      l'arbre est mélangé et laissé tel quel. Aucun `git add` n'a lieu ici. L'appelant de la chaîne
      (`orchestrateur.Chaine.masquer_passage`) écrit en plus un témoin qui nomme les fichiers non rétablis ; marqueur,
      témoin ou `*.masque.tmp` restant font refuser tout lancement (`deltalib.masquage_etat.controle`) jusqu'à la levée
      par le superviseur."""
    prets: list[tuple[Path, str, Path]] = []
    faits: list[tuple[Path, str]] = []
    try:
        for f, ancien, nouveau in a_ecrire:
            prets.append((f, ancien, _preparer(f, nouveau)))
        for f, ancien, tmp in prets:
            tmp.replace(f)
            faits.append((f, ancien))
    except OSError as erreur:
        restes = [tmp for _, _, tmp in prets if not _retirer(tmp)]
        for f, ancien in faits:
            try:
                _preparer(f, ancien).replace(f)
            except OSError:
                _retirer(f.with_name(f.name + SUFFIXE_TEMPORAIRE))
                restes.append(f)
        if restes:
            raise RetablissementIncomplet(restes) from erreur
        raise


def compter(texte: str, utilisateurs, *, servi: bool = False, json_: bool = False) -> int:
    """Lignes de `texte` qui portent au moins un motif de la règle (lecture de la garde : chaînes décodées d'un JSON)."""
    lire = identifiants.motifs_json if json_ else identifiants.motifs
    return sum(1 for ligne in identifiants.lignes(texte, json_) if lire(ligne, utilisateurs, servi=servi))


def masquer_chemins(racine: Path, chemins, utilisateurs=None) -> tuple[list[str], list[str]]:
    """Étape de code du passage (orchestrateur.Chaine.masquer_passage) : masque chaque fichier des `chemins` (relatifs à
    `racine`, fichiers ou dossiers) qui se trouve sous `docs/data/`, hors `docs/commun`. Rend (fichiers masqués, JSON qui
    deviendraient invalides et restent non écrits), chemins relatifs à `racine`, jamais leur contenu. Tout ou rien : tous les
    textes masqués sont calculés avant la première écriture, si bien qu'une suite que la règle ne sait pas masquer
    (`identifiants.MasquageIncomplet`, dont `DecodageIncoherent`) remonte sans qu'aucun fichier ait changé.

    Journal d'intention (`deltalib.masquage_etat`), si au moins un fichier change :
    1. le marqueur est posé durablement AVANT la première réécriture ; s'il ne peut pas l'être (`MarqueurNonEcrit`),
       rien n'est réécrit ;
    2. le lot est écrit (`_ecrire_tout`) ;
    3. chaque cible est relue : elle doit valoir le texte calculé, sinon `CoherenceNonVerifiee` et le marqueur reste ;
       puis fsync de chaque cible et de son dossier ;
    4. le marqueur est retiré (`MarqueurNonRetire` si ce retrait échoue : il reste).
    Une erreur d'E/S rétablie (`_ecrire_tout`) retire le marqueur seulement si chaque cible relue vaut son texte lu et
    qu'aucun temporaire ne reste ; un double échec (`RetablissementIncomplet`) ou un arrêt brutal le laisse. Aucun
    chemin ne retire le marqueur sans cette vérification."""
    racine = Path(racine).resolve()
    utilisateurs = identifiants.utilisateurs_locaux() if utilisateurs is None else tuple(utilisateurs)
    masques, invalides, vus = [], [], set()
    a_ecrire: list[tuple[Path, str, str]] = []
    for c in chemins:
        base = (racine / c).resolve()
        if not base.is_relative_to(racine / "docs" / "data") or protege(base.relative_to(racine)):
            continue
        for f in ([base] if base.is_file() and not base.is_symlink() else fichiers(base) if base.is_dir() else []):
            rel = f.relative_to(racine).as_posix()
            if rel in vus or f.name.endswith(".tmp"):
                continue
            vus.add(rel)
            issue, _, _, ancien, nouveau = _masquage(f, utilisateurs, servi=identifiants.servi_par(rel))  # K2, R4
            if issue == "masque":
                masques.append(rel)
                a_ecrire.append((f, ancien, nouveau))
            elif issue == "json-invalide":
                invalides.append(rel)
    if a_ecrire:
        _ecrire_journalise(racine, masques, a_ecrire)
    return masques, invalides


class CoherenceNonVerifiee(OSError):
    """Une cible relue après le lot ne vaut pas le texte attendu, ou un temporaire reste : le marqueur reste."""


def _coherent(a_ecrire: list[tuple[Path, str, str]], rang: int) -> bool:
    """Chaque cible relue vaut son texte de rang `rang` (1 : lu, 2 : masqué), sans temporaire restant."""
    try:
        return all(f.read_text(encoding="utf-8") == t[rang - 1] and not f.with_name(f.name + SUFFIXE_TEMPORAIRE).exists()
                   for f, *t in a_ecrire)
    except OSError:
        return False


def _ecrire_journalise(racine: Path, masques: list[str], a_ecrire: list[tuple[Path, str, str]]) -> None:
    """Étapes 1 à 4 du journal d'intention de `masquer_chemins`."""
    masquage_etat.poser_marqueur(racine, masques)
    try:
        _ecrire_tout(a_ecrire)
    except RetablissementIncomplet:
        raise
    except OSError as erreur:
        if not _coherent(a_ecrire, 1):
            raise CoherenceNonVerifiee("rétablissement non vérifié après un échec d'écriture du masquage : "
                                       "marqueur laissé") from erreur
        try:
            masquage_etat.retirer_marqueur(racine)
        except MarqueurNonRetire as retrait:
            raise retrait from erreur
        raise
    if not _coherent(a_ecrire, 2):
        raise CoherenceNonVerifiee("lot de masquage relu différent du texte calculé : marqueur laissé")
    try:
        for chemin in [f for f, _, _ in a_ecrire] + sorted({f.parent for f, _, _ in a_ecrire}):
            masquage_etat.fsync(chemin)
    except OSError as exc:
        raise CoherenceNonVerifiee(f"lot de masquage non rendu durable ({type(exc).__name__}) : marqueur laissé") from exc
    masquage_etat.retirer_marqueur(racine)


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
