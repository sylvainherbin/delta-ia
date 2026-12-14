"""Capteur de la liste X officielle (décisions de Sylvain du 22/10/2026) : relevé par l'API X, analyseur, statuts d'échec, jeton du
trousseau, comptes de lectures, purge et branchement dans la chaîne. Aucun appel réseau ni accès au trousseau réel."""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest
import requests

import orchestrateur as orc
from conftest import FIXTURES
from deltalib import capteur_x
from deltalib.analyseurs import x_liste
from deltalib.modeles import ErreurSource, FormatInattendu
from deltalib.passage import recuperer
from deltalib.sources import Source


@pytest.fixture(autouse=True)
def etat_xdg_de_test(tmp_path, monkeypatch):
    """SUITE 4, point 2 : une chaîne propre écrit la référence d'empreinte git sous XDG_STATE_HOME ; jamais le vrai ~/.local/state."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "etat-xdg"))
    monkeypatch.setenv("PYTHONPYCACHEPREFIX", str(tmp_path / "pycache-de-test"))  # SUITE 5, point 2 : .pyc des étapes, jamais sous le vrai %t

BRUT = json.loads((FIXTURES / "x_liste_brut.json").read_text(encoding="utf-8"))
API = json.loads((FIXTURES / "x_api_liste.json").read_text(encoding="utf-8"))
MAINTENANT = datetime(2026, 10, 22, 21, 30, tzinfo=timezone.utc)
JETON = "jeton-secret-de-test-0123456789"
ANTHROPIC = ("@AnthropicAI", "@claudeai", "@ClaudeDevs")
OPENAI = ("@OpenAI", "@ChatGPT", "@OpenAIDevs")


def source(sid="x-liste-anthropic", comptes=ANTHROPIC, **options) -> Source:
    return Source(id=sid, perimetre="claude", produit="claude", type="x_liste", url=capteur_x.LISTE_URL,
                  statut="a_valider", officielle=True, note="", options={"comptes": list(comptes), **options})


def brut(**changes) -> dict:
    return {**json.loads(json.dumps(BRUT)), **changes}


def attendus(comptes):
    return {p["id"] for p in BRUT["posts"] if p["compte"] in comptes and p["type"] not in ("repost", "reponse")}


# ------------------------------------------------------------------------------------------------ analyseur

def test_analyseur_filtre_par_compte_ecarte_reposts_et_reponses_et_date_l_identifiant():
    r = x_liste.parser_brut(brut(), source(), MAINTENANT)
    assert {e.id for e in r.elements} == {f"x-{i}" for i in attendus(ANTHROPIC)} and r.elements
    # ce qui n'est pas traité est inscrit dans `ignores` (D3) : jamais perdu, jamais relu comme nouveauté
    assert len(r.elements) + len(r.ignores) == len(BRUT["posts"])
    e = next(e for e in r.elements if e.titre.startswith("@claudeai"))
    assert e.titre == "@claudeai — post du 2026-10-22 20:04 UTC" and "Texte d'essai" not in e.titre and "Texte d'essai" in e.contenu
    assert e.date_publication == "2026-10-22" and e.url == "https://x.com/claudeai/status/2113360845409583307"
    assert e.officielle and e.produit == "claude" and e.source_id == "x-liste-anthropic"
    r2 = x_liste.parser_brut(brut(), source("x-liste-openai", OPENAI), MAINTENANT)
    assert {e.id for e in r2.elements} == {f"x-{i}" for i in attendus(OPENAI)}
    assert not ({e.id for e in r.elements} & {e.id for e in r2.elements})


@pytest.mark.parametrize("modif, attendu", [
    ({"statut": "jeton_absent", "message": "trousseau verrouillé"}, "jeton_absent — trousseau verrouillé"),
    ({"statut": "credits_epuises", "message": "crédits X épuisés (402)"}, "credits_epuises — crédits X épuisés"),
    ({"statut": "limite_atteinte", "message": None}, "limite_atteinte — sans message"),
    ({"releve_le": (MAINTENANT - timedelta(hours=40)).isoformat()}, "relevé X périmé"),
])
def test_un_releve_en_echec_est_une_erreur_de_source_explicite(modif, attendu):
    with pytest.raises(ErreurSource, match=attendu):
        x_liste.parser_brut(brut(**modif), source(), MAINTENANT)


def test_brut_mal_forme_ou_source_sans_comptes():
    with pytest.raises(FormatInattendu):
        x_liste.parser_brut({"statut": "ok"}, source(), MAINTENANT)
    with pytest.raises(FormatInattendu, match="comptes"):
        x_liste.parser_brut(brut(), source(comptes=()), MAINTENANT)
    with pytest.raises(FormatInattendu, match="date de relevé"):
        x_liste.parser_brut(brut(releve_le="hier"), source(), MAINTENANT)


def test_fichier_absent_donne_un_echec_de_source_et_le_passage_continue(tmp_path, client):
    elements, echecs, traitees, _ = recuperer([source(fichier=str(tmp_path / "absent.json"))], client)
    assert elements == [] and traitees == []
    assert len(echecs) == 1 and "relevé X absent" in echecs[0].en_dict()["erreur"]


def test_jeton_refuse_passage_non_bloque_autres_sources_intactes(tmp_path, sources, client):
    f = tmp_path / "x.json"
    f.write_text(json.dumps(brut(statut="jeton_refuse", message="X refuse le jeton (401)", releve_le=datetime.now(timezone.utc).isoformat())))
    elements, echecs, traitees, _ = recuperer([source(fichier=str(f)), sources["claude-code-changelog"]], client)
    assert traitees == ["claude-code-changelog"] and elements
    assert "jeton_refuse — X refuse le jeton (401)" in echecs[0].en_dict()["erreur"]


def test_relevé_partiel_est_signalé_sans_perdre_les_posts(tmp_path, client):
    f = tmp_path / "x.json"
    f.write_text(json.dumps(brut(partiel="page 2 non lue : limite de X atteinte (429)", releve_le=datetime.now(timezone.utc).isoformat())))
    elements, echecs, traitees, _ = recuperer([source(fichier=str(f))], client)
    assert elements and traitees == ["x-liste-anthropic"]
    assert [(e.partiel, "429" in e.erreur) for e in echecs] == [(True, True)]


def test_sources_inscrites_dans_sources_yaml(sources):
    for sid in ("x-liste-anthropic", "x-liste-openai"):
        s = sources[sid]
        assert s.type == "x_liste" and s.statut == "ok" and s.officielle
        assert s.options["comptes"] and s.url == capteur_x.LISTE_URL
    assert not ({c.lower() for c in sources["x-liste-anthropic"].options["comptes"]}
                & {c.lower() for c in sources["x-liste-openai"].options["comptes"]})


# ------------------------------------------------------------------------------------------------ poste_depuis_api

COMPTES = {"1": "claudeai", "2": "ClaudeDevs"}


def tweet(ident="2113360845409583307", auteur="1", **kw):
    return {"id": ident, "author_id": auteur, "text": "t", "created_at": "2026-10-22T20:04:24.000Z", **kw}


@pytest.mark.parametrize("kw, genre", [
    ({}, "original"),
    ({"referenced_tweets": [{"type": "retweeted", "id": "9"}]}, "repost"),
    ({"referenced_tweets": [{"type": "quoted", "id": "9"}]}, "citation"),
    ({"referenced_tweets": [{"type": "replied_to", "id": "9"}], "in_reply_to_user_id": "1"}, "reponse_a_soi"),
    ({"referenced_tweets": [{"type": "replied_to", "id": "9"}], "in_reply_to_user_id": "77"}, "reponse"),
])
def test_genre_du_post(kw, genre):
    assert capteur_x.poste_depuis_api(tweet(**kw), COMPTES)["type"] == genre


def test_post_mal_forme_ou_compte_inconnu_ecarte_et_date_lue_dans_l_identifiant():
    assert capteur_x.poste_depuis_api(tweet(auteur="99"), COMPTES) is None
    assert capteur_x.poste_depuis_api(tweet(ident="abc"), COMPTES) is None
    p = capteur_x.poste_depuis_api(tweet(created_at="1999-01-01T00:00:00.000Z"), COMPTES)
    assert p["date_iso"] == "2026-10-22T20:04:24.548000Z" and p["url"] == "https://x.com/claudeai/status/2113360845409583307"


# ------------------------------------------------------------------------------------------------ relevé

class Rep:
    def __init__(self, statut=200, corps=None, entetes=None, texte_json=True):
        self.status_code, self._corps, self.headers, self._json = statut, corps, entetes or {"x-rate-limit-remaining": "899"}, texte_json

    def json(self):
        if not self._json:
            raise ValueError("pas du JSON")
        return self._corps


class Session:
    def __init__(self, *reponses):
        self.reponses, self.appels = list(reponses), []

    def get(self, url, headers=None, params=None, timeout=None):
        self.appels.append({"url": url, "headers": headers, "params": dict(params), "timeout": timeout})
        r = self.reponses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def page(*idents, suivant="pg2", utilisateurs=None):
    """Page de l'API dont les posts sont tirés de la réponse enregistrée."""
    par_id = {t["id"]: t for t in API["data"]}
    return {"data": [par_id[i] for i in idents], "includes": {"users": utilisateurs or API["includes"]["users"]},
            "meta": {"next_token": suivant, "result_count": len(idents)} if suivant else {"result_count": len(idents)}}


