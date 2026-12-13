"""Delta-IA en deux couches, lot L2 : extraction tous systèmes, générateur isolé, textes bilingues et cache de traduction,
scission des sources, publication versionnée, miroir hors ligne et surveillance du producteur."""

import functools
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

import commun_auto
import valider
from deltalib.couches import config as mod_config
from deltalib.couches import projection, publication, racines as mod_racines, schemas, scission, traduction
from deltalib.couches.controle import fidelite
from deltalib.couches.generateur import LectureRefusee, LecteurBorne, generer
from deltalib.couches.lecteur import Lecteur
from deltalib.couches.projection import ImportImpossible, importer
from deltalib.couches.sentinelles import Detecteur
from test_couches import MAINTENANT_FIXTURE, RACINE, _json, depot, instance  # noqa: F401 (fixtures)

SENTINELLE = "sentinelle" + "-privee-l2-7f3a"
TEMOIN = "temoin" + "-hors-liste-l2-c41e"
AVIS_EQUIPE = ("recommandation", "statut_usage")  # D136 : seuls champs personnels admis dans le suivi de l'équipe
PAGE = """# Commands

## All commands

| Command | Purpose |
| --- | --- |
| `/a <arg>` | Runs /a. |
| `/winonly` | Windows only. Opens a PowerShell prompt. |
| `/macx` | Available on macOS. Opens the Keychain. |
| `/partout` | Works everywhere with `--flag`, see https://exemple.org/doc. |
"""
SOURCES = {"documentation": [{"id": "cc-commandes", "perimetre": "claude", "produit": "claude-code", "extracteur": "tableau",
                              "url": "https://code.claude.com/docs/en/commands.md", "statut": "ok",
                              "options": {"section": "All commands", "categorie": "commandes"}}]}


class Faux:
    """Rédacteur de test : « FR <texte> », repères conservés ; garde chaque charge reçue."""
    outil = "faux"

    def __init__(self, jetons_entree=100, casser=False):
        self.charges, self.jetons_entree, self.casser = [], jetons_entree, casser

    def traduire(self, charge):
        self.charges.append(dict(charge))
        reponse = {k: ("FR " + v).replace("⟦0⟧", "") if self.casser else "FR " + v for k, v in charge.items()}
        return reponse, {"jetons_entree": self.jetons_entree, "jetons_sortie": 50, "cout_usd_catalogue": 0.001,
                         "modele": "faux-1", "octets_envoyes": len(json.dumps(charge))}


@pytest.fixture
def depot2(depot):
    """Dépôt L1 + documentation lue (raw/kb), profil qui exclut Windows et macOS, sources modèles, sentinelles privées."""
    (depot / "sources.yaml").write_text(yaml.safe_dump(SOURCES), encoding="utf-8")
    page = depot / "raw" / "kb" / "claude-code" / "cc-commandes" / "page.md"
    page.parent.mkdir(parents=True)
    page.write_text(PAGE, encoding="utf-8")
    (depot / "profil.yaml").write_text(yaml.safe_dump({"base": {"exclure_systemes": ["windows", "macos"]},
                                                       "note": SENTINELLE}), encoding="utf-8")
    (depot / "CONTEXTE.md").write_text(f"# Contexte\n\n{SENTINELLE}\n", encoding="utf-8")
    cat = depot / "docs" / "data" / "kb" / "claude" / "commandes.json"
    doc = json.loads(cat.read_text(encoding="utf-8"))
    doc["entrees"][0]["retiree"] = True  # retirée chez l'instance, encore décrite par la documentation
    doc["entrees"][0]["recommandation"] = {"verdict": "tester", "pourquoi": f"Pour {SENTINELLE}."}
    doc["entrees"][1]["description"] = f"Utile à {SENTINELLE}."
    _json(cat, doc)
    (depot / "kb-modeles").mkdir()
    (depot / "kb-modeles" / "x.yaml").write_text(yaml.safe_dump({
        "famille": "x", "fournisseur": "X", "date_releve": "2026-10-20", "executants_operer": ["dev"],
        "modeles": [{"modele": "x-1", "nom": "X 1", "statut_usage": "utilise",
                     "constats_internes": [{"date": "2026-10-20", "titre": "t", "constat": f"Constat interne {SENTINELLE} long"}],
                     "efforts": [{"effort": "high", "usage": "x --effort high",
                                  "recommandation_operer": {"verdict": "utiliser", "pourquoi": "Missions de code longues"}}]}]}),
        encoding="utf-8")
    return depot


def _octets(dossier: Path) -> bytes:
    return b"".join(p.read_bytes() for p in sorted(dossier.rglob("*")) if p.is_file())


def _generation(racines) -> Path:
    return racines.commun / json.loads(racines.commun_actif.read_text(encoding="utf-8"))["generation"]


def _kb(racines, rel="kb/claude/commandes.json") -> dict:
    doc = json.loads((_generation(racines) / rel).read_text(encoding="utf-8"))
    return {f["id"]: f for f in doc["entrees"]}


# --- extraction couvrant les systèmes ---

