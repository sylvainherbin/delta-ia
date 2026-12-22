"""Règle `noms-proteges` (D139) : aucun nom de personne dans ce que le dépôt publie ou fait lire aux modèles.

La liste des noms (la politique) reste hors du dépôt : un nom par ligne, dans le fichier que nomme `DELTA_NOMS_PROTEGES`,
sinon dans `~/.config/delta/noms-proteges.txt`. Absente, illisible ou vide : `PolitiqueAbsente`, jamais une garde muette.

La recherche ignore la casse. Un nom d'un seul mot se cherche en mot entier (`_`, `-` et `.` séparent) ; un nom de
plusieurs mots, et chaque paire de noms d'un mot, se cherchent aussi en forme collée, y compris au milieu d'un
identifiant plus long. Un fichier JSON se lit sur ses clés et ses chaînes décodées, champ par champ ; un autre, ligne par
ligne. Aucune fonction ne rend la valeur trouvée : le diagnostic nomme le fichier, le champ et la règle.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable, Iterator
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from . import identifiants

REGLE = "noms-proteges"
VARIABLE = "DELTA_NOMS_PROTEGES"
CHEMIN_PAR_DEFAUT = "~/.config/delta/noms-proteges.txt"
MASQUE = "[nom]"

# Ce que la garde lit : dossiers et fichiers servis, consignes et textes lus par les modèles.
DOSSIERS_GARDES = ("docs/assets/", "docs/commun/", "docs/data/", "mcp/lib/", ".claude/skills/", ".agents/skills/", "prompts/")
FICHIERS_GARDES = ("REGLES.md",)
# Texte de l'éditeur, cité tel quel : hors garde, à toute profondeur sous ces clés.
CLES_EDITEUR = frozenset({"sources", "description_source", "url", "id"})
# Les deux seules exceptions, temporaires : (début du chemin de fichier, champ ; `*` vaut une clé ou un rang).
EXCEPTIONS = (
    # Étage 2 : les versions passées des fiches se migrent avec leur propre contrôle.
    ("docs/data/kb/", ("entrees", "*", "historique")),
    # Livraison B : le titre est produit par fiches_modeles.py ; l'exception disparaît avec l'ancien libellé.
    ("docs/data/kb/modeles.json", ("modeles", "*", "description_commune")),
)

# Titre de `description_commune` : l'ancien libellé n'est reconnu que par sa partie neutre, suivie d'un nom de la politique.
TITRE_FORFAITS = "### Coût en quota sur les forfaits de l'instance"
DEBUT_TITRE_FORFAITS = "### Coût en quota sur les forfaits de "

RE_JETON_JSON = re.compile(r'"(?:[^"\\]|\\.)*"|[{}\[\],:]', re.S)


class PolitiqueAbsente(ValueError):
    """Aucune liste de noms lisible : la garde ne peut rien affirmer, donc elle échoue."""

    def __init__(self, cause: str):
        super().__init__(f"politique {REGLE} absente : fichier {cause} ({VARIABLE}, sinon {CHEMIN_PAR_DEFAUT})")


class Occurrence(NamedTuple):
    ou: str      # fichier, ou fichier:ligne, nom protégé masqué
    champ: str   # champ JSON, nom protégé masqué ; vide hors JSON


class ChaineJson(NamedTuple):
    champ: tuple          # clés et rangs, du document à la chaîne
    cle: bool             # vrai pour une clé, faux pour une valeur
    debut: int
    fin: int              # littéral, guillemets compris : texte[debut:fin]


class Politique:
    """Les noms protégés, compilés une fois. `motif` les trouve ; rien ne les affiche."""

    def __init__(self, noms: Iterable[str]):
        mots = [n.split() for n in noms]
        seuls = list(dict.fromkeys(m[0] for m in mots if len(m) == 1))
        colles = [r"[\s._-]*".join(map(re.escape, m)) for m in mots if len(m) > 1]
        colles += [re.escape(a + b) for a in seuls for b in seuls if a.lower() != b.lower()]
        entiers = "|".join(map(re.escape, sorted(seuls, key=len, reverse=True)))
        colles = sorted(dict.fromkeys(colles), key=len, reverse=True)
        self.motif = re.compile("|".join([*colles, *([rf"(?<![^\W_])(?:{entiers})(?![^\W_])"] if entiers else [])]), re.I)
        self._present = re.compile("|".join(map(re.escape, dict.fromkeys(m[0] for m in mots))) + r"|\\u", re.I)

    def __repr__(self) -> str:
        return f"<politique {REGLE}>"

    def trouve(self, texte: str) -> bool:
        return self.motif.search(texte) is not None

    def possible(self, texte: str) -> bool:
        """Faux si aucun nom ne peut figurer dans `texte`, même échappé (`\\uXXXX`) : évite de le découper."""
        return self._present.search(texte) is not None

    def est_un_nom(self, texte: str) -> bool:
        return self.motif.fullmatch(texte) is not None

    def masquer(self, texte: str) -> str:
        return self.motif.sub(MASQUE, texte)


def charger() -> Politique:
    """La politique de la machine ; `PolitiqueAbsente` si le fichier manque, ne se lit pas ou ne porte aucun nom."""
    chemin = Path(os.environ.get(VARIABLE) or CHEMIN_PAR_DEFAUT).expanduser()
    try:
        texte = chemin.read_text(encoding="utf-8-sig")  # un BOM collé au premier nom le rendrait introuvable
    except FileNotFoundError:
        raise PolitiqueAbsente("introuvable") from None
    except (OSError, UnicodeDecodeError):
        raise PolitiqueAbsente("illisible") from None
    noms = [ligne.strip() for ligne in texte.splitlines() if ligne.strip()]
    if not noms:
        raise PolitiqueAbsente("vide")
    return Politique(noms)


def est_garde(relatif: str) -> bool:
    """Vrai si la garde lit ce fichier (chemin relatif à la racine du dépôt)."""
    return (relatif in FICHIERS_GARDES or relatif.startswith(DOSSIERS_GARDES)
            or (relatif.startswith("docs/") and PurePosixPath(relatif).suffix == ".html"))


def est_exempte(relatif: str, champ: tuple) -> bool:
    """Vrai pour le texte de l'éditeur (`CLES_EDITEUR`) et pour les deux `EXCEPTIONS`."""
    if not CLES_EDITEUR.isdisjoint(champ):
        return True
    return any(relatif.startswith(debut) and len(champ) >= len(motif)
               and all(m in ("*", c) for m, c in zip(motif, champ))
               for debut, motif in EXCEPTIONS)


