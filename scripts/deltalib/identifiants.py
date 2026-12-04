"""Règle `identifiants-locaux` : ce qu'aucune donnée publiée ne porte (décision du 04/12/2026, voie a).

Une seule règle, partagée par la garde (`valider.py`, sur tous les fichiers suivis), le masquage à l'écriture
(`ecrire_masque`, seule voie d'écriture d'une donnée publiée ; `scripts/masquer_identifiants.py`), les gardes d'entrée
(`catalogue.appliquer_commentaires`) et `reglages_pont.py` :

1. **chemin personnel** : un dossier personnel (`/home/<x>`, `/Users/<x>`, `C:\\Users\\<x>`), hors noms d'exemple de la
   documentation publique (`/Users/me`, `/home/runner`…). Masqué en `~`.
2. **jeton local** : un jeton formé sur le nom d'utilisateur local, lu à l'exécution (nom du HOME et compte courant),
   en mot entier, casse ignorée :
   - suivi d'un tiret, c'est un **nom de machine** ou de session (`<utilisateur>-<suffixe>`, `<a>-<utilisateur>-<b>`) :
     le préfixe `<utilisateur>-` devient `session-`, qui nomme le rôle (`session-mint`, la session de gestion de la machine) ;
   - seul, c'est un **nom d'utilisateur** : il devient `utilisateur`.
   La borne de mot est `[A-Za-z0-9_]` : un nom qui contient l'utilisateur sans en être un jeton entier (le compte public
   propriétaire du dépôt, ses URL) n'est jamais pris.
3. **adresse IP privée** : une IPv4 des plages privées (10/8, 172.16/12, 192.168/16), partagée (CGNAT, 100.64/10) ou de
   lien local (169.254/16). Masquée en `adresse-privee`. Restent admises la boucle locale (127/8), les plages de
   documentation (192.0.2/24, 198.51.100/24, 203.0.113/24) et une adresse de réseau citée comme plage (`x.x.x.0`, avec ou
   sans `/n`).
4. **numéro de mission** (`m-` et 12 chiffres hexadécimaux), dans un fichier servi sous `docs/` seulement (`servi=True`).

Normalisation commune à la garde et au masquage (`formes`) : un texte est lu tel quel puis décodé (`%XX`) jusqu'à
stabilité, en `DECODAGES_MAX` passes au plus. Un chemin `%252Fhome%252F<x>` ou un jeton collé à une séquence (`%3D<x>`)
n'est pas rendu anonyme par l'encodage.

Aucun nom de machine, de session ou d'utilisateur n'est écrit ici : ils sont lus à l'exécution. Un compte générique
(CI : `runner`) ou un nom d'exemple n'est pas un utilisateur local : en CI, seules les parties 1, 3 et 4 s'appliquent.
"""

from __future__ import annotations

import getpass
import ipaddress
import json
import os
import re
from pathlib import Path
from urllib.parse import quote, unquote

REGLE = "identifiants-locaux"

RE_DOSSIER_PERSONNEL = re.compile(r"(?:/home/|/Users/|[A-Za-z]:\\+Users\\+)([A-Za-z0-9_][\w.-]*)")
# Noms d'exemple de la documentation publique (`/Users/me/.codex`, `/Users/my-project/src`) : pas le dossier d'une personne.
RE_NOM_EXEMPLE = re.compile(r"(?:me|you|user|username|name|example|alice|bob|jane|john|runner|(?:my|your)-[\w.-]*)", re.I)
# Comptes système ou d'intégration continue : leur nom est un mot courant de la documentation, pas une personne.
COMPTES_GENERIQUES = {"root", "admin", "ubuntu", "debian", "runner", "vscode", "codespace", "node", "app", "build", "ci"}
# Mots du masquage : jamais pris pour un utilisateur local, sans quoi le masquage ne serait pas idempotent.
MOTS_DU_MASQUAGE = {"session", "utilisateur"}
BORNE = "A-Za-z0-9_"

# Passes de décodage `%XX` au plus : `%2F` (1), `%252F` (2), `%25252F` (3). Au-delà, le texte n'est plus décodé.
DECODAGES_MAX = 3
# Suite de caractères sans espace ni délimiteur (guillemets, chevrons, barre oblique inverse) ; celle qui porte une séquence
# `%XX` et un motif est décodée, masquée puis réencodée d'un seul niveau. Le remplacement reste dans sa chaîne JSON.
RE_SUITE = re.compile(r"[^\s\"'`<>\\]+")
RE_ECHAPPEMENT = re.compile(r"%[0-9A-Fa-f]{2}")
SURS_URL = "/:?&=#@!$()*+,;~-._"  # restent lisibles après réencodage