IDS = [t["id"] for t in API["data"]]


USAGE = {"data": {"cap_reset_day": 22, "project_cap": "3000000", "project_id": "1", "project_usage": "50"}}


def test_premier_releve_une_page_et_comptes_de_lectures(tmp_path):
    s = Session(Rep(corps=API), Rep(corps=USAGE))
    b = capteur_x.releve(tmp_path, JETON, s, connus=set())
    assert b["statut"] == "ok" and len(s.appels) == 2 and len(b["posts"]) == 33 and b["partiel"] is None
    assert b["lectures"] == {"pages": 1, "posts": 33, "utilisateurs": 6, "cout_estime_usd": 0.225, "limite_restante": "899",
                             "cycle_posts_lus": 50, "plafond_posts": 3000000, "jour_remise": 22}
    assert s.appels[1]["url"] == capteur_x.USAGE_URL
    a = s.appels[0]
    assert a["url"] == capteur_x.API_URL and a["headers"]["Authorization"] == f"Bearer {JETON}"
    assert a["params"]["max_results"] == capteur_x.MAX_RESULTS and a["params"]["expansions"] == "author_id" and a["timeout"] == capteur_x.DELAI_S
    assert JETON not in json.dumps(b)
    assert [p["id"] for p in b["posts"]] == sorted(IDS, reverse=True)[:33]


