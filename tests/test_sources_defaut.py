"""Sources en défaut du 04/12/2026 : tableau des dépréciations OpenAI sous parent (gabarit du 13/11/2026), relecture au
changement de gabarit, résumé des échéances en échec, URL finale après redirection, échecs consécutifs par source (veille
et pont des réglages) ; corrections c1 (URL finale dans tout échec, changelog des apps Claude, partiel avec retraits, motif
masqué, message de boîte du pont, premières annonces). Échantillons réels du 04/12/2026 (tests/fixtures/deprec_openai_20261204.md,
tests/fixtures/claude_changelog_20261204.html), client simulé, aucun réseau. Les symboles ajoutés par la branche sont importés dans les tests : sur la base, chaque test échoue par son nom."""

import io
import json
import re
import sys
from datetime import date, datetime, timezone

import pytest
import requests
import yaml

import fetch
from conftest import FIXTURES, RACINE, FauxClient
from deltalib.echeances import extraire_retraits, resume_echeances
from deltalib.modeles import ErreurReseau, FormatInattendu
from deltalib.passage import Echec
from test_etape_2c import URL_ANTHROPIC, URL_OPENAI, PAGE_OPENAI, dossiers, lire, passage, valider
from test_etape_2d import avancer as avancer_jour
from test_etape_2d import ech, ids_ech, jour_fige
from test_reglages_pont import FAMILLE, utilisateur_injecte

PAGE_1204 = (FIXTURES / "deprec_openai_20261204.md").read_text(encoding="utf-8")
MODELES_11_12 = ["gpt-5", "gpt-5-mini", "gpt-5-nano", "gpt-5-pro", "o3", "o3-pro"]
ID_FT_J14 = "echeance-openai-deprecations-self-serve-fine-tuning-job-creation-2026-12-15-j14"
AUCUN_RETRAIT = "aucun retrait extrait de la page : gabarit changé ?"


def id_ech(modele, palier):
    return f"echeance-openai-deprecations-{modele}-2026-12-11-{palier}"


def etat(tmp_path, perimetre, **extra):
    from deltalib.etat import ecrire_json
    ecrire_json(tmp_path / "state" / f"{perimetre}.json", {"version": 1, "maj_le": "2026-11-01T10:00:00+00:00",
                                                           "vus": {"x": {"source_id": "autre"}}, **extra})


@pytest.fixture
def racine(tmp_path):
    dossiers(tmp_path)
    return tmp_path


# --- T-DEPREC-TABLEAU, T-DEPREC-ANCIEN : tableau posé sous le parent ---------------------------------------------

def test_deprec_tableau_sous_parent_donne_les_retraits_du_11_12(sources):
    """T-DEPREC-TABLEAU (attendu 1) : sur la base, aucune ligne d'un tableau posé sous un parent n'est lue."""
    s = sources["openai-deprecations"]
    retraits, _ = extraire_retraits(PAGE_1204, s)
    assert sorted(r.cle for r in retraits if r.date_retrait == "2026-12-11") == MODELES_11_12
    par = {(r.cle, r.date_retrait): r for r in retraits}
    gpt5 = par[("gpt-5", "2026-12-11")]
    assert gpt5.date_annonce == "2026-06-11" and gpt5.remplacement == "gpt-6.2-sol"
    assert gpt5.url == "https://developers.openai.com/api/docs/deprecations#upcoming-deprecations"
    ft = par[("self-serve-fine-tuning-job-creation", "2026-12-15")]
    assert ft.url.endswith("#feature-and-endpoint-deprecations"), "parent des fonctionnalités, facultatif"
    from deltalib.analyseurs.html_notes import parser_annonces_datees
    annonces = {e.id: e for e in parser_annonces_datees(PAGE_1204, s)}
    assert annonces["openai-deprecations-2026-12-11-gpt-5"].date_publication == "2026-06-11", "date d'annonce : « Notice date »"


def test_deprec_ancien_gabarit_sans_tableau_sous_parent(sources):
    """T-DEPREC-ANCIEN : la page du 01/10 n'a aucune ligne sous un parent ; ses retraits restent ceux de ses annonces
    (tests de tests/test_etape_2c.py et tests/test_etape_2d.py inchangés)."""
    from deltalib.analyseurs.html_notes import rangees_parents
    from deltalib.kb.markdown import sections
    s = sources["openai-deprecations"]
    assert list(rangees_parents(*sections(PAGE_OPENAI), s)) == []
    retraits, _ = extraire_retraits(PAGE_OPENAI, s)
    assert ("gpt-5-4-cyber", "2026-10-01") in {(r.cle, r.date_retrait) for r in retraits}


# --- T-ECHEANCE-RATTRAPAGE ---------------------------------------------------------------------------------------

