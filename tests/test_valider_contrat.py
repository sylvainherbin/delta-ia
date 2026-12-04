"""SPEC §7.1 et §7.7 : chaque quotidien écrit sous le contrat de l'équipe déclare `"contrat": "equipe-1"` ;
`debut_equipe` est la date du premier qui le déclare, jamais une date inscrite. Témoins par le vrai valider.py
(`valider.valider`) sur données inertes : copies des archives réelles ou quotidiens synthétiques dans tmp_path."""

import json
import shutil
from datetime import date

import pytest

import etat
import valider
from conftest import FIXTURES_PROFILS, RACINE, ecrire_quotidien, element_depuis_brut
from deltalib import equipe, profil
from deltalib.couches import classement as cl
from test_etat import faux_mcp, maison_factice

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


# --- C2 : le quotidien du jour sans contrat garde son schéma d'origine ; sous contrat, le refus reste strict ---------

def test_quotidien_du_jour_sans_contrat_juge_sous_son_schema_d_origine(tmp_path):
    racine = _racine(tmp_path)
    element = element_depuis_brut({"id": "entree", "produit": "codex", "titre": "Nouveauté", "url": URL})
    element.update(projets_concernes=["projet-retire"],
                   contexte_sections={"projet.retire": {"sha1": "a" * 40, "pourquoi": "Section retirée depuis."}})
    f = ecrire_quotidien(racine, "openai", {}, "2026-01-12", extra_elements=[element])
    hors_contexte = ("hors de CONTEXTE.md §2", "ctx-id inconnu de CONTEXTE.md")
    assert [e for e in _erreurs(racine) if any(m in e for m in hors_contexte)] == []
    doc = json.loads(f.read_text(encoding="utf-8"))
    doc["contrat"] = profil.CONTRAT_EQUIPE
    doc["elements"][0]["impact_equipe"] = None
    f.write_text(json.dumps(doc), encoding="utf-8")
    refus = [e for e in _erreurs(racine) if any(m in e for m in hors_contexte)]
    assert len(refus) == 2 and all(e.startswith("2026-01-12.json elements[0]") for e in refus), refus


# --- C1 : T-PREMIER-PASSAGE, le premier passage sous contrat rejoué avec les vrais scripts dans l'ordre du skill -----

SKILL_CLAUDE = RACINE / ".claude" / "skills" / "delta" / "SKILL.md"
REPERES = {  # repère du skill (commande ou titre d'étape) -> étape rejouée
    "`.venv/bin/python scripts/etat.py`": "etat",
    "3. **Synthèse** dans `docs/data/p/J.json`": "quotidien",
    "`.venv/bin/python scripts/fetch.py --kb claude-code claude`": "base",
    "`.venv/bin/python scripts/valider.py --perimetre p --date $J": "valider",
}
PRATIQUE = ("## Pratiques\n<!-- ctx-id: methode.modeles-equipe -->\n"
            "| relecteur-codex | relecture-diff | modele-exemple | high | fiche-exemple |\n")
FICHE = {"id": "fiche-exemple", "usage": "claude --model modele-exemple",
         "sources": [{"url": "https://example.org/modeles", "officielle": True}]}
PRODUIT = {"claude": "claude-code", "openai": "codex"}
RELEVER = etat.relever  # le vrai relevé, gardé avant que le témoin n'en fige l'horodatage


def ordre_du_skill(texte):
    """Étapes du périmètre `claude` de /delta (section 1 du skill), dans l'ordre où le skill les écrit."""
    section = texte[texte.index("## 1. Pour chaque périmètre"):texte.index("## 2. Fin de passage")]
    vus = []
    for repere, etape in REPERES.items():
        i = section.find(repere)
        while i >= 0:
            vus.append((i, etape))
            i = section.find(repere, i + 1)
    return [etape for _, etape in sorted(vus)]


def _passage(racine, perimetre, jour, contrat):
    element = element_depuis_brut({"id": f"entree-{jour}", "produit": PRODUIT[perimetre], "titre": "Nouveauté",
                                   "url": URL}, impact="nul")
    if contrat:
        element["impact_equipe"] = IMPACT
    f = ecrire_quotidien(racine, perimetre, {}, jour, extra_elements=[element])
    if contrat:
        f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "contrat": profil.CONTRAT_EQUIPE}),
                     encoding="utf-8")


def _releve(racine, monkeypatch, releve_le):
    """Les vrais etat.main et equipe.conseils ; seuls la lecture de la machine et l'écriture d'OPÉRER sont remplacées."""
    maison = racine.parent / "maison"
    releve = RELEVER(maison if maison.exists() else maison_factice(maison), lister_mcp=faux_mcp)
    monkeypatch.setattr(etat, "relever", lambda: {**releve, "releve_le": releve_le})
    monkeypatch.setattr(etat.organisation, "ecrire_releve", lambda racine: None)
    assert etat.main(["--racine", str(racine)]) == 0