def nom_du_champ(champ: tuple) -> str:
    return "".join(f"[{c}]" if isinstance(c, int) else f".{c}" for c in champ).lstrip(".") or "(document)"


def chaines(texte: str) -> Iterator[ChaineJson]:
    """Clés et valeurs textuelles d'un document JSON valide, avec leur champ et leur place exacte dans `texte`."""
    pile: list = []       # une clé (objet) ou un rang (tableau) par niveau ouvert
    attend_cle = False
    for m in RE_JETON_JSON.finditer(texte):
        jeton = m.group(0)
        if jeton == "{":
            pile.append(None)
            attend_cle = True
        elif jeton == "[":
            pile.append(0)
            attend_cle = False
        elif jeton in "}]":
            pile.pop()
            attend_cle = False
        elif jeton == ",":
            if isinstance(pile[-1], int):
                pile[-1] += 1
            else:
                attend_cle = True
        elif jeton == ":":
            attend_cle = False
        elif attend_cle:
            pile[-1] = json.loads(jeton)
            yield ChaineJson(tuple(pile), True, m.start(), m.end())
        else:
            yield ChaineJson(tuple(pile), False, m.start(), m.end())


def occurrences(relatif: str, texte: str, politique: Politique) -> list[Occurrence]:
    """Noms protégés d'un fichier gardé, exceptions ôtées, sans jamais en recopier la valeur."""
    ou = politique.masquer(relatif)
    trouvees = [Occurrence(ou, "(nom du fichier)")] if politique.trouve(relatif) else []
    if not politique.possible(texte):
        return trouvees
    if identifiants.est_json(relatif) and identifiants.json_lisible(texte, relatif):
        par_ligne = relatif.endswith(".jsonl")
        for n, document in enumerate(identifiants.lignes(texte, True) if par_ligne else [texte], 1):
            for c in chaines(document):
                if politique.trouve(json.loads(document[c.debut:c.fin])) and not est_exempte(relatif, c.champ):
                    trouvees.append(Occurrence(f"{ou}:{n}" if par_ligne else ou, politique.masquer(nom_du_champ(c.champ))))
        return trouvees
    return trouvees + [Occurrence(f"{ou}:{n}", "") for n, ligne in enumerate(texte.splitlines(), 1) if politique.trouve(ligne)]


def titre_forfaits_neutre(document, politique: Politique):
    """Copie de `document` (catalogue de modèles) où l'ancien titre des forfaits, dans `modeles.*.description_commune`,
    devient le nouveau. Rien d'autre ne change : toute autre différence reste visible à la comparaison."""
    modeles = document.get("modeles") if isinstance(document, dict) else None
    if not isinstance(modeles, dict):
        return document

    def ligne_neutre(ligne: str) -> str:
        ancien = ligne.startswith(DEBUT_TITRE_FORFAITS) and politique.est_un_nom(ligne[len(DEBUT_TITRE_FORFAITS):])
        return TITRE_FORFAITS if ancien else ligne

    def modele_neutre(modele):
        if not isinstance(modele, dict) or not isinstance(modele.get("description_commune"), str):
            return modele
        lignes = modele["description_commune"].split("\n")
        return {**modele, "description_commune": "\n".join(map(ligne_neutre, lignes))}

    return {**document, "modeles": {cle: modele_neutre(m) for cle, m in modeles.items()}}
