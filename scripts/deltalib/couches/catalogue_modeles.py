"""Lecture locale du catalogue des couples, partagée par le bilan, la politique et le lecteur Python."""

import json

from . import schemas
from .racines import Racines
from .stockage import ecrire

CHEMIN_MODELES = "kb/modeles.json"
FICHIER_PROPRE = "modeles-propres.json"


def ecrire_modeles_propres(racines: Racines, catalogue: dict) -> bool:
    return ecrire(racines.personnel / FICHIER_PROPRE,
                  {"schema": schemas.PERSONNEL, "schema_version": schemas.VERSION,
                   "vue": "modeles_propres", "catalogue": catalogue})


def lire_modeles(racines: Racines, *, dossier=None, document=None, personnel: bool = True) -> tuple[str | None, dict]:
    """Génération active et couples locaux, dédupliqués par identité. Le commun prime en cas de recouvrement.

    Le lecteur qui a déjà contrôlé le manifeste peut fournir son dossier et son document.
    """
    try:
        if dossier is None:
            actif = json.loads(racines.commun_actif.read_text(encoding="utf-8"))
            generation = actif["generation"]
            if not isinstance(generation, str) or not schemas.RE_GENERATION.fullmatch(generation):
                return None, {}
            dossier = racines.commun / generation
        if document is None:
            document = json.loads((dossier / CHEMIN_MODELES).read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError):
        return None, {}
    if not personnel:
        return dossier.name, document
    try:
        prive = json.loads((racines.personnel / FICHIER_PROPRE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dossier.name, document
    if not isinstance(prive, dict) or prive.get("schema") != schemas.PERSONNEL \
            or prive.get("schema_version") != schemas.VERSION or prive.get("vue") != "modeles_propres":
        return dossier.name, document
    catalogue = prive.get("catalogue")
    if not isinstance(catalogue, dict) or not isinstance(catalogue.get("entrees"), list) \
            or not isinstance(catalogue.get("modeles"), dict) or any(
                not isinstance(e, dict) or not isinstance(e.get("identite"), str)
                or not isinstance(e.get("modele"), str) or e["modele"] not in catalogue["modeles"]
                for e in catalogue["entrees"]):
        return dossier.name, document
    couples = {e["identite"]: e for e in document.get("entrees", [])}
    for e in catalogue["entrees"]:
        couples.setdefault(e["identite"], e)
    modeles = {**catalogue["modeles"], **document.get("modeles", {})}
    return dossier.name, {**document, "entrees": list(couples.values()), "modeles": modeles,
                          "total": len(couples), "total_modeles": len(modeles)}
