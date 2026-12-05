"""Publication gardée : Pages ne sert que `docs/` d'un SHA dont la garde a réussi, et `--publication` applique la garde.

Hermétique : le workflow se lit en YAML (aucun appel à GitHub), la route témoin est une copie de la route commune suivie,
et l'identifiant qu'elle porte vient de l'utilisateur local injecté (convention de `deltalib.identifiants`).
"""

import json
import shutil
from pathlib import Path

import pytest
import yaml

import valider
from conftest import RACINE
from deltalib import identifiants
from deltalib.couches.publication import valider_route
from deltalib.couches.stockage import sha256_fichier
from test_reglages_pont import utilisateur_injecte

WORKFLOW = RACINE / ".github" / "workflows" / "pages.yml"
ROUTE = RACINE / "docs" / "commun" / "v1"
# Condition exacte du déploiement (espaces réduits) : toute autre expression, même élargie (`|| true`), est refusée.
CONDITION_DEPLOIEMENT = ("github.ref == 'refs/heads/main' && needs.garde.result == 'success' "
                         "&& needs.source.outputs.build_type == 'workflow'")
# Garde de la route commune : code de la référence de confiance, dépôt contrôlé lu par `--racine` (test_garde_de_confiance).
PUBLICATION = '"$CONFIANCE/scripts/valider.py" --racine "$CONTROLE" --publication'


def _workflow() -> dict:
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    doc["on"] = doc.pop(True, doc.get("on"))  # YAML 1.1 : la clé `on` se lit True
    return doc


def _etapes(job: dict) -> list[dict]:
    return job.get("steps") or []


def _indice(etapes: list[dict], predicat) -> int:
    trouves = [i for i, e in enumerate(etapes) if predicat(e)]
    assert len(trouves) == 1, f"une seule étape attendue, trouvé {len(trouves)}"
    return trouves[0]


def _utilise(action: str):
    return lambda e: str(e.get("uses", "")).split("@")[0] == action


def _lance(texte: str):
    return lambda e: texte in str(e.get("run", ""))


# ---------------------------------------------------------------------------------------- T-DEPLOIEMENT-CONDITIONNE

def test_deploiement_conditionne_a_la_garde_du_meme_run():
    """T-DEPLOIEMENT-CONDITIONNE : le déploiement dépend du job de garde du même run (`needs`) et ne tourne que si cette
    garde a réussi, sur main, une fois la source de Pages basculée ; il ne déploie que le paquet que la garde a produit."""
    wf = _workflow()
    jobs = wf["jobs"]
    deployer, garde = jobs.get("deployer"), jobs.get("garde")
    assert garde and deployer, "T-DEPLOIEMENT-CONDITIONNE : jobs `garde` et `deployer` attendus"
    needs = deployer.get("needs")
    needs = [needs] if isinstance(needs, str) else list(needs or [])
    assert "garde" in needs, "T-DEPLOIEMENT-CONDITIONNE : `deployer` sans `needs: garde`"
    condition = " ".join(str(deployer.get("if", "")).split())
    assert condition == CONDITION_DEPLOIEMENT, \
        f"T-DEPLOIEMENT-CONDITIONNE : condition de déploiement différente de l'expression attendue : {condition!r}"
    etapes = _etapes(deployer)
    assert [str(e.get("uses", "")).split("@")[0] for e in etapes] == ["actions/deploy-pages"], \
        "T-DEPLOIEMENT-CONDITIONNE : `deployer` ne fait que déployer le paquet du run"
    assert deployer.get("permissions") == {"pages": "write", "id-token": "write"}
    assert deployer.get("environment", {}).get("name") == "github-pages"
    # Le paquet vient de la garde, après ses contrôles, sur main seulement.
    etapes = _etapes(garde)
    i_garde = _indice(etapes, _lance(PUBLICATION))
    i_paquet = _indice(etapes, _utilise("actions/upload-pages-artifact"))
    assert i_garde < i_paquet, "T-DEPLOIEMENT-CONDITIONNE : paquet de Pages produit avant la garde"
    assert etapes[i_paquet].get("with", {}).get("path") == "controle/docs", \
        "T-DEPLOIEMENT-CONDITIONNE : paquet hors du checkout du SHA contrôlé"
    assert etapes[i_paquet].get("if") == "github.ref == 'refs/heads/main'"
    assert all(not _utilise("actions/upload-pages-artifact")(e) for j, job in jobs.items() if j != "garde"
               for e in _etapes(job)), "T-DEPLOIEMENT-CONDITIONNE : un autre job produit un paquet de Pages"