def test_echeance_rattrapage_j14_le_05_12_puis_j1_le_10_12_sans_doublon(racine, monkeypatch):
    """T-ECHEANCE-RATTRAPAGE : aucun passage à J-14 (27/11) ; le 05/12 rattrape le palier j14, le 10/12 donne j1, et les
    identifiants inscrits dans `vus` ne reviennent pas d'un jour sur l'autre."""
    etat(racine, "openai")
    page = {URL_OPENAI: (PAGE_1204, "text/markdown; charset=utf-8")}
    b05 = avancer_jour(racine, monkeypatch, "openai", "2026-12-05", page)
    du_11 = [n for n in ech(b05) if "-2026-12-11-" in n["id"]]
    assert sorted(n["id"] for n in du_11) == sorted(id_ech(m, "j14") for m in MODELES_11_12)
    assert all(n["titre"].endswith("(dans 6 jours)") for n in du_11)
    assert ID_FT_J14 in ids_ech(b05)
    assert ech(avancer_jour(racine, monkeypatch, "openai", "2026-12-06", page)) == [], "déjà vues : aucun doublon"
    b10 = avancer_jour(racine, monkeypatch, "openai", "2026-12-10", page)
    assert ids_ech(b10) == sorted(id_ech(m, "j1") for m in MODELES_11_12), "j1 seul ; j14 du 15/12 déjà vu"
    assert all(n["titre"].endswith("(dans 1 jour)") for n in ech(b10))
    assert ech(avancer_jour(racine, monkeypatch, "openai", "2026-12-10", page)) == [], "même jour relancé"
    vus = lire(racine / "state" / "openai.json")["vus"]
    assert {id_ech(m, p) for m in MODELES_11_12 for p in ("j14", "j1")} <= set(vus)
    r = lire(racine / "raw" / "echeances.json")
    assert r["sources"]["openai"]["statut"] == "ok"


# --- T-RESUME-PARTIEL --------------------------------------------------------------------------------------------

def test_resume_partiel_page_lue_sans_retrait_est_un_echec(sources):
    """T-RESUME-PARTIEL (attendu 3) : sur la base, une page lue sans aucun retrait rendait `ok` avec une liste vide."""
    s = sources["openai-deprecations"]
    echecs = [Echec(s.id, s.url, AUCUN_RETRAIT, partiel=True)]
    r = resume_echeances("openai", [s], {s.id: (s, [], [])}, echecs, date(2026, 12, 4), "2026-12-04T05:00:00+00:00")
    assert r["statut"] == "echec" and r["echeances"] == []
    assert r["raison"] == f"openai-deprecations : {AUCUN_RETRAIT}", "message dit une fois, pas répété par l'échec partiel"


def test_resume_partiel_extraction_en_echec_cite_son_erreur(sources):
    """T-RESUME-PARTIEL (attendu 3) : un échec partiel (extraction des retraits) n'est plus tu dans la raison."""
    s = sources["openai-deprecations"]
    erreur = "échéances : extraction des retraits en échec (ValueError: tableau illisible)"
    r = resume_echeances("openai", [s], {}, [Echec(s.id, s.url, erreur, partiel=True)], date(2026, 12, 4), "2026-12-04T05:00:00+00:00")
    assert r["statut"] == "echec" and r["raison"] == f"openai-deprecations : {erreur}"


# --- T-SANS-INONDATION -------------------------------------------------------------------------------------------

def test_sans_inondation_apres_changement_de_gabarit(racine, monkeypatch):
    """T-SANS-INONDATION (attendu 2) : l'état porte les identifiants de l'ancien gabarit (page du 01/10 validée) ; la page du
    04/12 n'en garde aucun : un seul élément d'état initial, aucune nouveauté par annonce."""
    etat(racine, "openai")
    avancer_jour(racine, monkeypatch, "openai", "2026-12-03")  # page de l'ancien gabarit (échantillon du 01/10)
    vus = lire(racine / "state" / "openai.json")["vus"]
    anciens = [i for i in vus if re.match(r"openai-deprecations-\d{4}-\d{2}-\d{2}-", i)]
    assert len(anciens) > 10, "identifiants d'annonce de l'ancien gabarit inscrits"
    page = {URL_OPENAI: (PAGE_1204, "text/markdown; charset=utf-8")}
    b04 = avancer_jour(racine, monkeypatch, "openai", "2026-12-04", page)
    assert not [e for e in b04["sources_en_echec"] if e["id"] == "openai-deprecations" and not e["partiel"]]
    annonces = [n["id"] for n in b04["nouveautes"] if re.match(r"openai-deprecations-\d{4}-\d{2}-\d{2}-", n["id"])]
    assert annonces == [], "aucune nouveauté par annonce"
    (groupe,) = [n for n in b04["nouveautes"] if "-gabarit-" in n["id"]]
    assert groupe["id"].startswith("etat-initial-openai-") and "Gabarit de page changé (openai-deprecations)" in groupe["contenu"]
    assert "openai-deprecations-2026-12-11-gpt-5" in b04["ignores"]
    b05 = avancer_jour(racine, monkeypatch, "openai", "2026-12-05", page)
    assert [n for n in b05["nouveautes"] if n["source_id"] == "openai-deprecations"] == [], "relu une fois, pas chaque jour"