def test_fiches_windows_macos_communes_sans_profil(depot2, instance):
    res = importer(depot2, instance, detecteur=Detecteur(["projet-sentinelle"]))
    fiches = _kb(instance)
    assert fiches["claude-code-commandes-winonly"]["systemes"] == ["windows"]
    assert fiches["claude-code-commandes-macx"]["systemes"] == ["macos"]
    assert fiches["claude-code-commandes-partout"]["systemes"] is None
    assert fiches["claude-code-commandes-a"]["retiree"] is False  # retirée par le profil, pas par l'éditeur
    couverture = json.loads((res.dossier / "manifest.json").read_text())["couverture_sources"]["base:claude"]
    assert set(couverture["ajoutees"]) == {"claude-code-commandes-winonly", "claude-code-commandes-macx",
                                           "claude-code-commandes-partout"}
    octets = _octets(res.dossier)
    assert b"exclure_systemes" not in octets and SENTINELLE.encode() not in octets
    assert fidelite(depot2, instance)[0] == []
    # L'extracteur retrouve la liste du profil après l'extraction.
    from deltalib.kb import extracteurs
    assert extracteurs._systemes_exclus is None


# --- frontière du générateur commun ---

def test_sentinelle_absente_de_l_entree_des_envois_et_de_la_sortie(depot2, instance, tmp_path):
    _json(depot2 / "docs" / "data" / "etat.json", {"releve_le": "2026-10-21", "pertinent_pour_profil": True,
                                                   "outils": {"x": SENTINELLE}, "comptes": {}})
    (depot2 / "kb-essais.yaml").write_text(yaml.safe_dump([{"date": "2026-10-21", "id": "claude-code-commandes-a",
                                                            "par": "m-x", "rapport": SENTINELLE}]), encoding="utf-8")
    faux = Faux()
    cache = tmp_path / "fr.json"
    importer(depot2, instance, detecteur=Detecteur(), traductions=cache, redacteur=faux, budget=50)
    entree = instance.production / "entree-commune"
    assert faux.charges and SENTINELLE.encode() not in _octets(entree)
    assert all(SENTINELLE not in json.dumps(c) for c in faux.charges)
    assert SENTINELLE.encode() not in _octets(_generation(instance)) and SENTINELLE.encode() not in cache.read_bytes()
    # Le générateur relancé seul n'ouvre que son entrée et le cache.
    gen = generer(entree, cache)
    assert gen.lus and all(Path(p).is_relative_to(entree.resolve()) or Path(p) == cache.resolve() for p in gen.lus)
    # Le magasin privé garde les rattachements des sources scindées.
    prive = json.loads((instance.personnel / "sources.json").read_text())
    assert SENTINELLE in json.dumps(prive)
    publique = json.loads((instance.production / "sources-publiques.json").read_text())
    assert "constats_internes" not in json.dumps(publique) and "x --effort high" in json.dumps(publique)


def test_lecteur_borne_refuse_hors_entree(tmp_path):
    (tmp_path / "entree").mkdir()
    (tmp_path / "profil.yaml").write_text("x", encoding="utf-8")
    lire = LecteurBorne([tmp_path / "entree"])
    with pytest.raises(LectureRefusee):
        lire(tmp_path / "profil.yaml")
    with pytest.raises(LectureRefusee):
        lire(tmp_path / "entree" / ".." / "profil.yaml")


def test_texte_prive_d_une_source_scindee_refuse(depot2, instance):
    cat = depot2 / "docs" / "data" / "kb" / "claude" / "commandes.json"
    doc = json.loads(cat.read_text(encoding="utf-8"))
    doc["entrees"][0]["description_source"] = f"Constat interne {SENTINELLE} long"
    _json(cat, doc)
    with pytest.raises(ImportImpossible, match="texte privé"):
        importer(depot2, instance, detecteur=Detecteur())
    assert not instance.commun_actif.exists()


# --- textes bilingues et cache ---

def test_cache_inchange_sur_relance_et_budget(depot2, instance, tmp_path):
    cache = tmp_path / "fr.json"
    faux = Faux()
    premier = importer(depot2, instance, detecteur=Detecteur(), traductions=cache, redacteur=faux, budget=1)
    assert premier.traduction["unites_envoyees"] == 1 and premier.textes["traduits_fr"] == 1
    importer(depot2, instance, detecteur=Detecteur(), traductions=cache, redacteur=faux, budget=100)
    envoyees = sum(len(c) for c in faux.charges)
    octets = cache.read_bytes()
    faux.charges.clear()
    relance = importer(depot2, instance, detecteur=Detecteur(), traductions=cache, redacteur=faux, budget=100)
    assert faux.charges == [] and relance.changements == [] and cache.read_bytes() == octets
    assert relance.textes["traduits_fr"] == relance.textes["textes"] == envoyees
    # Un seul extrait change : une seule unité renvoyée.
    cat = depot2 / "docs" / "data" / "kb" / "claude" / "commandes.json"
    doc = json.loads(cat.read_text(encoding="utf-8"))
    doc["entrees"][1]["description_source"] = "Runs /b differently."
    _json(cat, doc)
    importer(depot2, instance, detecteur=Detecteur(), traductions=cache, redacteur=faux, budget=100)
    assert [list(c.values()) for c in faux.charges] == [["Runs /b differently."]]
    # Les URL (et le code entre accents graves) sont masqués à l'envoi et rétablis au retour.
    fr = _kb(instance)["claude-code-commandes-partout"]["textes"]["description"]["fr"]
    assert fr["texte"].endswith("https://exemple.org/doc.")
    assert traduction.masquer("Use `a b` at https://x.org/y.") == ("Use ⟦0⟧ at ⟦1⟧.", ["`a b`", "https://x.org/y"])
    assert traduction.retablir("Utiliser ⟦0⟧ sur ⟦1⟧.", ["`a b`", "https://x.org/y"]) == "Utiliser `a b` sur https://x.org/y."
    assert traduction.retablir("Utiliser ⟦0⟧.", ["`a b`", "https://x.org/y"]) is None
    couts = (instance.production / "couts.jsonl").read_text().splitlines()
    assert len(couts) == 3 and json.loads(couts[0])["cout_usd_catalogue"] > 0