def test_s_arrete_a_la_premiere_page_qui_contient_un_post_deja_vu(tmp_path):
    s = Session(Rep(corps=page(*IDS[:10])), Rep(corps=page(*IDS[10:20])))
    b = capteur_x.releve(tmp_path, JETON, s, connus={IDS[9]})
    assert len([a for a in s.appels if a["url"] == capteur_x.API_URL]) == 1 and b["lectures"]["pages"] == 1 and b["lectures"]["posts"] == 10


def test_pagine_tant_que_la_page_est_faite_de_posts_nouveaux(tmp_path):
    s = Session(Rep(corps=page(*IDS[:10])), Rep(corps=page(*IDS[10:20])), Rep(corps=page(*IDS[20:25], suivant=None)))
    b = capteur_x.releve(tmp_path, JETON, s, connus={IDS[22]})
    assert len([a for a in s.appels if a["url"] == capteur_x.API_URL]) == 3 and s.appels[1]["params"]["pagination_token"] == "pg2"
    assert b["lectures"]["posts"] == 25 and b["lectures"]["cout_estime_usd"] == round(25 * 0.005 + 6 * 0.010, 4) and b["partiel"] is None


def test_aucun_post_connu_dans_les_pages_lues_est_signale(tmp_path):
    s = Session(*[Rep(corps=page(*IDS[i * 5:(i + 1) * 5])) for i in range(capteur_x.MAX_PAGES)])
    b = capteur_x.releve(tmp_path, JETON, s, connus={"1"})
    assert len([a for a in s.appels if a["url"] == capteur_x.API_URL]) == capteur_x.MAX_PAGES and b["statut"] == "ok" and "des posts plus anciens ont pu échapper" in b["partiel"]


def test_page_suivante_en_echec_garde_la_premiere_et_le_dit(tmp_path):
    s = Session(Rep(corps=page(*IDS[:10])), Rep(429, {"title": "Too Many Requests"}))
    b = capteur_x.releve(tmp_path, JETON, s, connus={"1"})
    assert b["statut"] == "ok" and len(b["posts"]) == 10 and "page 2 non lue" in b["partiel"] and "429" in b["partiel"]


@pytest.mark.parametrize("http, statut, mot", [
    (401, "jeton_refuse", "401"), (403, "acces_refuse", "403"), (402, "credits_epuises", "crédits"),
    (429, "limite_atteinte", "429"), (500, "erreur", "HTTP 500"),
])
def test_erreurs_http_donnent_un_statut_clair_sans_jeton(tmp_path, http, statut, mot):
    b = capteur_x.releve(tmp_path, JETON, Session(Rep(http, {"detail": "détail de X"})), connus={"1"})
    assert b["statut"] == statut and mot in b["message"] and b["posts"] == [] and JETON not in json.dumps(b)


def test_usage_en_echec_ne_gene_pas_le_releve(tmp_path):
    b = capteur_x.releve(tmp_path, JETON, Session(Rep(corps=API), Rep(500, {})), connus=set())
    assert b["statut"] == "ok" and "cycle_posts_lus" not in b["lectures"]


def test_jeton_absent_aucun_appel(tmp_path):
    s = Session()
    for jeton in (None, ""):
        b = capteur_x.releve(tmp_path, jeton, s)
        assert b["statut"] == "jeton_absent" and "secret-tool lookup service x compte delta" in b["message"]
    assert s.appels == []


def test_reseau_indisponible_reponse_illisible_et_liste_vide(tmp_path):
    b = capteur_x.releve(tmp_path, JETON, Session(requests.ConnectionError(f"boom {JETON}")), connus=set())
    assert b["statut"] == "erreur" and JETON not in json.dumps(b)
    assert capteur_x.releve(tmp_path, JETON, Session(Rep(texte_json=False)), connus=set())["statut"] == "illisible"
    b = capteur_x.releve(tmp_path, JETON, Session(Rep(corps={"meta": {"result_count": 0}})), connus=set())
    assert b["statut"] == "illisible" and "aucun post" in b["message"]


def test_identifiants_connus_lus_dans_les_etats_sans_texte(tmp_path):
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "claude.json").write_text(json.dumps({"vus": {"x-111": {"vu_le": "x"}, "autre": {}, "x-222": {}}}))
    (tmp_path / "state" / "openai.json").write_text(json.dumps({"vus": {"x-333": {}}}))
    (tmp_path / "state" / "casse.json").write_text("{")
    assert capteur_x.identifiants_connus(tmp_path) == {"111", "222", "333"}
    assert capteur_x.identifiants_connus(tmp_path / "vide") == set()


# ------------------------------------------------------------------------------------------------ jeton du trousseau

def test_jeton_lu_dans_le_trousseau_au_moment_de_l_appel(monkeypatch):
    appels = []
    def faux(cmd, **k):
        appels.append((cmd, k["env"]))
        return type("R", (), {"returncode": 0, "stdout": f"{JETON}\n"})()
    monkeypatch.setattr(capteur_x.subprocess, "run", faux)
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    assert capteur_x.lire_jeton() == JETON
    cmd, env = appels[0]
    assert cmd == ["secret-tool", "lookup", "service", "x", "compte", "delta"]
    assert env["XDG_RUNTIME_DIR"].startswith("/run/user/") and env["DBUS_SESSION_BUS_ADDRESS"].endswith("/bus")


