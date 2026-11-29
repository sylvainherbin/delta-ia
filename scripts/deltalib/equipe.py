"""Impact de la veille et pratiques déclarées par l’équipe productrice."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

ROLES = ("superviseur", "chef-dev", "chef-desktop", "chef-banc", "chef-integration",
         "design-univers-3d", "design-desktop-univers", "dev-claude", "mission-codex",
         "relecteur-sonnet", "relecteur-codex")
TACHES = ("relecture-diff", "mission-code", "inventaire", "audit-transversal")
SECTION = "methode.modeles-equipe"


def erreur_impact(valeur, urls) -> str | None:
    if valeur is None:
        return None
    champs = {"roles", "outil", "niveau", "action", "commande", "url"}
    if not isinstance(valeur, dict) or set(valeur) != champs:
        return "impact_equipe attend roles, outil, niveau, action, commande et url"
    roles, niveau = valeur["roles"], valeur["niveau"]
    if not isinstance(roles, list) or any(r not in ROLES for r in roles) or len(set(roles)) != len(roles):
        return "impact_equipe.roles doit lister des rôles connus, sans doublon"
    if niveau not in ("agir", "surveiller", "sans_objet") or (not roles and niveau != "sans_objet"):
        return "impact_equipe.niveau ou attribution des rôles invalide"
    for champ in ("outil", "action", "commande"):
        v = valeur[champ]
        if v is not None and (not isinstance(v, str) or not v.strip()):
            return f"impact_equipe.{champ} doit être un texte non vide ou null"
    if niveau == "agir" and not valeur["action"]:
        return "impact_equipe.action est nécessaire pour agir"
    if (valeur["commande"] and not valeur["action"]) or (niveau == "sans_objet" and valeur["action"]):
        return "impact_equipe.action et commande incompatibles avec le niveau"
    url = valeur["url"]
    if not isinstance(url, str) or not url.startswith(("https://", "http://")) or url not in urls:
        return "impact_equipe.url doit être une URL de source de l’entrée"
    return None


def _source(offre, modele, effort):
    """Vérifie la correspondance de la fiche avant de publier le couple déclaré."""
    if not offre or offre.get("retiree"):
        return None
    if "modele" in offre:
        if offre["modele"] != modele or (effort and offre.get("effort") != effort):
            return None
    elif modele not in str(offre.get("usage", "")).split():
        return None
    for source in offre.get("sources", []):
        url = source.get("url")
        if source.get("officielle") and isinstance(url, str) and urlsplit(url).scheme == "https":
            return url
    return None


def conseils(racine: Path) -> list[dict]:
    """Joint le tableau de CONTEXTE aux fiches réellement présentes. Une référence périmée ne donne aucun conseil."""
    contexte = (racine / "CONTEXTE.md").read_text(encoding="utf-8")
    marque = f"<!-- ctx-id: {SECTION} -->"
    if marque not in contexte:
        return []
    section = re.split(r"^#{1,6} ", contexte.split(marque, 1)[1], maxsplit=1, flags=re.M)[0]
    base = racine / "docs/data/kb"
    fiches = {}
    for chemin in [base / "modeles.json", *sorted(base.glob("*/fonctionnalites.json")),
                   *sorted(base.glob("*/commandes.json")), *sorted(base.glob("*/parametres.json"))]:
        if not chemin.is_file():
            continue
        doc = json.loads(chemin.read_text(encoding="utf-8"))
        for fiche in doc["entrees"]:
            famille = doc.get("modeles", {}).get(fiche.get("modele"), {})
            fiches[fiche["id"]] = {**famille, **fiche}
    sortie = []
    couples = set()
    for ligne in section.splitlines():
        if not ligne.startswith("|") or not ligne.endswith("|"):
            continue
        cellules = [s.strip() for s in ligne[1:-1].split("|")]
        if cellules[0] == "Rôle" or set(cellules[0]) == {"-"}:
            continue
        if len(cellules) != 5:
            raise ValueError(f"tableau {SECTION} : cinq colonnes attendues")
        role, tache, modele, effort, ident = cellules
        if (role, tache) in couples or role not in ROLES or tache not in TACHES:
            raise ValueError(f"tableau {SECTION} : rôle ou tâche inconnu ou en double")
        couples.add((role, tache))
        effort = None if effort in ("—", "") else effort
        if effort not in (None, "low", "medium", "high", "xhigh", "max", "ultra"):
            raise ValueError(f"tableau {SECTION} : effort inconnu")
        source = _source(fiches.get(ident), modele, effort)
        if source:
            sortie.append({"role": role, "tache": tache, "modele": modele, "effort": effort,
                           "fiche": ident, "url": source, "pratique": SECTION})
    return sortie
