"""Résolution unique de Node pour la suite (CI remise au vert, 04/12/2026).

Ordre : la variable DELTA_NODE (chemin d'un exécutable), puis `node` du PATH. Aucun chemin de machine n'est essayé
(ni ~/.nvm, ni un dossier de version). Node absent : échec nommé NodeIntrouvable, jamais un saut de test.
En CI, le workflow installe la version déclarée par mcp/package.json dans `devEngines.runtime` (version de
l'outillage de test, lue par setup-node avant `engines.node`, qui borne le déploiement) et la place dans le PATH.
Sur une machine où node est hors du PATH, le lanceur exporte DELTA_NODE ou ajoute le dossier de node au PATH.
Les scripts mcp/preuve-p15*.sh appliquent la même règle.
"""

import os
import shutil

VARIABLE = "DELTA_NODE"


class NodeIntrouvable(AssertionError):
    """Node absent : la suite échoue nommément au lieu de sauter les tests qui en dépendent."""


def noeud() -> str:
    explicite = os.environ.get(VARIABLE)
    if explicite:
        if os.path.isfile(explicite) and os.access(explicite, os.X_OK):
            return explicite
        raise NodeIntrouvable(f"{VARIABLE} ne désigne pas un exécutable : {explicite}")
    trouve = shutil.which("node")
    if not trouve:
        raise NodeIntrouvable(f"node introuvable : définir {VARIABLE} ou placer node dans le PATH")
    return trouve
