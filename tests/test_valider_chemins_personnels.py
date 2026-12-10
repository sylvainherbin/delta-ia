"""Garde de publication : aucun chemin de dossier personnel dans un fichier publié de docs/ ou de rapports/."""

import json
import re
import subprocess
from pathlib import Path

import pytest

import masquer_identifiants
import valider
from conftest import FIXTURES_PROFILS, RACINE, ecrire_quotidien
from deltalib import identifiants
from deltalib.couches.sentinelles import nom_de_machine, nom_instance, reduire_chemins_personnels, reduire_noms_de_machine

PERSONNE = "exemple"  # utilisateur de fixture : les chemins personnels de test se construisent depuis lui (règle identifiants-locaux)
CHEMIN = f"/home/{PERSONNE}/projets/veille"
CHEMIN_EXEMPLE = "/Users/" + "my-project/src"
# Témoin indépendant de la règle Delta-IA, issu de discipline/src/delta/portabilite/monde_know.py:22.
MOTIF_LOT = re.compile(r"(?P<racine>[/]home/|/Users/|(?i:[A-Z]:\\+Users\\+))(?P<nom>[\w][\w.-]*)")


@pytest.fixture
def identite_exemple(monkeypatch):
    monkeypatch.setattr(identifiants, "utilisateurs_locaux", lambda: (PERSONNE,))
    monkeypatch.setattr(valider, "nom_instance", lambda: PERSONNE)


def _racine(tmp_path):
    (tmp_path / "CONTEXTE.md").write_text((FIXTURES_PROFILS / "camille" / "CONTEXTE.md").read_text(encoding="utf-8"), encoding="utf-8")
    ecrire_quotidien(tmp_path, "openai", {}, "2026-10-04")
    return ["--racine", str(tmp_path), "--perimetre", "openai"]


@pytest.mark.parametrize("fichier", ["docs/data/openai/2026-10-03.json", "docs/data/kb/a-tester.json", "docs/index.html",
                                     "rapports/selection/2026-W50.md"])
@pytest.mark.parametrize("contenu", [f"codex exec -C {CHEMIN}", f"cd /Users/{PERSONNE}/src", f"C:\\Users\\{PERSONNE}\\src"])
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


def test_t1_masquage_neutralise_les_chemins_d_exemple(tmp_path, identite_exemple):
    dossier = tmp_path / "docs"
    dossier.mkdir()
    cible = dossier / "exemples.json"
    exemples = [CHEMIN_EXEMPLE, "/home/" + "runner/x", r"C:\Users\me\y"]
    cible.write_text(json.dumps(exemples) + "\n", encoding="utf-8")
    assert masquer_identifiants.main(["--racine", str(dossier), "--depot", str(tmp_path)]) == 0
    texte = cible.read_text(encoding="utf-8")
    assert not MOTIF_LOT.search(texte), "T1 : la garde des lots refuse encore un chemin d'exemple"
    assert json.loads(texte) == ["<dossier-personnel>/my-project/src", "<dossier-personnel>/runner/x",
                                r"<dossier-personnel>\me\y"], "T1 : le nom et le suffixe de l'exemple doivent rester lisibles"


def test_t2_masquage_conserve_le_tilde_pour_un_nom_reel():
    assert identifiants.masquer_texte(f"/home/{PERSONNE}-reel/x", ()) == "~/x"


@pytest.mark.parametrize("encodage", ["utf-8", "utf-16"])
def test_t3_cli_refuse_un_chemin_d_exemple_dans_un_fichier_servi_hors_route(tmp_path, capsys, encodage, identite_exemple):
    args = _racine(tmp_path)
    cible = tmp_path / "docs" / "notes.txt"
    cible.write_text(f"Exemples\n{CHEMIN_EXEMPLE}\n~/projets/veille\n", encoding=encodage)
    assert valider.main(args) == 1, "T3 : la garde des fichiers servis doit refuser le chemin d'exemple"
    err = capsys.readouterr().err
    assert "docs/notes.txt:2: chemin personnel refusé par la garde des lots (motif /Users/<utilisateur>)" in err
    assert "my-project" not in err

    route = tmp_path / "docs" / "commun" / "v1"
    route.mkdir(parents=True)
    cible.rename(route / cible.name)  # La parité de la garde globale porte sur les fichiers hors route commune.
    cible.write_text("Exemples\n<dossier-personnel>/my-project/src\n~/projets/veille\n", encoding=encodage)
    assert valider.main(args) == 0


def test_t4_masquage_idempotent_et_json_valide(tmp_path):
    cible = tmp_path / "exemples.json"
    cible.write_text(json.dumps({"url": f"p=%252FUsers%252F{PERSONNE}%252Fsrc", "gabarit": "/Users/.../src"}),
                     encoding="utf-8")
    masquer_identifiants.masquer_fichier(cible, (), ecrire=True, servi=True)
    premier = cible.read_bytes()
    assert json.loads(premier) == {"url": "p=~%252Fsrc", "gabarit": "<dossier-personnel>/src"}
    masquer_identifiants.masquer_fichier(cible, (), ecrire=True, servi=True)
    assert cible.read_bytes() == premier, "T4 : le second masquage doit rendre exactement les mêmes octets"


