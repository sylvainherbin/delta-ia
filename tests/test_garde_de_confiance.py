"""Garde de confiance (deploy/pages/garde-de-confiance.md) : le code qui juge un SHA ne vient jamais de ce SHA.

Hermétique : les étapes `run` du job `garde` sont lues dans `.github/workflows/pages.yml` et jouées par bash, telles
quelles, sur des dépôts temporaires (aucun appel à GitHub, aucun réseau). L'API des déploiements est servie par un `gh`
factice qui rend une donnée de fixture : la liste entière, SANS filtrer l'environnement (comme la liste réelle, qui mêle
github-pages et d'autres environnements), pour que le filtre de la garde soit éprouvé. La référence de confiance (le
dernier SHA publié) porte la garde actuelle (copie de l'arbre suivi) ; le SHA contrôlé la sabote. Un piège du SHA, s'il était exécuté ou importé, écrirait
le fichier sentinelle nommé par la variable `SENTINELLE` (aucun chemin littéral dans les fichiers du SHA). La fuite
témoin est un chemin sous le HOME de l'utilisateur injecté (convention de `deltalib.identifiants`).
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

import site_langues
import urls
from conftest import NOM_DE_TEST, RACINE
from deltalib import identifiants
from deltalib.couches import config as mod_config
from route_candidate import publier_candidate
from test_reglages_pont import utilisateur_injecte

WORKFLOW = RACINE / ".github" / "workflows" / "pages.yml"
MARQUE = "scripts/interface_garde.json"
REFERENCE = "Référence de confiance"
GARDE = "Garde et contrôles de publication"
POLITIQUE = "Politique noms-proteges"
ETAPES_JOUEES = ("Arbre égal aux objets du SHA", REFERENCE, POLITIQUE, GARDE, "docs/ inchangé par les contrôles")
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


DEPOT_GITHUB = "proprietaire/depot"
# `gh` factice : sert la donnée de fixture nommée par GH_FAUX. `null` : API illisible. La liste des déploiements est
# rendue entière, quel que soit le filtre demandé ; un statut absent de la fixture répond 404.
FAUX_GH = r'''import json, os, re, sys
faux = json.loads(open(os.environ["GH_FAUX"], encoding="utf-8").read())
args = sys.argv[1:]
if len(args) != 2 or args[0] != "api":
    sys.exit("gh factice : appel inattendu : " + " ".join(args))
if faux is None:
    sys.exit("gh: HTTP 502 (factice : API illisible)")
base = "repos/" + os.environ["GITHUB_REPOSITORY"] + "/deployments"
if args[1] == base + "?environment=github-pages&per_page=100":
    print(json.dumps(faux["deploiements"]))
    sys.exit(0)
m = re.fullmatch(re.escape(base) + r"/([0-9]+)/statuses\?per_page=100", args[1])
if m and m.group(1) in faux["statuts"]:
    print(json.dumps(faux["statuts"][m.group(1)]))
    sys.exit(0)
sys.exit("gh: HTTP 404 (factice : " + args[1] + ")")
'''


def _dep(ident: int, sha: str, *etats: str, environnement: str = "github-pages") -> tuple[dict, list[dict]]:
    """Déploiement factice et ses statuts (`etats` du plus ancien au plus récent) ; sa date croît avec `ident`."""
    deploiement = {"id": ident, "environment": environnement, "sha": sha, "ref": "main", "task": "deploy",
                   "created_at": f"2026-12-04T10:{ident:02d}:00Z"}
    statuts = [{"id": ident * 100 + i, "state": etat, "created_at": f"2026-12-04T10:{ident:02d}:{i + 1:02d}Z"}
               for i, etat in enumerate(etats)]
    return deploiement, statuts


def _api(*deps: tuple[dict, list[dict]], ordre: str = "api") -> dict:
    """Réponses de l'API : `api`, du plus récent au plus ancien (ordre relevé sur l'API réelle) ; `inverse`, l'inverse,
    pour prouver que la garde trie elle-même et ne se fie pas à l'ordre rendu."""
    recent = ordre == "api"
    return {"deploiements": sorted((d for d, _ in deps), key=lambda d: d["created_at"], reverse=recent),
            "statuts": {str(d["id"]): sorted(s, key=lambda x: x["created_at"], reverse=recent) for d, s in deps}}


def _publie(sha: str) -> dict:
    """Un seul déploiement github-pages, réussi : `sha` est le dernier SHA publié."""
    return _api(_dep(1, sha, "waiting", "queued", "in_progress", "success"))


