"""Résolution unique de Node (CI remise au vert, règle approuvée le 04/12/2026).

Remplace l'ancienne résolution de test_relais_reference (PATH, puis ~/.nvm/current/bin/node, sinon saut hors CI) :
la suite trouve node par DELTA_NODE puis par le PATH, jamais par un chemin de machine, et son absence est un échec
nommé. La CI installe la version de l'outillage que mcp/package.json déclare (devEngines.runtime), puis exécute aussi
la suite du connecteur sous la version de déploiement (engines.node).
"""

import json
import re
import subprocess
from datetime import date
from pathlib import Path

import pytest
import yaml

import noeud
from noeud import NodeIntrouvable, VARIABLE

RACINE = Path(__file__).resolve().parent.parent
RESOLVEUR = "noeud.py"


class NodeDeMachinePris(AssertionError):
    """n-node : la résolution retombe sur un chemin de machine au lieu d'échouer nommément."""


def _executable(chemin: Path) -> Path:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text("#!/bin/sh\n", encoding="utf-8")
    chemin.chmod(0o755)
    return chemin


@pytest.fixture
def sans_node(tmp_path, monkeypatch):
    """PATH sans node, HOME de machine complet (lien nvm current et dossier de version), aucune variable."""
    vide = tmp_path / "bin-vide"
    vide.mkdir()
    home = tmp_path / "home"
    version = _executable(home / ".nvm/versions/node/v24.22.2/bin/node")
    (home / ".nvm/current").symlink_to(version.parent.parent)
    monkeypatch.setenv("PATH", str(vide))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.delenv(VARIABLE, raising=False)
    return tmp_path


def test_variable_d_abord(sans_node, monkeypatch):
    explicite = _executable(sans_node / "ailleurs/node")
    du_path = _executable(sans_node / "bin-vide/node")
    assert noeud.noeud() == str(du_path)
    monkeypatch.setenv(VARIABLE, str(explicite))
    assert noeud.noeud() == str(explicite)


def test_variable_invalide_echoue_sans_repli(sans_node, monkeypatch):
    _executable(sans_node / "bin-vide/node")
    monkeypatch.setenv(VARIABLE, str(sans_node / "absent/node"))
    with pytest.raises(NodeIntrouvable, match=VARIABLE):
        noeud.noeud()


def test_chasse_node_absent_echec_nomme_jamais_chemin_de_machine(sans_node):
    try:
        trouve = noeud.noeud()
    except NodeIntrouvable as erreur:
        assert VARIABLE in str(erreur) and "PATH" in str(erreur)
    else:
        raise NodeDeMachinePris(f"node pris hors de {VARIABLE} et du PATH : {trouve}")


def test_aucun_saut_ni_chemin_de_machine_pour_node():
    for chemin in sorted((RACINE / "tests").glob("*.py")):
        if chemin.name == "test_noeud.py":
            continue
        texte = chemin.read_text(encoding="utf-8")
        assert not re.search(r"pytest\.skip\([^)]*[Nn]ode", texte), chemin.name
        assert ".nvm/current/bin/node" not in texte and '"current" / "bin" / "node"' not in texte, chemin.name
        if chemin.name != RESOLVEUR:  # seule exemption : le résolveur porte la recherche dans le PATH
            assert 'shutil.which("node")' not in texte, f"{chemin.name} : passer par tests/noeud.py"
    for chemin in sorted((RACINE / "mcp").glob("preuve-p15*.sh")):
        texte = chemin.read_text(encoding="utf-8")
        assert ".nvm" not in texte, chemin.name
        assert texte.count('noeud="${DELTA_NODE:-$(command -v node || true)}"') == 1, chemin.name
        assert "node introuvable : définir DELTA_NODE ou placer node dans le PATH" in texte, chemin.name


OUTILLAGE = ">=24.20.0"  # entryFile des événements node:test, lu par mcp/preuve-p15d.sh : Node 24.20.0 et 26.6.0 (nodejs/node#64309)

