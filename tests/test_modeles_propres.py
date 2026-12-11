"""Portée des fiches de modèles et lecture du catalogue privé par les consommateurs locaux."""

import json
import shutil
from datetime import datetime, timezone

import pytest
import yaml

import valider
from conftest import RACINE
from deltalib.couches import bilan, instance, publication, schemas
from deltalib.couches.generateur import manifeste
from deltalib.couches.lecteur import Lecteur
from deltalib.couches.projection import alimenter_equipe, importer, lire_entrees, projeter
from deltalib.couches.racines import Racines
from deltalib.couches.sentinelles import Detecteur
from deltalib.couches.stockage import ecrire_public
from deltalib.kb import fiches_modeles as fm

T = datetime(2026, 12, 11, 9, tzinfo=timezone.utc)
EXEMPLE = "modele-exemple"
CHEMIN_MODELES = "kb/modeles.json"


def _racines(base):
    return Racines(*(base / nom for nom in ("configuration", "etat", "cache", "runtime")), origine="instance")


def _lire(chemin):
    return json.loads(chemin.read_text(encoding="utf-8"))


def _ids(doc):
    return {e["id"] for e in doc["entrees"]}


@pytest.fixture
def catalogue_exemple(tmp_path):
    depot = tmp_path / "depot"
    shutil.copytree(RACINE / fm.DOSSIER_SOURCE, depot / fm.DOSSIER_SOURCE)
    chemin = depot / fm.DOSSIER_SOURCE / "codex.yaml"
    doc = yaml.safe_load(chemin.read_text(encoding="utf-8"))
    modele = {**doc["modeles"][0], "modele": EXEMPLE, "modele_operer": EXEMPLE, "nom": "Modèle exemple",
              "aliases_modele": [EXEMPLE]}
    doc["modeles"] = [modele]
    chemin.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    avant = fm.ecrire_modeles(depot)
    public_avant = _lire(fm.chemin_kb_modeles(depot))
    commun_avant, *_ = projeter(lire_entrees(depot), Detecteur())
    doc["portee"] = "propre"
    chemin.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    complet = fm.ecrire_modeles(depot)
    return depot, avant, public_avant, commun_avant[CHEMIN_MODELES], complet


def test_t_source_ne_projette_que_les_couples_communs(catalogue_exemple):
    depot, avant, public_avant, _, complet = catalogue_exemple
    cibles = {e["id"] for e in avant["entrees"] if e["modele"] == EXEMPLE}
    assert cibles
    attendus = _ids(public_avant) - cibles
    assert attendus
    commun, *_ = projeter(lire_entrees(depot), Detecteur())
    assert _ids(commun[CHEMIN_MODELES]) == attendus, "T-SOURCE projection commune"
    assert _ids(fm.publication_modeles(complet)) == attendus, "T-SOURCE vue publique"
    assert cibles <= _ids(complet), "T-SOURCE catalogue complet"


def test_t_garde_gen_refuse_une_fiche_propre_dans_une_generation_valide(tmp_path, catalogue_exemple, capsys, monkeypatch):
    monkeypatch.setattr("deltalib.couches.sentinelles.termes_instance", lambda _: [])
    depot, _, _, ancien, _ = catalogue_exemple
    documents = {CHEMIN_MODELES: ancien}
    manifest = manifeste(documents, {})
    generation = tmp_path / manifest["generation"]
    ecrire_public(generation / CHEMIN_MODELES, ancien)
    ecrire_public(generation / "manifest.json", manifest)
    assert schemas.valider_generation(generation, Detecteur()) == [], "témoin structurel de T-GARDE-GEN"
    cible = next(e["id"] for e in ancien["entrees"] if e["modele"] == EXEMPLE)
    assert valider.main(["--racine", str(depot), "--commun", str(generation)]) == 1, "T-GARDE-GEN"
    assert f"{CHEMIN_MODELES}: modele-propre: {cible}" in capsys.readouterr().err, "T-GARDE-GEN motif"


def test_t_garde_public_nomme_la_fiche_et_le_fichier(catalogue_exemple):
    depot, _, public_avant, _, _ = catalogue_exemple
    ecrire_public(fm.chemin_kb_modeles(depot), public_avant)
    cible = next(e["id"] for e in public_avant["entrees"] if e["modele"] == EXEMPLE)
    ecrire_public(depot / "docs" / "index-exemple.json", {"noms": {"modele exemple": [cible]}})
    rapport = valider.Rapport()
    valider.verifier_modeles(depot, rapport)
    assert f"docs/data/{CHEMIN_MODELES}: modele-propre: {cible}" in rapport.erreurs, "T-GARDE-PUBLIC"
    assert f"docs/index-exemple.json: modele-propre: {cible}" in rapport.erreurs, "T-GARDE-PUBLIC index dérivé"


def test_t_garde_jsonl_detecte_une_reference_propre_apres_un_separateur_unicode(catalogue_exemple):
    depot, _, _, _, complet = catalogue_exemple
    cible = next(e["id"] for e in complet["entrees"] if e["modele"] == EXEMPLE)
    chemin = depot / "docs" / "index-exemple.jsonl"
    premiere = json.dumps({"description": "Première partie\u2028seconde partie"}, ensure_ascii=False)
    seconde = json.dumps({"references": [cible]})
    chemin.write_text(f"{premiere}\n{seconde}\n", encoding="utf-8")

    rapport = valider.Rapport()
    valider.verifier_modeles(depot, rapport)

    assert rapport.erreurs == [f"docs/index-exemple.jsonl: modele-propre: {cible}"], "T-GARDE-JSONL référence propre"