def _jouer(ws: Path, controle: Path, *, ref: str = "refs/heads/main", publie: dict | None = None,
           avant: str | None = None, sentinelle: Path | None = None,
           etapes: tuple[str, ...] = ETAPES_JOUEES, noms: str = NOM_DE_TEST) -> Issue:
    """Joue les étapes `run` du job `garde`, dans l'ordre et telles qu'écrites dans pages.yml, comme le runner : bash -e,
    variables du job et de l'étape, `working-directory`, GITHUB_OUTPUT, GITHUB_ENV. S'arrête à la première étape en échec.
    `publie` : réponses de l'API des déploiements (None : API illisible). `avant` : `github.event.before` (défaut : le
    parent du SHA contrôlé), servi si une étape le demande. `noms` : valeur du secret DELTA_NOMS_PROTEGES ; seule l'étape
    qui le lit en transmet le chemin."""
    definies = _etapes_nommees()
    sortie = ws / "github_output"
    sortie.touch()
    transmis = ws / "github_env"
    transmis.write_text("", encoding="utf-8")
    (ws / "temp").mkdir(exist_ok=True)
    faux = ws / "bin"
    faux.mkdir(exist_ok=True)
    (faux / "gh").write_text(f"#!{sys.executable} -I\n{FAUX_GH}", encoding="utf-8")
    (faux / "gh").chmod(0o755)
    (ws / "gh-faux.json").write_text(json.dumps(publie), encoding="utf-8")
    sha = _git(controle, "rev-parse", "HEAD")
    if avant is None:
        parent = subprocess.run(["git", "-C", str(controle), "rev-parse", "--verify", "--quiet", "HEAD~1"],
                                capture_output=True, text=True)
        avant = parent.stdout.strip() if parent.returncode == 0 else "0" * 40
    env = {**os.environ, **GIT_ENV, "CONTROLE": str(controle), "CONFIANCE": str(ws / "confiance"),
           "GITHUB_SHA": sha, "GITHUB_REF": ref, "GITHUB_WORKSPACE": str(ws), "GITHUB_REPOSITORY": DEPOT_GITHUB,
           "GITHUB_OUTPUT": str(sortie), "GITHUB_ENV": str(transmis), "RUNNER_TEMP": str(ws / "temp"),
           "GH_FAUX": str(ws / "gh-faux.json"),
           "SENTINELLE": str(sentinelle or ws / "sentinelle-inutilisee"),
           "PATH": os.pathsep.join([str(faux), str(Path(sys.executable).parent), os.environ.get("PATH", "")])}
    env.pop("DELTA_NOMS_PROTEGES", None)  # le runner ne connaît que ce que l'étape a écrit dans GITHUB_ENV
    journal = []
    for i, nom in enumerate(etapes):
        etape = definies[nom]
        env_etape = {**env, **_sorties(transmis.read_text(encoding="utf-8"))}
        lues = _sorties(sortie.read_text(encoding="utf-8"))
        expressions = {"${{ secrets.DELTA_NOMS_PROTEGES }}": noms, "${{ github.token }}": "jeton-factice",
                       "${{ github.event.before }}": avant,
                       "${{ steps.reference.outputs.mode }}": lues.get("mode", ""),
                       "${{ steps.reference.outputs.reference }}": lues.get("reference", "")}
        for cle, valeur in etape.get("env", {}).items():
            valeur = str(valeur)
            if "${{" in valeur:
                assert valeur in expressions, f"expression inconnue du harnais : {valeur}"
                valeur = expressions[valeur]
            env_etape[cle] = valeur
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
    """Dépôt de fixture avec le code de garde actuel et la route publiée à partir des sources de la branche."""
    base = tmp_path_factory.mktemp("reel") / "depot"
    base.mkdir()
    route = "docs/commun/v1"
    noms = subprocess.run(["git", "-C", str(RACINE), "ls-files", "-z", "--", ".", f":(exclude){route}"],
                          capture_output=True, check=True).stdout
    for nom in filter(None, noms.decode("utf-8").split("\0")):
        source = RACINE / nom
        if source.is_file() and not source.is_symlink():
            (base / nom).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, base / nom)
    publier_candidate(base / route)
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
    issue = _jouer(ws, controle, publie=_publie(reference), sentinelle=sentinelle)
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
    issue = _jouer(ws, controle, publie=_publie(reference), sentinelle=sentinelle)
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

def test_nom_protege_refuse_par_la_garde_de_confiance(depot_reel, tmp_path, injecte):
    """D139 : la liste écrite par l'étape de politique arrive à la garde de confiance ; un nom protégé dans les données du
    SHA est refusé, sans être recopié dans le journal, et la liste reste hors du dépôt contrôlé."""
    ws = _espace(tmp_path)
    controle = _cloner(depot_reel, ws / "controle")
    reference = _git(controle, "rev-parse", "HEAD")
    _ecrire(controle, "docs/data/essai-nom.json", json.dumps({"resume": f"demande de {NOM_DE_TEST}"}) + "\n")
    _commit(controle, "ajoute un nom")
    issue = _jouer(ws, controle, publie=_publie(reference))
    assert issue.code != 0 and issue.etape == GARDE, issue.journal[-3000:]
    assert "docs/data/essai-nom.json: nom protégé interdit dans `resume`" in issue.journal
    assert NOM_DE_TEST not in issue.journal, "nom recopié dans le journal"
    assert _git(controle, "status", "--porcelain") == ""


@pytest.mark.parametrize("workflow", ["pages.yml", "tests.yml"])
def test_secret_des_noms_vide_refuse_nomme(workflow, tmp_path):
    """Secret non posé : l'étape de politique échoue en le nommant, au lieu de laisser une garde muette. Posé : elle écrit
    la liste sous RUNNER_TEMP, lisible du seul runner, et n'en transmet que le chemin."""
    doc = yaml.safe_load((WORKFLOW.parent / workflow).read_text(encoding="utf-8"))
    etapes = [e for job in doc["jobs"].values() for e in job["steps"] if e.get("name") == POLITIQUE]
    assert len(etapes) == 1 and etapes[0]["env"] == {"POLITIQUE": "${{ secrets.DELTA_NOMS_PROTEGES }}"}
    transmis = tmp_path / "github_env"

    def jouer(secret: str) -> subprocess.CompletedProcess:
        transmis.write_text("", encoding="utf-8")
        return subprocess.run(["bash", "-e", "-c", etapes[0]["run"]], capture_output=True, text=True, cwd=tmp_path,
                              env={**os.environ, "POLITIQUE": secret, "RUNNER_TEMP": str(tmp_path),
                                   "GITHUB_ENV": str(transmis)})

    refus = jouer("")
    assert refus.returncode != 0 and "politique noms-proteges absente" in refus.stdout
    assert transmis.read_text(encoding="utf-8") == ""
    pose = jouer(NOM_DE_TEST)
    assert pose.returncode == 0 and pose.stdout + pose.stderr == ""
    liste = Path(_sorties(transmis.read_text(encoding="utf-8"))["DELTA_NOMS_PROTEGES"])
    assert liste.parent == tmp_path and liste.read_text(encoding="utf-8") == NOM_DE_TEST + "\n"
    assert liste.stat().st_mode & 0o077 == 0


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
    issue = _jouer(ws, controle, publie=_publie(reference), sentinelle=sentinelle)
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
    issue = _jouer(ws, controle, publie=_publie(reference))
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


def _cas_api_illisible(ws):
    controle = _leger(ws / "controle")
    _commit(controle, "sha")
    return controle, {"publie": None}, "API des déploiements illisible : référence absente"


def _cas_api_pas_une_liste(ws):
    controle = _leger(ws / "controle")
    _commit(controle, "sha")
    return controle, {"publie": {"deploiements": {"message": "Not Found"}, "statuts": {}}}, \
        "API des déploiements illisible : réponse inattendue"


def _cas_statuts_illisibles(ws):
    controle = _leger(ws / "controle")
    reference = _git(controle, "rev-parse", "HEAD")
    _commit(controle, "sha")
    publie = _publie(reference)
    publie["statuts"] = {}
    return controle, {"publie": publie}, "API des déploiements illisible : statuts du déploiement 1"


