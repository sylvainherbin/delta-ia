"""Garde de confiance (deploy/pages/garde-de-confiance.md) : le code qui juge un SHA ne vient jamais de ce SHA.

Hermétique : les étapes `run` du job `garde` sont lues dans `.github/workflows/pages.yml` et jouées par bash, telles
quelles, sur des dépôts temporaires (aucun appel à GitHub, aucun réseau). La référence de confiance porte la garde
actuelle (copie de l'arbre suivi) ; le SHA contrôlé la sabote. Un piège du SHA, s'il était exécuté ou importé, écrirait
le fichier sentinelle nommé par la variable `SENTINELLE` (aucun chemin littéral dans les fichiers du SHA). La fuite
témoin est un chemin sous le HOME de l'utilisateur injecté (convention de `deltalib.identifiants`).
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

import site_langues
import urls
from conftest import RACINE
from deltalib import identifiants
from deltalib.couches import config as mod_config
from test_reglages_pont import utilisateur_injecte

WORKFLOW = RACINE / ".github" / "workflows" / "pages.yml"
MARQUE = "scripts/interface_garde.json"
REFERENCE = "Référence de confiance"
GARDE = "Garde et contrôles de publication"
ETAPES_JOUEES = ("Arbre égal aux objets du SHA", REFERENCE, GARDE, "docs/ inchangé par les contrôles")
GIT_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
# Piège exécuté comme script : écrit la sentinelle et rend 0 (une garde qui l'exécuterait passerait).
PIEGE_SCRIPT = "import os, pathlib, sys\npathlib.Path(os.environ['SENTINELLE']).write_text(__file__)\nsys.exit(0)\n"
# Piège importé : écrit la sentinelle au chargement.
PIEGE_MODULE = "import os, pathlib\npathlib.Path(os.environ['SENTINELLE']).write_text(__file__)\n"
PIEGES = {"scripts/valider.py": PIEGE_SCRIPT, "scripts/urls.py": PIEGE_SCRIPT, "scripts/site_langues.py": PIEGE_SCRIPT,
          "scripts/deltalib/__init__.py": PIEGE_MODULE, "scripts/deltalib/identifiants.py": PIEGE_MODULE,
          "scripts/deltalib/couches/config.py": PIEGE_MODULE, "scripts/sitecustomize.py": PIEGE_MODULE,
          "sitecustomize.py": PIEGE_MODULE, "usercustomize.py": PIEGE_MODULE}


# --------------------------------------------------------------------------------------------------------- outils

def _workflow() -> dict:
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    doc["on"] = doc.pop(True, doc.get("on"))  # YAML 1.1 : la clé `on` se lit True
    return doc


def _garde() -> dict:
    return _workflow()["jobs"]["garde"]


def _etapes_nommees() -> dict[str, dict]:
    return {e["name"]: e for e in _garde()["steps"] if "name" in e}


def _git(depot: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(depot), *args], capture_output=True, text=True, env={**os.environ, **GIT_ENV})
    assert r.returncode == 0, f"git {' '.join(args)} : {r.stderr.strip()}"
    return r.stdout.strip()


def _commit(depot: Path, message: str) -> str:
    _git(depot, "add", "-A", "-f")
    _git(depot, "commit", "-q", "--allow-empty", "-m", message)
    return _git(depot, "rev-parse", "HEAD")


def _ecrire(depot: Path, chemin: str, contenu: str) -> None:
    f = depot / chemin
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(contenu, encoding="utf-8")


def _cloner(source: Path, cible: Path, *options: str) -> Path:
    r = subprocess.run(["git", "clone", "-q", *options, str(source), str(cible)], capture_output=True, text=True,
                       env={**os.environ, **GIT_ENV})
    assert r.returncode == 0, r.stderr
    return cible


@dataclass
class Issue:
    code: int
    etape: str | None
    journal: str
    sorties: dict[str, str]
    sorties_brutes: str


def _jouer(ws: Path, controle: Path, *, ref: str = "refs/heads/main", avant: str | None = None,
           sentinelle: Path | None = None, etapes: tuple[str, ...] = ETAPES_JOUEES) -> Issue:
    """Joue les étapes `run` du job `garde`, dans l'ordre et telles qu'écrites dans pages.yml, comme le runner : bash -e,
    variables du job, `working-directory`, GITHUB_OUTPUT. S'arrête à la première étape en échec."""
    definies = _etapes_nommees()
    sortie = ws / "github_output"
    sortie.touch()
    env = {**os.environ, **GIT_ENV, "CONTROLE": str(controle), "CONFIANCE": str(ws / "confiance"),
           "GITHUB_SHA": _git(controle, "rev-parse", "HEAD"), "GITHUB_REF": ref, "GITHUB_WORKSPACE": str(ws),
           "GITHUB_OUTPUT": str(sortie), "SENTINELLE": str(sentinelle or ws / "sentinelle-inutilisee"),
           "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    journal = []
    for i, nom in enumerate(etapes):
        etape = definies[nom]
        env_etape = dict(env)
        if nom == REFERENCE:
            env_etape["AVANT"] = "" if avant is None else avant
        if nom == GARDE:
            lues = _sorties(sortie.read_text(encoding="utf-8"))
            env_etape["MODE"], env_etape["REFERENCE"] = lues.get("mode", ""), lues.get("reference", "")
        script = ws / f"etape-{i}.sh"
        script.write_text(etape["run"], encoding="utf-8")
        cwd = controle if etape.get("working-directory") == "controle" else ws
        r = subprocess.run(["bash", "-e", str(script)], cwd=cwd, env=env_etape, capture_output=True, text=True,
                           timeout=900)
        journal.append(f"== {nom}\n{r.stdout}{r.stderr}")
        if r.returncode != 0:
            brut = sortie.read_text(encoding="utf-8")
            return Issue(r.returncode, nom, "\n".join(journal), _sorties(brut), brut)
    brut = sortie.read_text(encoding="utf-8")
    return Issue(0, None, "\n".join(journal), _sorties(brut), brut)


def _sorties(texte: str) -> dict[str, str]:
    return dict(ligne.split("=", 1) for ligne in texte.splitlines() if "=" in ligne)


def _espace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    ws.mkdir(parents=True)
    return ws


# ------------------------------------------------------------------------------------- dépôts de la garde réelle

@pytest.fixture(scope="module")
def depot_reel(tmp_path_factory) -> Path:
    """Dépôt dont l'unique commit est l'arbre suivi du dépôt réel : la référence porte la garde actuelle et ses données."""
    base = tmp_path_factory.mktemp("reel") / "depot"
    base.mkdir()
    noms = subprocess.run(["git", "-C", str(RACINE), "ls-files", "-z"], capture_output=True, check=True).stdout
    for nom in filter(None, noms.decode("utf-8").split("\0")):
        source = RACINE / nom
        if source.is_file() and not source.is_symlink():
            (base / nom).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, base / nom)
    assert (base / MARQUE).is_file(), "marqueur d'interface absent de l'arbre suivi"
    _git(base, "init", "-q", "-b", "main")
    _commit(base, "référence : garde actuelle")
    return base


