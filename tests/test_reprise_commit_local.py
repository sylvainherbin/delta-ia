"""T-REPRISE-COMMIT-LOCAL (c1 D1) : un commit local NON publié, porteur d'un identifiant construit depuis l'utilisateur
injecté, est présent au redémarrage. Pour chaque chemin de push de la chaîne de nuit hors orchestrateur (selection_auto,
capteur_x, commun_auto), rien n'est poussé et aucun objet porteur n'atteint le distant local nu (tous ses objets lus).
Les chemins de l'orchestrateur (étape gardée, push du masque) : tests/test_orchestrateur.py."""

import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

import commun_auto
import selection_auto as auto
from deltalib import capteur_x
from test_capteur_x import depot_publication  # noqa: F401  (fixture)
from test_orchestrateur import _objets, _porteurs
from test_selection_auto import LUNDI, publication  # noqa: F401  (fixture)

UTIL = "dupont"  # utilisateur local de fixture : l'identifiant porteur en est construit


@pytest.fixture(autouse=True)
def neutre(monkeypatch):
    """Ni configuration git personnelle (hooks, signature) ni réseau ; identité de commit neutre."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for v in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(v, "t")
    for v in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(v, "t@t")


def git(racine: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(racine), *args], check=True, capture_output=True, text=True).stdout.strip()


def porteur_local(racine: Path) -> None:
    f = racine / "docs/data/claude/2026-10-03.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"resume": f"lancé par {UTIL}-mint"}) + "\n")
    git(racine, "add", "--", "docs/data/claude/2026-10-03.json")
    git(racine, "commit", "-qm", "delta(claude): quotidien local")
    assert git(racine, "rev-list", "--count", "origin/main..HEAD") == "1"


def rien_de_pousse(racine: Path, distant: Path, avant: set[str]) -> None:
    assert _objets(distant) == avant, "rien n'est poussé"
    assert _porteurs(distant, _objets(distant), UTIL) == [], "aucun objet porteur au distant"
    assert git(racine, "rev-list", "--count", "origin/main..HEAD") == "1", "le commit local reste local"


def test_reprise_commit_local_selection_auto(publication):  # noqa: F811
    racine, distant = publication
    porteur_local(racine)
    avant = _objets(distant)
    with pytest.raises(RuntimeError, match="commit local non publié"):
        auto.executer(racine, LUNDI)
    rien_de_pousse(racine, distant, avant)


def test_reprise_commit_local_capteur_x(depot_publication):  # noqa: F811
    racine, _ = depot_publication
    distant = racine / "raw" / "distant.git"
    git(racine, "init", "--bare", "-q", str(distant))
    git(racine, "remote", "add", "origin", str(distant))
    git(racine, "push", "-q", "origin", "main")
    git(racine, "fetch", "-q", "origin")
    porteur_local(racine)
    avant = _objets(distant)
    code, commit, message = capteur_x.publier_ids(racine)
    assert (code, commit) == (1, "aucun") and "différée" in message
    rien_de_pousse(racine, distant, avant)
    assert git(racine, "status", "--porcelain") == ""


def test_reprise_commit_local_commun_auto(tmp_path):
    racine, distant = tmp_path / "depot", tmp_path / "origin.git"
    racine.mkdir()
    git(racine, "init", "-q", "-b", "main")
    (racine / "notes.txt").write_text("intact\n")
    git(racine, "add", "notes.txt")
    git(racine, "commit", "-qm", "initial")
    subprocess.run(["git", "init", "--bare", "-q", str(distant)], check=True, capture_output=True)
    git(racine, "remote", "add", "origin", str(distant))
    git(racine, "push", "-q", "-u", "origin", "main")
    porteur_local(racine)
    avant = _objets(distant)
    with pytest.raises(RuntimeError, match="commit local non publié"):
        commun_auto.publier(racine, datetime(2026, 10, 3, 4, 30, tzinfo=timezone.utc))
    rien_de_pousse(racine, distant, avant)