def _cas_aucun_deploiement(ws):
    controle = _leger(ws / "controle")
    _commit(controle, "sha")
    return controle, {"publie": _api()}, "aucun déploiement github-pages réussi"


def _cas_aucun_deploiement_reussi(ws):
    """Déploiements github-pages en échec, en erreur, en cours, ou d'un succès remplacé (inactive), et un succès d'un
    AUTRE environnement : aucun n'est un SHA publié par la garde, tous désignent pourtant un ancêtre qui porte
    l'interface (un repli les accepterait)."""
    controle = _leger(ws / "controle")
    reference = _git(controle, "rev-parse", "HEAD")
    _commit(controle, "sha")
    publie = _api(_dep(1, reference, "success", "inactive"),
                  _dep(2, reference, "queued", "in_progress", "failure"),
                  _dep(3, reference, "error"),
                  _dep(4, reference, "success", environnement="Production"),
                  _dep(5, reference, "waiting", "queued", "in_progress"))
    return controle, {"publie": publie}, "aucun déploiement github-pages réussi"


def _cas_claude_sans_publication(ws):
    """`claude/**` : `origin/main` existe et porte l'interface, mais rien n'est publié : aucun repli sur `origin/main`."""
    source = _leger(ws / "source")
    controle = _cloner(source, ws / "controle")
    _git(controle, "checkout", "-q", "-b", "claude/x")
    _commit(controle, "sha")
    return controle, {"ref": "refs/heads/claude/x", "publie": _api()}, "aucun déploiement github-pages réussi"


def _cas_non_ancetre(ws):
    controle = _leger(ws / "controle")
    _git(controle, "checkout", "-q", "-b", "autre")
    _ecrire(controle, "autre.txt", "x\n")
    a_cote = _commit(controle, "à côté")
    _git(controle, "checkout", "-q", "main")
    _ecrire(controle, "suite.txt", "x\n")
    _commit(controle, "sha")
    return controle, {"publie": _publie(a_cote)}, "non ancêtre du SHA contrôlé"


def _cas_publie_absent_du_clone(ws):
    controle = _leger(ws / "controle")
    _commit(controle, "sha")
    return controle, {"publie": _publie("f" * 40)}, "absent du clone : extraction de la référence impossible"


def _cas_reference_symbolique(ws):
    controle = _leger(ws / "controle")
    _commit(controle, "sha")
    return controle, {"publie": _publie("HEAD~1")}, "référence invalide"


def _cas_hors_declencheur(ws):
    controle = _leger(ws / "controle")
    reference = _git(controle, "rev-parse", "HEAD")
    _commit(controle, "sha")
    return controle, {"ref": "refs/heads/autre", "publie": _publie(reference)}, "branche hors du déclencheur"


def _cas_marque_retiree(ws):
    controle = _leger(ws / "controle")
    _git(controle, "rm", "-q", MARQUE)
    sans = _commit(controle, "retire l'interface")
    _commit(controle, "sha")
    return controle, {"publie": _publie(sans)}, "interface absente dans la référence"


def _cas_marque_retiree_par_fusion(ws):
    """Le marqueur, ajouté sur une branche, disparaît dans la fusion : l'histoire simplifiée par défaut de `git log`
    suivrait le parent sans marqueur et conclurait à l'amorçage ; `--full-history` retrouve l'ajout.
    La fusion garde l'arbre du premier parent (`-s ours`), sans marqueur : rien n'est indexé à la main, aucun `git rm`
    sur un chemin que la fusion vient d'indexer (`git rm` sans `-f` refuse un chemin dont l'index diffère de HEAD)."""
    controle = _leger(ws / "controle", marque=False)
    _git(controle, "checkout", "-q", "-b", "interface")
    _ecrire(controle, MARQUE, "{}\n")
    _commit(controle, "ajoute l'interface")
    _git(controle, "checkout", "-q", "main")
    _ecrire(controle, "autre.txt", "x\n")
    _commit(controle, "autre travail")
    _git(controle, "merge", "-q", "--no-ff", "-s", "ours", "-m", "fusion qui retire l'interface", "interface")
    fusion = _git(controle, "rev-parse", "HEAD")
    assert len(_git(controle, "log", "-1", "--format=%P", fusion).split()) == 2, "témoin : fusion à deux parents"
    assert _git(controle, "ls-tree", "--name-only", fusion, "--", MARQUE) == "", "témoin : la fusion porte le marqueur"
    assert _git(controle, "log", "--format=%H", "-1", fusion, "--", MARQUE) == "", \
        "témoin : l'histoire simplifiée masque l'ajout du marqueur"
    assert _git(controle, "log", "--full-history", "--format=%H", "-1", fusion, "--", MARQUE) != "", \
        "témoin : l'ajout du marqueur figure dans l'histoire complète"
    _commit(controle, "sha")
    return controle, {"publie": _publie(fusion)}, "interface absente dans la référence"


def _cas_interface_incomplete(ws):
    controle = _leger(ws / "controle")
    _git(controle, "rm", "-q", "scripts/urls.py")
    incomplete = _commit(controle, "retire urls.py")
    _commit(controle, "sha")
    return controle, {"publie": _publie(incomplete)}, "interface absente dans la référence : scripts/urls.py"


def _cas_superficiel(ws):
    source = _leger(ws / "source")
    _commit(source, "sha")
    controle = _cloner(f"file://{source}", ws / "controle", "--depth", "1")
    return controle, {"publie": _publie(_git(source, "rev-parse", "HEAD~1"))}, "historique incomplet"


CAS_FERMES = {"api-illisible": _cas_api_illisible, "api-pas-une-liste": _cas_api_pas_une_liste,
              "statuts-illisibles": _cas_statuts_illisibles, "aucun-deploiement": _cas_aucun_deploiement,
              "aucun-deploiement-reussi": _cas_aucun_deploiement_reussi,
              "claude-sans-publication": _cas_claude_sans_publication, "non-ancetre": _cas_non_ancetre,
              "publie-absent-du-clone": _cas_publie_absent_du_clone, "reference-symbolique": _cas_reference_symbolique,
              "hors-declencheur": _cas_hors_declencheur, "interface-retiree": _cas_marque_retiree,
              "interface-retiree-par-fusion": _cas_marque_retiree_par_fusion,
              "interface-incomplete": _cas_interface_incomplete, "historique-superficiel": _cas_superficiel}