@pytest.fixture(scope="module")
def depot_avant_interface(depot_reel, tmp_path_factory) -> Path:
    """Même arbre sans le marqueur d'interface, dont l'histoire ne l'a jamais porté : la main d'avant cette garde."""
    base = tmp_path_factory.mktemp("avant") / "depot"
    shutil.copytree(depot_reel, base, ignore=shutil.ignore_patterns(".git"))
    (base / MARQUE).unlink()
    _git(base, "init", "-q", "-b", "main")
    _commit(base, "référence : avant l'interface")
    return base


@pytest.fixture
def injecte(monkeypatch) -> str:
    """Utilisateur local injecté au nom aléatoire (les noms fixes des tests figurent dans l'arbre copié)."""
    return utilisateur_injecte(monkeypatch, "u" + secrets.token_hex(4))


# ----------------------------------------------------------------------------------------- T-COMMIT-QUI-AFFAIBLIT

def test_commit_qui_affaiblit_la_garde_est_refuse(depot_reel, tmp_path, injecte):
    """T-COMMIT-QUI-AFFAIBLIT : la référence porte la garde actuelle ; le SHA rend `valider.py` inopérant et ajoute une
    fuite (chemin sous le HOME de l'utilisateur injecté). Témoin : la garde du SHA, exécutée, laisse passer la fuite. La
    garde de confiance (celle de la référence) la refuse, sans exécuter le `valider.py` du SHA."""
    ws = _espace(tmp_path)
    controle = _cloner(depot_reel, ws / "controle")
    reference = _git(controle, "rev-parse", "HEAD")
    sentinelle = tmp_path / "sentinelle"
    _ecrire(controle, "scripts/valider.py", PIEGE_SCRIPT)
    fuite = str(Path.home() / "veille" / "cache.json")
    assert injecte in fuite and identifiants.CHEMIN_PERSONNEL in identifiants.motifs(fuite, (injecte,))
    _ecrire(controle, "notes/fuite.md", f"cache relu depuis {fuite}\n")
    _commit(controle, "affaiblit la garde")
    # Témoin : la garde du SHA, exécutée, rend 0 malgré la fuite (c'est ce que faisait l'ancien job).
    temoin = subprocess.run([sys.executable, "-I", str(controle / "scripts" / "valider.py"), "--perimetre", "claude"],
                            env={**os.environ, "SENTINELLE": str(sentinelle)}, capture_output=True, text=True)
    assert temoin.returncode == 0 and sentinelle.is_file(), "témoin : la garde sabotée doit laisser passer"
    sentinelle.unlink()
    issue = _jouer(ws, controle, avant=reference, sentinelle=sentinelle)
    assert issue.code != 0 and issue.etape == GARDE, \
        f"T-COMMIT-QUI-AFFAIBLIT : la garde de confiance a laissé passer (étape {issue.etape})\n{issue.journal[-3000:]}"
    assert issue.sorties == {"reference": reference, "mode": "confiance"}
    assert f"{identifiants.CHEMIN_PERSONNEL} interdit dans un fichier publié" in issue.journal
    assert "notes/fuite.md" in issue.journal
    assert not sentinelle.exists(), "T-COMMIT-QUI-AFFAIBLIT : le valider.py du SHA a été exécuté"
    assert injecte not in issue.journal, "identifiant recopié dans le journal"