# --- T-REDIRECTION -----------------------------------------------------------------------------------------------

FINALE = "https://claude.com/changelog"
MENTION_FINALE = f" (URL finale {FINALE}, après 1 redirection(s))"
PAGE_SANS_CARTE = "<!DOCTYPE html><html><body></body></html>"


class Redirige:
    """Client simulé : toute URL demandée est servie après une redirection 301 vers `FINALE`."""

    def __init__(self, texte=PAGE_SANS_CARTE):
        self.texte = texte

    def get(self, url, accept=None):
        from deltalib.http import Reponse
        return Reponse(FINALE, 200, "text/html; charset=utf-8", self.texte, ((301, url),))


def test_redirection_page_html_cite_l_url_finale(sources):
    """T-REDIRECTION (attendu 5) : Markdown attendu, HTML reçu après redirection : le message cite l'URL finale. c1 S1 : la
    mention est composée par le passage (`message_echec`) et non plus par l'analyseur, d'où l'appel par `recuperer`."""
    from deltalib.passage import recuperer
    s = sources["claude-platform-notes"]
    _, echecs, traitees, _ = recuperer([s], Redirige())
    assert traitees == [] and [(e.id, e.partiel) for e in echecs] == [(s.id, False)]
    assert echecs[0].erreur == "FormatInattendu: page HTML reçue alors que du Markdown était attendu" + MENTION_FINALE


def test_redirection_tout_analyseur_cite_l_url_finale(sources):
    """T-REDIRECTION-TOUT (c1 S1) : sur la base, seul le cas « Markdown attendu » de `html_notes` citait l'URL finale ; le
    changelog redirigé sans carte (`html_changelog`) levait FormatInattendu sans elle."""
    from deltalib.passage import recuperer
    s = sources["claude-apps-notes"]
    _, echecs, _, _ = recuperer([s], Redirige())
    (e,) = echecs
    assert e.erreur == ("FormatInattendu: aucune carte `article[data-post]` : gabarit de claude.com/changelog changé ?"
                        + MENTION_FINALE)


def test_redirection_echec_partiel_d_echeances_cite_l_url_finale(sources):
    """T-REDIRECTION-TOUT (c1 S1) : l'échec partiel des échéances, signalé après `recuperer`, cite l'URL finale de la page lue ;
    sans redirection, le message reste nu."""
    from deltalib.http import Reponse
    from deltalib.passage import echeances_du_jour
    s = sources["openai-deprecations"]
    redirigee = Reponse(FINALE, 200, "text/markdown", "", ((301, s.url),))
    for reponse, suffixe in ((redirigee, MENTION_FINALE), (Reponse(s.url, 200, "text/markdown", ""), "")):
        echecs = []
        echeances_du_jour({s.id: (s, [], [])}, {"vus": {}}, date(2026, 12, 4), echecs, {s.id: reponse})
        assert [(e.id, e.partiel, e.erreur) for e in echecs] == [(s.id, True, f"échéances : 1 signalement(s) — {AUCUN_RETRAIT}"
                                                                  + suffixe)]


def test_redirection_refus_http_ne_reprend_pas_la_reponse_precedente(sources, monkeypatch):
    """T-REDIRECTION-TOUT (c1 S1) : un refus HTTP cite lui-même son URL finale (`Client.get`) ; le passage n'y ajoute pas
    celle d'une requête précédente, redirigée, de la même source."""
    import deltalib.passage as P
    s = sources["claude-platform-notes"]

    def deux_pages(source, client, borne=None):
        client.get("https://exemple.test/index")
        client.get("https://exemple.test/article")

    class IndexPuisRefus(Redirige):
        def get(self, url, accept=None):
            if url.endswith("/article"):
                raise ErreurReseau(f"HTTP 404 pour {url}")
            return super().get(url, accept)

    monkeypatch.setitem(P.ANALYSEURS, s.type, deux_pages)
    _, echecs, _, _ = P.recuperer([s], IndexPuisRefus())
    assert [e.erreur for e in echecs] == ["ErreurReseau: HTTP 404 pour https://exemple.test/article"]


# --- T-CHANGELOG (c1 S2) : notes des apps Claude lues sur claude.com/changelog --------------------------------------

CHANGELOG_1204 = (FIXTURES / "claude_changelog_20261204.html").read_text(encoding="utf-8")
DATES_CHANGELOG = ["2026-12-02", "2026-12-01", "2026-11-30", "2026-11-24", "2026-11-20"]


