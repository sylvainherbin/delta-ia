"""D54 à D56 : versions installées, dernière version publiée connue de Delta, contrôle de versions.json."""

import json
from pathlib import Path

import pytest

import valider
import versions as v
from deltalib.modeles import OUTILS_SUIVIS


def test_comparer():
    assert v.comparer("2.1.280", "2.1.280") == "a_jour"
    assert v.comparer("2.1.281", "2.1.280") == "a_jour"
    assert v.comparer("0.155.0-alpha.16", "0.156.1") == "en_retard"
    assert v.comparer("0.156.1-alpha.1", "0.156.1") == "en_retard"
    assert v.comparer("26.917.51856", "26.908", composantes=2) == "a_jour"
    assert v.comparer("26.901.1", "26.908", composantes=2) == "en_retard"
    assert v.comparer(None, "1.0.0") == "inconnu" and v.comparer("1.0.0", None) == "inconnu"


def test_versions_publiees_depuis_etat_brut_et_quotidiens(tmp_path):
    (tmp_path / "state").mkdir(); (tmp_path / "raw").mkdir(); (tmp_path / "docs" / "data" / "openai").mkdir(parents=True)
    (tmp_path / "state" / "openai.json").write_text(json.dumps({"vus": {
        "rust-v0.155.1": {"source_id": "codex-cli-releases"}, "rust-v0.156.1": {"source_id": "codex-cli-releases"},
        }}))
    (tmp_path / "raw" / "openai-nouveautes.json").write_text(json.dumps({"nouveautes": [
        {"id": "rust-v0.158.0", "source_id": "codex-cli-releases", "version": "0.158.0"}]}))
    (tmp_path / "docs" / "data" / "openai" / "2026-09-23.json").write_text(json.dumps({"elements": [
        {"ids_bruts": ["rust-v0.157.0"], "version": "0.157.0"}]}))
    assert v.versions_publiees(tmp_path, "codex-cli-releases", r"rust-v(\d+\.\d+\.\d+)", "openai") == ["0.155.1", "0.156.1", "0.157.0", "0.158.0"]


def test_detecter_sans_outils_ni_source(tmp_path, monkeypatch):
    monkeypatch.setattr(v, "claude_code", lambda: (None, "claude --version", "exécutable `claude` introuvable"))
    monkeypatch.setattr(v, "codex_terminal", lambda: ("0.155.1", "codex --version", None))
    lignes = {l["outil"]: l for l in v.detecter(tmp_path)}
    assert set(lignes) == {"Claude Code", "Codex CLI (terminal)"}
    assert lignes["Claude Code"]["version"] is None and lignes["Claude Code"]["raison"] and lignes["Claude Code"]["statut"] == "inconnu"
    cli = lignes["Codex CLI (terminal)"]
    assert cli["derniere_publiee"] is None and cli["statut"] == "inconnu", "pas de source : pas de comparaison, jamais d'alerte inventée"
    assert "Aucune stable publiée connue" in cli["note"]
    assert all(ligne["ecart"] is None for ligne in lignes.values())


def test_ecart_avec_ids_des_publications_groupees_et_ordre_numerique(tmp_path, monkeypatch):
    racine = tmp_path / "docs/data/openai"
    racine.mkdir(parents=True)
    (racine / "2026-11-01.json").write_text(json.dumps({"elements": [
        {"id": "deja-installee", "ids_bruts": ["rust-v0.9.0"]},
        {"id": "publication", "ids_bruts": ["rust-v0.10.0", "rust-v0.11.0"]},
        {"id": "seconde", "ids_bruts": ["rust-v0.10.0", "rust-v0.12.0-alpha.1"]}]}))
    monkeypatch.setattr(v, "claude_code", lambda: (None, "claude --version", "absent"))
    monkeypatch.setattr(v, "codex_terminal", lambda: ("0.9.0", "codex --version", None))
    assert v.detecter(tmp_path)[1]["ecart"] == [
        {"version": "0.10.0", "ids_nouveautes": ["publication", "seconde"]},
        {"version": "0.11.0", "ids_nouveautes": ["publication"]}]