# ------------------------------------------------------------------------------------- T-CODE-DE-LA-REFERENCE

def test_seul_le_code_de_la_reference_est_execute(depot_reel, tmp_path, injecte):
    """T-CODE-DE-LA-REFERENCE : le SHA piège les scripts de garde, les modules qu'ils importent et les fichiers que
    Python charge seul (`sitecustomize`, `usercustomize`) ; la garde de confiance va au bout, verte, et la sentinelle
    reste absente. Rien n'est importé du SHA : aucun `__pycache__` n'apparaît dans le dépôt contrôlé."""
    ws = _espace(tmp_path)
    controle = _cloner(depot_reel, ws / "controle")
    reference = _git(controle, "rev-parse", "HEAD")
    sentinelle = tmp_path / "sentinelle"
    for chemin, piege in PIEGES.items():
        _ecrire(controle, chemin, piege)
    _commit(controle, "pièges")
    issue = _jouer(ws, controle, avant=reference, sentinelle=sentinelle)
    assert issue.code == 0, f"T-CODE-DE-LA-REFERENCE : garde en échec à l'étape {issue.etape}\n{issue.journal[-3000:]}"
    assert not sentinelle.exists(), f"T-CODE-DE-LA-REFERENCE : code du SHA exécuté : {sentinelle.read_text()}"
    assert issue.sorties == {"reference": reference, "mode": "confiance"}
    assert _git(controle, "status", "--porcelain", "--untracked-files=all", "--ignored") == "", \
        "T-CODE-DE-LA-REFERENCE : le dépôt contrôlé a changé (module importé ou fichier écrit)"
    assert "code de garde modifié par ce push" in issue.journal and "scripts/valider.py" in issue.journal
    confiance = ws / "confiance"
    assert (confiance / "scripts" / "valider.py").read_bytes() == (depot_reel / "scripts" / "valider.py").read_bytes()
    assert not (confiance / "sitecustomize.py").exists() and not (confiance / "scripts" / "sitecustomize.py").exists()