# Code servi par le connecteur (déployé depuis mcp/vercel.json, ou lancé en local par stdio.js et bureau.js) et version de
# Node où chaque fonction qu'il appelle existe sans option. Le maximum est le plancher technique : la borne de
# déploiement engines.node doit l'admettre (elle ne descend pas sous ce plancher).
SERVI = ("api/*.js", "lib/*.js", "stdio.js", "bureau.js")
FONCTIONS_NODE = {
    r"\bfetch\(": (18, 0, 0),
    r"AbortSignal\.timeout\(": (17, 3, 0),
    r"structuredClone\(": (17, 0, 0),
    r"Object\.hasOwn\(": (16, 9, 0),
    r"\.at\(-?\d": (16, 6, 0),
    r"\.replaceAll\(": (15, 0, 0),
    r"\.findLast(Index)?\(": (18, 0, 0),
    r"\.to(Sorted|Reversed|Spliced)\(": (20, 0, 0),
    r"import\.meta\.(dirname|filename)": (20, 11, 0),
    r"(Object|Map)\.groupBy\(": (21, 0, 0),
    r"Promise\.withResolvers\(": (22, 0, 0),
    r"\.(union|intersection|difference|symmetricDifference)\(": (22, 0, 0),
    r"\bentryFile\b": (24, 20, 0),
}


def _paquet():
    return json.loads((RACINE / "mcp/package.json").read_text(encoding="utf-8"))


FLUX = RACINE / ".github/workflows/tests.yml"


def _flux():
    return yaml.safe_load(FLUX.read_text(encoding="utf-8"))


def _setup_node(etapes):
    return [i for i, e in enumerate(etapes) if str(e.get("uses", "")).startswith("actions/setup-node@")]


def _npm_test(etapes):
    return [i for i, e in enumerate(etapes) if e.get("working-directory") == "mcp"
            and re.search(r"^npm test$", str(e.get("run", "")), re.M)]


def test_la_ci_installe_la_version_de_l_outillage():
    runtime = _paquet()["devEngines"]["runtime"]
    assert runtime["name"] == "node" and runtime["version"] == OUTILLAGE
    flux = _flux()
    etapes = flux["jobs"]["tests"]["steps"]
    noeuds = _setup_node(etapes)
    # setup-node lit devEngines.runtime avant engines.node dans le package.json désigné. Une seule étape installe ainsi
    # l'outillage, et c'est la première : pytest et le premier npm test tournent sous cette version.
    par_fichier = [i for i in noeuds if "node-version-file" in (etapes[i].get("with") or {})]
    assert noeuds, "setup-node absent"
    assert par_fichier == noeuds[:1] and etapes[noeuds[0]]["with"] == {"node-version-file": "mcp/package.json"}
    pytest_etape = next(i for i, e in enumerate(etapes) if str(e.get("name", "")).startswith("pytest"))
    assert noeuds[0] < pytest_etape, "node installé avant pytest"
    suivant = noeuds[1] if len(noeuds) > 1 else len(etapes)
    assert pytest_etape < suivant, "pytest tourne sous la version de l'outillage"
    assert any(noeuds[0] < i < suivant for i in _npm_test(etapes)), "npm test tourne sous la version de l'outillage"
    assert VARIABLE not in json.dumps(flux), "la CI trouve node par le PATH"


class ExecutionSousEnginesAbsente(AssertionError):
    """n-x2 : la CI n'exécute plus la suite du connecteur sous la version de déploiement (engines.node)."""


