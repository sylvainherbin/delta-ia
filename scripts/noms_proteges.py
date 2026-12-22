#!/usr/bin/env python3
"""Remplace les noms protégés de `docs/data` par le rôle de la personne (règle `noms-proteges`, D139).

Usage :
  noms_proteges.py [--racine DEPOT] [--dry-run]

Même lecture que la garde de `valider.py` (deltalib.noms_proteges : politique, champs gardés, exceptions). Dans chaque
champ gardé, le nom devient « le propriétaire de l'instance », accordé à ce qui le précède (« de » → « du », « à » → « au »,
« par », « pour », « que », « où », « et » → « … le », sujet → « le », majuscule en tête de phrase) ; dans un champ de
longueur bornée que cette forme ferait déborder, « le propriétaire ». Un contexte que les règles ne couvrent pas n'est
jamais deviné : le script s'arrête et rien n'est écrit, dans aucun fichier.

Seules les valeurs concernées changent, à leur place dans le fichier : le reste est identique à l'octet près. Relancé, le
script ne trouve plus rien. La sortie donne des fichiers, des champs et des comptes, jamais un nom ni un extrait.
Codes : 0 = fait (ou rien à faire) ; 1 = contexte non couvert, rien d'écrit ; 2 = politique ou dossier absent.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from deltalib import identifiants, noms_proteges  # noqa: E402
from deltalib.contexte import POURQUOI_MAX  # noqa: E402
from deltalib.kb.catalogue import LONGUEUR_AFFIRMATION, LONGUEUR_CADUC, RAISON_IMPOSSIBLE_MAX  # noqa: E402
from valider import LONGUEURS  # noqa: E402

RACINE = Path(__file__).resolve().parent.parent
FORMES = ("propriétaire de l'instance", "propriétaire")  # la courte seulement si la longue déborde d'un champ borné

# Ce qui précède le nom → ce qui précède le rôle. Première règle qui convient ; aucune : contexte non couvert.
REGLES = (
    (re.compile(r"(?<!\w)de $"), "du "),
    (re.compile(r"(?<!\w)De $"), "Du "),
    (re.compile(r"(?<!\w)à $"), "au "),
    (re.compile(r"(?<!\w)À $"), "Au "),
    (re.compile(r"(?<!\w)(?:[Pp]ar|[Pp]our|[Qq]ue|[Oo]ù|[Ee]t) $"), None),  # mot gardé, article ajouté
    (re.compile(r"[;,] $"), None),
)
RE_TETE_DE_PHRASE = re.compile(r"(?:^|[.!?]\s+|\n\s*)$")
RE_SUITE = re.compile(r"\s|[.,;:)]|$")


class ContexteNonCouvert(ValueError):
    """Le nom est dans un contexte qu'aucune règle ne couvre, ou le champ déborderait même avec la forme courte."""


def longueur_max(champ: tuple) -> int | None:
    """Borne du champ, lue là où le dépôt la définit ; None pour un champ libre."""
    if champ[-1] == "pourquoi":
        if "contexte_sections" in champ:
            return POURQUOI_MAX
        if "recommandation" in champ:
            return min(b["pourquoi"] for b in LONGUEURS.values())
    if "provenance" in champ:
        return {"affirmation": LONGUEUR_AFFIRMATION, "caduc_si": LONGUEUR_CADUC}.get(champ[-1])
    return RAISON_IMPOSSIBLE_MAX if champ[-1] == "exemple_impossible" else None


def _remplacer(texte: str, politique: noms_proteges.Politique, forme: str) -> str:
    morceaux, fin = [], 0
    for m in politique.motif.finditer(texte):
        avant = texte[fin:m.start()]
        if not RE_SUITE.match(texte, m.end()):
            raise ContexteNonCouvert("suite du nom non couverte")
        if RE_TETE_DE_PHRASE.search(texte[:m.start()]):
            avant += "Le "
        else:
            for motif, remplacement in REGLES:
                trouve = motif.search(avant)
                if trouve:
                    avant = avant + "le " if remplacement is None else avant[:trouve.start()] + remplacement
                    break
            else:
                raise ContexteNonCouvert("contexte non couvert")
        morceaux += [avant, forme]
        fin = m.end()
    return "".join([*morceaux, texte[fin:]])