@pytest.mark.parametrize("res", [type("R", (), {"returncode": 1, "stdout": ""})(), type("R", (), {"returncode": 0, "stdout": "\n"})(),
                                 OSError("secret-tool absent")])
def test_jeton_absent_ou_trousseau_inaccessible(monkeypatch, res):
    def faux(*a, **k):
        if isinstance(res, Exception):
            raise res
        return res
    monkeypatch.setattr(capteur_x.subprocess, "run", faux)
    assert capteur_x.lire_jeton() is None


# ------------------------------------------------------------------------------------------------ écriture, comptes, purge

def test_lancer_ecrit_le_brut_et_une_ligne_de_comptes_sans_texte(tmp_path):
    b = capteur_x.lancer(tmp_path, jeton=lambda: JETON, session=Session(Rep(corps=API)))
    assert b["statut"] == "ok"
    ecrit = json.loads((tmp_path / "raw" / "x-liste.json").read_text(encoding="utf-8"))
    assert len(ecrit["posts"]) == 33 and JETON not in json.dumps(ecrit)
    ligne = json.loads((tmp_path / "raw" / "x-cout.jsonl").read_text(encoding="utf-8").strip())
    assert ligne["posts"] == 33 and ligne["cout_estime_usd"] == 0.225 and ligne["statut"] == "ok" and ligne["nouveaux"] == 21
    assert "Texte d'essai" not in json.dumps(ligne)
    capteur_x.lancer(tmp_path, jeton=lambda: None)
    assert len((tmp_path / "raw" / "x-cout.jsonl").read_text(encoding="utf-8").splitlines()) == 2


def test_lancer_ne_leve_jamais(tmp_path):
    def plante():
        raise RuntimeError(f"boom {JETON}")
    b = capteur_x.lancer(tmp_path, jeton=plante)
    assert b["statut"] == "erreur" and "RuntimeError" in b["message"] and JETON not in json.dumps(b)


def test_purge_supprime_le_brut_et_vide_le_texte_des_posts_x_seulement(tmp_path):
    raw = tmp_path / "raw"
    (raw / "historique" / "2026-10-22").mkdir(parents=True)
    (raw / "x-liste.json").write_text("{}")
    (raw / "x-cout.jsonl").write_text('{"posts": 33}\n')
    def nouveautes(chemin):
        chemin.write_text(json.dumps({"nouveautes": [
            {"id": "x-1", "source_id": "x-liste-anthropic", "contenu": "texte du post", "empreinte": "abc"},
            {"id": "c-1", "source_id": "claude-code-changelog", "contenu": "notes de version"}]}))
    nouveautes(raw / "claude-nouveautes.json")
    nouveautes(raw / "historique" / "2026-10-22" / "claude-nouveautes-0400.json")
    touches, restes = capteur_x.purger(tmp_path)
    assert len(touches) == 3 and restes == [] and not (raw / "x-liste.json").exists() and (raw / "x-cout.jsonl").exists()
    for chemin in (raw / "claude-nouveautes.json", raw / "historique" / "2026-10-22" / "claude-nouveautes-0400.json"):
        n = {e["id"]: e for e in json.loads(chemin.read_text())["nouveautes"]}
        assert n["x-1"]["contenu"] == "" and n["x-1"]["empreinte"] is None and n["c-1"]["contenu"] == "notes de version"
    assert capteur_x.purger(tmp_path) == ([], [])


# ------------------------------------------------------------------------------------------------ chaîne

def test_la_chaine_ne_lance_le_capteur_que_si_la_configuration_le_demande(tmp_path, monkeypatch):
    appels = []
    monkeypatch.setattr(orc.subprocess, "run", lambda *a, **k: appels.append(a[0]) or type("R", (), {"returncode": 0})())
    monkeypatch.setattr(orc, "journaliser", lambda *a: appels.append(("journal", a[1], a[3])))
    cfg = orc.charger_config()
    assert cfg["chaine"]["capteur_x"]["delai_s"] > 0       # actif dans la configuration livrée
    sans = {**cfg, "chaine": {k: v for k, v in cfg["chaine"].items() if k != "capteur_x"}}
    orc.Chaine(tmp_path, sans, []).releve_x()
    assert appels == []
    orc.Chaine(tmp_path, cfg, []).releve_x()
    assert appels[0][0] == sys.executable and appels[0][1].endswith("scripts/capteur_x.py") and appels[1] == ("journal", "capteur-x", 0)
    assert "--ids-en-attente" in appels[0]
    assert appels[2] == ("journal", "capteur-x-publication", 0)
    assert "--claude" not in appels[0]


def test_un_capteur_en_echec_ne_bloque_pas_la_chaine(tmp_path, monkeypatch):
    journaux = []
    def plante(*a, **k):
        raise OSError("boom")
    monkeypatch.setattr(orc.subprocess, "run", plante)
    monkeypatch.setattr(orc, "journaliser", lambda *a: journaux.append((a[1], a[3])))
    orc.Chaine(tmp_path, orc.charger_config(), []).releve_x()
    assert journaux == [("capteur-x", 124)]


def test_purge_de_fin_de_chaine(tmp_path):
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "x-liste.json").write_text("{}")
    orc.Chaine(tmp_path, orc.charger_config(), []).purge_x()
    assert not (tmp_path / "raw" / "x-liste.json").exists()