RE_IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?!\.?\d)")
RESEAUX_PRIVES = tuple(ipaddress.IPv4Network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",  # privées (RFC 1918)
    "100.64.0.0/10",                                  # partagées, CGNAT (RFC 6598)
    "169.254.0.0/16",                                 # lien local (RFC 3927)
))
MASQUE_ADRESSE = "adresse-privee"

RE_NUMERO_MISSION = re.compile(r"(?<![A-Za-z0-9_-])m-[0-9a-f]{12}(?![A-Za-z0-9_])")

CHEMIN_PERSONNEL = "chemin personnel"
NOM_DE_MACHINE = "nom de machine"
NOM_D_UTILISATEUR = "nom d'utilisateur"
ADRESSE_PRIVEE = "adresse IP privée"
NUMERO_DE_MISSION = "numéro de mission"

# Exemptions de la garde, fichier suivi par fichier suivi, avec leur motif : seuls les témoins de la règle elle-même. Aucun
# dossier entier n'est exempté ; les autres fixtures construisent leurs valeurs depuis l'utilisateur injecté ou utilisent
# les noms d'exemple et les plages de documentation que la règle admet déjà.
EXEMPTIONS: dict[str, dict[str, str]] = {
    "tests/test_identifiants_publies.py": {
        ADRESSE_PRIVEE: "témoins de refus de la règle : une adresse par plage refusée (privée, CGNAT, lien local)",
    },
    "tests/test_securite_http.py": {
        ADRESSE_PRIVEE: "témoins de refus de la garde SSRF (deltalib.http.Client) : une requête sortante vers une adresse "
                        "privée ou de lien local doit être refusée ; adresses de plage, aucune machine réelle",
    },
}


def exempte(fichier: str, motif: str) -> bool:
    """Vrai si `fichier` (chemin relatif au dépôt) est exempté de `motif` par `EXEMPTIONS`."""
    return motif in EXEMPTIONS.get(fichier, {})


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


def formes(texte: str) -> tuple[str, ...]:
    """`texte` puis ses décodages `%XX` successifs, jusqu'à stabilité et en `DECODAGES_MAX` passes au plus. Normalisation
    commune à la garde (`motifs`) et au masquage (`masquer_texte`)."""
    vues = [texte]
    while "%" in vues[-1] and len(vues) <= DECODAGES_MAX:
        suivant = unquote(vues[-1])
        if suivant == vues[-1]:
            break
        vues.append(suivant)
    return tuple(vues)


def re_jeton(utilisateurs) -> re.Pattern | None:
    """Jeton local en mot entier ; groupe `tiret` présent pour un nom de machine ou de session. None sans utilisateur."""
    noms = _noms(utilisateurs)
    if not noms:
        return None
    alternatives = "|".join(re.escape(n) for n in sorted(noms, key=len, reverse=True))
    return re.compile(rf"(?<![{BORNE}])(?:{alternatives})(?![{BORNE}])(?P<tiret>-(?=[{BORNE}]))?", re.I)


def _chemin_clair(texte: str) -> str | None:
    return next((m.group(0) for m in RE_DOSSIER_PERSONNEL.finditer(texte) if not RE_NOM_EXEMPLE.fullmatch(m.group(1))), None)


def _est_privee(adresse: str) -> bool:
    try:
        ip = ipaddress.IPv4Address(adresse)
    except ValueError:  # octet hors bornes ou zéro de tête : pas une adresse
        return False
    if ip.packed[-1] == 0:  # adresse de réseau citée comme plage (x.x.x.0, avec ou sans /n)
        return False
    return any(ip in r for r in RESEAUX_PRIVES)


def chemin_personnel(texte: str) -> str | None:
    """Premier chemin de dossier personnel de `texte` ou de ses formes décodées, hors noms d'exemple, ou None."""
    return next((c for t in formes(texte) if (c := _chemin_clair(t))), None)


def jeton_local(texte: str, utilisateurs=None) -> str | None:
    """Nature du premier jeton local de `texte` ou de ses formes décodées (`nom de machine` ou `nom d'utilisateur`), sans le
    recopier, ou None."""
    regex = re_jeton(utilisateurs)
    if regex is None:
        return None
    for t in formes(texte):
        if (m := regex.search(t)):
            return NOM_DE_MACHINE if m.group("tiret") else NOM_D_UTILISATEUR
    return None


def adresse_privee(texte: str) -> bool:
    """Vrai si `texte` ou une de ses formes décodées porte une IPv4 privée, partagée ou de lien local."""
    return any(_est_privee(m.group(0)) for t in formes(texte) for m in RE_IPV4.finditer(t))