def neutraliser(texte: str, politique: noms_proteges.Politique, maximum: int | None = None) -> str:
    """`texte` où chaque nom protégé est remplacé par le rôle ; `ContexteNonCouvert` si une règle manque."""
    for forme in FORMES:
        nouveau = _remplacer(texte, politique, forme)
        if maximum is None or len(nouveau.strip()) <= maximum:
            return nouveau
    raise ContexteNonCouvert(f"plus de {maximum} caractères, même avec la forme courte")


def migrer_texte(relatif: str, texte: str, politique: noms_proteges.Politique) -> tuple[str, Counter, list[str]]:
    """(texte migré, champs changés par nom de champ, refus) d'un fichier JSON de `docs/data`."""
    morceaux, fin, champs, refus = [], 0, Counter(), []
    for c in noms_proteges.chaines(texte):
        brut = texte[c.debut:c.fin]
        valeur = json.loads(brut)
        if not politique.trouve(valeur) or noms_proteges.est_exempte(relatif, c.champ):
            continue
        ou = f"{politique.masquer(relatif)} : `{politique.masquer(noms_proteges.nom_du_champ(c.champ))}`"
        ascii_ = brut.isascii() and "\\u" in brut
        if c.cle:
            refus.append(f"{ou} : clé, jamais réécrite")
            continue
        if json.dumps(valeur, ensure_ascii=ascii_) != brut:
            refus.append(f"{ou} : écriture JSON non reproductible à l'octet près")
            continue
        try:
            nouveau = neutraliser(valeur, politique, longueur_max(c.champ))
        except ContexteNonCouvert as e:
            refus.append(f"{ou} : {e}")
            continue
        morceaux += [texte[fin:c.debut], json.dumps(nouveau, ensure_ascii=ascii_)]
        fin = c.fin
        champs[".".join(x for x in c.champ if isinstance(x, str))] += 1
    return "".join([*morceaux, texte[fin:]]), champs, refus


def _ecrire(f: Path, texte: str) -> None:
    tmp = f.with_name(f.name + ".noms.tmp")
    tmp.write_bytes(texte.encode("utf-8"))
    os.chmod(tmp, f.stat().st_mode & 0o7777)
    tmp.replace(f)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--racine", type=Path, default=RACINE, help="racine du dépôt (défaut : celui du script)")
    p.add_argument("--dry-run", action="store_true", help="essai à blanc : compte sans écrire")
    a = p.parse_args(argv)
    donnees = a.racine / "docs" / "data"
    if not donnees.is_dir():
        print("noms_proteges : docs/data introuvable sous la racine donnée", file=sys.stderr)
        return 2
    try:
        politique = noms_proteges.charger()
    except noms_proteges.PolitiqueAbsente as e:
        print(f"noms_proteges : {e}", file=sys.stderr)
        return 2
    a_ecrire: list[tuple[Path, str]] = []
    champs, refus = Counter(), []
    for f in sorted(donnees.rglob("*.json")):
        relatif = f.relative_to(a.racine).as_posix()
        texte = f.read_bytes().decode("utf-8")
        if not politique.possible(texte):
            continue
        if not identifiants.json_lisible(texte, f):
            refus.append(f"{politique.masquer(relatif)} : JSON illisible")
            continue
        nouveau, changes, non_couverts = migrer_texte(relatif, texte, politique)
        refus += non_couverts
        champs += changes
        if nouveau != texte:
            a_ecrire.append((f, nouveau))
            print(f"{politique.masquer(relatif)} : {sum(changes.values())} champ(s)")
    if refus:
        print(f"noms_proteges : {len(refus)} occurrence(s) non couverte(s), rien d'écrit", file=sys.stderr)
        for x in refus:
            print(f"  - {x}", file=sys.stderr)
        return 1
    if not a.dry_run:
        for f, nouveau in a_ecrire:
            _ecrire(f, nouveau)
    for champ, n in sorted(champs.items(), key=lambda x: (-x[1], x[0])):
        print(f"  {n:>4}  {champ}")
    print(f"{sum(champs.values())} champ(s) dans {len(a_ecrire)} fichier(s){' (essai à blanc)' if a.dry_run else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
