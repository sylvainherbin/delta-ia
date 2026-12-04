"""Sources en défaut du 04/12/2026 : tableau des dépréciations OpenAI sous parent (gabarit du 13/11/2026), relecture au
changement de gabarit, résumé des échéances en échec, URL finale après redirection, échecs consécutifs par source (veille
et pont des réglages). Échantillon réel du 04/12/2026 (tests/fixtures/deprec_openai_20261204.md), client simulé, aucun
réseau. Les symboles ajoutés par la branche sont importés dans les tests : sur la base, chaque test échoue par son nom."""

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
from test_reglages_pont import FAMILLE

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

def test_redirection_page_html_cite_l_url_finale(sources):
    """T-REDIRECTION (attendu 5) : Markdown attendu, HTML reçu après redirection : le message cite l'URL finale."""
    from deltalib.analyseurs import html_notes
    from deltalib.http import Reponse
    s = sources["claude-platform-notes"]
    finale = "https://claude.com/changelog"

    class Redirige:
        def get(self, url, accept=None):
            return Reponse(finale, 200, "text/html; charset=utf-8", "<!DOCTYPE html><html><body></body></html>", ((301, url),))

    with pytest.raises(FormatInattendu, match=re.escape(f"URL finale {finale}, après 1 redirection(s)")):
        html_notes.analyser(s, Redirige())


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