def _racine_du_passage(tmp_path, monkeypatch):
    racine = tmp_path / "depot"
    racine.mkdir()
    (racine / "CONTEXTE.md").write_text((FIXTURES_PROFILS / "camille" / "CONTEXTE.md").read_text(encoding="utf-8")
                                         + "\n" + PRATIQUE, encoding="utf-8")
    _passage(racine, "claude", "2026-12-04", contrat=False)  # veille : archive sans contrat
    _releve(racine, monkeypatch, "2026-12-04T03:30:00+00:00")
    assert profil.debut_equipe(racine) is None and "conseils_roles" not in _etat(racine)
    return racine


def _etat(racine):
    return json.loads((racine / "docs" / "data" / "etat.json").read_text(encoding="utf-8"))


def _valider_jour(racine, perimetre, jour):
    """Erreurs d'etat.json et du contrat : celles que l'ordre des étapes décide (le reste dépend des fixtures)."""
    erreurs = _erreurs(racine, perimetre, jour)
    return [e for e in erreurs if e.startswith("etat.json")] + _contrat(erreurs)


def test_T_PREMIER_PASSAGE_route_claude(tmp_path, monkeypatch):
    """Premier quotidien sous contrat écrit par /delta : étapes du skill rejouées dans son ordre, puis valider.py vert,
    et etat.json porte les conseils calculés sur le quotidien du jour et sur la base mise à jour."""
    racine = _racine_du_passage(tmp_path, monkeypatch)
    jour, erreurs = "2026-12-05", None
    for etape in ordre_du_skill(SKILL_CLAUDE.read_text(encoding="utf-8")):
        if etape == "etat":
            _releve(racine, monkeypatch, f"{jour}T03:30:00+00:00")
        elif etape == "quotidien":
            _passage(racine, "claude", jour, contrat=True)
        elif etape == "base":  # la base ajoute la fiche citée par la pratique : les conseils changent ici
            base = racine / "docs" / "data" / "kb" / "claude"
            base.mkdir(parents=True, exist_ok=True)
            (base / "fonctionnalites.json").write_text(json.dumps({"entrees": [FICHE]}), encoding="utf-8")
        else:
            erreurs = _valider_jour(racine, "claude", jour)
    assert profil.debut_equipe(racine) == jour
    assert erreurs == [], erreurs
    assert _etat(racine)["conseils_roles"] == equipe.conseils(racine) != []


def test_T_PREMIER_PASSAGE_route_openai(tmp_path, monkeypatch):
    """Premier quotidien sous contrat écrit par $delta (Claude sauté) : la route Codex n'écrit pas etat.json (SPEC §3) ;
    l'état relevé la veille reste valide, et les deux validations sont vertes."""
    racine = _racine_du_passage(tmp_path, monkeypatch)
    jour = "2026-12-05"
    _passage(racine, "openai", jour, contrat=True)
    assert profil.debut_equipe(racine) == jour
    assert _valider_jour(racine, "openai", jour) == []
    assert _valider_jour(racine, "claude", jour) == []
    _releve(racine, monkeypatch, f"{jour}T23:30:00+00:00")  # relevé suivant (lendemain à Paris) : conseils exigés
    etat_json = racine / "docs" / "data" / "etat.json"
    etat_json.write_text(json.dumps({k: v for k, v in _etat(racine).items() if k != "conseils_roles"}), encoding="utf-8")
    assert _valider_jour(racine, "claude", jour) == [
        "etat.json: conseils_roles doit reproduire les pratiques déclarées rattachées aux fiches sourcées"]


def test_ordre_du_skill_etat_releve_apres_le_quotidien_et_la_base():
    """Le second relevé de /delta suit le fichier du jour et la base, et précède la validation ; la route Codex
    (skill et sa copie) ne lance pas etat.py, qu'elle ne peut pas écrire (SPEC §3)."""
    assert ordre_du_skill(SKILL_CLAUDE.read_text(encoding="utf-8")) == ["etat", "quotidien", "base", "etat", "valider"]
    for texte in (".agents/skills/delta/SKILL.md", "prompts/codex-delta.md"):
        assert "scripts/etat.py" not in (RACINE / texte).read_text(encoding="utf-8"), texte


def test_jour_du_releve_a_paris():
    assert valider.jour_du_releve("2026-12-04T23:30:00+00:00") == "2026-12-05"
    assert valider.jour_du_releve("2026-12-04T03:30:00Z") == "2026-12-04"
    assert valider.jour_du_releve("illisible") is None