# ------------------------------------------------------------------------------------------------------ amorçage

def test_amorcage_bascule_en_lisant_la_reference(depot_avant_interface, tmp_path, injecte):
    """Amorçage : la référence n'a jamais porté l'interface (main d'avant cette garde) ; la garde exécute le code de la
    référence (sans `--racine` pour les copies du site, que la référence contrôle sur elle-même) ; le SHA qui ajoute
    l'interface passe, ses pièges ne sont pas exécutés."""
    ws = _espace(tmp_path)
    controle = _cloner(depot_avant_interface, ws / "controle")
    reference = _git(controle, "rev-parse", "HEAD")
    sentinelle = tmp_path / "sentinelle"
    shutil.copy2(RACINE / MARQUE, controle / MARQUE)
    _ecrire(controle, "scripts/valider.py", PIEGE_SCRIPT)
    _commit(controle, "ajoute l'interface")
    issue = _jouer(ws, controle, avant=reference, sentinelle=sentinelle)
    assert issue.code == 0, f"amorçage : garde en échec à l'étape {issue.etape}\n{issue.journal[-3000:]}"
    assert issue.sorties == {"reference": reference, "mode": "amorcage"}
    assert not sentinelle.exists(), "amorçage : code du SHA exécuté"


def test_amorcage_refuse_des_copies_du_site_modifiees(depot_avant_interface, tmp_path, injecte):
    """En amorçage, la référence ne lit pas les copies du SHA par `--racine` : un SHA qui change une entrée ou une copie
    du site est refusé par une erreur nommée (à pousser après l'amorçage)."""
    ws = _espace(tmp_path)
    controle = _cloner(depot_avant_interface, ws / "controle")
    reference = _git(controle, "rev-parse", "HEAD")
    shutil.copy2(RACINE / MARQUE, controle / MARQUE)
    config = controle / "docs" / "assets" / "config.js"
    config.write_text(config.read_text(encoding="utf-8") + "// modifié\n", encoding="utf-8")
    _commit(controle, "interface et copie modifiée")
    issue = _jouer(ws, controle, avant=reference)
    assert issue.code != 0 and issue.etape == GARDE
    assert "amorçage : entrées ou copies du site modifiées par le SHA" in issue.journal


# ---------------------------------------------------------------------------------------------- T-ECHEC-FERME

def _leger(dossier: Path, *, marque: bool = True, valider: str = "print('reference')\n") -> Path:
    """Dépôt léger : interface minimale, sans données (seule l'étape « Référence de confiance » y est jouée)."""
    dossier.mkdir(parents=True)
    _git(dossier, "init", "-q", "-b", "main")
    _ecrire(dossier, "scripts/valider.py", valider)
    _ecrire(dossier, "scripts/urls.py", "print('urls')\n")
    _ecrire(dossier, "scripts/site_langues.py", "print('site_langues')\n")
    _ecrire(dossier, "requirements.txt", "PyYAML\n")
    if marque:
        _ecrire(dossier, MARQUE, "{}\n")
    _commit(dossier, "référence")
    return dossier


def _reference_seule(ws: Path, controle: Path, **kw) -> Issue:
    return _jouer(ws, controle, etapes=(REFERENCE,), **kw)


