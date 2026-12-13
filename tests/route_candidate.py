"""Publie une route de test à partir des sources du dépôt dans un répertoire temporaire fourni par le lanceur."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "scripts"))

from deltalib.couches import publication  # noqa: E402
from deltalib.couches.projection import importer  # noqa: E402
from deltalib.couches.racines import Racines  # noqa: E402
from deltalib.couches.sentinelles import Detecteur  # noqa: E402


def publier_candidate(route: Path) -> None:
    with TemporaryDirectory(prefix="delta-producteur-") as dossier:
        base = Path(dossier)
        racines = Racines(*(base / nom for nom in ("configuration", "etat", "cache", "runtime")), origine="instance")
        resultat = importer(RACINE, racines, detecteur=Detecteur(), brut=base)
        publication.publier(racines, route, portee=resultat.portee_modeles)


if __name__ == "__main__":
    publier_candidate(Path(sys.argv[1]))
