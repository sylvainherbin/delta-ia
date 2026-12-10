"""Règle `identifiants-locaux` : ce qu'aucune donnée publiée ne porte (décision du 04/12/2026, voie a).

Une seule règle, partagée par la garde (`valider.py`, sur tous les fichiers suivis), le masquage à l'écriture
(`ecrire_masque`, seule voie d'écriture d'une donnée publiée ; `scripts/masquer_identifiants.py`), les gardes d'entrée
(`catalogue.appliquer_commentaires`) et `reglages_pont.py` :

1. **chemin de dossier personnel** (`/home/<x>`, `/Users/<x>`, `C:\\Users\\<x>`) : masqué en `~` pour un nom réel.
   Pour un nom d'exemple de la documentation, le préfixe devient `<dossier-personnel>` et le nom est conservé.
   Les préfixes à pointillés sont ramenés au même gabarit. La garde des lots exige cette neutralisation dans les
   fichiers servis, en plus du contrôle des données personnelles.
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
   Masqué en `mission interne`.

Normalisation commune à la garde et au masquage (`formes`) : un texte est lu tel quel puis décodé (`%XX`) jusqu'à
stabilité, en `DECODAGES_MAX` passes au plus. Un chemin `%252Fhome%252F<x>` ou un jeton collé à une séquence (`%3D<x>`)
n'est pas rendu anonyme par l'encodage.

Fichiers JSON (`.json`, `.jsonl`) : la règle s'applique à chaque chaîne DÉCODÉE, clés comprises (`motifs_json`,
`masquer_json`, `masquer_valeur`), pas seulement au texte sérialisé, où l'échappement (`\\n`, `\\t`, `\\r`) colle une lettre
au jeton ou au numéro et lui fait perdre sa borne de mot. Une donnée publiée s'écrit masquée sur une copie de ses valeurs,
avant sérialisation (`ecrire_json_masque`). La garde, le compte et le masquage découpent un JSON de la même façon
(`lignes`, sur `"\\n"` seulement) et jugent « servi » par la même définition (`servi_par`).

Aucun nom de machine, de session ou d'utilisateur n'est écrit ici : ils sont lus à l'exécution. Un compte générique
(CI : `runner`) ou un nom d'exemple n'est pas un utilisateur local : en CI, seules les parties 1, 3 et 4 s'appliquent.
"""

from __future__ import annotations

import codecs
import getpass
import io
import ipaddress
import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import quote, unquote

REGLE = "identifiants-locaux"

RE_DOSSIER_PERSONNEL = re.compile(r"(?:/home/|/Users/|[A-Za-z]:\\+Users\\+)([A-Za-z0-9_][\w.-]*)")
# Motif de la garde des lots, discipline/src/delta/portabilite/monde_know.py:22. Les dépôts sont indépendants.
_RACINE_CHEMIN_LOT = r"(?P<racine>[/]home/|/Users/|(?i:[A-Z]:\\+Users\\+))"
RE_CHEMIN_LOT = re.compile(_RACINE_CHEMIN_LOT + r"(?P<nom>[\w][\w.-]*)")
RE_DOSSIER_A_MASQUER = re.compile(_RACINE_CHEMIN_LOT + r"(?P<nom>[\w][\w.-]*|\.\.\.(?![\w.-]))")
# Noms d'exemple de la documentation publique : le masquage conserve leur sens.
RE_NOM_EXEMPLE = re.compile(r"(?:me|you|user|username|name|example|alice|bob|jane|john|runner|(?:my|your)-[\w.-]*)", re.I)
GABARIT_DOSSIER = "<dossier-personnel>"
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
MASQUE_MISSION = "mission interne"

SUFFIXES_JSON = (".json", ".jsonl")
RE_CHAINE_JSON = re.compile(r'"(?:[^"\\\n]|\\.)*"')  # littéral de chaîne JSON, sur une ligne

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