def test_sortie_cli_inattendue_ne_devient_pas_une_version_ni_une_raison_publique(monkeypatch):
    monkeypatch.setattr(v.shutil, "which", lambda nom: "outil-prive")
    monkeypatch.setattr(v, "_executer", lambda cmd: ("donnee-privee 2.1.300", None))
    assert v.claude_code() == (None, "claude --version", "sortie non reconnue")
    assert v._version_codex("outil-prive") == (None, "codex --version", "sortie non reconnue")
    monkeypatch.setattr(v, "_executer", lambda cmd: ("codex-cli 1.2.3-lancementInterne", None))
    assert v._version_codex("outil-prive") == (None, "codex --version", "sortie non reconnue")
    monkeypatch.setattr(v, "_executer", lambda cmd: ("codex-cli 1.2.3-alpha.12", None))
    assert v._version_codex("outil-prive") == ("1.2.3-alpha.12", "codex --version", None)


def test_main_ecrit_versions_json_valide(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(v, "claude_code", lambda: ("2.1.280", "claude --version", None))
    monkeypatch.setattr(v, "codex_terminal", lambda: ("0.155.1", "codex --version", None))
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "claude.json").write_text(json.dumps({"vus": {"claude-code-2.1.280": {"source_id": "claude-code-changelog"}}}))
    assert v.main(["--racine", str(tmp_path)]) == 0
    lignes = json.loads((tmp_path / "docs" / "data" / "versions.json").read_text())
    assert lignes[0] == {**lignes[0], "outil": "Claude Code", "derniere_publiee": "2.1.280", "statut": "a_jour", "source_derniere": "claude-code-changelog"}
    r = valider.Rapport()
    assert [l["outil"] for l in lignes] == list(OUTILS_SUIVIS)
    valider.verifier_versions(tmp_path, r)
    assert r.ok, r.erreurs
    assert v.main(["--racine", str(tmp_path / "vide"), "--dry-run"]) == 0 and not (tmp_path / "vide").exists()


@pytest.mark.parametrize("modif, attendu", [
    (lambda l: l.update(statut="peut-etre"), "statut inconnu"),
    (lambda l: l.update(version=None, statut="inconnu"), "sans `raison`"),
    (lambda l: l.update(derniere_publiee=None), "doit être `inconnu`"),
    (lambda l: l.update(source_derniere=None), "sans `source_derniere`"),
    (lambda l: l.pop("methode"), "champs attendus"),
])
def test_versions_json_invalide(tmp_path, modif, attendu):
    l = {"outil": "Claude Code", "version": "2.1.280", "detectee_le": "2026-09-23T16:00:00+00:00", "methode": "claude --version",
         "derniere_publiee": "2.1.280", "source_derniere": "claude-code-changelog", "statut": "a_jour"}
    modif(l)
    (tmp_path / "docs" / "data").mkdir(parents=True)
    (tmp_path / "docs" / "data" / "versions.json").write_text(json.dumps([l]))
    r = valider.Rapport()
    valider.verifier_versions(tmp_path, r)
    assert any(attendu in e for e in r.erreurs), r.erreurs


def test_versions_dans_la_skill_delta():
    from pathlib import Path
    import fetch
    racine = Path(fetch.RACINE)
    skill = (racine / ".claude" / "skills" / "delta" / "SKILL.md").read_text(encoding="utf-8")
    assert "scripts/versions.py" in skill and "docs/data/versions.json" in skill
    assert "docs/data/versions.json" in (racine / "SPEC.md").read_text(encoding="utf-8")