def test_garde_contient_les_controles_de_publication_et_pas_la_suite():
    """Frontière : la garde qui conditionne le déploiement joue valider.py sur les trois périmètres, la route commune
    (`--publication`, gardée) et les contrôles de copie du site ; ni pytest ni npm (un test rouge sans rapport avec ce
    qui est servi ne gèle pas le site)."""
    garde = _workflow()["jobs"]["garde"]
    script = "\n".join(str(e.get("run", "")) for e in _etapes(garde))
    assert "for p in claude openai actu; do" in script
    assert 'python -I "$CONFIANCE/scripts/valider.py" --racine "$CONTROLE" --perimetre "$p"' in script
    for commande in (f'python -I {PUBLICATION} "$CONTROLE/docs/commun/v1"',
                     'python -I "$CONFIANCE/scripts/urls.py" --racine "$CONTROLE" --verifier',
                     'python -I "$CONFIANCE/scripts/site_langues.py" --racine "$CONTROLE" --verifier'):
        assert commande in script, commande
    assert "pytest" not in script and "npm" not in script


def test_rien_ne_se_deploie_avant_la_bascule():
    """Avant la bascule (source « Deploy from a branch », `build_type: legacy`), le job `source` le lit en lecture seule
    et `deployer` est sauté : le workflow ne casse rien. Déclencheur : push seulement (aucun autre SHA déployable)."""
    wf = _workflow()
    assert set(wf["on"]) == {"push"} and "main" in wf["on"]["push"]["branches"]
    assert wf["permissions"] == {"contents": "read"}
    source = wf["jobs"]["source"]
    assert source.get("permissions") == {"pages": "read"}
    lire = " ".join(str(e.get("run", "")) for e in _etapes(source))
    assert "/pages" in lire and ".build_type" in lire and "legacy|workflow)" in lire
    assert wf["concurrency"] == {"group": "pages-${{ github.ref }}", "cancel-in-progress": False}


# ---------------------------------------------------------------------------------------------------- T-SHA-EXACT

def test_garde_sur_le_checkout_exact_du_sha_deploye():
    """T-SHA-EXACT : la garde tourne sur le checkout du SHA poussé (`ref: github.sha`, jamais une branche), prouve que
    la copie de travail égale les objets de ce SHA avant les contrôles et que `docs/` n'a pas bougé après ; le
    déploiement ne fait aucun checkout (il sert le paquet de ce checkout)."""
    jobs = _workflow()["jobs"]
    etapes = _etapes(jobs["garde"])
    i_checkout = _indice(etapes, _utilise("actions/checkout"))
    ref = etapes[i_checkout].get("with", {}).get("ref")
    assert ref == "${{ github.sha }}", f"T-SHA-EXACT : checkout de la garde sur {ref!r}, pas sur github.sha"
    i_arbre = _indice(etapes, _lance("git status --porcelain --untracked-files=all --ignored)"))
    assert 'tete="$(git rev-parse HEAD)"' in etapes[i_arbre]["run"] \
        and 'if [ "$tete" != "$GITHUB_SHA" ]; then' in etapes[i_arbre]["run"], \
        "T-SHA-EXACT : HEAD non comparé au SHA du run"
    i_garde = _indice(etapes, _lance(PUBLICATION))
    i_apres = _indice(etapes, _lance("git diff --quiet HEAD -- docs"))
    i_paquet = _indice(etapes, _utilise("actions/upload-pages-artifact"))
    assert i_checkout < i_arbre < i_garde < i_apres < i_paquet, "T-SHA-EXACT : ordre checkout, arbre, garde, docs, paquet"
    arbre = etapes[i_arbre]["run"]
    assert 'liens="$(git ls-files -s -- docs | awk \'$1 == "120000"\')"' in arbre and '[ -n "$liens" ]' in arbre, \
        "T-SHA-EXACT : lien symbolique sous docs/ non refusé"
    assert "grep -q" not in arbre, "T-SHA-EXACT : sortie anticipée dans un tube : le contrôle peut échouer ouvert"
    for nom, job in jobs.items():
        if nom != "garde":
            assert not any(_utilise("actions/checkout")(e) for e in _etapes(job)), f"T-SHA-EXACT : checkout dans {nom}"