def refus_des_lots(contenu: bytes, fichier: str) -> Iterator[tuple[str, str]]:
    """Diagnostics sur les lignes physiques, avec le décodage de discipline/src/delta/portabilite/lot.py:284-300."""
    debut = contenu[:8192]
    if debut.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        encodage = "utf-32"
    elif debut.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encodage = "utf-16"
    elif b"\x00" in debut:
        return
    else:
        encodage = "utf-8-sig"
    fichier = RE_CHEMIN_LOT.sub(r"\g<racine><utilisateur>", fichier)
    texte = io.StringIO(contenu.decode(encodage, errors="replace"), newline=None)
    for numero, ligne in enumerate(texte, 1):
        if (m := RE_CHEMIN_LOT.search(ligne)):
            yield f"{fichier}:{numero}", f"chemin personnel refusé par la garde des lots (motif {m['racine']}<utilisateur>)"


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


def motifs(texte: str, utilisateurs=None, *, servi: bool = False, exemples: bool = False) -> list[str]:
    """Motifs de la règle que porte `texte`, dans l'ordre chemin, jeton, adresse, mission ; jamais l'identifiant lui-même.
    `servi` : le texte vient d'un fichier servi sous `docs/` (les numéros de mission n'y sont pas admis).
    `exemples` : le compte avant masquage inclut les chemins d'exemple à neutraliser."""
    chemin = (any(RE_DOSSIER_A_MASQUER.search(t) for t in formes(texte)) if exemples else chemin_personnel(texte))
    trouves = [CHEMIN_PERSONNEL] if chemin else []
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


def _remplacement_dossier(m: re.Match) -> tuple[int, int, str]:
    if m["nom"] == "...":
        return m.start(), m.end(), GABARIT_DOSSIER
    if RE_NOM_EXEMPLE.fullmatch(m["nom"]):
        # Garder le séparateur et laisser les autres motifs contrôler le nom d'exemple et le suffixe.
        fin = m.start() + len(m["racine"].rstrip("/\\"))
        return m.start(), fin, GABARIT_DOSSIER
    return m.start(), m.end(), "~"


def _remplacements(texte: str, regex: re.Pattern | None, adresses: bool, servi: bool = False) -> list[tuple]:
    """Remplacements de la règle dans `texte`, triés et sans recouvrement : (début, fin, remplaçant). Ordre de priorité :
    chemin personnel, adresse privée, numéro de mission (`servi`), jeton local ; un motif inclus dans un autre déjà pris
    (le jeton d'un chemin personnel) disparaît avec lui."""
    trouves = [_remplacement_dossier(m) for m in RE_DOSSIER_A_MASQUER.finditer(texte)
               if not RE_NOM_EXEMPLE.fullmatch(m["nom"])]
    if adresses:
        trouves += [(m.start(), m.end(), MASQUE_ADRESSE) for m in RE_IPV4.finditer(texte) if _est_privee(m.group(0))]
    if servi:
        trouves += [(m.start(), m.end(), MASQUE_MISSION) for m in RE_NUMERO_MISSION.finditer(texte)]
    if regex:
        trouves += [(m.start(), m.end(), role_du_jeton(m)) for m in regex.finditer(texte)]
    pris: list[tuple] = []
    for r in trouves:
        if all(r[1] <= a or b <= r[0] for a, b, _ in pris):
            pris.append(r)
    return sorted(pris)


def _appliquer(texte: str, remplacements, encoder=None) -> str:
    """`texte` où chaque intervalle (début, fin) devient son remplaçant (passé par `encoder` s'il est donné)."""
    morceaux, pos = [], 0
    for debut, fin, rempl in remplacements:
        morceaux += [texte[pos:debut], encoder(rempl) if encoder else rempl]
        pos = fin
    return "".join(morceaux) + texte[pos:]


def _masquer_clair(texte: str, regex: re.Pattern | None, adresses: bool, servi: bool = False) -> str:
    return _appliquer(texte, _remplacements(texte, regex, adresses, servi))