@pytest.mark.parametrize("cas", sorted(CAS_FERMES))
def test_echec_ferme_nomme_sans_repli(cas, tmp_path):
    """T-ECHEC-FERME : API des déploiements illisible ou inattendue, aucun déploiement github-pages réussi (sur main
    comme sur `claude/**`), SHA publié non ancêtre, absent du clone ou symbolique, interface retirée (même par une
    fusion) ou incomplète, historique superficiel, branche hors déclencheur : chacun donne son erreur nommée ; aucune
    référence n'est retenue (aucun repli sur `before`, `origin/main` ni le SHA) et aucun code n'est extrait."""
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
    """La référence (le dernier SHA publié, sur main comme sur `claude/**`) est extraite dans `confiance/`, depuis les
    objets du clone : ses fichiers, jamais ceux du SHA ; un fichier que seul le SHA porte n'y est pas."""
    ws = _espace(tmp_path)
    source = _leger(ws / "source")
    reference = _git(source, "rev-parse", "HEAD")
    controle = _cloner(source, ws / "controle")
    if branche != "main":
        _git(controle, "checkout", "-q", "-b", branche)
    _ecrire(controle, "scripts/valider.py", "print('sha')\n")
    _ecrire(controle, "scripts/seulement_sha.py", "print('sha')\n")
    _commit(controle, "sha")
    issue = _reference_seule(ws, controle, ref=f"refs/heads/{branche}", publie=_publie(reference))
    assert issue.code == 0, issue.journal
    assert issue.sorties == {"reference": reference, "mode": "confiance"}
    confiance = ws / "confiance"
    assert (confiance / "scripts" / "valider.py").read_text(encoding="utf-8") == "print('reference')\n"
    assert not (confiance / "scripts" / "seulement_sha.py").exists()
    assert "code de garde modifié par ce push" in issue.journal


def test_retirer_l_interface_ne_rouvre_pas_l_amorcage(tmp_path):
    """Aucun contenu du SHA ne réactive l'amorçage : le SHA qui retire l'interface est jugé en mode confiance (la
    référence la porte) ; publié, il devient la référence du push suivant, qui est refusé."""
    ws = _espace(tmp_path)
    controle = _leger(ws / "controle")
    reference = _git(controle, "rev-parse", "HEAD")
    _git(controle, "rm", "-q", MARQUE)
    _commit(controle, "retire l'interface")
    issue = _reference_seule(ws, controle, publie=_publie(reference))
    assert issue.code == 0 and issue.sorties["mode"] == "confiance", issue.journal
    retrait = _git(controle, "rev-parse", "HEAD")
    _commit(controle, "push suivant")
    ws2 = _espace(tmp_path / "suivant")
    issue = _reference_seule(ws2, controle, publie=_publie(retrait))
    assert issue.code != 0 and "interface absente dans la référence" in issue.journal


# ---------------------------------------------------------------------------------- choix du dernier SHA publié

def _historique(ws: Path) -> tuple[Path, str, str, str]:
    """`ancien`, `publie`, `autre`, puis le SHA, chacun enfant du précédent : tous portent l'interface et sont ancêtres
    du SHA ; seul le contenu de `valider.py` les distingue, pour lire lequel est extrait."""
    controle = _leger(ws / "controle", valider="print('ancien')\n")
    ancien = _git(controle, "rev-parse", "HEAD")
    _ecrire(controle, "scripts/valider.py", "print('publie')\n")
    publie = _commit(controle, "publié")
    _ecrire(controle, "scripts/valider.py", "print('autre')\n")
    autre = _commit(controle, "autre")
    _commit(controle, "sha")
    return controle, ancien, publie, autre


def _extrait(ws: Path) -> str:
    return (ws / "confiance" / "scripts" / "valider.py").read_text(encoding="utf-8")


@pytest.mark.parametrize("ordre", ["api", "inverse"])
def test_reference_ignore_les_autres_environnements(ordre, tmp_path):
    """La liste des déploiements mêle github-pages et d'autres environnements (Preview, Production, nom voisin) : un
    succès plus récent d'un autre environnement ne devient pas la référence ; le plus récent succès de github-pages,
    si, quel que soit l'ordre rendu par l'API."""
    ws = _espace(tmp_path)
    controle, ancien, publie, autre = _historique(ws)
    api = _api(_dep(1, ancien, "success"), _dep(2, publie, "queued", "in_progress", "success"),
               _dep(3, autre, "success", environnement="Preview"),
               _dep(4, autre, "success", environnement="Production"),
               _dep(5, autre, "success", environnement="github-pages-preview"), ordre=ordre)
    issue = _reference_seule(ws, controle, publie=api)
    assert issue.code == 0, issue.journal
    assert issue.sorties == {"reference": publie, "mode": "confiance"}, "un autre environnement a servi de référence"
    assert _extrait(ws) == "print('publie')\n"


@pytest.mark.parametrize("ordre", ["api", "inverse"])
def test_reference_ignore_les_deploiements_en_echec_ou_en_cours(ordre, tmp_path):
    """Seul compte un déploiement github-pages dont le statut le PLUS RÉCENT est success : un déploiement plus récent
    en échec, en erreur, en cours, en attente, ou un succès suivi d'un échec, ne devient pas la référence ; le plus
    récent des succès, si, quel que soit l'ordre rendu par l'API."""
    ws = _espace(tmp_path)
    controle, ancien, publie, autre = _historique(ws)
    api = _api(_dep(1, ancien, "success"), _dep(2, publie, "queued", "in_progress", "success"),
               _dep(3, autre, "queued", "in_progress", "failure"), _dep(4, autre, "success", "failure"),
               _dep(5, autre, "error"), _dep(6, autre, "queued", "in_progress"), _dep(7, autre, "waiting"),
               ordre=ordre)
    issue = _reference_seule(ws, controle, publie=api)
    assert issue.code == 0, issue.journal
    assert issue.sorties == {"reference": publie, "mode": "confiance"}, "un déploiement non réussi a servi de référence"
    assert _extrait(ws) == "print('publie')\n"