def numero_de_mission(texte: str) -> bool:
    return any(RE_NUMERO_MISSION.search(t) for t in formes(texte))


def motifs(texte: str, utilisateurs=None, *, servi: bool = False) -> list[str]:
    """Motifs de la règle que porte `texte`, dans l'ordre chemin, jeton, adresse, mission ; jamais l'identifiant lui-même.
    `servi` : le texte vient d'un fichier servi sous `docs/` (les numéros de mission n'y sont pas admis)."""
    trouves = [CHEMIN_PERSONNEL] if chemin_personnel(texte) else []
    if (jeton := jeton_local(texte, utilisateurs)):
        trouves.append(jeton)
    if adresse_privee(texte):
        trouves.append(ADRESSE_PRIVEE)
    if servi and numero_de_mission(texte):
        trouves.append(NUMERO_DE_MISSION)
    return trouves


def role_du_jeton(m: re.Match) -> str:
    mot = "session-" if m.group("tiret") else "utilisateur"
    return mot.upper() if m.group(0).isupper() else mot


def _masquer_clair(texte: str, regex: re.Pattern | None, adresses: bool) -> str:
    garder = lambda m: m.group(0) if RE_NOM_EXEMPLE.fullmatch(m.group(1)) else "~"  # noqa: E731
    texte = RE_DOSSIER_PERSONNEL.sub(garder, texte)
    if adresses:
        texte = RE_IPV4.sub(lambda m: MASQUE_ADRESSE if _est_privee(m.group(0)) else m.group(0), texte)
    return regex.sub(role_du_jeton, texte) if regex else texte


def _porte(texte: str, regex: re.Pattern | None, adresses: bool) -> bool:
    return any(_chemin_clair(t) or (regex and regex.search(t))
               or (adresses and any(_est_privee(m.group(0)) for m in RE_IPV4.finditer(t))) for t in formes(texte))


def masquer_texte(texte: str, utilisateurs=None, *, adresses: bool = True) -> str:
    """`texte` où chaque chemin personnel devient `~`, chaque jeton local son rôle (`session-…`, `utilisateur`) et chaque
    adresse privée `adresse-privee`, y compris sous un encodage `%XX` (même normalisation que la garde : `formes`). Une
    suite encodée qui porte un motif est décodée, masquée puis réencodée d'un seul niveau ; les remplacements ne portent ni
    guillemet ni barre oblique inverse : un texte JSON reste du JSON valide. `adresses=False` : chemins et jetons seuls."""
    regex = re_jeton(utilisateurs)

    def sequence(m: re.Match) -> str:
        brut = m.group(0)
        if not RE_ECHAPPEMENT.search(brut) or not _porte(brut, regex, adresses):
            return brut
        return quote(_masquer_clair(formes(brut)[-1], regex, adresses), safe=SURS_URL)

    if "%" in texte:
        texte = RE_SUITE.sub(sequence, texte)
    return _masquer_clair(texte, regex, adresses)


def masquer_valeur(valeur, utilisateurs=None):
    """Copie de `valeur` (texte, liste ou objet, clés comprises) masquée par `masquer_texte` ; `valeur` n'est pas modifiée."""
    noms = _noms(utilisateurs)
    if isinstance(valeur, str):
        return masquer_texte(valeur, noms)
    if isinstance(valeur, list):
        return [masquer_valeur(v, noms) for v in valeur]
    if isinstance(valeur, dict):
        return {masquer_texte(k, noms) if isinstance(k, str) else k: masquer_valeur(v, noms) for k, v in valeur.items()}
    return valeur


def ecrire_masque(chemin: Path, texte: str, utilisateurs=None) -> str:
    """Seule voie d'écriture d'une donnée publiée : le texte déjà sérialisé est masqué (`masquer_texte`), puis écrit
    atomiquement (`<nom>.tmp`, puis remplacement ; le mode d'un fichier existant est conservé). Rien de l'appelant n'est
    modifié ni réaffecté : seule la copie écrite est masquée. Renvoie le texte écrit."""
    contenu = masquer_texte(texte, utilisateurs)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name(chemin.name + ".tmp")
    tmp.write_text(contenu, encoding="utf-8")
    if chemin.exists():
        os.chmod(tmp, chemin.stat().st_mode & 0o7777)
    tmp.replace(chemin)
    return contenu


def ecrire_json_masque(chemin: Path, valeur, utilisateurs=None, **options) -> str:
    """`valeur` sérialisée par `json.dumps(valeur, **options)` (défaut `ensure_ascii=False`), plus un saut de ligne, puis
    écrite par `ecrire_masque`."""
    options.setdefault("ensure_ascii", False)
    return ecrire_masque(chemin, json.dumps(valeur, **options) + "\n", utilisateurs)
