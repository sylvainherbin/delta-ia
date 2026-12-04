"""Règle `identifiants-locaux` : ce qu'aucune donnée publiée ne porte (décision du 04/12/2026, voie a).

Une seule règle, partagée par la garde (`valider.py`), le masquage à l'écriture (`catalogue.ecrire`,
`scripts/masquer_identifiants.py`), les gardes d'entrée (`catalogue.appliquer_commentaires`) et `reglages_pont.py` :

1. **chemin personnel** : un dossier personnel (`/home/<x>`, `/Users/<x>`, `C:\\Users\\<x>`, aussi encodé dans une URL :
   `%2Fhome%2F<x>`), hors noms d'exemple de la documentation publique (`/Users/me`, `/home/runner`…). Masqué en `~`.
2. **jeton local** : un jeton formé sur le nom d'utilisateur local, lu à l'exécution (nom du HOME et compte courant),
   en mot entier, casse ignorée :
   - suivi d'un tiret, c'est un **nom de machine** ou de session (`<utilisateur>-<suffixe>`, `<a>-<utilisateur>-<b>`) :
     le préfixe `<utilisateur>-` devient `session-`, qui nomme le rôle (`session-mint`, la session de gestion de la machine) ;
   - seul, c'est un **nom d'utilisateur** : il devient `utilisateur`.
   La borne de mot est `[A-Za-z0-9_]` : un nom qui contient l'utilisateur sans en être un jeton entier (le compte public
   propriétaire du dépôt, ses URL) n'est jamais pris.

Aucun nom de machine, de session ou d'utilisateur n'est écrit ici : ils sont lus à l'exécution. Un compte générique
(CI : `runner`) ou un nom d'exemple n'est pas un utilisateur local : en CI, seule la première partie s'applique.
"""

from __future__ import annotations

import getpass
import re
from pathlib import Path
from urllib.parse import unquote

REGLE = "identifiants-locaux"

RE_DOSSIER_PERSONNEL = re.compile(r"(?:/home/|/Users/|[A-Za-z]:\\+Users\\+)([A-Za-z0-9_][\w.-]*)")
RE_DOSSIER_ENCODE = re.compile(r"%2F(?:home|Users)%2F([A-Za-z0-9_][\w.-]*?)(?=%2F|[^\w.-]|$)", re.I)  # dans une URL
# Noms d'exemple de la documentation publique (`/Users/me/.codex`, `/Users/my-project/src`) : pas le dossier d'une personne.
RE_NOM_EXEMPLE = re.compile(r"(?:me|you|user|username|name|example|alice|bob|jane|john|runner|(?:my|your)-[\w.-]*)", re.I)
# Comptes système ou d'intégration continue : leur nom est un mot courant de la documentation, pas une personne.
COMPTES_GENERIQUES = {"root", "admin", "ubuntu", "debian", "runner", "vscode", "codespace", "node", "app", "build", "ci"}
# Mots du masquage : jamais pris pour un utilisateur local, sans quoi le masquage ne serait pas idempotent.
MOTS_DU_MASQUAGE = {"session", "utilisateur"}
BORNE = "A-Za-z0-9_"

CHEMIN_PERSONNEL = "chemin personnel"
NOM_DE_MACHINE = "nom de machine"
NOM_D_UTILISATEUR = "nom d'utilisateur"


def est_nom_local(nom: str | None) -> bool:
    """Vrai si `nom` peut désigner l'utilisateur de cette machine : trois caractères au moins, ni compte générique, ni nom
    d'exemple, ni mot du masquage."""
    return (bool(nom) and len(nom) >= 3 and nom.lower() not in COMPTES_GENERIQUES | MOTS_DU_MASQUAGE
            and not RE_NOM_EXEMPLE.fullmatch(nom) and re.fullmatch(rf"[{BORNE}.-]+", nom) is not None)


def _compte_courant() -> str | None:
    try:
        return getpass.getuser()
    except (KeyError, OSError):  # aucun compte lisible (conteneur sans passwd ni LOGNAME)
        return None


