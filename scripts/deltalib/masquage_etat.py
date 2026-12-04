"""État durable du masquage des identifiants (`masquer_identifiants.masquer_chemins`) et contrôle unique qui le lit.

Trois signaux, tous sous la racine du dépôt :
- le marqueur `rapports/auto/masquage-en-cours.json`, journal d'intention : posé durablement (fsync du fichier et du
  dossier) AVANT la première réécriture d'un lot, retiré seulement après la cohérence VÉRIFIÉE du lot (chaque cible
  relue égale au texte calculé). Un marqueur présent au lancement suivant signale un masquage interrompu, y compris par
  un arrêt brutal, qui ne lève aucune exception et n'écrit aucun témoin ;
- le témoin `rapports/auto/masquage-incomplet.json`, écrit par l'orchestrateur après un double échec d'E/S
  (`RetablissementIncomplet`) : il nomme les fichiers non rétablis, pour le constat ;
- un temporaire `*.masque.tmp` restant sous `docs/data/` : la commande `masquer_identifiants.py` (fichier par fichier,
  sans marqueur) en laisse un si elle est interrompue.

`controle` est la seule lecture de ces signaux. L'appellent, sous le verrou de passage et avant toute opération git qui
écrit : la chaîne (`orchestrateur.Chaine.controle_masquage`), `selection_auto.executer`, `commun_auto.executer` et
`capteur_x.publier_ids`. Aucune levée automatique : le superviseur constate puis retire les signaux.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

DOSSIER = Path("rapports/auto")  # = `chaine.sortie_dossier` (scripts/orchestrateur.toml), vérifié par les tests
MARQUEUR = "masquage-en-cours.json"
TEMOIN = "masquage-incomplet.json"
SUFFIXE_TEMPORAIRE = ".masque.tmp"
PREFIXE = "masquage incomplet : "


class MarqueurNonEcrit(OSError):
    """Le marqueur n'a pas pu être posé durablement : rien n'est réécrit."""


class MarqueurNonRetire(OSError):
    """Lot écrit et vérifié, mais le marqueur n'a pas pu être retiré : il reste, et le lancement suivant refuse."""


def marqueur(racine: Path) -> Path:
    return Path(racine) / DOSSIER / MARQUEUR


def temoin(racine: Path) -> Path:
    return Path(racine) / DOSSIER / TEMOIN


def fsync(chemin: Path) -> None:
    """fsync d'un fichier ou d'un dossier (ouvert en lecture seule)."""
    fd = os.open(chemin, os.O_RDONLY | (os.O_DIRECTORY if os.path.isdir(chemin) else 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def poser_marqueur(racine: Path, chemins: list[str]) -> None:
    """Pose le marqueur, `chemins` relatifs à `racine` : création exclusive, écriture, fsync du fichier puis de son dossier
    (et des parents des dossiers créés). Un marqueur déjà présent (masquage antérieur non constaté) ou toute erreur :
    `MarqueurNonEcrit`, après retrait au mieux d'un marqueur partiel ; l'appelant ne réécrit alors rien."""
    f = marqueur(racine)
    crees = [d for d in (f.parent, *f.parent.parents) if not d.exists()]
    fd, cree = None, False
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        cree = True
        contenu = json.dumps({"quand": datetime.now().isoformat(timespec="seconds"), "chemins": chemins},
                             ensure_ascii=False, indent=1) + "\n"
        os.write(fd, contenu.encode("utf-8"))
        os.fsync(fd)
        for d in [f.parent] + [c.parent for c in crees]:
            fsync(d)
    except OSError as exc:
        if cree:
            try:
                f.unlink()
            except OSError:
                pass
        raise MarqueurNonEcrit(f"marqueur de masquage non posé ({type(exc).__name__}) : rien n'est réécrit") from exc
    finally:
        if fd is not None:
            os.close(fd)


def retirer_marqueur(racine: Path) -> None:
    """Retire le marqueur puis fsync son dossier ; tout échec : `MarqueurNonRetire` (le marqueur peut rester)."""
    f = marqueur(racine)
    try:
        f.unlink()
        fsync(f.parent)
    except OSError as exc:
        raise MarqueurNonRetire(f"marqueur de masquage non retiré ({type(exc).__name__}) : "
                                "le lancement suivant refusera jusqu'au constat") from exc


def temporaires(racine: Path) -> list[str]:
    """Temporaires `*.masque.tmp` restants sous `docs/data/`, seul dossier que le masquage écrit. Chemins relatifs à
    `racine`, liens compris, sans suivre de lien. Parcours illisible : un élément qui le dit (refus aussi)."""
    base = os.path.join(racine, "docs", "data")
    if not os.path.isdir(base):
        return []
    trouves: list[str] = []

    def erreur(exc: OSError) -> None:
        raise exc

    try:
        for d, dossiers, fichiers in os.walk(base, onerror=erreur):
            rel = os.path.relpath(d, racine)
            trouves += [os.path.join(rel, n) for n in dossiers + fichiers if n.endswith(SUFFIXE_TEMPORAIRE)]
    except OSError as exc:
        return [f"docs/data (parcours illisible : {exc.strerror or exc})"]
    return sorted(trouves)


def _signal(racine: Path, f: Path, nom: str) -> str | None:
    if not (f.exists() or f.is_symlink()):
        return None
    try:
        chemins = json.loads(f.read_text(encoding="utf-8")).get("chemins") or []
    except (OSError, ValueError, AttributeError):
        chemins = []
    return (f"{nom} {f.relative_to(racine)}"
            + (" (" + ", ".join(str(c) for c in chemins[:8]) + ")" if chemins else ""))


def controle(racine: Path, quoi: str, suite: str = "la chaîne s'arrête") -> str | None:
    """None, ou le refus nommé : il commence par `PREFIXE`, nomme chaque signal présent (marqueur, témoin, temporaires),
    chemins relatifs à `racine`, puis ce qui n'est pas lancé (`quoi`) et `suite`."""
    racine = Path(racine)
    parts = [p for p in (_signal(racine, marqueur(racine), "marqueur de masquage en cours"),
                         _signal(racine, temoin(racine), "témoin")) if p]
    restants = temporaires(racine)
    if restants:
        parts.append("temporaire(s) restant(s) " + ", ".join(restants[:8]))
    if not parts:
        return None
    return (PREFIXE + " ; ".join(parts) + f" ; {quoi} non lancée ; arbre possiblement mélangé, rien n'est ajouté, "
            f"commité ni poussé ; à constater puis lever par le superviseur seul ; {suite}")