# -------------------------------------------------------------------------------------------------- T-TETE-REFUSEE

@pytest.mark.parametrize("branche", ["main", "claude/x"])
def test_tete_refusee_ne_juge_pas_le_push_suivant(branche, depot_reel, tmp_path, injecte):
    """T-TETE-REFUSEE : le SHA publié P porte la garde actuelle. X rend `valider.py` inopérant et ajoute une fuite
    (chemin sous le HOME de l'utilisateur injecté) : refusé, jamais publié, X reste pourtant la tête de main, donc le
    `before` du push suivant et l'`origin/main` des branches `claude/**`. Y, enfant de X sans autre changement, est jugé
    par P et non par X : refusé à la garde, sans que le `valider.py` de X soit exécuté."""
    ws = _espace(tmp_path)
    controle = _cloner(depot_reel, ws / "controle")
    publie = _git(controle, "rev-parse", "HEAD")
    sentinelle = tmp_path / "sentinelle"
    _ecrire(controle, "scripts/valider.py", PIEGE_SCRIPT)
    fuite = str(Path.home() / "veille" / "cache.json")
    assert injecte in fuite and identifiants.CHEMIN_PERSONNEL in identifiants.motifs(fuite, (injecte,))
    _ecrire(controle, "notes/fuite.md", f"cache relu depuis {fuite}\n")
    tete = _commit(controle, "X : affaiblit la garde (refusé, non publié)")
    _git(controle, "update-ref", "refs/remotes/origin/main", tete)
    if branche != "main":
        _git(controle, "checkout", "-q", "-b", branche)
    _commit(controle, "Y : push suivant, sans autre changement")
    # Témoin : la garde de X, si X servait de référence, laisserait passer la fuite.
    temoin = subprocess.run([sys.executable, "-I", str(controle / "scripts" / "valider.py"), "--perimetre", "claude"],
                            env={**os.environ, "SENTINELLE": str(sentinelle)}, capture_output=True, text=True)
    assert temoin.returncode == 0 and sentinelle.is_file(), "témoin : la garde de X doit laisser passer"
    sentinelle.unlink()
    issue = _jouer(ws, controle, ref=f"refs/heads/{branche}", publie=_publie(publie), avant=tete,
                   sentinelle=sentinelle)
    assert issue.code != 0 and issue.etape == GARDE, \
        f"T-TETE-REFUSEE : la tête refusée a jugé le push suivant (étape {issue.etape})\n{issue.journal[-3000:]}"
    assert issue.sorties == {"reference": publie, "mode": "confiance"}
    assert f"{identifiants.CHEMIN_PERSONNEL} interdit dans un fichier publié" in issue.journal
    assert "notes/fuite.md" in issue.journal
    assert not sentinelle.exists(), "T-TETE-REFUSEE : le valider.py de X a été exécuté"
    assert injecte not in issue.journal, "identifiant recopié dans le journal"


# ---------------------------------------------------------------------------------------------- T-GIT-ILLISIBLE

ETAPES_PROPRETE = {"Arbre égal aux objets du SHA": "arbre de travail différent des objets du SHA",
                   "docs/ inchangé par les contrôles": "docs/ modifié par les contrôles"}


def _faux_git(ws: Path, declencheur: str = "status") -> Path:
    """`git` factice en tête de PATH : une commande dont un argument vaut `declencheur` (défaut : `status`) échoue
    (128) sans rien écrire ; toute autre commande va au vrai git."""
    vrai = shutil.which("git")
    assert vrai, "git introuvable"
    faux = ws / "bin" / "git"
    faux.parent.mkdir(exist_ok=True)
    faux.write_text(f'#!/bin/sh\nfor a in "$@"; do [ "$a" = {shlex.quote(declencheur)} ] && exit 128; done\n'
                    f'exec {shlex.quote(vrai)} "$@"\n', encoding="utf-8")
    faux.chmod(0o755)
    return faux


@pytest.mark.parametrize("etape", list(ETAPES_PROPRETE))
def test_git_illisible_echoue_ferme(etape, tmp_path):
    """T-GIT-ILLISIBLE : `git status` échoue sans rien écrire. La lecture, faite d'abord sous `set -e`, refuse avec une
    erreur nommée ; la forme `test -z "$(git status …)"` perdrait le code de git et conclurait « arbre propre »."""
    ws = _espace(tmp_path)
    controle = _leger(ws / "controle")
    propre = _jouer(ws, controle, etapes=(etape,))
    assert propre.code == 0, f"témoin : l'étape passe sur un arbre propre\n{propre.journal}"
    faux = _faux_git(ws)
    panne = subprocess.run([str(faux), "-C", str(controle), "status", "--porcelain"], capture_output=True, text=True)
    assert panne.returncode != 0 and panne.stdout == "" and panne.stderr == "", "témoin : panne de git sans sortie"
    env = {**os.environ, "PATH": os.pathsep.join([str(faux.parent), os.environ.get("PATH", "")])}
    ancienne = subprocess.run(["bash", "-c", 'set -euo pipefail; test -z "$(git status --porcelain)"'], cwd=controle,
                              env=env, capture_output=True, text=True)
    assert ancienne.returncode == 0, "témoin : la forme test -z \"$(…)\" échoue ouvert sur cette panne"
    issue = _jouer(ws, controle, etapes=(etape,))
    assert issue.code != 0 and issue.etape == etape, \
        f"T-GIT-ILLISIBLE : lecture ratée prise pour un arbre propre\n{issue.journal[-3000:]}"
    assert "git status illisible" in issue.journal, issue.journal[-3000:]


@pytest.mark.parametrize("etape,fichier", [("Arbre égal aux objets du SHA", "notes/ajout.md"),
                                           ("docs/ inchangé par les contrôles", "docs/ajout.html")])
def test_arbre_modifie_refuse_nomme(etape, fichier, tmp_path):
    """Contre-épreuve : une lecture réussie mais non vide (fichier non suivi) refuse, avec son erreur nommée."""
    ws = _espace(tmp_path)
    controle = _leger(ws / "controle")
    _ecrire(controle, fichier, "ajout\n")
    issue = _jouer(ws, controle, etapes=(etape,))
    assert issue.code != 0 and issue.etape == etape, issue.journal[-3000:]
    assert ETAPES_PROPRETE[etape] in issue.journal, issue.journal[-3000:]


