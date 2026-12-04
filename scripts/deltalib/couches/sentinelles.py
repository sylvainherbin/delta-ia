"""Données personnelles dans un champ commun : défense en profondeur de la projection (conception §3.1).

Un champ C est extrait des sources publiques par le code ; s'il contient malgré tout un secret, une trace OPÉRER, un
chemin de dossier personnel, un courriel réel ou un terme propre à l'instance, il est mis en attente au lieu d'être
exporté. Les termes de l'instance sont lus à l'exécution (HOME, courriel git, projets de CONTEXTE.md) et ne sont jamais
écrits dans un fichier suivi. Seuls les noms de projet composés (`mon-projet`) servent de terme : un nom d'un seul mot
courant (« marketing ») apparaît dans la documentation publique et bloquerait des fiches sans raison.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from urllib.parse import unquote

from ..confidentialite import RE_ORGANISATION_PRIVEE, RE_SECRETS

RE_DOSSIER_PERSONNEL = re.compile(r"(?:/home/|/Users/|[A-Za-z]:\\+Users\\+)([A-Za-z0-9_][\w.-]*)")
RE_DOSSIER_ENCODE = re.compile(r"%2F(?:home|Users)%2F([A-Za-z0-9_][\w.-]*?)(?=%2F|[^\w.-]|$)", re.I)  # dans une URL
# Noms d'exemple de la documentation publique (`/Users/me/.codex`, `/Users/my-project/src`) : pas le dossier d'une personne.
RE_NOM_EXEMPLE = re.compile(r"(?:me|you|user|username|name|example|alice|bob|jane|john|runner|(?:my|your)-[\w.-]*)", re.I)
RE_COURRIEL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
# Domaines réservés à la documentation (RFC 2606, RFC 6761), exigés entiers : example.com/org/net et leurs sous-domaines,
# TLD .test, .invalid, .localhost, .example. `a@example-corp.com` ou `a@test.fr` restent des courriels.
DOMAINES_EXEMPLE = ("example.com", "example.org", "example.net")
TLD_RESERVES = ("test", "invalid", "localhost", "example")


def chemin_personnel(texte: str) -> str | None:
    """Premier chemin de dossier personnel de `texte` (`/home/<nom>`, `/Users/<nom>`, `C:\\Users\\<nom>`), hors noms
    d'exemple de la documentation, ou None. Commun à la projection, aux commentaires de la base et à valider.py.
    Un chemin encodé dans une URL (`path=%2Fhome%2F<nom>`) est lu décodé : l'encodage ne le rend pas anonyme."""
    for t in (texte, unquote(texte)) if "%" in texte else (texte,):
        trouve = next((m.group(0) for m in RE_DOSSIER_PERSONNEL.finditer(t) if not RE_NOM_EXEMPLE.fullmatch(m.group(1))), None)
        if trouve:
            return trouve
    return None


def nom_instance(home: Path | None = None) -> str | None:
    """Nom du HOME de l'instance qui lit les données, sauf compte générique ou nom d'exemple ; lu à l'exécution, jamais écrit
    dans un fichier suivi. En CI (`runner`), aucun."""
    nom = (home or Path.home()).name
    if len(nom) >= 3 and nom.lower() not in COMPTES_GENERIQUES and not RE_NOM_EXEMPLE.fullmatch(nom):
        return nom
    return None


def _re_machine(nom: str):
    return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(nom) + r"-", re.I)


def nom_de_machine(texte: str, nom: str | None) -> bool:
    """Vrai si `texte` porte un nom de machine ou de session de l'instance : le nom du HOME suivi d'un tiret
    (`<nom>-mint`, `<NOM>-MINT-*`). Ces noms désignent un poste ou une session, pas un rôle de l'équipe : la base est publiée."""
    return bool(nom) and bool(_re_machine(nom).search(texte))


def reduire_noms_de_machine(valeur, nom: str | None):
    """`valeur` (texte, liste ou objet) où le préfixe `<nom>-` d'un nom de machine ou de session devient `session-`
    (`<nom>-mint` → `session-mint`, même casse). Sert, comme `reduire_chemins_personnels`, aux valeurs écrites avant la
    garde que l'on recopie ou que rien ne réécrit."""
    if not nom:
        return valeur
    if isinstance(valeur, str):
        return _re_machine(nom).sub(lambda m: "SESSION-" if m.group(0).isupper() else "session-", valeur)
    if isinstance(valeur, list):
        return [reduire_noms_de_machine(v, nom) for v in valeur]
    if isinstance(valeur, dict):
        return {k: reduire_noms_de_machine(v, nom) for k, v in valeur.items()}
    return valeur