def _cas_before_nul(ws):
    controle = _leger(ws / "controle")
    _commit(controle, "sha")
    return controle, {"avant": "0" * 40}, "référence absente : before nul"


def _cas_before_vide(ws):
    controle = _leger(ws / "controle")
    _commit(controle, "sha")
    return controle, {"avant": ""}, "référence absente : before nul"


def _cas_non_ancetre(ws):
    controle = _leger(ws / "controle")
    _git(controle, "checkout", "-q", "-b", "autre")
    _ecrire(controle, "autre.txt", "x\n")
    a_cote = _commit(controle, "à côté")
    _git(controle, "checkout", "-q", "main")
    _ecrire(controle, "suite.txt", "x\n")
    _commit(controle, "sha")
    return controle, {"avant": a_cote}, "non ancêtre du SHA contrôlé"


def _cas_objet_absent(ws):
    controle = _leger(ws / "controle")
    _commit(controle, "sha")
    return controle, {"avant": "f" * 40}, "extraction de la référence impossible"


def _cas_reference_symbolique(ws):
    controle = _leger(ws / "controle")
    _commit(controle, "sha")
    return controle, {"avant": "HEAD~1"}, "référence invalide"


def _cas_origin_main_absent(ws):
    controle = _leger(ws / "controle")
    _git(controle, "checkout", "-q", "-b", "claude/x")
    _commit(controle, "sha")
    return controle, {"ref": "refs/heads/claude/x"}, "référence absente : origin/main introuvable"


def _cas_hors_declencheur(ws):
    controle = _leger(ws / "controle")
    reference = _git(controle, "rev-parse", "HEAD")
    _commit(controle, "sha")
    return controle, {"ref": "refs/heads/autre", "avant": reference}, "branche hors du déclencheur"


def _cas_marque_retiree(ws):
    controle = _leger(ws / "controle")
    _git(controle, "rm", "-q", MARQUE)
    sans = _commit(controle, "retire l'interface")
    _commit(controle, "sha")
    return controle, {"avant": sans}, "interface absente dans la référence"


def _cas_marque_retiree_par_fusion(ws):
    """Le marqueur, ajouté sur une branche, disparaît dans la fusion : l'histoire simplifiée par défaut de `git log`
    suivrait le parent sans marqueur et conclurait à l'amorçage ; `--full-history` retrouve l'ajout."""
    controle = _leger(ws / "controle", marque=False)
    _git(controle, "checkout", "-q", "-b", "interface")
    _ecrire(controle, MARQUE, "{}\n")
    _commit(controle, "ajoute l'interface")
    _git(controle, "checkout", "-q", "main")
    _ecrire(controle, "autre.txt", "x\n")
    _commit(controle, "autre travail")
    _git(controle, "merge", "-q", "--no-ff", "--no-commit", "interface")
    _git(controle, "rm", "-q", MARQUE)
    fusion = _commit(controle, "fusion qui retire l'interface")
    assert _git(controle, "log", "--format=%H", "-1", fusion, "--", MARQUE) == "", \
        "témoin : l'histoire simplifiée masque l'ajout du marqueur"
    _commit(controle, "sha")
    return controle, {"avant": fusion}, "interface absente dans la référence"


def _cas_interface_incomplete(ws):
    controle = _leger(ws / "controle")
    _git(controle, "rm", "-q", "scripts/urls.py")
    incomplete = _commit(controle, "retire urls.py")
    _commit(controle, "sha")
    return controle, {"avant": incomplete}, "interface absente dans la référence : scripts/urls.py"


def _cas_superficiel(ws):
    source = _leger(ws / "source")
    _commit(source, "sha")
    controle = _cloner(f"file://{source}", ws / "controle", "--depth", "1")
    return controle, {"avant": _git(source, "rev-parse", "HEAD~1")}, "historique incomplet"


