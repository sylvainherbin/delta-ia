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

from ..confidentialite import RE_ORGANISATION_PRIVEE, RE_SECRETS
from .. import identifiants
# Règle `identifiants-locaux` (deltalib.identifiants) : chemins personnels et jetons formés sur l'utilisateur local.
from ..identifiants import (COMPTES_GENERIQUES, RE_DOSSIER_ENCODE, RE_DOSSIER_PERSONNEL, RE_NOM_EXEMPLE,  # noqa: F401
                            chemin_personnel, est_nom_local)

RE_COURRIEL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
# Domaines réservés à la documentation (RFC 2606, RFC 6761), exigés entiers : example.com/org/net et leurs sous-domaines,
# TLD .test, .invalid, .localhost, .example. `a@example-corp.com` ou `a@test.fr` restent des courriels.
DOMAINES_EXEMPLE = ("example.com", "example.org", "example.net")
TLD_RESERVES = ("test", "invalid", "localhost", "example")


def nom_instance(home: Path | None = None) -> str | None:
    """Nom du HOME de l'instance qui lit les données, sauf compte générique ou nom d'exemple ; lu à l'exécution, jamais écrit
    dans un fichier suivi. En CI (`runner`), aucun."""
    nom = (home or Path.home()).name
    return nom if est_nom_local(nom) else None


def nom_de_machine(texte: str, nom: str | None) -> bool:
    """Vrai si `texte` porte un jeton local de la règle `identifiants-locaux` formé sur `nom` : nom de machine ou de
    session (`<nom>-mint`, `<NOM>-MINT-*`) ou nom seul, en mot entier. Ces noms désignent un poste, une session ou un
    compte, pas un rôle de l'équipe : la base est publiée."""
    return bool(nom) and identifiants.jeton_local(texte, (nom,)) is not None


def reduire_noms_de_machine(valeur, nom: str | None):
    """`valeur` (texte, liste ou objet) où chaque jeton local formé sur `nom` devient son rôle (règle `identifiants-locaux` :
    `<nom>-mint` → `session-mint`, même casse ; `<nom>` seul → `utilisateur`). Sert aux valeurs écrites avant la garde que
    l'on recopie ou que rien ne réécrit."""
    if not nom:
        return valeur
    if isinstance(valeur, str):
        regex = identifiants.re_jeton((nom,))
        return regex.sub(identifiants.role_du_jeton, valeur) if regex else valeur
    if isinstance(valeur, list):
        return [reduire_noms_de_machine(v, nom) for v in valeur]
    if isinstance(valeur, dict):
        return {k: reduire_noms_de_machine(v, nom) for k, v in valeur.items()}
    return valeur


def reduire_chemins_personnels(valeur):
    """`valeur` (texte, liste ou objet) où chaque dossier personnel est ramené à `~` (`/home/<nom>/x` → `~/x`), hors noms
    d'exemple. Sert aux valeurs antérieures à la garde que l'on recopie (historique) : rien de neuf n'y entre ainsi."""
    if isinstance(valeur, str):
        return identifiants.masquer_texte(valeur, ())  # règle identifiants-locaux, partie chemins seule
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