def test_t5_base_servie_sans_chemin_refuse_par_les_lots():
    refus = []
    for chemin in sorted((RACINE / "docs" / "data" / "kb").rglob("*")):
        if chemin.is_file():
            refus.extend(f"{chemin.relative_to(RACINE)}:{n}" for n, ligne in
                         enumerate(chemin.read_text(encoding="utf-8").splitlines(), 1) if MOTIF_LOT.search(ligne))
    assert not refus, f"T5 : motif de la garde des lots dans {', '.join(refus)}"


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


@pytest.mark.parametrize("fichier", ["docs/data/claude/2026-10-03.json", "docs/data/kb/claude/parametres.json",
                                     "rapports/selection/2026-W50.md"])
@pytest.mark.parametrize("contenu", ["lancer claude doctor depuis camille-mint", "rapports NEXT-CAMILLE-MINT-*",
                                     "garder Opus à Camille-trading."])
def test_cli_refuse_un_nom_de_machine_de_l_instance_dans_tout_fichier_publie(tmp_path, capsys, monkeypatch, fichier, contenu):
    """C5 : un nom de poste ou de session (`<nom du HOME>-…`, lu à l'exécution) ne se publie pas ; le nom n'est pas recopié."""
    monkeypatch.setattr(valider, "nom_instance", lambda: "camille")
    args = _racine(tmp_path)
    assert valider.main(args) == 0
    cible = tmp_path / fichier
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text("ligne neutre\n" + contenu + "\n", encoding="utf-8")
    assert valider.main(args) == 1
    err = capsys.readouterr().err
    assert f"{fichier}:2: nom de machine interdit dans un fichier publié" in err
    assert "mint" not in err.lower() and "trading" not in err
    assert not nom_de_machine(reduire_noms_de_machine(contenu, "camille"), "camille")


def test_nom_de_machine_lu_a_l_execution_ni_compte_generique_ni_mot_compose(tmp_path, monkeypatch):
    monkeypatch.setattr(valider, "nom_instance", lambda: "camille")
    args = _racine(tmp_path)
    cible = tmp_path / "docs" / "data" / "kb" / "openai" / "notes.json"
    cible.parent.mkdir(parents=True)
    cible.write_text('{"a": "https://exemple.github.io/camille-site", "b": "mariecamille-mint", "c": "camille"}\n',
                     encoding="utf-8")
    assert valider.main(args) == 1, "un sous-chemin d'URL au nom de l'instance reste un nom de machine"
    cible.write_text('{"c": "camille seul"}\n', encoding="utf-8")
    assert valider.main(args) == 1, "règle identifiants-locaux : le nom d'utilisateur seul, en mot entier, est refusé aussi"
    cible.write_text('{"b": "mariecamille-mint", "c": "utilisateur seul", "d": "session-mint"}\n', encoding="utf-8")
    assert valider.main(args) == 0, "mot composé (compte public) et rôles masqués acceptés"
    assert reduire_noms_de_machine({"r": ["Camille-mint", "NEXT-CAMILLE-MINT-*"]}, "camille") == {
        "r": ["session-mint", "NEXT-SESSION-MINT-*"]}
    assert nom_instance(Path("/home") / "camille") == "camille"
    assert nom_instance(Path("/home/runner")) is None, "compte de CI : aucun nom d'instance"
    assert reduire_noms_de_machine("camille-mint", None) == "camille-mint"


@pytest.mark.parametrize("contenu", [f"codex://new?path=%2Fhome%2F{PERSONNE}%2Fprojets%2Fveille",
                                     f"folder=%2fUsers%2f{PERSONNE}%2frepo"])
def test_cli_refuse_un_chemin_personnel_encode_dans_une_url(tmp_path, capsys, contenu):
    args = _racine(tmp_path)
    cible = tmp_path / "docs" / "data" / "kb" / "openai" / "notes.json"
    cible.parent.mkdir(parents=True)
    cible.write_text(json.dumps({"exemple": contenu}) + "\n", encoding="utf-8")
    assert valider.main(args) == 1
    assert "notes.json:1: chemin personnel interdit dans un fichier publié" in capsys.readouterr().err
    assert reduire_chemins_personnels(contenu).split("=", 1)[1].startswith("~%2")
    cible.write_text(json.dumps({"exemple": "codex://new?path=%2FUsers%2Fme%2Frepo"}) + "\n", encoding="utf-8")
    assert valider.main(args) == 0, "nom d'exemple de la documentation"


def test_sorties_publiees_du_depot_sans_chemin_personnel_ni_nom_de_machine():
    """Témoin sur le dépôt lui-même : les fichiers publiés de docs/ et de rapports/ ne portent ni chemin personnel ni,
    quand l'instance a un nom (hors CI), nom de machine ou de session."""
    r = valider.Rapport()
    valider.verifier_chemins_personnels(RACINE, r)
    assert r.erreurs == []
