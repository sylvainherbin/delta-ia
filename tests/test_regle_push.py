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


# L'ancienne garde « un seul push, après les tests et `valider.py` » (CLAUDE.md et SPEC §6, D9) portait sur le push du
# développeur, que D132 retire. La règle qu'elle protégeait, aucun push sans validation, est écrite aujourd'hui dans
# REGLES §6 et l'étape 5 de SPEC §5, et D129 (SPEC, 15/10/2026) la précise pour le mode automatique : un push par lot,
# seulement après sa validation et son commit, avant le lot suivant.
PUSH_APRES_VALIDATION = "Ne pas pousser si `scripts/valider.py` échoue."
PUSH_PAR_LOT = ("En mode automatique (D70, D129), chaque lot validé et commité est poussé et journalisé avant le lot "
                "suivant ; une erreur ultérieure ne laisse pas un commit valide local (sauf échec du push lui-même, à signaler).")
SPEC_ETAPE_VALIDER = "Ne pas pousser s'il échoue."
D129_POUSSE = ("(4) Chaque lot validé et commité est poussé et journalisé avant toute commande du lot suivant "
               "(exception matérielle : échec du push, à signaler)")


def _section(texte: str, debut: str, fin: str) -> str:
    i = texte.index(debut)
    return texte[i:texte.index(fin, i)]


def test_push_seulement_apres_validation():
    regles = _section((RACINE / "REGLES.md").read_text(encoding="utf-8"), "## 6. Git", "## 7.")
    spec = (RACINE / "SPEC.md").read_text(encoding="utf-8")
    assert regles.count(PUSH_APRES_VALIDATION + " " + PUSH_PAR_LOT) == 1, "REGLES §6 : push après valider.py, par lot (D129)"
    etape = next(l for l in spec.splitlines() if l.startswith("5. `python scripts/valider.py"))
    assert etape.endswith(SPEC_ETAPE_VALIDER), "SPEC §5 étape 5 : pas de push si valider.py échoue"
    d129 = next(l for l in spec.splitlines() if l.startswith("| D129 |"))
    assert d129.count(D129_POUSSE) == 1, "D129 (4) : push par lot validé et commité"
