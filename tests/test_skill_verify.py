"""Skill de projet `verify` : contrôle avant commit de code, sans effet sur les passages ni sur les commits de données."""

from conftest import RACINE

SKILL = RACINE / ".claude" / "skills" / "verify" / "SKILL.md"


def test_skill_verify_existe_avec_son_frontmatter():
    assert SKILL.is_file()
    texte = SKILL.read_text(encoding="utf-8")
    assert texte.startswith("---\n")
    entete = texte.split("---\n", 2)[1]
    assert "name: verify" in entete.splitlines()
    assert "description:" in entete
    # Claude doit pouvoir la lancer lui-même avant un commit.
    assert "disable-model-invocation" not in entete


def test_skill_verify_exempte_passages_et_donnees():
    texte = SKILL.read_text(encoding="utf-8")
    for motif in ("/delta", "/delta-kb", "$delta", "$delta-kb", "docs/data/", "state/", "rapports/"):
        assert motif in texte
    assert "Hors champ" in texte


def test_skill_verify_lance_pytest_et_valider():
    texte = SKILL.read_text(encoding="utf-8")
    # la suite complète (pytest -q puis valider.py ×3) reste le repli, via verifier.py
    assert "pytest -q" in texte and "valider.py" in texte
    for perimetre in ("claude", "openai", "actu"):
        assert perimetre in texte
    assert ".venv/bin/python scripts/verifier.py" in texte


def test_skill_verify_preuve_exacte_au_banc_et_relecture():
    texte = SKILL.read_text(encoding="utf-8")
    for motif in ("banc distant", "Aucun test au K8", "hash exact", "headSha", "voie protégée"):
        assert motif in texte
    ordre = ["preuve du banc", "relecteur indépendant", "chef d’intégration", "git merge --ff-only"]
    positions = [texte.index(motif) for motif in ordre]
    assert positions == sorted(positions)
    assert "jamais `--force`" in texte
    assert "ne lance jamais la suite complète" in texte


def test_skill_verify_fusionne_sans_rebase_apres_la_preuve():
    texte = SKILL.read_text(encoding="utf-8")
    assert "vérifie `origin/main`" in texte
    assert "preuve sur la nouvelle tête" in texte
    assert "Pas de `git pull --rebase` entre la fusion et le push" in texte
    assert "git pull --rebase && git push" not in texte


def test_skill_verify_applique_ci_preuve():
    """D94 sur le dépôt public : ciblé, push de branche, CI verte sur le hash exact, contrôle machine, fusion --ff-only,
    et repli sur la suite complète sans CI verte exploitable."""
    texte = SKILL.read_text(encoding="utf-8")
    section = texte[texte.index("## Preuve par la CI (dépôt public)"):]
    ordre = ["verifier.py --cible", "git push origin <branche>", "verifier.py --ci <branche>", "verifier.py --local",
             "git merge --ff-only"]
    positions = [section.index(motif) for motif in ordre]
    assert positions == sorted(positions)
    assert "headSha" in section and "hash exact" in section
    assert "**Repli**" in section and "la suite complète redevient exigée" in section
    assert "jamais au K8" in section and "jamais `--force`" in section


def test_skill_verify_fusionne_par_fetch_ff_push_et_abandonne_le_rebase():
    texte = SKILL.read_text(encoding="utf-8")
    assert "git fetch origin && git merge --ff-only <branche> && git push origin main" in texte
    assert "`git rebase --abort` si un rebase est en cours" in texte


def test_skill_verify_passe_par_le_verrou_commun():
    """VERROU-COMMUN (D94) : verifier.py sous verrou-tests, npm test du serveur MCP aussi, code 75, CI hors verrou."""
    texte = SKILL.read_text(encoding="utf-8")
    assert "verrou-tests --depot <racine> --nom delta-ia -- …" in texte
    assert "verrou-tests --depot mcp -- npm test" in texte
    assert "Code 75" in texte and "VERIFY_VERROU_TENU" in texte
    assert "La CI (D87, D94) n'est pas concernée" in texte
    assert "deux fichiers" not in texte and "verify-machine" not in texte