# ------------------------------------------------------------------------------------------------ purge en échec fermé

TEXTE_POST = "texte du post à ne jamais journaliser"
HISTORIQUE = "raw/historique/2026-12-07"


def avec_texte_x(chemin):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps({"nouveautes": [
        {"id": "x-1", "source_id": "x-liste-openai", "contenu": TEXTE_POST, "empreinte": "abc"},
        {"id": "c-1", "source_id": "claude-code-changelog", "contenu": "notes de version"}]}))


def chaine_seule(racine, etapes=()):
    """Chaîne de l'utilisateur injecté réduite à sa fin : relevé X neutre (aucun réseau ni trousseau), journal réel dans
    `<racine>/rapports/passages.log`. Rend (code de la chaîne, {périmètre: (code, cause)})."""
    c = orc.Chaine(racine, orc.charger_config(), list(etapes))
    c.releve_x = lambda: None
    code = c.executer()
    lignes = [l.split(" | ") for l in (racine / "rapports" / "passages.log").read_text(encoding="utf-8").splitlines()]
    return code, {l[2]: (int(l[5]), l[6] if len(l) > 6 else "") for l in lignes if l[1] == "orchestrateur"}


def test_purge_illisible_nommee_et_chaine_rouge(tmp_path):
    """T-PURGE-ILLISIBLE : un brut d'historique illisible est nommé (chemin relatif, motif, sans texte), la purge ne s'arrête
    pas au premier, et la chaîne finit en code 1 avec une cause qui nomme la purge. Mutant m1 (`continue` muet) : rouge."""
    illisible = tmp_path / HISTORIQUE / "claude-nouveautes-040000.json"
    illisible.parent.mkdir(parents=True)
    illisible.write_text('{"nouveautes": [{"source_id": "x-liste-anthropic", "contenu": "' + TEXTE_POST)   # tronqué
    format_inattendu = tmp_path / HISTORIQUE / "openai-nouveautes-040000.json"
    format_inattendu.write_text(json.dumps({"nouveautes": {"x-1": TEXTE_POST}}))
    lisible = tmp_path / "raw" / "claude-nouveautes.json"
    avec_texte_x(lisible)
    touches, restes = capteur_x.purger(tmp_path)
    assert restes == [f"{HISTORIQUE}/claude-nouveautes-040000.json : illisible (JSONDecodeError)",
                      f"{HISTORIQUE}/openai-nouveautes-040000.json : illisible (format inattendu)"]
    assert touches == ["raw/claude-nouveautes.json"] and TEXTE_POST not in lisible.read_text()   # le suivant est purgé
    code, lignes = chaine_seule(tmp_path)
    assert code == 1 and lignes["chaine"][0] == 1 and "purge du texte X en échec" in lignes["chaine"][1]
    assert lignes["capteur-x-purge"][0] == 1
    cause = lignes["capteur-x-purge"][1]
    assert f"{HISTORIQUE}/claude-nouveautes-040000.json : illisible" in cause and "2 chemin(s) non purgé(s)" in cause
    assert TEXTE_POST not in cause and str(tmp_path) not in cause


def test_purge_ecriture_impossible_nommee(tmp_path, monkeypatch):
    """Un brut lisible dont la réécriture échoue est nommé ; les autres sont purgés quand même."""
    avec_texte_x(tmp_path / "raw" / "claude-nouveautes.json")
    avec_texte_x(tmp_path / HISTORIQUE / "claude-nouveautes-040000.json")
    vrai = type(tmp_path).write_text
    def ecrit(self, *a, **k):
        if self.parent.name == "raw":
            raise PermissionError(13, "refus", str(self))
        return vrai(self, *a, **k)
    monkeypatch.setattr(type(tmp_path), "write_text", ecrit)
    touches, restes = capteur_x.purger(tmp_path)
    assert restes == ["raw/claude-nouveautes.json : écriture impossible (PermissionError)"]
    assert touches == [f"{HISTORIQUE}/claude-nouveautes-040000.json"]


def test_purge_qui_leve_rend_la_chaine_rouge(tmp_path, monkeypatch):
    """T-PURGE-LEVE : `purger` qui lève donne `capteur-x-purge` non nul (motif sans message d'exception) et la chaîne en code 1.
    Mutant m2 (purge hors du calcul de la chaîne) : rouge."""
    def leve(racine):
        raise OSError(f"{racine}/raw : {TEXTE_POST}")
    monkeypatch.setattr(capteur_x, "purger", leve)
    code, lignes = chaine_seule(tmp_path)
    assert code == 1 and lignes["capteur-x-purge"] == (1, "purge du texte X impossible (OSError)")
    assert lignes["chaine"] == (1, "étapes terminées, purge du texte X en échec")


def test_purge_en_echec_apres_une_etape_en_echec_reste_lancee_et_nommee(tmp_path, monkeypatch):
    """La purge reste lancée après l'échec d'une étape, et la cause de la chaîne nomme les deux."""
    def leve(racine):
        raise OSError("disque")
    monkeypatch.setattr(capteur_x, "purger", leve)
    e = orc.Etape(nom="delta", agent="claude", commande=[], delai_s=1)
    monkeypatch.setattr(orc.Chaine, "executer_etape", lambda self, etape: self._fin(etape, 1, False, True, "échec simulé"))
    code, lignes = chaine_seule(tmp_path, etapes=[e])
    assert code == 1 and lignes["delta"][0] == 1 and lignes["capteur-x-purge"][0] == 1
    assert lignes["chaine"] == (1, "au moins une étape en échec ; purge du texte X en échec")