def reduire_chemins_personnels(valeur):
    """`valeur` (texte, liste ou objet) où chaque dossier personnel est ramené à `~` (`/home/<nom>/x` → `~/x`), hors noms
    d'exemple. Sert aux valeurs antérieures à la garde que l'on recopie (historique) : rien de neuf n'y entre ainsi."""
    if isinstance(valeur, str):
        garder = lambda m: m.group(0) if RE_NOM_EXEMPLE.fullmatch(m.group(1)) else "~"  # noqa: E731
        return RE_DOSSIER_ENCODE.sub(garder, RE_DOSSIER_PERSONNEL.sub(garder, valeur))
    if isinstance(valeur, list):
        return [reduire_chemins_personnels(v) for v in valeur]
    if isinstance(valeur, dict):
        return {k: reduire_chemins_personnels(v) for k, v in valeur.items()}
    return valeur


def courriel_reel(texte: str) -> bool:
    for m in RE_COURRIEL.finditer(texte):
        domaine = m.group(1).lower().rstrip(".")
        if any(domaine == d or domaine.endswith("." + d) for d in DOMAINES_EXEMPLE):
            continue
        if domaine.rsplit(".", 1)[-1] in TLD_RESERVES:
            continue
        return True
    return False
# Comptes système ou d'intégration continue : leur nom est un mot courant de la documentation, pas une personne.
COMPTES_GENERIQUES = {"root", "admin", "ubuntu", "debian", "runner", "vscode", "codespace", "node", "app", "build", "ci"}
RE_ORGANISATION = [re.compile(m.pattern.decode("ascii")) for m in RE_ORGANISATION_PRIVEE]


def termes_instance(depot: Path | None, home: Path | None = None, contexte: Path | None = None) -> list[str]:
    """Termes propres à l'instance qui lit les données : nom du HOME, courriel git du dépôt, projets composés de CONTEXTE.md.
    Un fichier absent n'est pas une erreur (profil absent accepté)."""
    termes: set[str] = set()
    if (nom := nom_instance(home)):
        termes.add(nom)
    if depot is not None:
        try:
            courriel = subprocess.run(["git", "-C", str(depot), "config", "user.email"], capture_output=True,
                                      text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            courriel = ""
        if courriel:
            termes.add(courriel)
    contexte = contexte if contexte is not None else (depot / "CONTEXTE.md" if depot else None)
    if contexte is not None and contexte.is_file():
        from ..contexte import ContexteInvalide, analyser
        try:
            sections, deprecies = analyser(contexte.read_text(encoding="utf-8"))
        except (ContexteInvalide, OSError, UnicodeDecodeError):
            sections, deprecies = {}, set()
        projets = {cle for cle, section in sections.items() if section.get("niveau") == 3} | deprecies
        termes.update(cle.removeprefix("projet.") for cle in projets
                      if cle.startswith("projet.") and "-" in cle.removeprefix("projet."))
    return sorted(termes)


class Detecteur:
    def __init__(self, termes: list[str] | tuple[str, ...] = ()):
        self.termes = [re.compile(r"(?<![\w-])" + re.escape(t) + r"(?![\w-])", re.I) for t in termes if t]

    def motif(self, valeur) -> str | None:
        """Nature de la première donnée personnelle trouvée dans les textes de `valeur` (sans la recopier), ou None."""
        for texte in _textes(valeur):
            for regex, libelle in RE_SECRETS:
                if regex.search(texte):
                    return f"secret ({libelle})"
            if any(r.search(texte) for r in RE_ORGANISATION):
                return "trace OPÉRER"
            if chemin_personnel(texte):
                return "chemin personnel"
            if courriel_reel(texte):
                return "courriel"
            if any(r.search(texte) for r in self.termes):
                return "terme de l'instance"
        return None


def _textes(valeur):
    if isinstance(valeur, str):
        yield valeur
    elif isinstance(valeur, dict):
        for k, v in valeur.items():
            yield str(k)
            yield from _textes(v)
    elif isinstance(valeur, list):
        for v in valeur:
            yield from _textes(v)