def test_changelog_une_entree_par_date_meme_identifiants(sources, client):
    """T-CHANGELOG (c1 S2) : échantillon réel du 04/12/2026, 20 cartes sur 5 dates : une entrée par date (D1), identifiant
    `claude-apps-notes-<date>` des notes du centre d'aide, `version` null, une puce par carte ; même résultat par `analyser`."""
    from deltalib.analyseurs import html_notes
    s = sources["claude-apps-notes"]
    els = html_notes.parser_html_changelog(CHANGELOG_1204, s)
    assert [e.id for e in els] == [f"claude-apps-notes-{d}" for d in DATES_CHANGELOG]
    assert [e.date_publication for e in els] == DATES_CHANGELOG
    assert all(e.version is None and e.produit == "claude" and e.source_id == s.id for e in els)
    assert [sum(ligne.startswith("- **") for ligne in e.contenu.splitlines()) for e in els] == [3, 3, 2, 7, 5]
    assert els[0].titre.startswith("Control mobile app access for your organization ; ")
    assert "(https://claude.com/changelog/control-claude-mobile-access)" in els[0].contenu
    assert [e.id for e in html_notes.analyser(s, client).elements] == [e.id for e in els]


def test_changelog_sans_carte_leve_format_inattendu(sources):
    """T-CHANGELOG (c1 S2) : aucune carte `article[data-post]` : FormatInattendu nommé, jamais une liste vide."""
    from deltalib.analyseurs.html_notes import parser_html_changelog
    with pytest.raises(FormatInattendu, match=re.escape("aucune carte `article[data-post]`")) as e:
        parser_html_changelog(PAGE_SANS_CARTE, sources["claude-apps-notes"])
    assert type(e.value).__name__ == "FormatInattendu"


def test_changelog_carte_sans_date_leve_format_inattendu(sources):
    """T-CHANGELOG (c1 S2) : une carte sans date lisible (date de la première carte effacée) : FormatInattendu qui nomme la
    carte, jamais une carte ignorée."""
    from deltalib.analyseurs.html_notes import parser_html_changelog
    sans_date = CHANGELOG_1204.replace('postDate text-caption">Dec 2, 2026<', 'postDate text-caption">bientôt<', 1)
    assert sans_date != CHANGELOG_1204
    with pytest.raises(FormatInattendu, match=re.escape(
            "carte https://claude.com/changelog/control-claude-mobile-access sans date lisible")) as e:
        parser_html_changelog(sans_date, sources["claude-apps-notes"])
    assert type(e.value).__name__ == "FormatInattendu"


class SessionRedirigee:
    def __init__(self, etapes):
        self.etapes = list(etapes)
        self.headers = {}

    def get(self, url, headers=None, timeout=None, allow_redirects=True, stream=False):
        statut, cible = self.etapes.pop(0)
        r = requests.Response()
        r.status_code = statut
        r.raw = io.BytesIO(b"x")
        r.url = url
        r.encoding = "utf-8"
        if cible:
            r.headers["Location"] = cible
        return r


def test_redirection_erreur_http_cite_l_url_finale(monkeypatch):
    """T-REDIRECTION (attendu 5) : un refus HTTP après redirection cite l'URL déclarée et l'URL finale."""
    import socket
    from deltalib.http import Client
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", p))])
    c = Client(session=SessionRedirigee([(301, "https://exemple.test/finale"), (404, None)]), dormir=lambda s: None)
    with pytest.raises(ErreurReseau) as e:
        c.get("https://exemple.test/declaree")
    assert str(e.value) == ("HTTP 404 pour https://exemple.test/declaree "
                            "(URL finale https://exemple.test/finale, après 1 redirection(s))")


# --- T-CONSECUTIFS : veille ----------------------------------------------------------------------------------------

PANNE_ANTHROPIC = {URL_ANTHROPIC: ErreurReseau("HTTP 503 pour " + URL_ANTHROPIC)}


def alertes_de(racine, chaine, source_id):
    chemin = racine / "raw" / "echeances.json"
    if not chemin.exists():
        return []
    return [a for a in lire(chemin)["signalements"] if a.get("chaine") == chaine and a.get("source_id") == source_id]