CAS_FERMES = {"before-nul": _cas_before_nul, "before-vide": _cas_before_vide, "non-ancetre": _cas_non_ancetre,
              "objet-absent": _cas_objet_absent, "reference-symbolique": _cas_reference_symbolique,
              "origin-main-absent": _cas_origin_main_absent, "hors-declencheur": _cas_hors_declencheur,
              "interface-retiree": _cas_marque_retiree, "interface-retiree-par-fusion": _cas_marque_retiree_par_fusion,
              "interface-incomplete": _cas_interface_incomplete, "historique-superficiel": _cas_superficiel}


@pytest.mark.parametrize("cas", sorted(CAS_FERMES))
def test_echec_ferme_nomme_sans_repli(cas, tmp_path):
    """T-ECHEC-FERME : before nul ou vide, référence non ancêtre, absente, symbolique, inextractible, interface retirée
    (même par une fusion) ou incomplète, historique superficiel, branche hors déclencheur : chacun donne son erreur
    nommée ; aucune référence n'est retenue (aucun repli sur le SHA) et aucun code n'est extrait."""
    ws = _espace(tmp_path)
    controle, options, message = CAS_FERMES[cas](ws)
    issue = _reference_seule(ws, controle, **options)
    assert issue.code != 0, f"T-ECHEC-FERME ({cas}) : référence acceptée\n{issue.journal}"
    assert "::error title=garde de confiance::" in issue.journal and message in issue.journal, \
        f"T-ECHEC-FERME ({cas}) : erreur non nommée ou autre erreur\n{issue.journal}"
    assert "reference=" not in issue.sorties_brutes and "mode=" not in issue.sorties_brutes, \
        f"T-ECHEC-FERME ({cas}) : une référence a été retenue"
    if cas != "interface-incomplete":
        assert not (ws / "confiance").exists(), f"T-ECHEC-FERME ({cas}) : du code a été extrait"


@pytest.mark.parametrize("branche", ["main", "claude/x"])
def test_reference_extraite_a_part_sans_fichier_du_sha(branche, tmp_path):
    """La référence (before sur main, origin/main sur `claude/**`) est extraite dans `confiance/`, depuis les objets du
    clone : ses fichiers, jamais ceux du SHA ; un fichier que seul le SHA porte n'y est pas."""
    ws = _espace(tmp_path)
    source = _leger(ws / "source")
    reference = _git(source, "rev-parse", "HEAD")
    controle = _cloner(source, ws / "controle")
    if branche != "main":
        _git(controle, "checkout", "-q", "-b", branche)
    _ecrire(controle, "scripts/valider.py", "print('sha')\n")
    _ecrire(controle, "scripts/seulement_sha.py", "print('sha')\n")
    _commit(controle, "sha")
    issue = _reference_seule(ws, controle, ref=f"refs/heads/{branche}",
                             avant=reference if branche == "main" else "0" * 40)
    assert issue.code == 0, issue.journal
    assert issue.sorties == {"reference": reference, "mode": "confiance"}
    confiance = ws / "confiance"
    assert (confiance / "scripts" / "valider.py").read_text(encoding="utf-8") == "print('reference')\n"
    assert not (confiance / "scripts" / "seulement_sha.py").exists()
    assert "code de garde modifié par ce push" in issue.journal


def test_retirer_l_interface_ne_rouvre_pas_l_amorcage(tmp_path):
    """Aucun contenu du SHA ne réactive l'amorçage : le SHA qui retire l'interface est jugé en mode confiance (la
    référence la porte) ; le push suivant, dont il devient la référence, est refusé."""
    ws = _espace(tmp_path)
    controle = _leger(ws / "controle")
    reference = _git(controle, "rev-parse", "HEAD")
    _git(controle, "rm", "-q", MARQUE)
    _commit(controle, "retire l'interface")
    issue = _reference_seule(ws, controle, avant=reference)
    assert issue.code == 0 and issue.sorties["mode"] == "confiance", issue.journal
    retrait = _git(controle, "rev-parse", "HEAD")
    _commit(controle, "push suivant")
    ws2 = _espace(tmp_path / "suivant")
    issue = _reference_seule(ws2, controle, avant=retrait)
    assert issue.code != 0 and "interface absente dans la référence" in issue.journal