def _octets_decodes(octets: bytes) -> list[tuple[str, int, int]]:
    """Décodage UTF-8 de `octets` en `replace` (celui de `unquote`), caractère par caractère, avec l'intervalle d'octets
    [début, fin) qui le produit : un caractère valide, ses propres octets ; un U+FFFD, la plage que le décodeur remplace
    (`UnicodeDecodeError.start`, `.end`), y compris un octet de tête resté en attente en fin de suite. Chaque intervalle est
    donc non vide. Un décodeur incrémental ne le dit pas : il rend le U+FFFD d'un octet de tête invalide à l'arrivée de
    l'octet suivant, et celui de l'octet en attente final sans aucun octet neuf (`%C3%de` : `(i, i)`)."""
    res: list[tuple[str, int, int]] = []
    pos = 0
    while pos < len(octets):
        try:
            valide, erreur = octets[pos:].decode("utf-8"), None
        except UnicodeDecodeError as exc:
            valide, erreur = octets[pos:pos + exc.start].decode("utf-8"), (pos + exc.start, pos + exc.end)
        for c in valide:
            fin = pos + len(c.encode("utf-8"))
            res.append((c, pos, fin))
            pos = fin
        if erreur is None:
            break
        res.append(("�", *erreur))
        pos = erreur[1]
    return res


def _decoder_avec_carte(texte: str) -> tuple[str, list[tuple[int, int]]]:
    """Un niveau de `unquote` (UTF-8, `replace`) et, pour chaque caractère décodé, l'intervalle [début, fin) de `texte`
    dont il provient (`%C3%A9` → `é` : les six caractères ; `%C3%de` → deux U+FFFD : `%C3`, puis `%de`). Une suite de
    `%XX` est décodée d'un bloc (`_octets_decodes`), comme le fait `unquote`."""
    sortie: list[str] = []
    carte: list[tuple[int, int]] = []
    i, n = 0, len(texte)
    while i < n:
        if not RE_ECHAPPEMENT.match(texte, i):
            sortie.append(texte[i])
            carte.append((i, i + 1))
            i += 1
            continue
        debut, octets = i, bytearray()
        while RE_ECHAPPEMENT.match(texte, i):
            octets.append(int(texte[i + 1:i + 3], 16))
            i += 3
        for c, a, b in _octets_decodes(bytes(octets)):  # l'octet k de la suite : texte[debut + 3k : debut + 3k + 3]
            sortie.append(c)
            carte.append((debut + 3 * a, debut + 3 * b))
    return "".join(sortie), carte


class MasquageIncomplet(ValueError):
    """Une suite encodée porte encore un motif de la règle après `len(suite) + 1` passes de remplacement : elle n'est
    jamais rendue en clair."""


class DecodageIncoherent(MasquageIncomplet):
    """Le décodage pas à pas d'une suite encodée ne rend pas exactement `unquote`, ou laisse un caractère sans origine
    (intervalle vide ou hors de la suite) : le remplacement ne saurait où porter. La suite n'est jamais rendue en clair, et
    l'erreur est nommée (jamais un `IndexError`)."""


def _vues_et_origines(brut: str) -> list[tuple[str, list[tuple[int, int]]]]:
    """Chaque forme de `brut` (`formes`, comme la garde), avec, pour chacun de ses caractères, l'intervalle [début, fin)
    de `brut` dont il provient (niveau 0 : le caractère lui-même). Une carte incohérente lève `DecodageIncoherent`."""
    vues = formes(brut)
    origine = [(i, i + 1) for i in range(len(brut))]
    res = [(vues[0], origine)]
    for courant, suivant in zip(vues, vues[1:]):
        decode, carte = _decoder_avec_carte(courant)
        # le décodage pas à pas doit rendre exactement `unquote`, et chaque caractère une origine non vide dans `courant`
        if decode != suivant or len(carte) != len(decode) or any(not 0 <= a < b <= len(courant) for a, b in carte):
            raise DecodageIncoherent(f"règle {REGLE} : décodage %XX pas à pas incohérent ; la suite n'est pas rendue")
        origine = [(origine[a][0], origine[b - 1][1]) for a, b in carte]
        res.append((suivant, origine))
    return res


def _encoder(rempl: str, niveau: int) -> str:
    for _ in range(niveau):
        rempl = quote(rempl, safe=SURS_URL)
    return rempl