def test_consecutifs_alerte_au_deuxieme_echec_et_remise_a_zero(racine, monkeypatch):
    """T-CONSECUTIFS (attendu 6) : un échec, pas d'alerte ; le deuxième jour en échec, l'alerte est dans les `signalements`
    de raw/echeances.json ; un succès la retire et remet le compteur à zéro."""
    etat(racine, "claude")
    b1 = avancer_jour(racine, monkeypatch, "claude", "2026-11-20", PANNE_ANTHROPIC)
    assert b1["echecs_consecutifs"]["anthropic-deprecations"]["n"] == 1
    assert all(a["source_id"] != "anthropic-deprecations" for a in b1["alertes_echecs"])
    assert alertes_de(racine, "claude", "anthropic-deprecations") == []
    assert lire(racine / "state" / "claude.json")["echecs_consecutifs"]["anthropic-deprecations"]["n"] == 1
    b2 = avancer_jour(racine, monkeypatch, "claude", "2026-11-21", PANNE_ANTHROPIC)
    (a,) = alertes_de(racine, "claude", "anthropic-deprecations")
    assert a in b2["alertes_echecs"] and a["perimetre"] == "claude"
    assert (a["echecs_consecutifs"], a["depuis"]) == (2, "2026-11-20") and "HTTP 503" in a["dernier_motif"]
    assert a["texte"].startswith("claude : source anthropic-deprecations en échec à 2 passages consécutifs (depuis 2026-11-20)")
    assert lire(racine / "raw" / "echeances.json")["sources"]["claude"]["statut"] == "echec", "résumé gardé à côté de l'alerte"
    b3 = avancer_jour(racine, monkeypatch, "claude", "2026-11-22")
    assert "anthropic-deprecations" not in b3["echecs_consecutifs"]
    assert alertes_de(racine, "claude", "anthropic-deprecations") == []
    assert "anthropic-deprecations" not in lire(racine / "state" / "claude.json")["echecs_consecutifs"]


def test_consecutifs_meme_jour_relance_ne_compte_qu_une_fois():
    """T-CONSECUTIFS (attendu 6) : une période ne compte qu'une fois ; une source non lue sort du compteur."""
    import deltalib.echecs_consecutifs as EC
    c1, a1 = EC.avancer("claude", {}, ["s"], {"s": "panne"}, "2026-11-20")
    c2, a2 = EC.avancer("claude", c1, ["s"], {"s": "panne"}, "2026-11-20")
    assert c2["s"]["n"] == 1 and a1 == a2 == []
    c3, a3 = EC.avancer("claude", c2, ["s"], {"s": "panne"}, "2026-11-21")
    assert c3["s"]["n"] == 2 and len(a3) == 1
    assert EC.avancer("claude", c3, [], {"s": "panne"}, "2026-11-22") == ({}, [])


@pytest.mark.parametrize("statut", ["bloque", "desactive"])
def test_consecutifs_source_bloquee_ou_desactivee_n_alerte_pas(racine, monkeypatch, statut):
    """T-CONSECUTIFS (attendu 6) : une source passée à `bloque` ou `desactive` n'est pas lue : ni comptée, ni alertée, et
    son alerte précédente est retirée du canal."""
    doc = yaml.safe_load((RACINE / "sources.yaml").read_text(encoding="utf-8"))
    (s,) = [x for x in doc["sources"] if x["id"] == "anthropic-deprecations"]
    s["statut"] = statut
    chemin = racine / "sources.yaml"
    chemin.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    precedent = {"anthropic-deprecations": {"n": 3, "depuis": "2026-11-17", "derniere_periode": "2026-11-19",
                                            "dernier_motif": "HTTP 503"}}
    etat(racine, "claude", echecs_consecutifs=precedent)
    ancienne = {"perimetre": "claude", "chaine": "claude", "source_id": "anthropic-deprecations", "echecs_consecutifs": 3,
                "depuis": "2026-11-17", "dernier_motif": "HTTP 503", "texte": "ancienne alerte"}
    (racine / "raw" / "echeances.json").write_text(json.dumps({"sources": {}, "perimetre": {}, "signalements": [ancienne]}),
                                                     encoding="utf-8")
    jour_fige(monkeypatch, "2026-11-20")
    _, brut = passage(racine, monkeypatch, "claude", PANNE_ANTHROPIC, "--sources", str(chemin))
    assert "anthropic-deprecations" not in brut["echecs_consecutifs"]
    assert all(a["source_id"] != "anthropic-deprecations" for a in brut["alertes_echecs"])
    assert alertes_de(racine, "claude", "anthropic-deprecations") == []


def test_consecutifs_sans_valider_rien_n_est_ecrit(racine, monkeypatch):
    """T-CONSECUTIFS (attendu 6) : sans `--valider`, l'état ne change pas ; deux passages non validés ne font pas deux échecs."""
    etat(racine, "claude")
    avant = (racine / "state" / "claude.json").read_bytes()
    b1 = avancer_jour(racine, monkeypatch, "claude", "2026-11-20", PANNE_ANTHROPIC, valide=False)
    b2 = avancer_jour(racine, monkeypatch, "claude", "2026-11-21", PANNE_ANTHROPIC, valide=False)
    assert (racine / "state" / "claude.json").read_bytes() == avant
    assert b1["echecs_consecutifs"]["anthropic-deprecations"]["n"] == b2["echecs_consecutifs"]["anthropic-deprecations"]["n"] == 1
    assert alertes_de(racine, "claude", "anthropic-deprecations") == []
    jour_fige(monkeypatch, "2026-11-22")
    (racine / "raw" / "echeances.json").unlink()
    monkeypatch.setattr(fetch, "Client", lambda: FauxClient(PANNE_ANTHROPIC))
    fetch.main(["--racine", str(racine), "--perimetre", "claude", "--dry-run"])
    assert not (racine / "raw" / "echeances.json").exists(), "dry-run : canal non écrit"