def test_traductions_refusees_sans_repere_ou_avec_contexte_ajoute(depot2, instance, tmp_path):
    cache = tmp_path / "fr.json"
    res = importer(depot2, instance, detecteur=Detecteur(), traductions=cache, redacteur=Faux(casser=True), budget=100)
    assert res.textes["traduits_fr"] == res.traduction["acceptees"]
    assert res.traduction["refusees"] >= 1  # `/partout` : repère perdu
    assert "texte" not in json.dumps(_kb(instance)["claude-code-commandes-partout"]["textes"]["description"].get("fr", {}))
    res = importer(depot2, instance, detecteur=Detecteur(), traductions=tmp_path / "fr2.json",
                   redacteur=Faux(jetons_entree=traduction.SURCOUT_MAX + 10_000), budget=100)
    assert res.traduction["lots_refuses"] == 1 and res.textes["traduits_fr"] == 0
    envois = (instance.production / "traductions-envois.jsonl").read_text().splitlines()
    assert json.loads(envois[-1])["erreur"] == "contexte_inattendu"


def test_enveloppe_validee_et_hors_empreinte(depot2, instance, tmp_path):
    importer(depot2, instance, detecteur=Detecteur(), traductions=tmp_path / "fr.json", redacteur=Faux(), budget=100)
    doc = json.loads((_generation(instance) / "kb/claude/commandes.json").read_text())
    fiche = next(f for f in doc["entrees"] if f["id"] == "claude-code-commandes-winonly")
    assert schemas.empreinte_fiche(fiche["identite"], schemas.contenu_factuel(fiche)) == fiche["empreinte"]
    sans = {k: v for k, v in fiche.items() if k != "textes"}
    assert schemas.empreinte_fiche(sans["identite"], schemas.contenu_factuel(sans)) == fiche["empreinte"]

    def erreurs(modif):
        d = json.loads(json.dumps(doc))
        modif(next(f for f in d["entrees"] if f["id"] == "claude-code-commandes-winonly"))
        return schemas.valider_commun(d, "x", Detecteur(), set())
    assert erreurs(lambda f: None) == []
    assert erreurs(lambda f: f["textes"]["description"]["fr"].update(source_sha256="0" * 64))
    assert erreurs(lambda f: f["textes"]["description"]["en"].update(texte="Autre."))
    assert erreurs(lambda f: f["textes"]["description"].update(de={"texte": "x"}))
    assert erreurs(lambda f: f["textes"].update(exemple={"en": {}}))
    # Lecteur : français demandé, sinon repli anglais annoncé ; un avis importé n'est pas périmé par la traduction.
    lecteur = Lecteur(instance, langue="fr", maintenant=MAINTENANT_FIXTURE)
    bloc = lecteur.fiche("kb:claude:claude-code-commandes-a")
    assert bloc["commun"]["textes"]["description"]["langue"] == "fr"
    assert bloc["personnel"]["statut"] == "importe"


# --- scission des sources ---

def test_scission_reelle_sans_perte_ni_rattachement_public():
    publique, privee = scission.scinder_sources(RACINE)
    assert publique, "sources modèles ou méthodes attendues dans le dépôt"
    for rel in publique:
        source = scission.lire_modele(RACINE / rel) if rel.endswith(".yaml") else scission.lire_methode(RACINE / rel)
        assert scission.recomposer(publique[rel], privee[rel]) == source, rel
        texte = json.dumps(publique[rel], ensure_ascii=False)
        for cle in ("constats_internes", "sources_internes", "recommandation_operer", "statut_usage", "executants_operer",
                    "modele_operer", "jauges_operer", "corps"):
            assert f'"{cle}"' not in texte, (rel, cle)
    assert publique.get("kb-modeles/forfaits.yaml", {}) == {}
    assert scission.textes_prives(privee)


# --- publication, miroir et surveillance ---

@pytest.fixture
def serveur(tmp_path):
    route = tmp_path / "site" / "commun" / "v1"
    route.mkdir(parents=True)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Silencieux, directory=str(tmp_path / "site")))
    fil = threading.Thread(target=httpd.serve_forever, daemon=True)
    fil.start()
    yield route, f"http://127.0.0.1:{httpd.server_address[1]}/commun/v1/", httpd
    httpd.shutdown()