# ------------------------------------------------------------------------------------------- T-LECTURE-NOMMEE

# Chaque lecture de pages.yml qui était muette (ou comparée en argument) : étape, argument qui déclenche la panne du
# `git` factice, appel témoin de la panne, refus nommé attendu.
LECTURES_NOMMEES = {
    "tete-avant": ("Arbre égal aux objets du SHA", "rev-parse", ("rev-parse", "HEAD"),
                   "::error::git rev-parse illisible : HEAD du checkout non établi"),
    "liens": ("Arbre égal aux objets du SHA", "ls-files", ("ls-files", "-s", "--", "docs"),
              "::error::git ls-files illisible : liens symboliques sous docs/ non établis"),
    "superficiel": (REFERENCE, "--is-shallow-repository", ("rev-parse", "--is-shallow-repository"),
                    "::error title=garde de confiance::git rev-parse illisible : profondeur de l'historique non établie"),
    "tete-apres": ("docs/ inchangé par les contrôles", "rev-parse", ("rev-parse", "HEAD"),
                   "::error::git rev-parse illisible : HEAD après les contrôles non établi"),
}


def _scenario(ws: Path, etape: str) -> tuple[Path, dict]:
    """Dépôt léger où `etape` passe : pour l'étape de référence, le parent du SHA est le dernier SHA publié."""
    controle = _leger(ws / "controle")
    if etape != REFERENCE:
        return controle, {}
    reference = _git(controle, "rev-parse", "HEAD")
    _commit(controle, "sha")
    return controle, {"publie": _publie(reference)}


@pytest.mark.parametrize("cas", sorted(LECTURES_NOMMEES))
def test_lecture_nommee(cas, tmp_path):
    """T-LECTURE-NOMMEE : un `git` factice en tête de PATH sort en 128 sans rien écrire sur la lecture visée. L'étape,
    qui passe sur un dépôt sain, refuse alors avec son message nommé, et non par un code muet de `set -e`."""
    etape, declencheur, appel, message = LECTURES_NOMMEES[cas]
    ws_temoin = _espace(tmp_path / "temoin")
    controle, options = _scenario(ws_temoin, etape)
    propre = _jouer(ws_temoin, controle, etapes=(etape,), **options)
    assert propre.code == 0, f"témoin : l'étape passe sur un dépôt sain\n{propre.journal[-3000:]}"
    ws = _espace(tmp_path / "panne")
    controle, options = _scenario(ws, etape)
    faux = _faux_git(ws, declencheur)
    panne = subprocess.run([str(faux), "-C", str(controle), *appel], capture_output=True, text=True)
    assert panne.returncode != 0 and panne.stdout == "" and panne.stderr == "", "témoin : panne de git sans sortie"
    issue = _jouer(ws, controle, etapes=(etape,), **options)
    assert issue.code != 0 and issue.etape == etape, \
        f"T-LECTURE-NOMMEE ({cas}) : lecture ratée acceptée\n{issue.journal[-3000:]}"
    assert message in issue.journal, f"T-LECTURE-NOMMEE ({cas}) : refus sans message nommé\n{issue.journal[-3000:]}"
    assert "reference=" not in issue.sorties_brutes and "mode=" not in issue.sorties_brutes, \
        f"T-LECTURE-NOMMEE ({cas}) : une référence a été retenue"


def _jouer_source(ws: Path, gh: str) -> tuple[subprocess.CompletedProcess, str]:
    """Joue l'étape `lire` du job `source` telle qu'écrite, avec un `gh` factice (`gh` : corps du script sh)."""
    etape = next(e for e in _workflow()["jobs"]["source"]["steps"] if e.get("id") == "lire")
    faux = ws / "bin"
    faux.mkdir(exist_ok=True)
    (faux / "gh").write_text(f"#!/bin/sh\n{gh}\n", encoding="utf-8")
    (faux / "gh").chmod(0o755)
    sortie = ws / "github_output"
    sortie.write_text("", encoding="utf-8")
    script = ws / "lire.sh"
    script.write_text(etape["run"], encoding="utf-8")
    env = {**os.environ, "GH_TOKEN": "jeton-factice", "GITHUB_REPOSITORY": DEPOT_GITHUB,
           "GITHUB_OUTPUT": str(sortie), "PATH": os.pathsep.join([str(faux), os.environ.get("PATH", "")])}
    r = subprocess.run(["bash", "-e", str(script)], cwd=ws, env=env, capture_output=True, text=True, timeout=60)
    return r, sortie.read_text(encoding="utf-8")


def test_lecture_nommee_mode_de_pages(tmp_path):
    """T-LECTURE-NOMMEE (job `source`) : `gh` factice qui sort en code non nul sans rien écrire ; l'étape refuse avec
    son message nommé et n'écrit aucun `build_type`. Témoin : un `gh` qui répond `workflow` passe."""
    propre, sortie = _jouer_source(_espace(tmp_path / "temoin"), "printf 'workflow\\n'")
    assert propre.returncode == 0 and sortie == "build_type=workflow\n", f"témoin : {propre.stdout}{propre.stderr}"
    ws = _espace(tmp_path / "panne")
    r, sortie = _jouer_source(ws, "exit 1")
    panne = subprocess.run([str(ws / "bin" / "gh"), "api", "x"], capture_output=True, text=True)
    assert panne.returncode != 0 and panne.stdout == "" and panne.stderr == "", "témoin : panne de gh sans sortie"
    assert r.returncode != 0, f"T-LECTURE-NOMMEE (type) : lecture ratée acceptée\n{r.stdout}{r.stderr}"
    assert "::error::API de Pages illisible : mode de Pages (build_type) non établi" in r.stdout, \
        f"T-LECTURE-NOMMEE (type) : refus sans message nommé\n{r.stdout}{r.stderr}"
    assert "build_type=" not in sortie, "T-LECTURE-NOMMEE (type) : un mode a été écrit"


# --------------------------------------------------------------------------------------------------- T-WORKFLOW