def test_t_arbre_t_compte_sur_toutes_les_donnees_servies():
    route = RACINE / "docs/commun/v1"
    index = _lire(route / "index.json")
    public = _lire(fm.chemin_kb_modeles(RACINE))
    commun = _lire(route / index["generation"] / CHEMIN_MODELES)
    for doc in (public, commun):
        assert doc["total"] == len(doc["entrees"]) == 63 - 8, "T-COMPTE couples"
        assert doc["total_modeles"] == len(doc["modeles"]) == 17 - 4, "T-COMPTE modèles"
    complet = fm.construire_modeles(RACINE)
    portee = fm.portee_modeles(complet)
    assert len(portee.couples) == 8, "T-ARBRE déclaration des huit couples"
    rapport = valider.Rapport()
    valider.verifier_modeles(RACINE, rapport)
    assert rapport.ok, rapport.erreurs
    assert publication.valider_route(route, portee) == []
    for doc in (public, commun):
        assert _ids(doc) == _ids(complet) - portee.couples, "T-COMPTE identités"


def _bilan(couples):
    return {"vue": "reglages_bilan", "version": 1,
            "groupes": [{"modele": e["modele"], "effort": e["effort"], "executant": e["executant"],
                         "nature": "code", "missions": 1} for e in couples]}


def _ecrire_politique(racines, entree):
    chemin = racines.configuration / "politique.json"
    modele = {k: entree[k] for k in ("modele", "effort")}
    ecrire_public(chemin, {"operer": {"reglage_missions": {
        entree["executant"]: {"table": {"code": {"court": modele}}}}}})
    return chemin


def test_t_propre_bilan_rattache_les_huit_couples_par_le_magasin(tmp_path):
    from deltalib.couches.catalogue_modeles import FICHIER_PROPRE, lire_modeles
    from deltalib.couches.projection import amorcer_modeles_propres

    depot = tmp_path / "depot"
    shutil.copytree(RACINE / fm.DOSSIER_SOURCE, depot / fm.DOSSIER_SOURCE)
    complet = fm.ecrire_modeles(depot)
    portee = fm.portee_modeles(complet)
    attendus = [e for e in complet["entrees"] if e["id"] in portee.couples]
    assert len(attendus) == 8
    producteur = _racines(tmp_path / "producteur")
    equipe = _racines(tmp_path / "equipe")
    res = importer(depot, producteur)
    alimenter_equipe(depot, producteur, res, equipe, T.date().isoformat())
    chemin = equipe.personnel / FICHIER_PROPRE
    assert chemin.is_file() and schemas.permissions_privees(chemin)
    assert _ids(_lire(chemin)["catalogue"]) == portee.couples
    assert amorcer_modeles_propres(depot, equipe) is False
    assert _ids(_lire(res.dossier / CHEMIN_MODELES)).isdisjoint(portee.couples)

    bilan.enregistrer(equipe, bilan.COMMANDE_BILAN, _bilan([
        {**e, "executant": complet["modeles"][e["modele"]]["executant"]} for e in attendus]), T)
    projection = _lire(bilan.chemins(equipe)["couples"])
    identites = {f"kb:delta:modeles:{e['id']}" for e in attendus}
    assert set(projection["objets"]) == identites, "T-PROPRE rattachement des huit couples par bilan.py"
    assert projection["non_rattaches"] == []
    assert identites <= Lecteur(equipe).fiches.keys()
    assert identites.isdisjoint(Lecteur(equipe, personnel=False).fiches)
    _, local = lire_modeles(equipe)
    assert _ids(local) == _ids(complet)
    premier = attendus[0]
    choix = {**premier, "executant": complet["modeles"][premier["modele"]]["executant"]}
    reglage = instance.lire_reglages(equipe, _ecrire_politique(equipe, choix), "option")["cases"][0]
    assert reglage["couple"] == f"kb:delta:modeles:{premier['id']}"
    assert reglage["non_rattache"] is None


def test_client_sans_magasin_bilan_et_politique_sur_le_commun(tmp_path):
    from deltalib.couches.catalogue_modeles import lire_modeles

    client = _racines(tmp_path / "client")
    route = RACINE / "docs/commun/v1"
    index = _lire(route / "index.json")
    generation = index["generation"]
    shutil.copytree(route / generation, client.commun / generation)
    ecrire_public(client.commun_actif, {"generation": generation})
    doc = _lire(client.commun / generation / CHEMIN_MODELES)
    entree = doc["entrees"][0]
    choix = {**entree, "executant": doc["modeles"][entree["modele"]]["executant"]}
    assert not client.personnel.exists()
    assert lire_modeles(client) == (generation, doc)
    reglage = instance.lire_reglages(client, _ecrire_politique(client, choix), "option")["cases"][0]
    assert reglage["couple"] == entree["identite"] and reglage["non_rattache"] is None
    bilan.enregistrer(client, bilan.COMMANDE_BILAN, _bilan([choix]), T)
    projection = _lire(bilan.chemins(client)["couples"])
    assert set(projection["objets"]) == {entree["identite"]}
    assert projection["non_rattaches"] == []