# --- T-PONT-CONSECUTIFS, T-PONT-DESACTIVEE : pont des réglages ---------------------------------------------------

EXPORT_VIDE = {"version": 1, "vue": "reglages_bilan", "jusqu_au": "2026-12-01T11:00:00+01:00", "missions": 0, "groupes": []}
OK = [sys.executable, "-c", f"print({json.dumps(json.dumps(EXPORT_VIDE))})"]
KO = [sys.executable, "-c", "import sys; sys.exit(255)"]
VEILLE = {"perimetre": "claude", "chaine": "claude", "source_id": "anthropic-deprecations", "echecs_consecutifs": 2,
          "depuis": "2026-11-20", "dernier_motif": "HTTP 503", "texte": "alerte de la veille"}


@pytest.fixture
def pont(tmp_path, monkeypatch):
    import reglages_pont as rp
    depot = tmp_path / "depot"
    (depot / "kb-modeles").mkdir(parents=True)
    (depot / "kb-modeles" / "claude.yaml").write_text(FAMILLE, encoding="utf-8")
    alertes = tmp_path / "raw" / "echeances.json"
    alertes.parent.mkdir()
    alertes.write_text(json.dumps({"sources": {}, "perimetre": {}, "signalements": [VEILLE]}), encoding="utf-8")
    monkeypatch.setattr(rp, "ranger_instance", lambda cmd, doc: "rangé (test)")  # jamais l'instantané de la machine

    def lancer(quand, config, capsys):
        cfg = tmp_path / "cfg.json"
        cfg.write_text(json.dumps(config), encoding="utf-8")
        monkeypatch.setenv("DELTA_REGLAGES_CONFIG", str(cfg))

        class Horloge(datetime):
            @classmethod
            def now(cls, tz=None):
                return quand

        monkeypatch.setattr(rp, "datetime", Horloge)
        code = rp.main(["tout", "--racine", str(depot), "--dossier", str(tmp_path / "bilans"), "--alertes", str(alertes),
                        "--sans-ajustements", "--json"])
        return code, json.loads(capsys.readouterr().out)

    lancer.alertes = alertes
    lancer.compteur = tmp_path / "bilans" / "echecs-consecutifs.json"
    return lancer


SEMAINE_49 = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)  # mercredi : même semaine ISO quel que soit le fuseau
SEMAINE_50 = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
SEMAINE_51 = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


def test_pont_consecutifs_alerte_au_deuxieme_passage_par_la_fonction_commune(pont, monkeypatch, capsys):
    """T-PONT-CONSECUTIFS (attendu 6 bis) : `essai` en échec deux semaines de suite : alerte au second passage, dans
    raw/echeances.json et par `deltalib.echecs_consecutifs.avancer` (celle de la veille) ; un succès remet à zéro.
    Le code 3 et le bilan « echec » restent."""
    import deltalib.echecs_consecutifs as EC
    appels = []
    vraie = EC.avancer

    def espion(chaine, *args):
        appels.append(chaine)
        return vraie(chaine, *args)

    monkeypatch.setattr(EC, "avancer", espion)
    config = {"principal": OK, "essai": KO}
    code, r = pont(SEMAINE_49, config, capsys)
    assert code == 3 and {"source": "essai", "statut": "echec", "motif": "code 255"} in r["sources"]
    assert r["alertes_echecs"] == [] and appels == ["reglages-pont"]
    assert json.loads(pont.compteur.read_text(encoding="utf-8"))["essai"]["n"] == 1
    code, r = pont(SEMAINE_49, config, capsys)  # relancé la même semaine : une seule période
    assert code == 3 and r["alertes_echecs"] == []
    code, r = pont(SEMAINE_50, config, capsys)
    assert code == 3 and appels == ["reglages-pont"] * 3
    (a,) = r["alertes_echecs"]
    assert (a["chaine"], a["perimetre"], a["source_id"], a["echecs_consecutifs"], a["depuis"], a["dernier_motif"]) == (
        "reglages-pont", "reglages-pont", "essai", 2, "2026-W49", "code 255")
    assert a["texte"] == "reglages-pont : source essai en échec à 2 passages consécutifs (depuis 2026-W49) ; dernier motif : code 255"
    signalements = json.loads(pont.alertes.read_text(encoding="utf-8"))["signalements"]
    assert signalements == [VEILLE, a], "même canal que la veille, ses alertes gardées"
    code, r = pont(SEMAINE_51, {"principal": OK, "essai": OK}, capsys)
    assert code == 0 and r["alertes_echecs"] == []
    assert json.loads(pont.compteur.read_text(encoding="utf-8")) == {}
    assert json.loads(pont.alertes.read_text(encoding="utf-8"))["signalements"] == [VEILLE]


