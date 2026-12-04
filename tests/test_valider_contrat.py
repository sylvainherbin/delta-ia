"""SPEC §7.1 et §7.7 : chaque quotidien écrit sous le contrat de l'équipe déclare `"contrat": "equipe-1"` ;
`debut_equipe` est la date du premier qui le déclare, jamais une date inscrite. Témoins par le vrai valider.py
(`valider.valider`) sur données inertes : copies des archives réelles ou quotidiens synthétiques dans tmp_path."""

import json
import shutil
from datetime import date

import pytest

import valider
from conftest import FIXTURES_PROFILS, RACINE, ecrire_quotidien, element_depuis_brut
from deltalib import profil
from deltalib.couches import classement as cl

URL = "https://example.org/notes"
IMPACT = {"roles": ["chef-banc"], "outil": "Codex CLI", "niveau": "agir", "action": "Vérifier au banc.",
          "commande": None, "url": URL}
ARCHIVES = ("2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04")


def _racine(tmp_path):
    (tmp_path / "CONTEXTE.md").write_text((FIXTURES_PROFILS / "camille" / "CONTEXTE.md").read_text(encoding="utf-8"),
                                          encoding="utf-8")
    return tmp_path


def _quotidien(racine, perimetre, jour, contrat=None, impact_equipe=False):
    element = element_depuis_brut({"id": f"entree-{jour}", "produit": "codex", "titre": "Nouveauté", "url": URL},
                                  impact="nul")
    if impact_equipe:
        element["impact_equipe"] = IMPACT
    f = ecrire_quotidien(racine, perimetre, {}, jour, extra_elements=[element])
    if contrat is not None:
        f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "contrat": contrat}), encoding="utf-8")
    return f


def _erreurs(racine, perimetre="openai", jour="2026-01-12"):
    return valider.valider(perimetre, racine, date.fromisoformat(jour), None, racine / "CONTEXTE.md").erreurs


def _contrat(erreurs):
    return [e for e in erreurs if "`contrat`" in e or "impact_equipe absent" in e]


# --- Témoin 1 : les archives du 30/11 au 04/12, sans le champ, gardent leur schéma d'origine ------------------------

@pytest.mark.parametrize("perimetre", ["claude", "openai", "actu"])
def test_temoin_archives_du_30_11_au_04_12_sans_contrat_acceptees(tmp_path, perimetre):
    racine = tmp_path / "depot"
    copies = []
    for jour in ARCHIVES:
        source = RACINE / "docs" / "data" / perimetre / f"{jour}.json"
        if source.exists():
            cible = racine / "docs" / "data" / perimetre / source.name
            cible.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, cible)
            copies.append(jour)
    assert copies, f"aucune archive {perimetre} du 30/11 au 04/12 à copier"
    assert all("contrat" not in json.loads((racine / "docs" / "data" / perimetre / f"{j}.json").read_text(encoding="utf-8"))
               for j in copies), "témoin : archives écrites avant le contrat"
    shutil.copyfile(RACINE / "CONTEXTE.md", racine / "CONTEXTE.md")
    assert profil.debut_equipe(racine) is None
    assert _contrat(_erreurs(racine, perimetre, "2026-12-05")) == []


# --- Témoin 2 : après le premier quotidien sous contrat, une archive sans contrat est refusée -----------------------

def test_temoin_quotidien_sans_contrat_apres_le_premier_sous_contrat_refuse(tmp_path):
    racine = _racine(tmp_path)
    _quotidien(racine, "openai", "2026-01-09")
    _quotidien(racine, "openai", "2026-01-10", contrat="equipe-1", impact_equipe=True)
    _quotidien(racine, "openai", "2026-01-11")
    assert profil.debut_equipe(racine) == "2026-01-10"
    erreurs = _contrat(_erreurs(racine))
    assert [e.split(":")[0] for e in erreurs] == ["2026-01-11.json"]
    assert "`contrat` absent" in erreurs[0] and "2026-01-10" in erreurs[0]


def test_quotidien_sous_contrat_sans_impact_equipe_refuse(tmp_path):
    racine = _racine(tmp_path)
    _quotidien(racine, "openai", "2026-01-09")
    _quotidien(racine, "openai", "2026-01-10", contrat="equipe-1")
    erreurs = _contrat(_erreurs(racine))
    assert len(erreurs) == 1 and erreurs[0].startswith("2026-01-10.json elements[0]: impact_equipe absent")


def test_premier_contrat_d_un_autre_perimetre_vaut_pour_tous(tmp_path):
    racine = _racine(tmp_path)
    _quotidien(racine, "claude", "2026-01-10", contrat="equipe-1", impact_equipe=True)
    _quotidien(racine, "openai", "2026-01-09")
    _quotidien(racine, "openai", "2026-01-10")
    assert profil.debut_equipe(racine) == "2026-01-10"
    erreurs = _contrat(_erreurs(racine))
    assert [e.split(":")[0] for e in erreurs] == ["2026-01-10.json"]
    assert "`contrat` absent" in erreurs[0]


def test_contrat_inconnu_refuse_et_ne_compte_pas(tmp_path):
    racine = _racine(tmp_path)
    _quotidien(racine, "openai", "2026-01-10", contrat="equipe-2", impact_equipe=True)
    assert profil.debut_equipe(racine) is None
    erreurs = _contrat(_erreurs(racine))
    assert len(erreurs) == 1 and "`contrat` 'equipe-2' inconnu" in erreurs[0]


# --- Dérivation de debut_equipe ------------------------------------------------------------------------------------

def test_debut_equipe_derive_du_premier_quotidien_sous_contrat(tmp_path):
    assert profil.debut_equipe(tmp_path) is None
    for perimetre, jour, contrat in (("actu", "2026-03-02", "equipe-1"), ("openai", "2026-03-01", None),
                                     ("openai", "2026-03-04", "equipe-1"), ("claude", "2026-03-03", "equipe-1")):
        f = tmp_path / "docs" / "data" / perimetre / f"{jour}.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"date": jour, **({"contrat": contrat} if contrat else {})}), encoding="utf-8")
    assert profil.debut_equipe(tmp_path) == "2026-03-02"
    illisible = tmp_path / "docs" / "data" / "claude" / "2026-03-01.json"
    illisible.write_text('{"contrat": "equipe-1", ', encoding="utf-8")
    assert profil.debut_equipe(tmp_path) == "2026-03-02", "un fichier illisible ne compte pas (valider.py le refuse)"


def test_profil_yaml_ne_porte_plus_de_date():
    assert "debut_equipe" not in profil.charger(RACINE)
    assert profil.CONTRAT_EQUIPE == "equipe-1"


def test_contrat_classe_personnel_dans_la_couche_commune():
    assert cl.classer("quotidien", "contrat") == cl.PERSONNEL


def test_passages_ecrivent_le_contrat():
    for texte in (".claude/skills/delta/SKILL.md", ".agents/skills/delta/SKILL.md", "prompts/codex-delta.md"):
        assert '`"contrat": "equipe-1"`' in (RACINE / texte).read_text(encoding="utf-8"), texte
