"""Résolution unique de Node (mission ci-verte-0412, brief approuvé le 04/12/2026, DECISIONS.md 17:55).

Remplace l'ancienne résolution de test_relais_reference (PATH, puis ~/.nvm/current/bin/node, sinon saut hors CI) :
la suite trouve node par DELTA_NODE puis par le PATH, jamais par un chemin de machine, et son absence est un échec
nommé. La CI installe la version que mcp/package.json déclare.
"""

import json
import re
from pathlib import Path

import pytest
import yaml

import noeud
from noeud import NodeIntrouvable, VARIABLE

RACINE = Path(__file__).resolve().parent.parent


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
        assert 'shutil.which("node")' not in texte, f"{chemin.name} : passer par tests/noeud.py"
    for chemin in sorted((RACINE / "mcp").glob("preuve-p15*.sh")):
        texte = chemin.read_text(encoding="utf-8")
        assert ".nvm" not in texte, chemin.name
        assert texte.count('noeud="${DELTA_NODE:-$(command -v node || true)}"') == 1, chemin.name
        assert "node introuvable : définir DELTA_NODE ou placer node dans le PATH" in texte, chemin.name


def test_la_ci_installe_la_version_declaree():
    paquet = json.loads((RACINE / "mcp/package.json").read_text(encoding="utf-8"))
    # entryFile des événements node:test (lu par mcp/preuve-p15d.sh) : Node 24.20.0 et 26.6.0 (nodejs/node#64309).
    assert paquet["engines"]["node"] == ">=24.20.0"
    flux = yaml.safe_load((RACINE / ".github/workflows/tests.yml").read_text(encoding="utf-8"))
    etapes = flux["jobs"]["tests"]["steps"]
    noeuds = [e for e in etapes if str(e.get("uses", "")).startswith("actions/setup-node@")]
    assert len(noeuds) == 1 and noeuds[0]["with"] == {"node-version-file": "mcp/package.json"}
    pytest_etape = next(i for i, e in enumerate(etapes) if str(e.get("name", "")).startswith("pytest"))
    assert etapes.index(noeuds[0]) < pytest_etape, "node installé avant pytest"
    assert VARIABLE not in json.dumps(flux), "la CI trouve node par le PATH"