def test_cli_codex_suivie_normalement(tmp_path, monkeypatch):
    monkeypatch.setattr(v, "claude_code", lambda: ("2.1.280", "claude --version", None))
    monkeypatch.setattr(v, "codex_terminal", lambda: ("0.155.1", "codex --version (npm global, nvm)", None))
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "openai.json").write_text(json.dumps({"vus": {"rust-v0.156.1": {"source_id": "codex-cli-releases"}}}))
    lignes = {l["outil"]: l for l in v.detecter(tmp_path)}
    cli = lignes["Codex CLI (terminal)"]
    assert cli["statut"] == "en_retard" and cli["derniere_publiee"] == "0.156.1" and cli["source_derniere"] == "codex-cli-releases", "D75 : alerte de retard"
    assert "CLI autonome de l’équipe" in cli["note"] and "dernière stable publiée 0.156.1" in cli["note"] and "un retard ne se rattrape pas tout seul" in cli["note"]
    assert cli["ecart"] == [{"version": "0.156.1", "ids_nouveautes": None}]
    assert "non_utilise" not in {l["statut"] for l in v.detecter(tmp_path)}
    assert [l["outil"] for l in v.detecter(tmp_path)] == list(OUTILS_SUIVIS)
    # CLI absente : inconnu, avec raison
    monkeypatch.setattr(v, "codex_terminal", lambda: (None, "codex --version", "introuvable"))
    cli = {l["outil"]: l for l in v.detecter(tmp_path)}["Codex CLI (terminal)"]
    assert cli["statut"] == "inconnu" and cli["raison"] == "introuvable"
    r = valider.Rapport()
    (tmp_path / "docs" / "data").mkdir(parents=True)
    (tmp_path / "docs" / "data" / "versions.json").write_text(json.dumps(v.detecter(tmp_path)))
    valider.verifier_versions(tmp_path, r)
    assert r.ok, r.erreurs