def test_pont_source_desactivee_ni_echec_ni_alerte(pont, capsys):
    """T-PONT-DESACTIVEE (attendu 6 bis) : `essai` déclarée {"desactive": "<motif>"} : ni échec, ni alerte, ni code 3 ;
    le bilan la dit désactivée et son compteur est effacé. Toute autre forme reste un échec visible."""
    code, _ = pont(SEMAINE_49, {"principal": OK, "essai": KO}, capsys)
    assert code == 3
    code, r = pont(SEMAINE_50, {"principal": OK, "essai": {"desactive": "instance d'essai arrêtée"}}, capsys)
    assert code == 0 and r["alertes_echecs"] == []
    assert {"source": "essai", "statut": "desactivee", "motif": "instance d'essai arrêtée"} in r["sources"]
    assert not any(s["statut"] == "echec" for s in r["sources"])
    assert json.loads(pont.compteur.read_text(encoding="utf-8")) == {}
    assert json.loads(pont.alertes.read_text(encoding="utf-8"))["signalements"] == [VEILLE]
    for forme in ({"desactive": ""}, {"desactive": "  "}, {"desactive": "x", "autre": 1}, {"desactive": None}, "desactive", None):
        code, r = pont(SEMAINE_51, {"principal": OK, "essai": forme}, capsys)
        assert code == 3 and {"source": "essai", "statut": "echec", "motif": "commande non configurée"} in r["sources"], forme


def test_pont_message_de_boite_dit_desactivees_et_alertes(pont, capsys, tmp_path):
    """T-PONT-BOITE (c1 S5) : le message déposé dans la boîte du chef dev (une ligne, `reglages_pont.py resume`, appelé par
    scripts/reglages-pont.sh) nomme les sources en échec, les sources désactivées avec leur motif et les alertes d'échecs
    consécutifs. Sur la base, le script ne disait que « SOURCE EN ÉCHEC »."""
    import reglages_pont as rp
    config = {"principal": OK, "essai": KO}
    pont(SEMAINE_49, config, capsys)
    _, r = pont(SEMAINE_50, config, capsys)
    texte = rp.resume_boite(r, "bilan.json")
    assert "SOURCE EN ÉCHEC : essai (code 255)" in texte
    assert ("ALERTE reglages-pont : source essai en échec à 2 passages consécutifs (depuis 2026-W49) ; dernier motif : code 255"
            in texte)
    _, r = pont(SEMAINE_51, {"principal": OK, "essai": {"desactive": "instance d'essai arrêtée"}}, capsys)
    chemin = tmp_path / "bilan.json"
    chemin.write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    assert rp.main(["resume", str(chemin)]) == 0
    sortie = capsys.readouterr().out
    assert "SOURCE DÉSACTIVÉE : essai (instance d'essai arrêtée)" in sortie
    assert "SOURCE EN ÉCHEC" not in sortie and "ALERTE" not in sortie
    assert sortie.endswith(f". Rapport : {chemin}\n") and sortie.count("\n") == 1
    assert rp.main(["resume", str(tmp_path / "absent.json")]) == 1, "rapport illisible : échec, pas un message vide"
    script = (RACINE / "scripts/reglages-pont.sh").read_text(encoding="utf-8")
    assert 'scripts/reglages_pont.py resume "$rapport"' in script and "SOURCE EN ÉCHEC" not in script


# --- c1 S3 : échec partiel avec retraits -------------------------------------------------------------------------

def test_resume_partiel_avec_retraits_n_est_jamais_ok(sources):
    """T-RESUME-PARTIEL-RETRAITS (c1 S3) : la page a donné ses retraits, mais la source est en échec partiel (date illisible) :
    le périmètre est `echec` avec la raison, et les retraits lus restent listés. Sur la base : « ok », raison nulle."""
    s = sources["openai-deprecations"]
    retraits, signales = extraire_retraits(PAGE_1204, s)
    jour = date(2026, 12, 4)
    sain = resume_echeances("openai", [s], {s.id: (s, retraits, signales)}, [], jour, "2026-12-04T05:00:00+00:00")
    assert sain["statut"] == "ok" and sain["raison"] is None, "témoin : sans échec, la même page est ok"
    erreur = "échéances : 1 signalement(s) — date de retrait illisible : « early 2027 »"
    r = resume_echeances("openai", [s], {s.id: (s, retraits, signales)}, [Echec(s.id, s.url, erreur, partiel=True)], jour,
                         "2026-12-04T05:00:00+00:00")
    assert r["statut"] == "echec" and r["raison"] == f"openai-deprecations : {erreur}"
    assert r["echeances"] == sain["echeances"] and {id_ech(m, "j14") for m in MODELES_11_12} <= {l["id"] for l in r["echeances"]}