def _masquer_encode(brut: str, regex: re.Pattern | None, adresses: bool, servi: bool) -> str:
    """K5 et R3 : `brut` (suite encodée `%XX`) masqué à son propre niveau d'encodage, sur CHAQUE forme que lit la garde.
    Pour chaque niveau de décodage (`formes`), du plus profond au texte d'origine, chaque motif trouvé à ce niveau est
    remplacé dans `brut` lui-même, sur les caractères encodés dont il provient, par son remplaçant encodé à ce niveau ; un
    motif dont les caractères sont déjà pris à un niveau plus profond (le même motif, vu à plusieurs niveaux) n'est remplacé
    qu'une fois. Le reste de `brut` est gardé octet pour octet (`%2Fhome%2F<x>%2Frepo` → `~%2Frepo`).
    Un motif vu à un niveau et détruit au suivant (un nom qui commence par deux chiffres hexadécimaux, derrière un `%`
    décodé : `%25<nom>`) est donc remplacé au niveau où il se lit. Le remplacement est repris jusqu'à ce qu'aucune forme ne
    porte de motif (un motif recouvert par un autre se traite à la passe suivante), en `len(brut) + 1` passes au plus ;
    au-delà, `MasquageIncomplet`, jamais un rendu en clair."""
    for _ in range(len(brut) + 1):
        remplacements: list[tuple[int, int, str]] = []
        for niveau, (vue, origine) in reversed(list(enumerate(_vues_et_origines(brut)))):
            for a, b, rempl in _remplacements(vue, regex, adresses, servi):
                debut, fin = origine[a][0], origine[b - 1][1]
                if all(fin <= x or y <= debut for x, y, _ in remplacements):
                    remplacements.append((debut, fin, _encoder(rempl, niveau)))
        if not remplacements:
            return brut
        brut = _appliquer(brut, sorted(remplacements))
    raise MasquageIncomplet(f"règle {REGLE} : une suite encodée porte encore un motif après masquage")


def _porte(texte: str, regex: re.Pattern | None, adresses: bool, servi: bool = False) -> bool:
    return any(RE_DOSSIER_A_MASQUER.search(t) or (regex and regex.search(t))
               or (adresses and any(_est_privee(m.group(0)) for m in RE_IPV4.finditer(t)))
               or (servi and RE_NUMERO_MISSION.search(t)) for t in formes(texte))


def masquer_texte(texte: str, utilisateurs=None, *, adresses: bool = True, servi: bool = False) -> str:
    """`texte` où un dossier personnel devient `~` ou un gabarit pour un exemple, chaque jeton local son rôle
    (`session-…`, `utilisateur`) et chaque adresse privée `adresse-privee`, y compris sous un encodage `%XX`. Dans
    une suite encodée, le motif est détecté sur la forme décodée et remplacé à son niveau d'encodage d'origine, le reste
    de la suite intact (`_masquer_encode`). `adresses=False` : chemins et jetons seuls.
    `servi` (fichier servi sous `docs/`, comme pour la garde) : chaque numéro de mission devient `mission interne`."""
    regex = re_jeton(utilisateurs)

    def sequence(m: re.Match) -> str:
        brut = m.group(0)
        if not RE_ECHAPPEMENT.search(brut) or not _porte(brut, regex, adresses, servi):
            return brut
        return _masquer_encode(brut, regex, adresses, servi)

    if "%" in texte:
        texte = RE_SUITE.sub(sequence, texte)
    return _masquer_clair(texte, regex, adresses, servi)


class TypeNonMasquable(TypeError):
    """Valeur que `masquer_valeur` ne sait pas parcourir : elle n'est jamais rendue telle quelle (en clair)."""


SCALAIRES_JSON = (bool, int, float, type(None))  # sans chaîne : sérialisés tels quels par json.dumps, rien à masquer