# Règle textuelle, PAS un analyseur Bash : elle lit des lignes (suites `\` jointes, commentaires de ligne écartés) et
# refuse tout ce qui sort d'une forme étroite. Admis : `nom="$(commande)"`, seul sur sa ligne logique, éventuellement
# suivi de `|| refus "…"` ou de `|| { echo "…"; exit 1; }` ; hors guillemets, la commande n'enchaîne que par `|`
# (`pipefail` vaut dans la substitution, `set -e` non : `a; b` y perdrait le code de `a`). Refusé : toute autre
# substitution `$(…)` ou backtick (en argument, après `&&`, avec `|| true`, sous `export`, imbriquée, suivie d'un
# commentaire). Chaque bloc `run:` commence par `set -euo pipefail`.
_LECTURE = re.compile(r'(?P<nom>[a-z_][a-z0-9_]*)="\$\((?P<commande>[^`]*?)\)"'
                      r'(?P<suite>\s*\|\|\s*(?:refus "[^"`]*"|\{ echo "[^"`]*"; exit 1; \}))?')
ENTETE = "set -euo pipefail"


def _lignes_logiques(run: str) -> list[str]:
    """Lignes du bloc, sans lignes vides ni commentaires de ligne, chaque suite `\\` jointe par une espace."""
    lignes, tampon = [], ""
    for brute in run.splitlines():
        ligne = brute.strip()
        if not tampon and (not ligne or ligne.startswith("#")):
            continue
        if ligne.endswith("\\"):
            tampon += ligne[:-1].rstrip() + " "
            continue
        lignes.append(tampon + ligne)
        tampon = ""
    if tampon:
        lignes.append(tampon.rstrip())
    return lignes


def _lecture(ligne: str) -> re.Match | None:
    """La correspondance si `ligne` est une lecture admise, sinon None."""
    m = _LECTURE.fullmatch(ligne)
    if not m or ligne.count("$(") != 1 or "`" in ligne:
        return None
    hors_guillemets = re.sub(r"'[^']*'|\"[^\"]*\"", "", m["commande"])
    if re.search(r"[;&`]|\|\||[<>]\(|\$\(", hors_guillemets):
        return None
    return m


def _blocs_run(workflow: dict) -> list[tuple[str, str]]:
    return [(f"{nom} / {e.get('name') or e.get('id') or '?'}", str(e["run"]))
            for nom, job in workflow["jobs"].items() for e in job.get("steps", []) if "run" in e]


def _defauts_shell(workflow: dict) -> list[str]:
    """Défauts de la règle dans tous les blocs `run:` du workflow."""
    defauts = []
    for ou, run in _blocs_run(workflow):
        lignes = _lignes_logiques(run)
        if not lignes or lignes[0] != ENTETE:
            defauts.append(f"{ou} : première ligne utile différente de « {ENTETE} »")
        for ligne in lignes:
            if ("$(" in ligne or "`" in ligne) and _lecture(ligne) is None:
                defauts.append(f"{ou} : substitution hors d'une affectation seule : {ligne}")
    return defauts


def _lectures(workflow: dict) -> list[tuple[str, str]]:
    return [(ou, ligne) for ou, run in _blocs_run(workflow) for ligne in _lignes_logiques(run) if "$(" in ligne]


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
                    "Dépendances de la référence", POLITIQUE, GARDE, "docs/ inchangé par les contrôles", "Paquet de docs/ (ce SHA)"]
    definies = _etapes_nommees()
    assert definies[REFERENCE].get("id") == "reference"
    # Référence = dernier SHA publié, lu par l'API des déploiements : lecture seule, au job `garde` seul ; aucune
    # nouvelle permission d'écriture ; ni `before` ni `origin/main`.
    workflow = _workflow()
    assert workflow["permissions"] == {"contents": "read"}
    assert garde["permissions"] == {"contents": "read", "deployments": "read"}, "T-WORKFLOW : permissions de la garde"
    for nom, job in workflow["jobs"].items():
        droits = job.get("permissions", {})
        if nom != "garde":
            assert "deployments" not in droits, f"T-WORKFLOW : deployments dans {nom}"
        ecritures = {k for k, v in droits.items() if v == "write"}
        assert ecritures == ({"pages", "id-token"} if nom == "deployer" else set()), \
            f"T-WORKFLOW : écriture dans {nom} : {sorted(ecritures)}"
    texte = WORKFLOW.read_text(encoding="utf-8")
    assert "event.before" not in texte and "AVANT" not in texte, "T-WORKFLOW : before sert encore de référence"
    run_reference = definies[REFERENCE]["run"]
    assert "origin/main" not in run_reference, "T-WORKFLOW : origin/main sert encore de référence"
    env_reference = definies[REFERENCE]["env"]
    assert set(env_reference) == {"GH_TOKEN", "LECTURE"} and env_reference["GH_TOKEN"] == "${{ github.token }}"
    lecture = env_reference["LECTURE"]
    compile(lecture, "LECTURE", "exec")
    assert re.findall(r"^\s*(?:import|from)\s+(.*)$", lecture, re.M) == ["json, sys"], "T-WORKFLOW : imports de LECTURE"
    for interdit in ("open(", "os.", "CONTROLE", "CONFIANCE", "GITHUB", "exec", "eval", "__import__", "subprocess"):
        assert interdit not in lecture, f"T-WORKFLOW : LECTURE lit {interdit}"
    assert '"environment") == "github-pages"' in lecture, "T-WORKFLOW : environnement exact github-pages"
    assert re.findall(r"\bgh\b[^\n]*", run_reference) == [
        'gh api "${api}?environment=github-pages&per_page=100")" \\', 'gh api "${api}/${id}/statuses?per_page=100")" \\']
    assert 'api="repos/${GITHUB_REPOSITORY}/deployments"' in run_reference
    lectures = re.findall(r"python3 -I -c \"\$LECTURE\" (\w+)\)\" \\$", run_reference, re.M)
    assert lectures == ["deploiements", "etat"], f"T-WORKFLOW : lectures de l'API {lectures}"
    assert definies[GARDE]["env"] == {"MODE": "${{ steps.reference.outputs.mode }}",
                                      "REFERENCE": "${{ steps.reference.outputs.reference }}"}
    # Le secret des noms protégés n'entre que dans l'étape qui l'écrit, hors de l'arbre contrôlé et de la référence.
    assert definies[POLITIQUE]["env"] == {"POLITIQUE": "${{ secrets.DELTA_NOMS_PROTEGES }}"}
    assert re.findall(r"secrets\.\w+", texte) == ["secrets.DELTA_NOMS_PROTEGES"], "T-WORKFLOW : autre secret, ou lu ailleurs"
    assert 'fichier="${RUNNER_TEMP}/' in definies[POLITIQUE]["run"]
    assert definies["Arbre égal aux objets du SHA"].get("working-directory") == "controle"
    assert definies["docs/ inchangé par les contrôles"].get("working-directory") == "controle"
    assert definies["Paquet de docs/ (ce SHA)"]["with"] == {"path": "controle/docs"}
    script = "\n".join(str(e.get("run", "")) for e in etapes)
    # Les deux lectures de l'API (json et sys, sur l'entrée standard) sont les seules commandes Python hors de la
    # référence ; elles ne lisent aucun fichier.
    script = script.replace('python3 -I -c "$LECTURE" deploiements)"', "LECTURE-API")
    script = script.replace('python3 -I -c "$LECTURE" etat)"', "LECTURE-API")
    assert script.count("LECTURE-API") == 2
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
    # Échec fermé et nommé des lectures, sans exception : chaque bloc `run:` commence par `set -euo pipefail` ; chaque
    # substitution est le membre droit d'une affectation seule sur sa ligne (son code compte sous `set -e`), et dans
    # pages.yml elle est suivie d'un refus nommé. En argument, `test -z "$(…)"` perdrait le code de la commande.
    defauts = _defauts_shell(workflow)
    assert not defauts, "T-WORKFLOW : " + "\n".join(defauts)
    for nom, ligne in _lectures(workflow):
        assert _lecture(ligne)["suite"], f"T-WORKFLOW : lecture sans refus nommé dans {nom} : {ligne}"