# ------------------------------------------------------------------------------------------- T-PUBLICATION-GARDEE

def _route_temoin(cible, identifiant: str | None):
    """Copie valide de la génération servie par la route suivie (sans précédente) ; avec `identifiant`, le porte dans le
    manifeste (`couverture_sources`, non contrôlé par le schéma) et réannonce son empreinte : la route reste valide."""
    index = json.loads((ROUTE / "index.json").read_text(encoding="utf-8"))
    generation = index["generation"]
    shutil.copytree(ROUTE / generation, cible / generation)
    manifeste = cible / generation / "manifest.json"
    if identifiant is not None:
        doc = json.loads(manifeste.read_text(encoding="utf-8"))
        doc["couverture_sources"]["temoin"] = {"echecs": [f"cache illisible : {identifiant}"]}
        manifeste.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    index["precedente"] = None
    index["manifest_sha256"] = sha256_fichier(manifeste)
    (cible / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return cible


@pytest.mark.parametrize("sous_la_racine", [True, False], ids=["route-sous-la-racine", "route-hors-racine"])
def test_publication_refuse_une_route_valide_qui_porte_un_identifiant(tmp_path, capsys, monkeypatch, sous_la_racine):
    """T-PUBLICATION-GARDEE : une route commune valide (`valider_route` sans erreur) qui porte un identifiant est refusée
    par `valider.py --publication` ; la même route sans identifiant est acceptée. Route sous la racine (garde globale)
    ou hors de la racine (garde de la route). L'identifiant est un chemin sous le HOME de l'utilisateur injecté."""
    assert (ROUTE / "index.json").is_file(), "route commune suivie absente : docs/commun/v1/index.json"
    nom = utilisateur_injecte(monkeypatch)
    chemin = str(Path.home() / "veille" / "cache.json")
    assert nom in chemin and identifiants.CHEMIN_PERSONNEL in identifiants.motifs(chemin, (nom,))
    racine = tmp_path / "depot"
    (racine / "docs" / "data").mkdir(parents=True)
    for porte, attendu in ((None, 0), (chemin, 1)):
        base = racine / "docs" / "commun" if sous_la_racine else tmp_path / "ailleurs"
        shutil.rmtree(base, ignore_errors=True)
        route = _route_temoin(base / "v1", porte)
        assert valider_route(route) == [], "témoin : la route doit rester valide pour `valider_route`"
        code = valider.main(["--racine", str(racine), "--publication", str(route)])
        sortie = capsys.readouterr()
        assert code == attendu, f"T-PUBLICATION-GARDEE : code {code} pour une route {'avec' if porte else 'sans'} " \
                                f"identifiant ({sortie.err.strip()[:300]})"
    assert f"{identifiants.CHEMIN_PERSONNEL} interdit dans un fichier publié" in sortie.err
    assert "/manifest.json:" in sortie.err and nom not in sortie.err + sortie.out, "identifiant recopié dans la sortie"
    assert sortie.err.count(f"{identifiants.CHEMIN_PERSONNEL} interdit") == 1, "une erreur par ligne, sans doublon"


def test_route_publiee_lien_symbolique_refuse(tmp_path):
    """La garde de la route refuse un lien symbolique (le paquet de Pages le déréférence, la garde ne le lit pas)."""
    route = tmp_path / "v1"
    route.mkdir()
    (tmp_path / "dehors.txt").write_text("x\n", encoding="utf-8")
    (route / "lien.txt").symlink_to(tmp_path / "dehors.txt")
    r = valider.Rapport()
    valider.verifier_route_publiee(route, tmp_path / "depot", r)
    assert r.erreurs == ["v1/lien.txt: lien symbolique dans la route publiée"]