def test_la_ci_execute_le_code_servi_sous_engines():
    # Décision du superviseur du 04/12/2026 : la version déployée est exécutée en CI, pas supposée. Elle est LUE dans
    # mcp/package.json (engines.node) par une étape du workflow, jamais écrite en dur.
    texte = FLUX.read_text(encoding="utf-8")
    etapes = _flux()["jobs"]["tests"]["steps"]
    noeuds = _setup_node(etapes)
    lectures = [i for i, e in enumerate(etapes) if '["engines"]["node"]' in str(e.get("run", ""))
                and "mcp/package.json" in str(e.get("run", "")) and "GITHUB_OUTPUT" in str(e.get("run", ""))]
    if len(noeuds) != 2 or len(lectures) != 1:
        raise ExecutionSousEnginesAbsente(f"attendu : une lecture d'engines.node ({len(lectures)}) et une seconde étape setup-node ({len(noeuds)})")
    lecture, deploiement = lectures[0], noeuds[1]
    sortie = "${{ steps.%s.outputs.node }}" % etapes[lecture]["id"]
    assert lecture < deploiement and etapes[deploiement]["with"] == {"node-version": sortie}, "setup-node installe la version lue"
    apres = [i for i in _npm_test(etapes) if i > deploiement]
    if len(apres) != 1:
        raise ExecutionSousEnginesAbsente("aucun npm test de mcp/ après l'installation d'engines.node")
    execution = etapes[apres[0]]
    assert execution.get("env", {}).get("ENGINES") == sortie, "la version vérifiée est celle d'engines.node"
    assert 'case "$(node --version)" in' in execution["run"] and "exit 1" in execution["run"], "majeure de node vérifiée avant npm test"
    assert not re.search(r"node-version:\s*['\"]?\d", texte), "aucune version de node écrite en dur"
    # aucun test de mcp/test/ ne lance l'outillage qui exige devEngines.runtime (entryFile) : toute la suite tourne aussi ici
    for chemin in sorted((RACINE / "mcp/test").glob("*.test.js")):
        source = chemin.read_text(encoding="utf-8")
        assert "preuve-p15d" not in source and "rapporteur-p15d" not in source and "entryFile" not in source, chemin.name


# Décision du superviseur du 04/12/2026 (rectifiée le soir même ; la règle « plus ancienne LTS maintenue » est annulée) :
# le connecteur se déploie sur la LTS ACTIVE la plus récente que Vercel propose, et engines.node la désigne ; aucune
# version hors maintenance n'est admise.
# Fins de vie (fin de la maintenance) par version majeure, et LTS ou non : calendrier officiel du projet Node,
# https://raw.githubusercontent.com/nodejs/Release/main/schedule.json (le même que https://nodejs.org/en/about/previous-releases),
# lu le 04/12/2026. Tables recopiées, aucune lecture réseau pendant les tests.
FIN_DE_VIE_NODE = {
    16: ("2023-09-11", True),
    17: ("2022-06-01", False),
    18: ("2025-04-30", True),
    19: ("2023-06-01", False),
    20: ("2026-04-30", True),
    21: ("2024-06-01", False),
    22: ("2027-04-30", True),
    23: ("2025-06-01", False),
    24: ("2028-04-30", True),
    25: ("2026-06-01", False),
    26: ("2029-04-30", True),
    27: ("2030-04-30", True),
}
# Phase « Active LTS » par version majeure LTS, même source, même lecture : du champ `lts` (inclus) au champ
# `maintenance` (exclu). None : date absente du calendrier (Node 27 n'a pas encore de date de maintenance).
LTS_ACTIVE_NODE = {
    18: ("2022-10-25", "2023-10-18"),
    20: ("2023-10-24", "2024-10-22"),
    22: ("2024-10-29", "2025-10-21"),
    24: ("2025-10-28", "2026-10-20"),
    26: ("2026-10-28", "2027-10-20"),
    27: ("2027-10-20", None),
}
# Versions que Vercel propose au déploiement (seules les majeures ; 26.x par défaut) :
# https://vercel.com/docs/functions/runtimes/node-js/node-js-versions (page mise à jour le 2026-02-27), lue le 04/12/2026.
VERCEL_PROPOSE = (22, 24, 26)
# RELIRE ces tables (schedule.json et la page de Vercel) :
# - à la prochaine version qui passe LTS active (Node 27, le 2027-10-20 d'après schedule.json) ;
# - quand Vercel retire ou ajoute une version ;
# - quand un test ci-dessous rougit sur une date sans changement du dépôt (c'est l'alarme voulue).


class BorneNodeIllisible(AssertionError):
    """engines.node n'a pas une forme qui fixe une seule majeure (`N.x` ou `^N.y.z`) : versions admises indéterminées."""


