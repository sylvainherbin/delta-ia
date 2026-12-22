"""D114 : index de recherche de la veille, sans modèle. Une ligne par élément des fichiers quotidiens publiés des trois
périmètres, écrite dans `docs/data/recherche.json`, pour que le site retrouve un mot dans `titre`, `resume`, `pour_toi` et
`action` sans charger chaque jour. Aucune phrase n'est rédigée : chaque valeur est recopiée de sa source, espaces réduits,
coupée à une longueur fixe. Fichier illisible : `statut: echec` et la raison, jamais une liste vide muette."""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date
from pathlib import Path

from . import identifiants, profil
from .couches.sentinelles import Detecteur
from .dates import maintenant_iso

PERIMETRES = ("claude", "actu", "openai")
FICHIER = Path("docs") / "data" / "recherche.json"
# longueur maximale de chaque champ recopié dans `texte` (le titre n'est pas coupé : il est court) ; le texte entier fait
# donc au plus 600 + 400 + 300 + 2 séparateurs de 3 caractères
MAX_RESUME, MAX_POUR_TOI, MAX_ACTION = 600, 400, 300
MAX_TEXTE = MAX_RESUME + MAX_POUR_TOI + MAX_ACTION + 2 * 3
SEPARATEUR = " · "
CHAMPS = {"genere_le", "statut", "raison", "sources", "total", "elements"}
CHAMPS_ELEMENT = {"id", "date", "perimetre", "titre", "impact", "texte"}
RE_JOUR = re.compile(r"\d{4}-\d{2}-\d{2}")
DONNEES_PRIVEES = Detecteur()
# Compte d'une personne : nommée, ou désignée par son rôle (D139), en forme longue ou courte. « le compte du propriétaire
# du dépôt » parle d'un tiers quelconque : c'est de la documentation, gardée.
COMPTE_NOMME = re.compile(r"\b(?:compte|profil)(?: personnel)? (?:d(?:e |['’])[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'-]+\b"
                          r"|du propriétaire\b(?: de l['’]instance\b|(?! d(?:e|u|es)\b| d['’])))")


def _lire_json(chemin: Path):
    return json.loads(chemin.read_text(encoding="utf-8"))


def _propre(v) -> str:
    """Texte recopié : NFC, espaces (retours à la ligne compris) réduits à un seul, vide si ce n'est pas une chaîne."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", v)).strip() if isinstance(v, str) else ""


def _coupe(s: str, maximum: int) -> str:
    """Coupe à `maximum` caractères au plus, sur une limite de mot, avec « … » ; `s` est rendu tel quel s'il tient."""
    if len(s) <= maximum:
        return s
    court = s[: maximum - 1]
    if " " in court and not s[maximum - 1].isspace():
        court = court.rsplit(" ", 1)[0]
    return court.rstrip(" ,;:.") + "…"


def _description_action(action) -> str:
    return _propre(action.get("description") if isinstance(action, dict) else action)


def _publiable(texte: str, ancien_profil: bool) -> str:
    """Garde les phrases consultables de la source ; l'index ne réexpose pas les données privées des archives."""
    phrases = re.split(r"(?<=[.!?])\s+", texte)
    return " ".join(s for s in phrases if not DONNEES_PRIVEES.motif(s) and not (ancien_profil and COMPTE_NOMME.search(s)))


def ligne(perimetre: str, jour: str, e: dict, debut_equipe: str | None = None) -> dict:
    ancien_profil = debut_equipe is not None and jour < debut_equipe
    morceaux = [_coupe(_publiable(_propre(e.get("resume")), ancien_profil), MAX_RESUME)]
    if not ancien_profil:
        morceaux.extend((_coupe(_publiable(_propre(e.get("pour_toi")), False), MAX_POUR_TOI),
                         _coupe(_publiable(_description_action(e.get("action")), False), MAX_ACTION)))
    impact = None if ancien_profil else e.get("impact")
    return {"id": e["id"], "date": jour, "perimetre": perimetre, "titre": _publiable(_propre(e.get("titre")), ancien_profil),
            "impact": impact if isinstance(impact, str) else None, "texte": SEPARATEUR.join(m for m in morceaux if m)}


def _cle(l: dict):
    return (l["date"], l["perimetre"], l["id"])


def construire(racine: Path, maintenant: str | None = None) -> dict:
    debut_equipe = profil.debut_equipe(racine)
    sources = {p: {"statut": "ok", "raison": None, "jours": []} for p in PERIMETRES}
    lignes: list[dict] = []
    for p in PERIMETRES:
        s = sources[p]
        for f in sorted((racine / "docs" / "data" / p).glob("????-??-??.json")):
            if not RE_JOUR.fullmatch(f.stem):
                continue
            try:
                date.fromisoformat(f.stem)
                q = _lire_json(f)
                if not isinstance(q, dict) or not isinstance(q.get("elements"), list):
                    raise ValueError("clé `elements` absente ou invalide")
                valides = [e for e in q["elements"] if isinstance(e, dict) and isinstance(e.get("id"), str)]
            except (OSError, ValueError) as err:
                s["statut"] = "echec"
                raison = f"{p}/{f.name} illisible : {err}"
                s["raison"] = f"{s['raison']} ; {raison}" if s["raison"] else raison
                continue
            s["jours"].append(f.stem)
            lignes.extend(ligne(p, f.stem, e, debut_equipe) for e in valides)
    lignes.sort(key=_cle, reverse=True)  # date décroissante, puis périmètre et id (ordre stable)
    pannes = [f"{nom} : {s['raison']}" for nom, s in sources.items() if s["statut"] != "ok"]
    return {"genere_le": maintenant or maintenant_iso(), "statut": "echec" if pannes else "ok",
            "raison": " | ".join(pannes) if pannes else None, "sources": sources, "total": len(lignes), "elements": lignes}


def _sans_horodatage(doc: dict) -> dict:
    return {k: v for k, v in doc.items() if k != "genere_le"}


def ecrire(racine: Path, doc: dict) -> bool:
    """Écrit `recherche.json` (JSON compact : le fichier est lu par le navigateur, pas par un humain). Vrai si le fichier a
    changé ; un contenu identique (hors `genere_le`) n'est pas réécrit."""
    chemin = racine / FICHIER
    if chemin.exists():
        try:
            if _sans_horodatage(_lire_json(chemin)) == _sans_horodatage(doc):
                return False
        except (OSError, ValueError):
            pass  # fichier existant illisible : repris à zéro
    # Index dérivé des quotidiens et de la base, déjà masqués : l'écriture passe quand même par la fonction masquée
    # de la règle identifiants-locaux, seule voie d'écriture d'une donnée publiée.
    identifiants.ecrire_json_masque(chemin, doc, racine=racine, separators=(",", ":"))
    return True