def test_codex_terminal_exclut_l_exe_de_l_app(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    app = tmp_path / "app" / "codex"; app.parent.mkdir(); app.write_text("#!/bin/sh\necho codex-cli 0.155.0-alpha.16.4\n"); app.chmod(0o755)
    npm = tmp_path / "nvm" / "codex"; npm.parent.mkdir(); npm.write_text("#!/bin/sh\necho codex-cli 0.155.1\n"); npm.chmod(0o755)
    monkeypatch.setattr(v, "_exe_codex_app", lambda: str(app))
    monkeypatch.setattr(v.shutil, "which", lambda n: str(app) if n == "codex" else None)
    monkeypatch.setattr(v.glob, "glob", lambda motif: [str(npm)])
    assert v.codex_terminal()[0] == "0.155.1", "le codex de l'app, même dans le PATH, n'est pas la CLI autonome"


def test_codex_terminal_nvm_current_sans_app_ni_path(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(v.shutil, "which", lambda n: None)
    monkeypatch.setattr(v.glob, "glob", lambda motif: [])
    nvm = tmp_path / ".nvm" / "current" / "bin"
    nvm.mkdir(parents=True)
    codex = nvm / "codex"
    codex.write_text("#!/bin/sh\necho codex-cli 9.9.9\n")
    codex.chmod(0o755)
    version, methode, erreur = v.codex_terminal()
    assert (version, methode, erreur) == ("9.9.9", "codex --version", None)


@pytest.mark.parametrize("modif, attendu", [
    (lambda l: l.update(derniere_publiee="0.156.1", source_derniere="codex-cli-releases"), "`embarque` : non comparé"),
    (lambda l: l.pop("note"), "`note` obligatoires"),
])
def test_versions_json_embarque_invalide(tmp_path, modif, attendu):
    l = {"outil": "Codex CLI (terminal)", "version": "0.155.0-alpha.16.4", "detectee_le": "2026-09-24T16:00:00+00:00",
         "methode": "codex --version", "derniere_publiee": None, "source_derniere": None, "statut": "embarque", "note": "n"}
    modif(l)
    (tmp_path / "docs" / "data").mkdir(parents=True)
    (tmp_path / "docs" / "data" / "versions.json").write_text(json.dumps([l]))
    r = valider.Rapport()
    valider.verifier_versions(tmp_path, r)
    assert any(attendu in e for e in r.erreurs), r.erreurs


def test_cli_codex_a_jour_en_retard_et_pre_version(tmp_path, monkeypatch):
    """D75 : la CLI du PATH est comparée comme Claude Code (versions complètes, stables seulement)."""
    monkeypatch.setattr(v, "claude_code", lambda: ("2.1.280", "claude --version", None))
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "openai.json").write_text(json.dumps({"vus": {"rust-v0.156.1": {"source_id": "codex-cli-releases"},
                                                                       "rust-v0.159.3": {"source_id": "codex-cli-releases"}}}))
    resultats = {}
    for installee in ("0.159.3", "0.160.0", "0.155.1", "0.159.4-alpha.2"):
        monkeypatch.setattr(v, "codex_terminal", lambda i=installee: (i, "codex --version", None))
        resultats[installee] = {l["outil"]: l for l in v.detecter(tmp_path)}["Codex CLI (terminal)"]["statut"]
    assert resultats == {"0.159.3": "a_jour", "0.160.0": "a_jour", "0.155.1": "en_retard", "0.159.4-alpha.2": "a_jour"}


def test_la_docstring_decrit_la_cli_comme_suivie():
    doc = v.__doc__
    assert "D75 : suivi normal" in doc and "un retard ne se rattrape" in doc and "Installée\n  mais non utilisée" not in doc


def test_spec_decrit_d75():
    from conftest import RACINE
    spec = (RACINE / "SPEC.md").read_text(encoding="utf-8")
    assert "| D75 |" in spec and "est comparée à la dernière stable et vaut à jour, en retard ou inconnu" in spec
    assert "installée mais non utilisée, vaut `non_utilise`" not in spec


# --- CLI seulement (08/11/2026) : ORQYRA ne suit ni Claude Desktop, ni ChatGPT Desktop, ni le Codex de l'app ChatGPT.

OUTILS_DESKTOP = ("Codex (app ChatGPT)", "ChatGPT Desktop", "Claude Desktop")


def test_detecter_ne_rend_que_les_deux_cli(tmp_path, monkeypatch):
    monkeypatch.setattr(v, "claude_code", lambda: ("2.1.280", "claude --version", None))
    monkeypatch.setattr(v, "codex_terminal", lambda: ("0.155.1", "codex --version", None))
    # même si les paquets de bureau sont installés, ils ne sont ni détectés ni écrits
    assert [l["outil"] for l in v.detecter(tmp_path)] == list(OUTILS_SUIVIS) == ["Claude Code", "Codex CLI (terminal)"]
    assert not any(hasattr(v, n) for n in ("codex_app", "versions_app_chatgpt", "paquet_dpkg", "note_app"))


def _ligne(outil):
    return {"outil": outil, "version": "1.0.0", "detectee_le": "2026-11-08T10:00:00+00:00", "methode": "x",
            "derniere_publiee": "1.0.0", "source_derniere": "claude-code-changelog", "statut": "a_jour"}


@pytest.mark.parametrize("desktop", OUTILS_DESKTOP)
def test_valider_refuse_un_outil_desktop_dans_versions_json(tmp_path, desktop):
    (tmp_path / "docs" / "data").mkdir(parents=True)
    (tmp_path / "docs" / "data" / "versions.json").write_text(json.dumps(
        [_ligne("Claude Code"), _ligne("Codex CLI (terminal)"), _ligne(desktop)]))
    r = valider.Rapport()
    valider.verifier_versions(tmp_path, r)
    assert any("outils suivis" in e for e in r.erreurs), r.erreurs


def test_valider_refuse_une_cli_manquante(tmp_path):
    (tmp_path / "docs" / "data").mkdir(parents=True)
    (tmp_path / "docs" / "data" / "versions.json").write_text(json.dumps([_ligne("Claude Code")]))
    r = valider.Rapport()
    valider.verifier_versions(tmp_path, r)
    assert any("outils suivis" in e for e in r.erreurs), r.erreurs


def test_versions_json_publie_ne_contient_que_les_deux_cli():
    from conftest import RACINE
    publie = json.loads((RACINE / "docs" / "data" / "versions.json").read_text(encoding="utf-8"))
    assert sorted(l["outil"] for l in publie) == sorted(OUTILS_SUIVIS)
    r = valider.Rapport()
    valider.verifier_versions(RACINE, r)
    assert r.ok, r.erreurs