def masquer_valeur(valeur, utilisateurs=None, *, servi: bool = False):
    """Copie de `valeur` dont chaque chaîne, telle que décodée, est masquée par `masquer_texte` ; `valeur` n'est pas
    modifiée. Parcourt tout ce que `json.dumps` sérialise sans `default` : chaîne, liste et tuple (copiés en list, tuple),
    objet (clés comprises : une clé chaîne est masquée, une clé scalaire gardée) et scalaires sans texte (booléen, nombre,
    None), rendus tels quels. Tout autre type, valeur ou clé : `TypeNonMasquable`, jamais un passage en clair."""
    noms = _noms(utilisateurs)
    if isinstance(valeur, str):
        return masquer_texte(valeur, noms, servi=servi)
    if isinstance(valeur, list):
        return [masquer_valeur(v, noms, servi=servi) for v in valeur]
    if isinstance(valeur, tuple):  # R2 : json.dumps sérialise un tuple (namedtuple compris) en liste
        return tuple(masquer_valeur(v, noms, servi=servi) for v in valeur)
    if isinstance(valeur, dict):
        return {_masquer_cle(k, noms, servi): masquer_valeur(v, noms, servi=servi) for k, v in valeur.items()}
    if isinstance(valeur, SCALAIRES_JSON):
        return valeur
    raise TypeNonMasquable(f"règle {REGLE} : type {type(valeur).__name__} non parcouru par le masquage")


def _masquer_cle(cle, noms, servi: bool):
    if isinstance(cle, str):
        return masquer_texte(cle, noms, servi=servi)
    if isinstance(cle, SCALAIRES_JSON):
        return cle
    raise TypeNonMasquable(f"règle {REGLE} : clé de type {type(cle).__name__} non parcourue par le masquage")


def est_json(chemin) -> bool:
    """Vrai pour un fichier JSON (`.json`) ou JSON par ligne (`.jsonl`) : la règle s'y lit sur les chaînes décodées."""
    return Path(chemin).suffix in SUFFIXES_JSON


class CheminSansRacine(ValueError):
    """`servi_par` reçoit un chemin absolu sans la racine du dépôt : « servi » ne se juge que relativement à elle."""


def servi_par(chemin, racine=None) -> bool:
    """Seule définition de « servi » (fichier publié par le site, où un numéro de mission n'est pas admis) : le chemin,
    RELATIF à la racine du dépôt, commence par `docs/`. Sans `racine`, `chemin` est déjà relatif à elle (garde :
    `git ls-files`) ; un chemin absolu sans `racine` lève `CheminSansRacine`. Avec `racine`, `chemin` est un chemin du
    système de fichiers (absolu ou relatif au dossier courant), rapporté à la racine résolue ; hors de la racine : non
    servi. Un dossier `docs` au-dessus de la racine ne compte pas. La garde (`valider.verifier_chemins_personnels`), les
    écrivains (`ecrire_masque`, `ecrire_json_masque`) et `masquer_identifiants.py` l'appellent tous."""
    p = Path(chemin)
    if racine is not None:
        try:
            p = p.resolve().relative_to(Path(racine).resolve())
        except ValueError:
            return False
    elif p.is_absolute():
        raise CheminSansRacine(f"règle {REGLE} : « servi » se juge sur un chemin relatif à la racine du dépôt")
    parties = Path(os.path.normpath(p)).parts
    return bool(parties) and parties[0] == "docs"


def lignes(texte: str, json_: bool) -> list[str]:
    """Seul découpage en lignes de la règle, commun à la garde (`valider.verifier_chemins_personnels`), au compte
    (`masquer_identifiants.compter`) et à `json_lisible`. Un JSON se découpe sur `"\\n"` seulement : U+2028, U+2029,
    U+0085 (et les autres fins de ligne de `str.splitlines`) sont admis bruts dans une chaîne JSON, et y couper la ligne
    ôterait la chaîne à `motifs_json` (`RE_CHAINE_JSON` ne voit plus ses guillemets). Un autre texte : `splitlines`."""
    return texte.split("\n") if json_ else texte.splitlines()


def json_lisible(texte: str, chemin) -> bool:
    """Vrai si `texte` se lit en JSON : en entier (`.json`), ou chaque ligne non vide (`.jsonl`, découpe `lignes`)."""
    try:
        if Path(chemin).suffix == ".jsonl":
            for ligne in lignes(texte, json_=True):
                if ligne.strip():
                    json.loads(ligne)
        else:
            json.loads(texte)
    except ValueError:
        return False
    return True