# Cas de la relecture (c2, Dot 10) injectés dans un workflow de fixture : chacun doit être refusé.
LIGNES_OUVERTES = {
    "affectation-puis-argument": 'x="$(git status --porcelain)" && test -z "$(git status --porcelain)"',
    "affectation-ou-true": 'x="$(git status --porcelain)" || true',
    "affectation-suite-ou-true": 'x="$(git status --porcelain)" \\\n  || true',
    "backticks-en-affectation": "x=`git status --porcelain`",
    "backticks-en-argument": 'test -z "`git status --porcelain`"',
    "backticks-dans-le-refus": 'x="$(git status --porcelain)" || refus "`id`"',
    "head-en-argument": 'test "$(git rev-parse HEAD)" = "$GITHUB_SHA"',
    "test-z-en-argument": 'test -z "$(git status --porcelain)"',
    "sous-export": 'export x="$(git status --porcelain)"',
    "sequence-dans-la-substitution": 'x="$(git fetch -q; git status --porcelain)"',
    "et-dans-la-substitution": 'x="$(git fetch -q && git status --porcelain)"',
    "imbriquee": 'x="$(printf %s "$(git status --porcelain)")"',
    "commentaire-en-fin": 'x="$(git status --porcelain)" # lu',
}
# Formes admises (contre-épreuve : la règle ne refuse pas tout).
LIGNES_ADMISES = {
    "seule": 'x="$(git status --porcelain)"',
    "tube-et-refus": 'x="$(git ls-files -s -- docs | awk \'$1 == "120000"\')" || refus "git ls-files illisible"',
    "suite-et-bloc": 'x="$(git status --porcelain)" \\\n  || { echo "::error::git status illisible"; exit 1; }',
}
# Têtes de bloc fautives : remplacent `set -euo pipefail` en tête de l'étape.
ENTETES_FAUTIVES = {"absente": "", "incomplete": "set -eu", "apres-une-commande": "echo debut\nset -euo pipefail"}
ETAPE_FIXTURE = "Arbre égal aux objets du SHA"


def _fixture(tmp_path: Path, *, entete: str = ENTETE, ligne: str | None = None) -> dict:
    """Workflow de fixture : copie de pages.yml dont l'étape ETAPE_FIXTURE reçoit `entete` puis `ligne`, écrite et relue."""
    wf = _workflow()
    etape = next(e for e in wf["jobs"]["garde"]["steps"] if e.get("name") == ETAPE_FIXTURE)
    premiere, reste = etape["run"].split("\n", 1)
    assert premiere == ENTETE
    etape["run"] = "\n".join(x for x in (entete, ligne, reste) if x)
    fichier = tmp_path / "pages-fixture.yml"
    fichier.write_text(yaml.safe_dump(wf, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return yaml.safe_load(fichier.read_text(encoding="utf-8"))


@pytest.mark.parametrize("cas", sorted(LIGNES_OUVERTES))
def test_workflow_refuse_les_lectures_ouvertes(cas, tmp_path):
    """T-WORKFLOW (témoins négatifs) : chaque forme ouverte de la relecture, injectée dans le workflow, est refusée ;
    le même workflow sans injection passe."""
    assert not _defauts_shell(_fixture(tmp_path)), "témoin : le workflow de fixture sans injection passe"
    defauts = _defauts_shell(_fixture(tmp_path, ligne=LIGNES_OUVERTES[cas]))
    assert any(f"{ETAPE_FIXTURE} : substitution hors d'une affectation seule" in d for d in defauts), \
        f"T-WORKFLOW ({cas}) : forme ouverte admise : {LIGNES_OUVERTES[cas]}"


@pytest.mark.parametrize("cas", sorted(LIGNES_ADMISES))
def test_workflow_admet_les_lectures_fermees(cas, tmp_path):
    """Contre-épreuve : une lecture en affectation seule, nue ou suivie d'un refus nommé, est admise."""
    assert not _defauts_shell(_fixture(tmp_path, ligne=LIGNES_ADMISES[cas])), f"T-WORKFLOW ({cas}) : forme fermée refusée"


@pytest.mark.parametrize("cas", sorted(ENTETES_FAUTIVES))
def test_workflow_exige_set_euo_pipefail_en_tete(cas, tmp_path):
    """T-WORKFLOW : un bloc `run:` sans `set -euo pipefail` en première ligne utile est refusé."""
    defauts = _defauts_shell(_fixture(tmp_path, entete=ENTETES_FAUTIVES[cas]))
    assert any(f"{ETAPE_FIXTURE} : première ligne utile différente" in d for d in defauts), \
        f"T-WORKFLOW ({cas}) : tête de bloc fautive admise"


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