def test_purge_du_temporaire_du_brut(tmp_path):
    """T-PURGE-TMP : `raw/x-liste.json.tmp` laissé par un renommage raté est purgé ; s'il ne peut pas l'être, il est nommé
    et la chaîne est rouge."""
    tmp = tmp_path / "raw" / "x-liste.json.tmp"
    tmp.parent.mkdir()
    tmp.write_text(json.dumps({"posts": [{"texte": TEXTE_POST}]}))
    assert capteur_x.purger(tmp_path) == (["raw/x-liste.json.tmp"], []) and not tmp.exists()
    tmp.mkdir()   # un dossier non vide ne se supprime pas par unlink
    (tmp / "reste").write_text(TEXTE_POST)
    touches, restes = capteur_x.purger(tmp_path)
    assert touches == [] and len(restes) == 1 and restes[0].startswith("raw/x-liste.json.tmp : suppression impossible (")
    code, lignes = chaine_seule(tmp_path)
    assert code == 1 and "raw/x-liste.json.tmp : suppression impossible" in lignes["capteur-x-purge"][1]
    assert lignes["chaine"][0] == 1


def test_purge_du_temporaire_de_collecte(tmp_path):
    """T-PURGE-TMP-COLLECTE : `raw/<p>-nouveautes.json.tmp` laissé par un renommage raté d'`ecrire_json` porte la charge du
    brut ; il est supprimé, quel que soit le périmètre (motif du producteur, pas de liste en dur). S'il ne peut pas l'être,
    il est nommé et la chaîne est rouge. Mutant m4 (temporaire de collecte ignoré) : rouge."""
    tmp = tmp_path / "raw" / "claude-nouveautes.json.tmp"
    avec_texte_x(tmp)
    autre = tmp_path / "raw" / "perimetre-futur-nouveautes.json.tmp"
    avec_texte_x(autre)
    assert capteur_x.purger(tmp_path) == (["raw/claude-nouveautes.json.tmp", "raw/perimetre-futur-nouveautes.json.tmp"], [])
    assert not tmp.exists() and not autre.exists()
    tmp.mkdir()   # un dossier non vide ne se supprime pas par unlink
    (tmp / "reste").write_text(TEXTE_POST)
    touches, restes = capteur_x.purger(tmp_path)
    assert touches == [] and len(restes) == 1
    assert restes[0].startswith("raw/claude-nouveautes.json.tmp : suppression impossible (")
    code, lignes = chaine_seule(tmp_path)
    assert code == 1 and lignes["chaine"] == (1, "étapes terminées, purge du texte X en échec")
    assert "raw/claude-nouveautes.json.tmp : suppression impossible" in lignes["capteur-x-purge"][1]
    assert TEXTE_POST not in lignes["capteur-x-purge"][1]


def test_purge_brut_sans_cle_nouveautes_nomme(tmp_path):
    """T-PURGE-SANS-CLE : un brut dict sans clé `nouveautes` n'est pas reconnu : nommé « format inattendu », chaîne rouge.
    Un brut valide à liste vide (`{"nouveautes": []}`) reste vert. Mutant m5 (clé absente = liste vide) : rouge."""
    rouge = tmp_path / "rouge"
    sans_cle = rouge / "raw" / "claude-nouveautes.json"
    sans_cle.parent.mkdir(parents=True)
    sans_cle.write_text(json.dumps({"perimetre": "claude", "elements": [{"source_id": "x-liste-openai", "contenu": TEXTE_POST}]}))
    (rouge / "raw" / "openai-nouveautes.json").write_text(json.dumps({"nouveautes": []}))
    assert capteur_x.purger(rouge) == ([], ["raw/claude-nouveautes.json : illisible (format inattendu)"])
    code, lignes = chaine_seule(rouge)
    assert code == 1 and lignes["chaine"] == (1, "étapes terminées, purge du texte X en échec")
    assert lignes["capteur-x-purge"] == (1, "purge du texte X incomplète, 1 chemin(s) non purgé(s) : "
                                            "raw/claude-nouveautes.json : illisible (format inattendu)")
    vert = tmp_path / "vert"
    (vert / "raw").mkdir(parents=True)
    for p in ("claude", "openai"):
        (vert / "raw" / f"{p}-nouveautes.json").write_text(json.dumps({"nouveautes": []}))
    assert capteur_x.purger(vert) == ([], [])
    code, lignes = chaine_seule(vert)
    assert code == 0 and lignes["chaine"] == (0, "toutes les étapes terminées sans échec") and "capteur-x-purge" not in lignes


@pytest.mark.parametrize("illisible, mode, nomme", [(HISTORIQUE, 0, HISTORIQUE), ("raw/historique", 0, "raw/historique"),
                                                    ("raw/historique", 0o400, HISTORIQUE)])
