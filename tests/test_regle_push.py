"""Règle de push en développement.

D9 (02/10/2026) autorisait le push après l'OK du chef Delta-IA. D132 (SPEC, 29/11/2026) la remplace : en développement,
le développeur livre une branche, les suites passent au banc, la relecture est indépendante et le chef d'intégration
fusionne. La garde reste la même : la règle de développement est écrite à l'identique dans CLAUDE.md et dans SPEC
(§6 et décision), aucun push n'y est accordé au développeur, et le reste de la règle Git est gardé.
"""

from conftest import RACINE

CLAUDE_DEV = ("en développement, livrer une branche au chef dev pour vérification au banc et relecture indépendante. "
              "La fusion relève du chef d’intégration.")
SPEC_DEV = ("- En développement, le développeur livre une branche. Les suites passent au banc, la relecture est "
            "indépendante et le chef d’intégration prend en charge la fusion.")
D132 = ("| D132 | Développement et publication (29/11/2026). D9, D70, D83, D87 et D94 s’appliquent avec livraison en "
        "branche, preuves au banc distant, relecture indépendante et fusion par le chef d’intégration.")
ANCIENNE = "push après l'OK du chef Delta-IA"


def _bloc_git_spec(spec: str) -> str:
    debut = spec.index("Git (D9) :\n")
    return spec[debut:spec.index("\n\n", debut)]


def test_phrase_dans_claude_md_et_spec():
    claude = (RACINE / "CLAUDE.md").read_text(encoding="utf-8")
    spec = (RACINE / "SPEC.md").read_text(encoding="utf-8")
    assert claude.count(CLAUDE_DEV) == 1, "CLAUDE.md : règle de développement D132"
    assert _bloc_git_spec(spec).count(SPEC_DEV) == 1 and spec.count(D132) == 1, "SPEC §6 et D132"
    # Aucun push n'est accordé au développeur : l'autorisation de D9 ne vaut plus que comme historique de sa décision.
    assert ANCIENNE not in claude and ANCIENNE not in _bloc_git_spec(spec)
    assert "push seulement sur accord" not in claude + spec


def test_le_reste_de_la_regle_est_garde():
    claude = (RACINE / "CLAUDE.md").read_text(encoding="utf-8")
    assert "`git add <chemins>` explicites, jamais `git add -A`, jamais `--force`" in claude
    assert "Sans dépôt distant : ni pull ni push" in claude
    assert "lancer `/delta` vaut accord de push sur les seuls chemins de l'agent" in claude
    spec = (RACINE / "SPEC.md").read_text(encoding="utf-8")
    assert "lancer `/delta` ou le prompt Codex vaut accord de push, sur les seuls chemins de l'agent" in _bloc_git_spec(spec)
    regles = (RACINE / "REGLES.md").read_text(encoding="utf-8")
    assert "**Jamais de `--force`**, jamais de réécriture d'historique." in regles
    assert "Ne pas pousser si `scripts/valider.py` échoue." in regles