# --- c1 S4 : motif masqué avant écriture -------------------------------------------------------------------------

def dossier_de_l_utilisateur(monkeypatch):
    """c2 S7 : utilisateur fictif injecté (`utilisateur_injecte`, convention de la règle `identifiants-locaux`) ; rend son
    nom et son dossier personnel, lu par `Path.home()` comme la règle le lit à l'exécution. Aucun dossier personnel
    littéral dans ce fichier suivi."""
    from pathlib import Path
    from deltalib import identifiants
    nom = utilisateur_injecte(monkeypatch)
    assert identifiants.utilisateurs_locaux() == (nom,)
    return nom, Path.home()


def test_consecutifs_motif_masque_et_borne(monkeypatch):
    """T-MOTIF-MASQUE (c1 S4, c2 S7) : un motif portant le dossier personnel de l'utilisateur de la machine est ramené à `~`
    avant d'être écrit (compteur, alerte), puis borné à `TAILLE_MAX_MOTIF` caractères."""
    import deltalib.echecs_consecutifs as EC
    nom, maison = dossier_de_l_utilisateur(monkeypatch)
    motif = f"FormatInattendu: fichier {maison / 'projets/delta/raw/x.json'} illisible " + "z" * 500
    precedent = {"s": {"n": 1, "depuis": "2026-11-19", "derniere_periode": "2026-11-19", "dernier_motif": "x"}}
    compteur, (alerte,) = EC.avancer("claude", precedent, ["s"], {"s": motif}, "2026-11-20")
    ecrit = compteur["s"]["dernier_motif"]
    assert ecrit.startswith("FormatInattendu: fichier ~/projets/delta/raw/x.json illisible z")
    assert len(ecrit) == EC.TAILLE_MAX_MOTIF and alerte["dernier_motif"] == ecrit
    publie = json.dumps([compteur, alerte])
    assert "/home/" not in publie and str(maison) not in publie and nom not in publie


def test_consecutifs_motif_masque_dans_l_etat_valide(racine, monkeypatch):
    """T-MOTIF-MASQUE (c1 S4, c2 S7) : par le passage et `--valider`, `state/claude.json` (public) ne porte pas le dossier
    personnel de l'utilisateur de la machine."""
    nom, maison = dossier_de_l_utilisateur(monkeypatch)
    message = f"HTTP 503 pour {URL_ANTHROPIC} (journal {maison / '.cache/delta/x.log'})"
    etat(racine, "claude")
    brut = avancer_jour(racine, monkeypatch, "claude", "2026-11-20", {URL_ANTHROPIC: ErreurReseau(message)})
    assert "~/.cache/delta/x.log" in brut["echecs_consecutifs"]["anthropic-deprecations"]["dernier_motif"]
    texte = (racine / "state" / "claude.json").read_text(encoding="utf-8")
    assert "~/.cache/delta/x.log" in texte and "/home/" not in texte and str(maison) not in texte and nom not in texte


# --- c1 S6 : premières annonces d'une source déjà tracée ---------------------------------------------------------

def test_premieres_annonces_d_une_source_tracee_ne_sont_pas_un_gabarit_change(racine, monkeypatch):
    """T-PREMIERES-ANNONCES (c1 S6) : `openai-deprecations` est tracée dans l'état (`sources`, D30) sans qu'aucune de ses
    annonces n'y soit inscrite : sa première lecture est regroupée (aucune nouveauté par annonce) sous un élément qui le dit,
    distinct d'un changement de gabarit. Sur la base : « Gabarit de page changé »."""
    etat(racine, "openai", sources={"openai-deprecations": {"vue_le": "2026-11-01T10:00:00+00:00"}})
    page = {URL_OPENAI: (PAGE_1204, "text/markdown; charset=utf-8")}
    b = avancer_jour(racine, monkeypatch, "openai", "2026-12-04", page)
    annonces = [n["id"] for n in b["nouveautes"] if re.match(r"openai-deprecations-\d{4}-\d{2}-\d{2}-", n["id"])]
    assert annonces == [], "aucune nouveauté par annonce"
    assert not [n for n in b["nouveautes"] if "-gabarit-" in n["id"] or "Gabarit de page changé" in (n["contenu"] or "")]
    (groupe,) = [n for n in b["nouveautes"] if "-premieres-" in n["id"]]
    assert groupe["id"].startswith("etat-initial-openai-")
    assert "Premières annonces d'une source déjà suivie (openai-deprecations)" in groupe["contenu"]
    assert "openai-deprecations-2026-12-11-gpt-5" in b["ignores"]