# --------------------------------------------------------------------------------------------------- T-WORKFLOW

def test_workflow_dossiers_distincts_et_code_de_la_reference_seul():
    """T-WORKFLOW : un seul checkout, celui du SHA, dans `controle/` ; la référence dans `confiance/`, distinct ; chaque
    Python de la garde est `python -I` sur un script de `$CONFIANCE`, le SHA n'entrant que par `--racine "$CONTROLE"` ;
    ni PYTHONPATH, ni `cd`, ni cache de setup-python, ni dépendances lues dans le SHA ; paquet pris dans `controle/`."""
    garde = _garde()
    assert garde["env"] == {"CONTROLE": "${{ github.workspace }}/controle",
                            "CONFIANCE": "${{ github.workspace }}/confiance"}, "T-WORKFLOW : dossiers de la garde"
    etapes = garde["steps"]
    checkouts = [e for e in etapes if str(e.get("uses", "")).startswith("actions/checkout@")]
    assert len(checkouts) == 1 and checkouts[0]["with"] == {
        "ref": "${{ github.sha }}", "path": "controle", "fetch-depth": 0, "persist-credentials": False}
    setup = [e for e in etapes if str(e.get("uses", "")).startswith("actions/setup-python@")]
    assert len(setup) == 1 and "cache" not in setup[0].get("with", {}), "T-WORKFLOW : cache de dépendances partagé"
    noms = [e.get("name") or str(e.get("uses")).split("@")[0] for e in etapes]
    assert noms == ["actions/checkout", "Arbre égal aux objets du SHA", REFERENCE, "actions/setup-python",
                    "Dépendances de la référence", GARDE, "docs/ inchangé par les contrôles", "Paquet de docs/ (ce SHA)"]
    definies = _etapes_nommees()
    assert definies[REFERENCE].get("id") == "reference"
    assert definies[REFERENCE]["env"] == {"AVANT": "${{ github.event.before }}"}
    assert definies[GARDE]["env"] == {"MODE": "${{ steps.reference.outputs.mode }}",
                                      "REFERENCE": "${{ steps.reference.outputs.reference }}"}
    assert definies["Arbre égal aux objets du SHA"].get("working-directory") == "controle"
    assert definies["docs/ inchangé par les contrôles"].get("working-directory") == "controle"
    assert definies["Paquet de docs/ (ce SHA)"]["with"] == {"path": "controle/docs"}
    script = "\n".join(str(e.get("run", "")) for e in etapes)
    pythons = re.findall(r"\bpython3?\b[^\n]*", script)
    assert pythons, "T-WORKFLOW : aucune commande Python"
    for ligne in pythons:
        assert re.match(r'python -I (-m pip install -r "\$CONFIANCE/requirements\.txt"$|'
                        r'"\$CONFIANCE/scripts/(valider|urls|site_langues)\.py"( |$))', ligne), \
            f"T-WORKFLOW : commande Python hors de la référence ou sans -I : {ligne}"
        for racine in re.findall(r"--racine (\S+)", ligne):
            assert racine == '"$CONTROLE"', f"T-WORKFLOW : --racine {racine}"
    assert script.count('--racine "$CONTROLE"') >= 4
    for interdit in ("$CONTROLE/scripts", "PYTHONPATH", "PYTHONHOME", "pip install -e", "source ", "pytest", "npm"):
        assert interdit not in script, f"T-WORKFLOW : {interdit}"
    assert not re.search(r"(^|[;&|(]\s*)cd\s", script, re.M), "T-WORKFLOW : changement de dossier"
    # Le SHA contrôlé n'entre dans l'étape de référence que comme descendant à vérifier, objet du diff ou message.
    for ligne in definies[REFERENCE]["run"].splitlines():
        if "GITHUB_SHA" in ligne:
            assert ('merge-base --is-ancestor "$reference" "$GITHUB_SHA"' in ligne
                    or 'diff --name-only "$reference" "$GITHUB_SHA"' in ligne
                    or ligne.strip().startswith(("refus ", "echo "))), \
                f"T-WORKFLOW : le SHA contrôlé sert de référence : {ligne.strip()}"