def test_purge_dossier_illisible_nomme_et_chaine_rouge(tmp_path, illisible, mode, nomme):
    """T-PURGE-DOSSIER : un dossier que la purge ne peut pas lister (mode 000), ou dont elle ne peut pas examiner une entrée
    (mode 400 : lisible, pas traversable), et qui contient un brut à texte X est nommé (chemin relatif, nom d'exception), le
    reste est purgé, la chaîne finit en code 1. glob le sautait en silence. Mutant m3 (parcours muet) : rouge."""
    avec_texte_x(tmp_path / HISTORIQUE / "claude-nouveautes-040000.json")
    lisible = tmp_path / "raw" / "claude-nouveautes.json"
    avec_texte_x(lisible)
    dossier = tmp_path / illisible
    try:
        dossier.chmod(mode)
        if os.geteuid() == 0 or os.access(dossier, os.R_OK | os.X_OK):
            pytest.skip("cet utilisateur contourne les droits POSIX à vérifier")
        touches, restes = capteur_x.purger(tmp_path)
        assert restes == [f"{nomme} : dossier illisible (PermissionError)"]
        assert touches == ["raw/claude-nouveautes.json"] and TEXTE_POST not in lisible.read_text()
        code, lignes = chaine_seule(tmp_path)
    finally:
        dossier.chmod(0o700)
    assert code == 1 and lignes["chaine"] == (1, "étapes terminées, purge du texte X en échec")
    assert lignes["capteur-x-purge"] == (1, f"purge du texte X incomplète, 1 chemin(s) non purgé(s) : "
                                            f"{nomme} : dossier illisible (PermissionError)")


def test_purge_complete_laisse_la_chaine_a_zero(tmp_path):
    """T-PURGE-OK : purge complète, aucune ligne `capteur-x-purge`, chaîne à 0 avec sa cause habituelle."""
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "x-liste.json").write_text(json.dumps({"posts": [{"texte": TEXTE_POST}]}))
    avec_texte_x(tmp_path / "raw" / "claude-nouveautes.json")
    avec_texte_x(tmp_path / HISTORIQUE / "claude-nouveautes-040000.json")
    code, lignes = chaine_seule(tmp_path)
    assert code == 0 and lignes["chaine"] == (0, "toutes les étapes terminées sans échec") and "capteur-x-purge" not in lignes
    assert not (tmp_path / "raw" / "x-liste.json").exists()
    assert all(TEXTE_POST not in f.read_text() for f in (tmp_path / "raw").rglob("*.json"))


# ------------------------------------------------------------------------------------------------ IDs publics et publication isolée

def test_ids_publics_projection_limitee_et_aucune_copie_de_texte(tmp_path):
    s = Session(Rep(corps=API), Rep(corps=USAGE))
    b = capteur_x.lancer(tmp_path, jeton=lambda: JETON, session=s)
    public = json.loads((tmp_path / capteur_x.FICHIER_IDS).read_text())
    assert set(public) == {"maj", "ids"}
    assert public == {"maj": b["releve_le"], "ids": sorted(IDS, key=int, reverse=True)[:30]}
    assert len(s.appels) == 2  # Liste et compteur déjà existants, aucune requête ajoutée.
    for f in tmp_path.rglob("*"):
        if f.is_file() and f != tmp_path / capteur_x.FICHIER_BRUT:
            assert all(p["texte"] not in f.read_text() for p in b["posts"] if p["texte"])


def test_ids_remplaces_et_erreur_garde_octets_precedents(tmp_path):
    capteur_x.ecrire(tmp_path, brut())
    b = brut(posts=[BRUT["posts"][-1]], releve_le="2026-10-23T02:00:00+00:00")
    capteur_x.ecrire(tmp_path, b)
    f = tmp_path / capteur_x.FICHIER_IDS
    assert json.loads(f.read_text()) == {"maj": b["releve_le"], "ids": [b["posts"][0]["id"]]}
    avant = f.read_bytes()
    capteur_x.lancer(tmp_path, jeton=lambda: JETON, session=Session(Rep(429)))
    assert f.read_bytes() == avant
    capteur_x.lancer(tmp_path, jeton=lambda: None)
    assert f.read_bytes() == avant
    capteur_x.purger(tmp_path)
    assert f.read_bytes() == avant


def test_ids_filtrage_numerique_deduplication_et_tri_numerique():
    # Identifiants fictifs, longueurs différentes pour détecter un tri lexicographique.
    b = brut(posts=[{"id": i, "texte": "à écarter"} for i in ["9", "11", "9", "abc", "１２", "1" * 26, 123]])
    assert capteur_x.identifiants_publics(b) == {"maj": b["releve_le"], "ids": ["11", "9"]}