def _plancher_technique():
    exige, motifs = (0, 0, 0), []
    for motif in SERVI:
        for chemin in sorted((RACINE / "mcp").glob(motif)):
            texte = chemin.read_text(encoding="utf-8")
            for regle, version in FONCTIONS_NODE.items():
                if re.search(regle, texte):
                    motifs.append((version, regle, chemin.name))
                    exige = max(exige, version)
    assert motifs, "code servi introuvable"
    return exige, max(motifs)


def _majeure_admise():
    """Seule majeure admise par engines.node. Une borne ouverte (>=) admettrait des majeures futures ou impaires,
    dont la maintenance est inconnue ou finie : elle est refusée."""
    borne = _paquet()["engines"]["node"]
    trouve = re.fullmatch(r"(\d+)\.x|\^(\d+)\.\d+\.\d+", borne)
    if not trouve:
        raise BorneNodeIllisible(f"engines.node = {borne!r} : attendu N.x ou ^N.y.z (une seule majeure)")
    return int(trouve.group(1) or trouve.group(2))


def test_la_borne_admet_le_code_servi():
    plancher, motif = _plancher_technique()
    majeure = _majeure_admise()
    assert (majeure, 0, 0) >= plancher, f"engines.node admet Node {majeure}, sous le plancher technique {plancher} : {motif}"


def test_engines_n_admet_aucune_version_hors_maintenance():
    # ALARME VOULUE : ce test rougit le jour où la majeure admise sort de maintenance (Node 26 : après le
    # 30/04/2029), sans aucun changement du dépôt. Le remède est de relever engines.node à la LTS active la plus récente
    # proposée par Vercel (et de relire les tables ci-dessus), jamais de reculer la date ni de sauter le test.
    majeure = _majeure_admise()
    assert majeure in FIN_DE_VIE_NODE, f"Node {majeure} absent du calendrier recopié : compléter FIN_DE_VIE_NODE"
    fin, lts = FIN_DE_VIE_NODE[majeure]
    aujourd_hui = date.today()
    assert lts, f"Node {majeure} n'est pas une LTS"
    assert aujourd_hui <= date.fromisoformat(fin), f"Node {majeure} hors maintenance depuis le {fin} : relever engines.node"
    assert majeure in VERCEL_PROPOSE, f"Vercel ne propose pas Node {majeure} : {VERCEL_PROPOSE}"


class EnginesSousLaLtsActive(AssertionError):
    """n-x2-bis : engines.node vise une majeure plus ancienne que la LTS active la plus récente proposée par Vercel ;
    la version déployée descendrait."""


def _lts_active(majeure, jour):
    if majeure not in LTS_ACTIVE_NODE:
        return False
    debut, maintenance = LTS_ACTIVE_NODE[majeure]
    return date.fromisoformat(debut) <= jour and (maintenance is None or jour < date.fromisoformat(maintenance))


def test_engines_vaut_la_lts_active_la_plus_recente_proposee():
    plancher, _ = _plancher_technique()
    aujourd_hui = date.today()
    actives = sorted(m for m in VERCEL_PROPOSE if _lts_active(m, aujourd_hui) and (m, 0, 0) >= plancher)
    assert actives, ("aucune LTS active proposée par Vercel aujourd'hui : relire schedule.json et la page de Vercel, "
                     "puis LTS_ACTIVE_NODE et VERCEL_PROPOSE")
    cible, majeure = actives[-1], _majeure_admise()
    if majeure < cible:
        raise EnginesSousLaLtsActive(f"engines.node vise Node {majeure}, sous Node {cible}, LTS active la plus récente "
                                     "proposée par Vercel : la version déployée descendrait")
    assert majeure == cible, f"engines.node doit viser Node {cible}, LTS active la plus récente proposée par Vercel (actives : {actives})"


def test_le_node_resolu_satisfait_l_outillage():
    sortie = subprocess.run([noeud.noeud(), "--version"], capture_output=True, text=True, check=True).stdout.strip()
    version = tuple(int(x) for x in sortie.lstrip("v").split("."))
    minimum = tuple(int(x) for x in OUTILLAGE.lstrip(">=").split("."))
    assert version >= minimum, f"node {sortie} : l'outillage de test exige {OUTILLAGE} (devEngines.runtime)"
