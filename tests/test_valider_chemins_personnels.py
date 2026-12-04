"""Garde de publication : aucun chemin de dossier personnel dans un fichier publié de docs/ ou de rapports/."""

import subprocess

import pytest

import valider
from conftest import FIXTURES_PROFILS, ecrire_quotidien

CHEMIN = "/home/exemple/projets/veille"


def _racine(tmp_path):
    (tmp_path / "CONTEXTE.md").write_text((FIXTURES_PROFILS / "camille" / "CONTEXTE.md").read_text(encoding="utf-8"), encoding="utf-8")
    ecrire_quotidien(tmp_path, "openai", {}, "2026-10-04")
    return ["--racine", str(tmp_path), "--perimetre", "openai"]


@pytest.mark.parametrize("fichier", ["docs/data/openai/2026-10-03.json", "docs/data/kb/a-tester.json", "docs/index.html",
                                     "rapports/selection/2026-W50.md"])
@pytest.mark.parametrize("contenu", [f"codex exec -C {CHEMIN}", "cd /Users/exemple/src", "C:\\Users\\exemple\\src"])
def test_cli_refuse_un_chemin_personnel_dans_tout_fichier_publie(tmp_path, capsys, fichier, contenu):
    args = _racine(tmp_path)
    assert valider.main(args) == 0
    cible = tmp_path / fichier
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text("ligne neutre\n" + contenu + "\n", encoding="utf-8")
    for options in ([], ["--kb"]):
        assert valider.main([*args, *options]) == 1
        err = capsys.readouterr().err
        assert f"{fichier}:2: chemin personnel interdit dans un fichier publié" in err
        assert "exemple/" not in err, "le chemin n'est pas recopié"


def test_cli_accepte_les_noms_d_exemple_de_la_documentation_et_le_tilde(tmp_path):
    args = _racine(tmp_path)
    cible = tmp_path / "docs" / "data" / "kb" / "openai" / "notes.json"
    cible.parent.mkdir(parents=True)
    cible.write_text('{"a": "/Users/me/.codex/config.toml", "b": "~/projets/veille", "c": "/Users/my-project/src"}\n',
                     encoding="utf-8")
    assert valider.main(args) == 0


def test_depot_git_rapport_ignore_hors_garde_rapport_publie_refuse(tmp_path, capsys):
    args = _racine(tmp_path)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("rapports/*\n!rapports/selection/\n", encoding="utf-8")
    local = tmp_path / "rapports" / "2026-12-04_1200-claude-passage.md"
    local.parent.mkdir()
    local.write_text(f"journal local : {CHEMIN}\n", encoding="utf-8")
    assert valider.main(args) == 0
    publie = tmp_path / "rapports" / "selection" / "2026-W50.json"
    publie.parent.mkdir()
    publie.write_text(f'{{"cwd": "{CHEMIN}"}}\n', encoding="utf-8")
    assert valider.main(args) == 1
    err = capsys.readouterr().err
    assert "rapports/selection/2026-W50.json:1: chemin personnel interdit" in err
    assert "2026-12-04_1200-claude-passage.md" not in err