def test_ids_ecriture_atomique_en_echec_garde_fichier(tmp_path, monkeypatch):
    capteur_x.ecrire_ids(tmp_path, brut())
    f = tmp_path / capteur_x.FICHIER_IDS
    avant = f.read_bytes()
    monkeypatch.setattr(capteur_x.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disque")))
    with pytest.raises(OSError):
        capteur_x.ecrire_ids(tmp_path, brut(posts=[]))
    assert f.read_bytes() == avant and not f.with_suffix(".json.tmp").exists()


def test_ids_en_attente_ne_salissent_pas_docs(tmp_path):
    capteur_x.lancer(tmp_path, jeton=lambda: JETON, session=Session(Rep(corps=API)), fichier_ids=capteur_x.FICHIER_IDS_ATTENTE)
    assert (tmp_path / capteur_x.FICHIER_IDS_ATTENTE).is_file()
    assert not (tmp_path / "docs").exists()


@pytest.fixture
def depot_publication(tmp_path):
    import subprocess
    def git(*args, cwd=tmp_path):
        return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q", "-b", "main")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "Test")
    (tmp_path / ".gitignore").write_text("raw/\n.tmp-*\n")
    (tmp_path / "notes.txt").write_text("intact")
    git("add", ".gitignore", "notes.txt")
    git("commit", "-qm", "initial")
    capteur_x.ecrire_ids(tmp_path, brut(posts=[{"id": "999999999999990001"}], releve_le="2026-10-23T00:00:00Z"), capteur_x.FICHIER_IDS_ATTENTE)
    return tmp_path, git


def test_publication_sans_distant_commit_du_seul_fichier_et_resiste_arret_actu(depot_publication):
    racine, git = depot_publication
    code, commit, message = capteur_x.publier_ids(racine)
    assert code == 0 and commit == git("rev-parse", "--short=12", "HEAD")
    assert git("show", "--format=", "--name-only", "HEAD") == str(capteur_x.FICHIER_IDS)
    assert git("log", "-1", "--format=%s").startswith("delta(x):")
    avant = (racine / capteur_x.FICHIER_IDS).read_bytes()
    (racine / capteur_x.FICHIER_IDS).write_text("cassé")
    cfg = orc.charger_config()["etapes"]["delta"]
    etape = orc.Etape(nom="delta", agent="claude", commande=[], delai_s=1, checkout=cfg["checkout"], clean=cfg["clean"])
    orc.arret_propre(racine, etape)
    assert (racine / capteur_x.FICHIER_IDS).read_bytes() == avant
    assert git("status", "--porcelain") == ""
    assert capteur_x.publier_ids(racine)[:2] == (0, "aucun")


@pytest.mark.parametrize("rejet", [False, True])
def test_publication_push_avant_avance_locale_et_rejet_sans_effet(depot_publication, rejet):
    racine, git = depot_publication
    distant = racine / "raw" / "distant.git"
    git("init", "--bare", "-q", str(distant))
    git("remote", "add", "origin", str(distant))
    git("push", "-q", "origin", "main")
    avant = git("rev-parse", "HEAD")
    if rejet:
        hook = distant / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
    code, commit, _ = capteur_x.publier_ids(racine)
    assert code == int(rejet)
    assert git("status", "--porcelain") == ""
    assert git("rev-parse", "HEAD") == git("rev-parse", "refs/heads/main", cwd=distant)
    if rejet:
        assert commit == "aucun" and git("rev-parse", "HEAD") == avant
        assert not (racine / capteur_x.FICHIER_IDS).exists()
    else:
        assert git("rev-parse", "HEAD") != avant
        assert json.loads((racine / capteur_x.FICHIER_IDS).read_text())["ids"] == ["999999999999990001"]


@pytest.mark.parametrize("corruption", ["texte", "ids", "date", "ordre"])
def test_publication_refuse_payload_inattendu_sans_modifier_depot(depot_publication, corruption):
    racine, git = depot_publication
    f = racine / capteur_x.FICHIER_IDS_ATTENTE
    d = json.loads(f.read_text())
    if corruption == "texte":
        d["texte"] = "ne pas publier"
    elif corruption == "ids":
        d["ids"] = ["abc"]
    elif corruption == "date":
        d["maj"] = "hier"
    else:
        d["ids"] = ["9", "11"]
    f.write_text(json.dumps(d))
    avant = git("rev-parse", "HEAD")
    assert capteur_x.publier_ids(racine)[:2] == (1, "aucun")
    assert git("rev-parse", "HEAD") == avant and git("status", "--porcelain") == ""


def test_releve_rate_ne_republie_pas_l_attente_et_publication_ratee_ne_bloque_pas(tmp_path, monkeypatch):
    attente = tmp_path / capteur_x.FICHIER_IDS_ATTENTE
    attente.parent.mkdir()
    attente.write_text('ancien relevé')
    journaux = []
    monkeypatch.setattr(orc, "journaliser", lambda *a: journaux.append((a[1], a[3])))
    vrai_run = orc.subprocess.run
    def faux_capteur(cmd, *a, **k):
        if not any(str(x).endswith("capteur_x.py") for x in cmd):  # git de l'empreinte de départ (126) : le vrai
            return vrai_run(cmd, *a, **k)
        assert not attente.exists()  # Un ancien succès ne doit pas masquer un échec actuel.
        return type("R", (), {"returncode": 0})()
    monkeypatch.setattr(orc.subprocess, "run", faux_capteur)
    c = orc.Chaine(tmp_path, orc.charger_config(), [])
    c.releve_x()
    assert journaux == [("capteur-x", 0), ("capteur-x-publication", 0)]
    journaux.clear()
    monkeypatch.setattr(capteur_x, "publier_ids", lambda *a: (1, "aucun", "publication différée"))
    # L'échec de publication est journalisé mais ne change pas l'issue de la chaîne.
    assert c.executer() == 0
    assert ("capteur-x-publication", 1) in journaux and journaux[-1] == ("chaine", 0)


def test_publication_sur_arbre_sale_garde_les_modifications(depot_publication):
    racine, git = depot_publication
    (racine / "notes.txt").write_text("travail à garder")
    avant = git("rev-parse", "HEAD")
    assert capteur_x.publier_ids(racine)[:2] == (1, "aucun")
    assert git("rev-parse", "HEAD") == avant
    assert (racine / "notes.txt").read_text() == "travail à garder"