def chaines_json(ligne: str) -> list[str]:
    """Chaînes JSON de `ligne` (clés comprises), décodées : `\\n`, `\\t`, `\\u…` deviennent les caractères qu'ils
    écrivent. Une chaîne JSON ne contient pas de saut de ligne brut : chacune tient sur sa ligne."""
    res = []
    for m in RE_CHAINE_JSON.finditer(ligne):
        try:
            res.append(json.loads(m.group(0)))
        except ValueError:
            continue
    return res


def motifs_json(ligne: str, utilisateurs=None, *, servi: bool = False, exemples: bool = False) -> list[str]:
    """Motifs d'une ligne d'un fichier JSON : ceux de la ligne telle quelle, puis ceux de chacune de ses chaînes décodées
    (`chaines_json`), sans doublon. Même lecture que le masquage (`masquer_json`, `masquer_valeur`)."""
    trouves = motifs(ligne, utilisateurs, servi=servi, exemples=exemples)
    for chaine in chaines_json(ligne):
        trouves += [m for m in motifs(chaine, utilisateurs, servi=servi, exemples=exemples) if m not in trouves]
    return trouves


def masquer_json(texte: str, utilisateurs=None, *, servi: bool = False) -> str:
    """Texte JSON dont chaque chaîne (clés comprises) est décodée, masquée (`masquer_texte`) puis réécrite ; une chaîne sans
    motif et le reste du texte gardent leur forme, puis le texte entier passe par `masquer_texte` (lignes non JSON)."""
    noms = _noms(utilisateurs)

    def chaine(m: re.Match) -> str:
        brut = m.group(0)
        try:
            valeur = json.loads(brut)
        except ValueError:
            return brut
        masque = masquer_texte(valeur, noms, servi=servi)
        return brut if masque == valeur else json.dumps(masque, ensure_ascii=brut.isascii() and "\\u" in brut)

    return masquer_texte(RE_CHAINE_JSON.sub(chaine, texte), noms, servi=servi)


def _ecrire(chemin: Path, contenu: str) -> str:
    """Écriture atomique (`<nom>.tmp`, puis remplacement ; le mode d'un fichier existant est conservé)."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name(chemin.name + ".tmp")
    tmp.write_text(contenu, encoding="utf-8")
    if chemin.exists():
        os.chmod(tmp, chemin.stat().st_mode & 0o7777)
    tmp.replace(chemin)
    return contenu


def ecrire_masque(chemin: Path, texte: str, utilisateurs=None, *, racine=None, servi: bool | None = None) -> str:
    """Seule voie d'écriture d'un texte publié déjà sérialisé : un fichier JSON est masqué sur ses chaînes décodées
    (`masquer_json`), un autre fichier sur son texte (`masquer_texte`), puis écrit atomiquement. `servi` : par défaut,
    `servi_par(chemin, racine)` (`racine` : racine du dépôt). Rien de l'appelant n'est modifié ni réaffecté. Renvoie le
    texte écrit."""
    servi = servi_par(chemin, racine) if servi is None else servi
    masquer = masquer_json if est_json(chemin) else masquer_texte
    return _ecrire(chemin, masquer(texte, utilisateurs, servi=servi))


def ecrire_json_masque(chemin: Path, valeur, utilisateurs=None, *, racine=None, servi: bool | None = None,
                       serialiser=None, **options) -> str:
    """Seule voie d'écriture d'une valeur JSON publiée : une COPIE de `valeur` est masquée chaîne par chaîne
    (`masquer_valeur`, clés comprises), puis sérialisée et écrite atomiquement ; `valeur` n'est ni modifiée ni réaffectée.
    Sérialisation : `serialiser(copie)` s'il est donné (mise en forme propre à l'écrivain), sinon
    `json.dumps(copie, **options)` (défaut `ensure_ascii=False`) plus un saut de ligne. `servi` : par défaut,
    `servi_par(chemin, racine)` (`racine` : racine du dépôt)."""
    servi = servi_par(chemin, racine) if servi is None else servi
    copie = masquer_valeur(valeur, utilisateurs, servi=servi)
    if serialiser is None:
        options.setdefault("ensure_ascii", False)
        return _ecrire(chemin, json.dumps(copie, **options) + "\n")
    return _ecrire(chemin, serialiser(copie))