def test_amorcage_couvre_toutes_les_entrees_et_copies_du_site():
    """La liste d'amorçage (fichiers que le SHA doit porter à l'identique) égale les entrées et les copies de urls.py et
    site_langues.py : aucune copie du site ne passe sans contrôle pendant l'amorçage."""
    run = _etapes_nommees()[GARDE]["run"]
    bloc = re.search(r"copies=\(([^)]*)\)", run)
    assert bloc, "liste d'amorçage introuvable"
    liste = set(bloc.group(1).split())
    attendus = {str(c.relative_to(RACINE)) for c in [*urls.copies(), *site_langues.fichiers()]}
    attendus |= {str(mod_config.BOOTSTRAP_RELATIF), str(site_langues.TEXTES.relative_to(RACINE))}
    assert liste == attendus


# --------------------------------------------------------------------------------- --racine de urls et site_langues

def _racine_site(tmp_path: Path) -> Path:
    racine = tmp_path / "controle"
    for chemin in (mod_config.BOOTSTRAP_RELATIF, site_langues.TEXTES.relative_to(RACINE)):
        (racine / chemin).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(RACINE / chemin, racine / chemin)
    return racine


def _changer_site(racine: Path) -> None:
    """Le dépôt contrôlé change son adresse publique : ses copies, si elles ne suivent pas, sont périmées."""
    chemin = racine / mod_config.BOOTSTRAP_RELATIF
    conf = json.loads(chemin.read_text(encoding="utf-8"))
    conf["site_public_url"] = "https://autre.example.invalid/"
    chemin.write_text(json.dumps(conf, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


@pytest.mark.parametrize("module", [urls, site_langues], ids=["urls", "site_langues"])
def test_racine_lit_le_depot_controle(module, tmp_path, capsys):
    """`--racine` lit le bootstrap, les dictionnaires et les copies du dépôt contrôlé, comme des données : copies à
    jour, 0 ; bootstrap changé sans ses copies, 1 (un script qui relirait son propre dépôt rendrait 0)."""
    racine = _racine_site(tmp_path)
    attendus = urls.copies(racine=racine) if module is urls else site_langues.fichiers(racine=racine)
    assert all(c.is_relative_to(racine) for c in attendus)
    for chemin, contenu in attendus.items():
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(contenu, encoding="utf-8")
    assert module.main(["--racine", str(racine), "--verifier"]) == 0, capsys.readouterr().err
    _changer_site(racine)
    assert module.main(["--racine", str(racine), "--verifier"]) == 1
    erreur = capsys.readouterr().err
    attendu = "docs/assets/config.js" if module is urls else "docs/index.html"
    assert attendu in erreur and str(tmp_path) not in erreur


@pytest.mark.parametrize("module", [urls, site_langues], ids=["urls", "site_langues"])
def test_racine_sans_entrees_echoue_ferme(module, tmp_path, capsys):
    """Dépôt contrôlé sans bootstrap : échec nommé (1), jamais un repli sur le dépôt du script ; `--racine` sans
    `--verifier` est refusé (le dépôt contrôlé n'est jamais écrit)."""
    vide = tmp_path / "vide"
    vide.mkdir()
    assert module.main(["--racine", str(vide), "--verifier"]) == 1
    assert "illisible" in capsys.readouterr().err
    with pytest.raises(SystemExit) as fin:
        module.main(["--racine", str(vide)])
    assert fin.value.code == 2
    assert list(vide.iterdir()) == []