class _Silencieux(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def _lectrice(tmp_path, nom="lectrice"):
    home = tmp_path / nom
    home.mkdir()
    _json(tmp_path / f"{nom}.json", {"schema": "delta.instance", "version": 1, "identite": nom, "home": str(home)})
    from deltalib.couches import racines as mod_racines
    return mod_racines.resoudre(profil=tmp_path / f"{nom}.json", env={})


def test_t6_publication_refuse_un_chemin_d_exemple_avant_ecriture(depot, instance, tmp_path):
    route = tmp_path / "route"
    t0 = MAINTENANT_FIXTURE
    detecteur = Detecteur(("exemple-compte",))
    initiale = importer(depot, instance, detecteur=detecteur).generation
    publication.publier(instance, route, t0)
    index_initial = (route / "index.json").read_bytes()
    avant = sorted(p.relative_to(route) for p in route.rglob("*"))

    rel = "kb/claude/commandes.json"
    fichier = depot / "docs" / "data" / rel
    doc = json.loads(fichier.read_bytes())
    chemin = "/Users/" + "my-project/src"
    doc["entrees"][0]["usage"] = chemin
    _json(fichier, doc)
    non_neutralisee = importer(depot, instance, detecteur=detecteur)
    lignes = (non_neutralisee.dossier / rel).read_text(encoding="utf-8").splitlines()
    numeros = [n for n, ligne in enumerate(lignes, 1) if chemin in ligne]
    assert len(numeros) == 1, "T6 : l'usage non neutralisé doit atteindre la génération commune"
    with pytest.raises(publication.PublicationImpossible) as erreur:
        publication.publier(instance, route, t0 + timedelta(days=1))
    assert str(erreur.value) == (f"{non_neutralisee.generation}/{rel}:{numeros[0]}: chemin personnel refusé par la garde "
                                 "des lots (motif /Users/<utilisateur>)")
    assert sorted(p.relative_to(route) for p in route.rglob("*")) == avant
    assert (route / "index.json").read_bytes() == index_initial

    doc["entrees"][0]["usage"] = "<dossier-personnel>/my-project/src"
    _json(fichier, doc)
    neutralisee = importer(depot, instance, detecteur=detecteur).generation
    assert publication.publier(instance, route, t0 + timedelta(days=1)) == {
        "generation": neutralisee, "precedente": initiale, "nouvelle": True}
    assert publication.valider_route(route) == []


def test_publication_route_versionnee(depot2, instance, tmp_path):
    route = tmp_path / "route"
    t0 = datetime(2026, 10, 24, 6, 45, tzinfo=timezone.utc)
    g1 = importer(depot2, instance, detecteur=Detecteur()).generation
    assert publication.publier(instance, route, t0) == {"generation": g1, "precedente": None, "nouvelle": True}
    assert publication.valider_route(route) == []
    assert valider.main(["--publication", str(route)]) == 0
    assert publication.publier(instance, route, t0 + timedelta(days=1))["nouvelle"] is False
    index = json.loads((route / "index.json").read_text())
    assert index["publie_le"].startswith("2026-10-25") and index["perimetres"]["claude"]["dernier_jour"] is None
    _json(depot2 / "docs" / "data" / "claude" / "index.json", {"perimetre": "claude", "agent": "claude-code",
                                                               "maj_le": "2026-10-22", "jours": [
                                                                   {"date": "2026-10-22", "genere_le": "2026-10-22T04:10:00+02:00",
                                                                    "impact": {"fort": 1}, "elements": 1, "ecartes": 0}]})
    g2 = importer(depot2, instance, detecteur=Detecteur()).generation
    assert publication.publier(instance, route, t0)["precedente"] == g1
    index = json.loads((route / "index.json").read_text())
    assert index["perimetres"]["claude"]["dernier_jour"] == "2026-10-22"
    assert b'"impact"' not in (route / g2 / "veille" / "claude.json").read_bytes()
    _json(depot2 / "docs" / "data" / "actu" / "index.json", {"perimetre": "actu", "maj_le": "2026-10-23",
                                                             "jours": [{"date": "2026-10-23", "genere_le": "2026-10-23T04:20:00+02:00"}]})
    g3 = importer(depot2, instance, detecteur=Detecteur()).generation
    publication.publier(instance, route, t0)
    assert sorted(p.name for p in route.iterdir()) == sorted(["index.json", g2, g3])
    (route / g3 / "kb" / "noms.json").write_text("{}", encoding="utf-8")
    assert publication.valider_route(route)


def test_miroir_hors_ligne_echec_reseau_et_304(depot2, instance, tmp_path, serveur):
    route, url, httpd = serveur
    importer(depot2, instance, detecteur=Detecteur())
    t = MAINTENANT_FIXTURE
    publication.publier(instance, route, maintenant=t)
    lectrice = _lectrice(tmp_path)
    assert publication.synchroniser(lectrice, url, maintenant=t)["statut"] == "nouvelle"
    assert publication.synchroniser(lectrice, url, maintenant=t)["statut"] == "inchange"  # 304 sur If-Modified-Since
    httpd.shutdown()
    httpd.server_close()
    lecteur = Lecteur(lectrice, personnel=True, maintenant=t)
    bloc = lecteur.fiche("claude-code-commandes-winonly")
    assert bloc["commun"]["statut"] == "disponible" and bloc["commun"]["fraicheur"] == "recente"
    assert bloc["personnel"]["statut"] == "non_personnalise"  # instance neuve : aucun avis hérité
    actif = lectrice.commun_actif.read_bytes()
    echec = publication.synchroniser(lectrice, url, maintenant=t)
    assert echec["statut"] == "echec" and "réseau" in echec["erreur"]
    assert lectrice.commun_actif.read_bytes() == actif
    lecteur = Lecteur(lectrice, maintenant=t)
    assert lecteur.commun_statut == "disponible" and lecteur.fiche("/winonly")["commun"]["derniere_erreur_synchro"]


def test_generation_alteree_sur_le_serveur_refusee(depot2, instance, tmp_path, serveur):
    route, url, _ = serveur
    importer(depot2, instance, detecteur=Detecteur())
    publication.publier(instance, route)
    lectrice = _lectrice(tmp_path)
    g1 = publication.synchroniser(lectrice, url)["generation"]
    _json(depot2 / "docs" / "data" / "actu" / "index.json", {"perimetre": "actu", "maj_le": "2026-10-23",
                                                             "jours": [{"date": "2026-10-23", "genere_le": "2026-10-23T04:20:00+02:00"}]})
    importer(depot2, instance, detecteur=Detecteur())
    g2 = publication.publier(instance, route)["generation"]
    veille = route / g2 / "veille" / "actu.json"
    saine = veille.read_bytes()
    veille.write_bytes(saine.replace(b"2026-10-23", b"2026-10-24"))
    import os
    os.utime(route / "index.json", (datetime.now().timestamp() + 5,) * 2)  # Last-Modified à la seconde : index récent
    res = publication.synchroniser(lectrice, url)
    assert res["statut"] == "echec" and "refusée" in res["erreur"]
    assert json.loads(lectrice.commun_actif.read_text())["generation"] == g1
    assert sorted(p.name for p in lectrice.commun.iterdir()) == [g1]
    synchro = json.loads(publication.chemin_synchro(lectrice).read_text())
    assert synchro["generation"] == g1 and synchro["etag"] is None and synchro["last_modified"] is None
    # Relance sur le même serveur : pas de 304 trompeur, l'échec et son erreur restent.
    res = publication.synchroniser(lectrice, url)
    assert res["statut"] == "echec" and json.loads(publication.chemin_synchro(lectrice).read_text())["erreur"]
    # Serveur rétabli : la nouvelle génération arrive, l'erreur s'efface, les validateurs suivent g2.
    veille.write_bytes(saine)
    res = publication.synchroniser(lectrice, url)
    assert res == {"statut": "nouvelle", "generation": g2, "erreur": None}
    synchro = json.loads(publication.chemin_synchro(lectrice).read_text())
    assert synchro["generation"] == g2 and synchro["erreur"] is None and synchro["last_modified"]
    assert synchro["publie_le"] == json.loads((route / "index.json").read_text())["publie_le"]
    assert publication.synchroniser(lectrice, url)["statut"] == "inchange"


def test_fraicheur_avis_et_surveillance():
    t = datetime(2026, 10, 24, 12, tzinfo=timezone.utc)
    iso = lambda h: (t - timedelta(hours=h)).isoformat()  # noqa: E731
    assert publication.fraicheur(t, iso(1), iso(2)) == "recente"
    assert publication.fraicheur(t, iso(1), iso(30)) == "ancienne"
    assert publication.fraicheur(t, iso(200), iso(2)) == "tres_ancienne"
    assert publication.fraicheur(t, None, None, "2026-10-23") == "recente"
    limite = datetime(2026, 10, 28, 23, 59, 59, tzinfo=timezone.utc)
    assert publication.fraicheur(limite, None, None, "2026-10-21") == "ancienne"
    assert publication.fraicheur(limite + timedelta(seconds=1), None, None, "2026-10-21") == "tres_ancienne"
    assert publication.fraicheur(t, None, None, None) is None
    index = {"schema": "delta.manifest", "schema_version": 1, "vue": "publication", "generation": "g-" + "0" * 16,
             "manifest_sha256": "0" * 64, "publie_le": iso(2), "precedente": None, "cycle_attendu_h": 24,
             "perimetres": {p: {"dernier_jour": "2026-10-24"} for p in ("claude", "openai", "actu")}}
    assert publication.surveiller(index, t) == {"ok": True, "alertes": [], "age_h": 2.0}
    index["publie_le"] = iso(40)
    index["perimetres"]["openai"]["dernier_jour"] = "2026-10-20"
    alertes = publication.surveiller(index, t)["alertes"]
    assert any(a.startswith("cycle_manque") for a in alertes) and any("openai" in a for a in alertes)


def test_avis_a_revoir_quand_le_commun_est_tres_ancien(depot2, instance):
    importer(depot2, instance, detecteur=Detecteur())
    tard = datetime(2027, 1, 1, tzinfo=timezone.utc)
    assert Lecteur(instance, maintenant=tard).fiche("kb:claude:claude-code-commandes-a")["personnel"]["statut"] == "a_revoir"


# --- configuration, service et route du dépôt ---

def test_configuration_bootstrap_et_locale(instance):
    conf = mod_config.charger(instance)
    assert conf["mode"] == "lecteur" and conf["reference_base_url"].endswith("/commun/v1/")
    assert conf["production"]["budget_traduction"] == 0
    _json(instance.config, {"mode": "producteur", "production": {"budget_traduction": 40}})
    conf = mod_config.charger(instance)
    assert conf["mode"] == "producteur" and conf["production"]["budget_traduction"] == 40
    _json(instance.config, {"inconnue": 1})
    with pytest.raises(mod_config.ConfigInvalide):
        mod_config.charger(instance)


def test_commun_auto_ne_publie_que_sa_route():
    assert commun_auto.est_publie("docs/commun/v1/index.json")
    assert commun_auto.est_publie("kb-traductions/fr.json")
    assert not commun_auto.est_publie("docs/data/versions.json")
    assert not commun_auto.est_publie("docs/commun/v1")  # le dossier lui-même n'est jamais un fichier publié
    assert not commun_auto.est_publie("profil.yaml")


@pytest.mark.parametrize("incident", ["absent", "perime", "desactive", "inactif", "echec", "bus",
                                      "sans_systemctl", "index_absent", "index_invalide", None])
def test_commun_auto_diagnostic_sans_publication(tmp_path, incident):
    """Vrai CLI, route au schéma réel, systemd simulé ; aucun accès Git, réseau ou magasin d'instance."""
    route = tmp_path / "docs" / "commun" / "v1"
    route.mkdir(parents=True)
    index = json.loads((RACINE / "docs/commun/v1/index.json").read_text())
    maintenant = datetime.now(timezone.utc)
    index["publie_le"] = maintenant.isoformat()
    for p in index["perimetres"].values():
        p["dernier_jour"] = maintenant.date().isoformat()
    if incident in ("absent", "perime"):
        # Régression A02 : état des unités et index réellement constatés le 03/11.
        index["publie_le"] = "2026-10-24T10:35:38+00:00"
        for p in index["perimetres"].values():
            p["dernier_jour"] = "2026-10-24"
    _json(route / "index.json", index)
    if incident == "index_absent":
        (route / "index.json").unlink()
    elif incident == "index_invalide":
        _json(route / "index.json", [])
    unites = {
        "delta-ia-commun.timer": {"LoadState": "loaded", "ActiveState": "active", "UnitFileState": "enabled"},
        "delta-ia-commun.service": {"LoadState": "loaded", "ActiveState": "inactive", "Result": "success"},
    }
    if incident == "absent":
        for u in unites.values():
            u.update(LoadState="not-found", ActiveState="inactive", UnitFileState="")
    elif incident == "desactive":
        unites["delta-ia-commun.timer"]["UnitFileState"] = "disabled"
    elif incident == "inactif":
        unites["delta-ia-commun.timer"]["ActiveState"] = "inactive"
    elif incident == "echec":
        unites["delta-ia-commun.service"].update(ActiveState="failed", Result="exit-code")
    binaires = tmp_path / "bin"
    binaires.mkdir()
    if incident != "sans_systemctl":
        systemctl = binaires / "systemctl"
        systemctl.write_text(
            f"#!{sys.executable}\nimport sys\n"
            "assert sys.argv[1:3] == ['--user', 'show']\n"
            f"unites = {unites!r}\n"
            f"sys.exit(1) if {incident == 'bus'!r} else None\n"
            "for k, v in unites[sys.argv[3]].items():\n    print(k + '=' + v)\n")
        systemctl.chmod(0o755)
    env = {**os.environ, "PATH": str(binaires), "PYTHONDONTWRITEBYTECODE": "1"}
    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR"):
        env[var] = str(tmp_path / var)
    avant = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    res = subprocess.run([sys.executable, "-B", str(RACINE / "scripts/commun_auto.py"),
                          "--diagnostic", "--racine", str(tmp_path)],
                         env=env, capture_output=True, text=True, timeout=30)
    assert res.returncode == (1 if incident else 0), res.stderr
    bilan = json.loads(res.stdout)
    assert bilan["ok"] is (incident is None)
    if incident in ("absent", "perime"):
        if incident == "absent":
            assert all(any(u in a and "not-found" in a for a in bilan["alertes"]) for u in unites)
        assert any(a.startswith("cycle_manque:") for a in bilan["alertes"])
        assert sum(a.startswith("perimetre_en_retard:") for a in bilan["alertes"]) == 3
    elif incident in ("index_absent", "index_invalide"):
        assert any(a.startswith("index_") for a in bilan["alertes"])
    elif incident:
        assert any("systemd" in a for a in bilan["alertes"])
    else:
        assert bilan["alertes"] == []  # oneshot inactif après un succès : état normal
    assert {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == avant

def test_commun_auto_statut_porcelain(tmp_path):
    import subprocess

    def g(*args):
        return subprocess.run(["git", *args], cwd=tmp_path, capture_output=True, text=True, check=True).stdout

    g("init", "-q")
    index = tmp_path / "docs/commun/v1/index.json"
    index.parent.mkdir(parents=True)
    index.write_text("initial", encoding="utf-8")
    g("add", "docs/commun/v1/index.json")
    g("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "base")
    index.write_text("modifié", encoding="utf-8")
    nouveau = tmp_path / "docs/commun/v1/nouveau.json"
    nouveau.write_text("nouveau", encoding="utf-8")
    statut = g("status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all")
    assert statut.startswith(" M docs/commun/v1/index.json\0")
    assert commun_auto.changements(tmp_path) == {"docs/commun/v1/index.json", "docs/commun/v1/nouveau.json"}
    commun_auto.verifier_arbre(tmp_path)
    (tmp_path / "hors-route.txt").write_text("hors route", encoding="utf-8")
    with pytest.raises(RuntimeError, match="hors de la route"):
        commun_auto.verifier_arbre(tmp_path)


def test_route_publiee_du_depot_valide():
    route = RACINE / "docs" / "commun" / "v1"
    if not (route / "index.json").is_file():
        pytest.skip("aucune route commune publiée dans ce dépôt")
    assert publication.valider_route(route) == []
    index = json.loads((route / "index.json").read_text())
    octets = _octets(route / index["generation"])
    for cle in (b'"pour_toi"', b'"recommandation"', b'"statut_usage"', b'"impact"', b'"constats_internes"',
                b'"recommandation_operer"', b'"contexte_sections"', b'"verdict"'):
        assert cle not in octets, cle
    cache = RACINE / "kb-traductions" / "fr.json"
    if cache.is_file():
        traduction.Cache(cache)  # forme v1 valide


def test_cli_surveiller_route(tmp_path, depot2, instance, capsys):
    import couches as cli
    route = tmp_path / "route"
    importer(depot2, instance, detecteur=Detecteur())
    publication.publier(instance, route)
    assert cli.main(["surveiller", "--route", str(route)]) == 1  # périmètres sans jour couvert
    assert "perimetre_absent" in capsys.readouterr().out
    shutil.rmtree(route)
    assert cli.main(["surveiller", "--route", str(route)]) == 1


def test_raccord_local_reprise_conserve_le_miroir_les_essais_et_les_reglages(depot2, instance, tmp_path, monkeypatch):
    home = tmp_path / "client"
    profil = tmp_path / "client.json"
    _json(profil, {"schema": "delta.instance", "version": 1, "identite": "lectrice", "home": str(home)})
    equipe = mod_racines.depuis_profil(profil)
    essai = {"source": "saisie locale", "date": "2026-10-22"}
    obj = projection.nouvel_objet("version:claude-code", None)
    obj["essais"] = [essai]
    _json(equipe.personnel / "overlay.json", {"schema": "delta.personnel", "schema_version": 1, "vue": "overlay",
          "commun_generation": None, "profil_empreinte": None, "objets": {"version:claude-code": obj}})
    _json(equipe.config, {"reglage": "propre"})
    origine = (equipe.personnel / "overlay.json").read_bytes()
    cat = depot2 / "docs/data/kb/claude/commandes.json"
    kb = json.loads(cat.read_text(encoding="utf-8"))
    kb["entrees"][0]["contexte_sections"]["projet.x"]["pourquoi"] = TEMOIN  # champ personnel non nommé, même fiche
    _json(cat, kb)
    avant = importer(depot2, instance)
    projection.alimenter_equipe(depot2, instance, avant, equipe, "2026-10-20")
    assert TEMOIN.encode() in (instance.personnel / "overlay.json").read_bytes()  # témoin vivant côté producteur
    # D136 (SPEC, 29/11/2026) : le producteur alimente les données privées nécessaires à OPÉRER. Seuls les avis
    # courants de l'équipe (AVIS_EQUIPE, liste fermée) portent une donnée de la couche personnelle ; rien d'autre.
    suivis = sorted(p for p in (equipe.personnel / "equipe").rglob("*") if p.is_file())
    assert [p.name for p in suivis] == [f"{avant.generation}.json"]
    suivi_doc = json.loads(suivis[0].read_text(encoding="utf-8"))
    porteurs = {(i, k) for i, o in suivi_doc["objets"].items() for k, v in o.items()
                if SENTINELLE in json.dumps(v, ensure_ascii=False)}
    assert porteurs == {("kb:claude:claude-code-commandes-a", "recommandation")}
    for o in suivi_doc["objets"].values():
        for k in AVIS_EQUIPE:
            o.pop(k, None)
    assert SENTINELLE not in json.dumps(suivi_doc, ensure_ascii=False)
    assert TEMOIN.encode() not in _octets(equipe.personnel / "equipe")
    versions = depot2 / "docs/data/versions.json"
    v = json.loads(versions.read_text())
    v[0]["derniere_publiee"] = "2.1.401"
    _json(versions, v)
    activer = projection._activer

    def interruption(destination, *args, **kwargs):
        if destination == equipe:
            raise OSError("interruption avant bascule")
        return activer(destination, *args, **kwargs)

    with monkeypatch.context() as mp:
        mp.setattr(projection, "_activer", interruption)
        with pytest.raises(OSError, match="interruption avant bascule"):
            projection.alimenter_equipe(depot2, instance, importer(depot2, instance), equipe, "2026-10-20")
    assert _generation(equipe).name == avant.generation
    apres = importer(depot2, instance)
    projection.alimenter_equipe(depot2, instance, apres, equipe, "2026-10-20")
    assert _generation(equipe).name == apres.generation == _generation(instance).name != avant.generation
    assert (equipe.personnel / "overlay.json").read_bytes() == origine
    assert json.loads(equipe.config.read_text()) == {"reglage": "propre"}
    assert Lecteur(equipe).objets["version:claude-code"]["essais"] == [essai]
    obj["historique_importe"] = [{"fichier": "docs/data/versions.json", "champs": {"version": "1.0.0", "ecart": ["ancien"]}}]
    manuel = json.loads(origine)
    manuel["objets"][obj["objet"]] = obj
    _json(equipe.personnel / "overlay.json", manuel)
    suivi = equipe.personnel / "equipe" / f"{apres.generation}.json"
    doc = json.loads(suivi.read_text())
    del doc["objets"]["version:claude-code"]
    _json(suivi, doc)
    nettoye = Lecteur(equipe).objets["version:claude-code"]
    assert nettoye["historique_importe"] == [] and nettoye["essais"] == [essai]


@pytest.mark.parametrize("producteur_equipe", [False, True])
def test_commun_auto_commit_limite_a_la_route(depot2, instance, monkeypatch, tmp_path, producteur_equipe):
    installation = tmp_path / "installation"
    profil_equipe = installation / "configuration/instance.json"
    _json(profil_equipe, {"schema": "delta.instance", "version": 1, "identite": "equipe", "mode": "essai",
                          "home": str(installation)})
    (installation / "projets").mkdir()
    if producteur_equipe:
        (installation / "projets/delta-ia").symlink_to(depot2, target_is_directory=True)
    monkeypatch.setattr(commun_auto.organisation, "INSTANCE_EQUIPE", installation)
    profil = depot2 / "profil.yaml"
    profil.write_text(yaml.safe_dump({"priorites": [SENTINELLE], "base": {"exclure_systemes": ["windows", "macos"]}}),
                      encoding="utf-8")
    sous_contrat = depot2 / "docs/data/claude/2026-10-21.json"  # SPEC §7.7 : debut_equipe = premier quotidien sous contrat
    _json(sous_contrat, {**json.loads(sous_contrat.read_text(encoding="utf-8")), "contrat": "equipe-1"})
    fichier = depot2 / "docs/data/etat.json"
    _json(fichier, {**json.loads(fichier.read_text()), "conseils_roles": [{"role": "dev-claude"}]})
    appels = []
    producteur = projection.generer

    def compter(*args, **kwargs):
        appels.append(1)
        return producteur(*args, **kwargs)

    monkeypatch.setattr(projection, "generer", compter)
    import subprocess

    def g(*args):
        return subprocess.run(["git", "-C", str(depot2), *args], capture_output=True, text=True, check=True).stdout
    g("init", "-q", "-b", "main")
    g("-c", "user.name=t", "-c", "user.email=t@example.com", "add", "-A")
    g("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "base")
    monkeypatch.setattr(commun_auto.mod_racines, "resoudre", lambda **_: instance)
    monkeypatch.setenv("GIT_AUTHOR_NAME", "t")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "t@example.com")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "t")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "t@example.com")
    t0 = datetime(2026, 10, 24, 6, 45, tzinfo=timezone.utc)
    message = commun_auto.publier(depot2, t0)
    assert message.startswith("commun-auto : g-")
    equipe = mod_racines.depuis_profil(profil_equipe)
    if producteur_equipe:
        assert _generation(equipe).name == _generation(instance).name
        assert (equipe.personnel / "equipe" / f"{_generation(instance).name}.json").stat().st_mode & 0o777 == 0o600
        donnees = Lecteur(equipe).objets["fichier:etat.json"]["historique_importe"]
        assert donnees == [{"fichier": "docs/data/etat.json", "champs": {"conseils_roles": [{"role": "dev-claude"}]}}]
        assert not (equipe.personnel / "overlay.json").exists()
    else:
        assert not equipe.commun_actif.exists() and not equipe.personnel.exists()
    assert len(appels) == 1
    assert g("status", "--porcelain") == ""
    publies = g("show", "--name-only", "--format=%s", "HEAD").split("\n")
    assert publies[0].startswith("delta(commun): 2026-10-24 — génération g-")
    assert all(p.startswith("docs/commun/v1/") for p in publies[1:] if p)
    assert publication.valider_route(depot2 / "docs" / "commun" / "v1") == []
    (depot2 / "profil.yaml").write_text("modifié\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="hors de la route"):
        commun_auto.publier(depot2, t0)
    g("checkout", "-q", "profil.yaml")
    g("checkout", "-q", "-b", "autre")
    with pytest.raises(RuntimeError, match="main"):
        commun_auto.publier(depot2, t0)


@pytest.mark.parametrize("panne", ["profil", "ecriture"])
def test_commun_auto_miroir_en_echec_apres_la_publication_commune(depot2, instance, monkeypatch, tmp_path, capsys, panne):
    """Un `instance.json` invalide ou une écriture du miroir en échec : la couche commune est publiée et commitée
    d'abord, puis l'échec du miroir de l'équipe est rendu, nommé, avec le code 3."""
    installation = tmp_path / "installation"
    _json(installation / "configuration/instance.json",
          {"schema": "delta.instance", "version": 1, "identite": "equipe", "mode": "essai", "home": str(installation),
           **({"compte": "inconnu"} if panne == "profil" else {})})
    (installation / "projets").mkdir()
    (installation / "projets/delta-ia").symlink_to(depot2, target_is_directory=True)
    monkeypatch.setattr(commun_auto.organisation, "INSTANCE_EQUIPE", installation)
    (depot2 / "profil.yaml").write_text(yaml.safe_dump({"base": {"exclure_systemes": ["windows", "macos"]}}), encoding="utf-8")
    sous_contrat = depot2 / "docs/data/claude/2026-10-21.json"  # SPEC §7.7 : debut_equipe = premier quotidien sous contrat
    _json(sous_contrat, {**json.loads(sous_contrat.read_text(encoding="utf-8")), "contrat": "equipe-1"})
    if panne == "ecriture":
        ecrire_generation = projection._ecrire_generation

        def refuser(destination, *args, **kwargs):
            if destination != instance:
                raise OSError("écriture du miroir refusée")
            return ecrire_generation(destination, *args, **kwargs)

        monkeypatch.setattr(projection, "_ecrire_generation", refuser)
    import subprocess

    def g(*args):
        return subprocess.run(["git", "-C", str(depot2), *args], capture_output=True, text=True, check=True).stdout
    g("init", "-q", "-b", "main")
    g("-c", "user.name=t", "-c", "user.email=t@example.com", "add", "-A")
    g("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "base")
    monkeypatch.setattr(commun_auto.mod_racines, "resoudre", lambda **_: instance)
    for var in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(var, "t")
    for var in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(var, "t@example.com")
    t0 = datetime(2026, 10, 24, 6, 45, tzinfo=timezone.utc)
    cause = {"profil": "RacinesInvalides", "ecriture": "OSError"}[panne]
    with pytest.raises(commun_auto.MiroirEquipeEnEchec, match=f"^miroir de l’équipe en échec : {cause}: ") as err:
        commun_auto.publier(depot2, t0)
    assert err.value.bilan.startswith("commun-auto : g-")
    publies = g("show", "--name-only", "--format=%s", "HEAD").split("\n")
    assert publies[0] == f"delta(commun): 2026-10-24 — génération {_generation(instance).name}"
    assert any(p.startswith("docs/commun/v1/") for p in publies[1:])
    assert publication.valider_route(depot2 / "docs" / "commun" / "v1") == []
    assert g("status", "--porcelain") == ""
    assert not (installation / mod_racines.DEFAUTS_K1["etat"] / "equipe" / mod_racines.COMPOSANT / "commun-actif.json").exists()
    monkeypatch.setattr(commun_auto, "executer", lambda racine, maintenant: commun_auto.publier(racine, t0))
    assert commun_auto.main(["--racine", str(depot2)]) == commun_auto.CODE_MIROIR == 3
    sortie = capsys.readouterr()
    assert sortie.out.startswith("commun-auto : g-")
    assert sortie.err.startswith(f"commun-auto : miroir de l’équipe en échec : {cause}: ")
