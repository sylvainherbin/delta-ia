"""O2 (26/09) : https://learn.chatgpt.com/docs/pricing.md suivie par empreinte de section (crédits, parrainage, limites).

Gabarit du 04/12/2026 (fixture `oa_pricing_20261204.md`, page réelle) : le chapeau de « Pricing » est vide, deux questions
suivies sont devenues des sections qui gardent leur ancienne ancre ; identifiants gardés quand le sens est le même,
`limites-consultation` ajouté (attendu 4, T-TARIFS)."""

import json

import pytest

import fetch
from conftest import FIXTURES, FauxClient
from deltalib.analyseurs.html_notes import parser_sections_suivies
from deltalib.modeles import FormatInattendu

PAGE = (FIXTURES / "oa_pricing_20261204.md").read_text(encoding="utf-8")
URL = "https://learn.chatgpt.com/docs/pricing.md"
IDS = ("plans-credits", "limites", "credits", "parrainage", "limites-atteintes", "limites-consultation")


def test_source_declaree(sources):
    s = sources["openai-tarifs"]
    assert s.perimetre == "openai" and s.statut == "a_valider" and s.officielle and s.options["suivre_revisions"]
    assert {c["id"] for c in s.options["sections"]} == set(IDS)


def test_sections_extrait_reel(sources):
    es = {e.id: e for e in parser_sections_suivies(PAGE, sources["openai-tarifs"])}
    assert set(es) == {f"openai-tarifs-{k}" for k in IDS}
    assert all(e.date_publication is None and e.contenu for e in es.values())
    assert "Referrals aren't currently available for ChatGPT Enterprise" in es["openai-tarifs-parrainage"].contenu
    assert es["openai-tarifs-parrainage"].url == "https://learn.chatgpt.com/docs/pricing#invite-friends-and-coworkers"
    # même sens que les anciennes questions : la page garde leur ancre au début de la section
    assert 'id="what-are-the-usage-limits-for-my-plan"' in es["openai-tarifs-limites"].contenu
    assert 'id="what-are-tokens-and-credits"' in es["openai-tarifs-credits"].contenu
    assert "Speed multipliers" not in es["openai-tarifs-limites"].contenu, "une section s'arrête à la suivante"
    assert "/status" in es["openai-tarifs-limites-consultation"].contenu
    assert "purchase additional" in es["openai-tarifs-limites-atteintes"].contenu


@pytest.mark.parametrize("titre,motif", [("## Invite friends and coworkers", "Invite friends"),
                                         ("## Included usage", "Included usage"),
                                         ("### Where can I see my current usage limits?", "Where can I see")])
def test_section_disparue_erreur_explicite(sources, titre, motif):
    with pytest.raises(FormatInattendu, match=motif):
        parser_sections_suivies(PAGE.replace(titre, "## Refer a friend"), sources["openai-tarifs"])


def test_revision_quand_une_section_change(tmp_path, monkeypatch):
    (tmp_path / "state").mkdir(); (tmp_path / "raw").mkdir()
    from conftest import ecrire_quotidien
    monkeypatch.setattr(fetch, "Client", lambda: FauxClient())
    fetch.main(["--racine", str(tmp_path), "--perimetre", "openai", "--depuis", "2026-09-20"])
    brut = json.loads((tmp_path / "raw" / "openai-nouveautes.json").read_text())
    ids = {n["id"] for n in brut["nouveautes"] if n["source_id"] == "openai-tarifs"}
    assert len(ids) == len(IDS), "premier passage : l'état actuel des sections arrive une fois"
    ecrire_quotidien(tmp_path, "openai", brut, "2026-09-26")
    assert fetch.main(["--racine", str(tmp_path), "--perimetre", "openai", "--valider", "--date", "2026-09-26"]) == 0
    # rien n'a changé : aucune nouveauté de la page
    fetch.main(["--racine", str(tmp_path), "--perimetre", "openai"])
    brut = json.loads((tmp_path / "raw" / "openai-nouveautes.json").read_text())
    assert not [n for n in brut["nouveautes"] if n["source_id"] == "openai-tarifs"]
    # le parrainage change : seule cette section revient, en révision
    change = PAGE.replace("Referrals aren't currently available for ChatGPT Enterprise.",
                          "Referrals are now available for ChatGPT Enterprise.")
    monkeypatch.setattr(fetch, "Client", lambda: FauxClient({URL: (change, "text/markdown")}))
    fetch.main(["--racine", str(tmp_path), "--perimetre", "openai"])
    brut = json.loads((tmp_path / "raw" / "openai-nouveautes.json").read_text())
    rev = [n for n in brut["nouveautes"] if n["source_id"] == "openai-tarifs"]
    assert [(n["id"], n.get("revision")) for n in rev] == [("openai-tarifs-parrainage", True)]