def utilisateurs_locaux(home: Path | None = None, compte: str | None = None) -> tuple[str, ...]:
    """Noms d'utilisateur locaux, lus à l'exécution : nom du HOME et compte courant (`LOGNAME`, `USER`, puis passwd)."""
    noms = {(home or Path.home()).name, compte if compte is not None else _compte_courant()}
    return tuple(sorted(n for n in noms if est_nom_local(n)))


def _noms(utilisateurs) -> tuple[str, ...]:
    if utilisateurs is None:
        return utilisateurs_locaux()
    if isinstance(utilisateurs, str):
        utilisateurs = (utilisateurs,)
    return tuple(n for n in utilisateurs if est_nom_local(n))


def re_jeton(utilisateurs) -> re.Pattern | None:
    """Jeton local en mot entier ; groupe `tiret` présent pour un nom de machine ou de session. None sans utilisateur."""
    noms = _noms(utilisateurs)
    if not noms:
        return None
    alternatives = "|".join(re.escape(n) for n in sorted(noms, key=len, reverse=True))
    return re.compile(rf"(?<![{BORNE}])(?:{alternatives})(?![{BORNE}])(?P<tiret>-(?=[{BORNE}]))?", re.I)


def chemin_personnel(texte: str) -> str | None:
    """Premier chemin de dossier personnel de `texte`, hors noms d'exemple, ou None. Un chemin encodé dans une URL
    (`path=%2Fhome%2F<nom>`) est lu décodé : l'encodage ne le rend pas anonyme."""
    for t in (texte, unquote(texte)) if "%" in texte else (texte,):
        trouve = next((m.group(0) for m in RE_DOSSIER_PERSONNEL.finditer(t) if not RE_NOM_EXEMPLE.fullmatch(m.group(1))), None)
        if trouve:
            return trouve
    return None


def jeton_local(texte: str, utilisateurs=None) -> str | None:
    """Nature du premier jeton local de `texte` (`nom de machine` ou `nom d'utilisateur`), sans le recopier, ou None."""
    regex = re_jeton(utilisateurs)
    m = regex.search(texte) if regex else None
    if not m:
        return None
    return NOM_DE_MACHINE if m.group("tiret") else NOM_D_UTILISATEUR


def motifs(texte: str, utilisateurs=None) -> list[str]:
    """Motifs de la règle que porte `texte`, dans l'ordre chemin puis jeton ; jamais l'identifiant lui-même."""
    trouves = [CHEMIN_PERSONNEL] if chemin_personnel(texte) else []
    if (jeton := jeton_local(texte, utilisateurs)):
        trouves.append(jeton)
    return trouves


def role_du_jeton(m: re.Match) -> str:
    mot = "session-" if m.group("tiret") else "utilisateur"
    return mot.upper() if m.group(0).isupper() else mot


def masquer_texte(texte: str, utilisateurs=None) -> str:
    """`texte` où chaque chemin personnel devient `~` et chaque jeton local son rôle (`session-…`, `utilisateur`). Les
    remplacements ne portent ni guillemet ni barre oblique inverse : un texte JSON reste du JSON valide."""
    garder = lambda m: m.group(0) if RE_NOM_EXEMPLE.fullmatch(m.group(1)) else "~"  # noqa: E731
    texte = RE_DOSSIER_ENCODE.sub(garder, RE_DOSSIER_PERSONNEL.sub(garder, texte))
    regex = re_jeton(utilisateurs)
    return regex.sub(role_du_jeton, texte) if regex else texte


def masquer_valeur(valeur, utilisateurs=None):
    """`valeur` (texte, liste ou objet, clés comprises) masquée par `masquer_texte`."""
    noms = _noms(utilisateurs)
    if isinstance(valeur, str):
        return masquer_texte(valeur, noms)
    if isinstance(valeur, list):
        return [masquer_valeur(v, noms) for v in valeur]
    if isinstance(valeur, dict):
        return {masquer_texte(k, noms) if isinstance(k, str) else k: masquer_valeur(v, noms) for k, v in valeur.items()}
    return valeur
