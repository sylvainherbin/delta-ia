#!/usr/bin/env python3
"""Copies publiques des adresses de Delta-IA (deux couches, lot L3).

La seule source est `scripts/deltalib/couches/bootstrap.json`. Le site (GitHub Pages, `docs/`) et le MCP public
(Vercel, `mcp/`) sont déployés séparément et ne lisent pas `scripts/` : ce script leur écrit une copie des seules
adresses et de la langue commune. `--verifier` rend 1 si une copie diffère de la source (test et CI).

    .venv/bin/python scripts/urls.py            # écrit les copies
    .venv/bin/python scripts/urls.py --verifier # contrôle sans écrire
    python -I <référence>/scripts/urls.py --racine <dépôt contrôlé> --verifier   # garde de confiance (pages.yml)

`--racine` : dépôt dont on lit le bootstrap et les copies, comme des données ; le code reste celui de ce script (défaut :
le dépôt de ce script). Rien du dépôt contrôlé n'est importé.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "scripts"))

from deltalib.couches import config as mod_config  # noqa: E402

CLES = ("site_public_url", "site_anciennes_urls", "reference_base_url", "donnees_compat_url", "mcp_public_url",
        "langue_commune_defaut", "fraicheur")
SITE = RACINE / "docs" / "assets" / "config.js"
MCP = RACINE / "mcp" / "lib" / "config.js"
ENTETE_SITE = "/* Généré par scripts/urls.py depuis scripts/deltalib/couches/bootstrap.json : ne pas modifier à la main. */\n"


def publiques(conf: dict | None = None) -> dict:
    conf = conf or mod_config.charger()
    return {cle: conf[cle] for cle in CLES}


def copies(conf: dict | None = None, racine: Path | None = None) -> dict[Path, str]:
    """Copies attendues. `racine` : autre dépôt, dont le bootstrap est lu comme une donnée et où les copies sont attendues."""
    if racine is None:
        site, mcp = SITE, MCP
    else:
        site, mcp = racine / SITE.relative_to(RACINE), racine / MCP.relative_to(RACINE)
        conf = conf or mod_config.charger(bootstrap=racine / mod_config.BOOTSTRAP_RELATIF)
    donnees = json.dumps(publiques(conf), ensure_ascii=False, indent=1)
    return {site: f"{ENTETE_SITE}window.DELTA_CONFIG = Object.freeze({donnees});\n",
            mcp: f"{ENTETE_SITE.replace('/* ', '// ').replace(' */', '')}export default Object.freeze({donnees});\n"}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--verifier", action="store_true", help="contrôler les copies sans écrire")
    p.add_argument("--racine", type=Path, default=None,
                   help="dépôt contrôlé, lu comme une donnée (défaut : le dépôt de ce script)")
    a = p.parse_args(argv)
    if a.racine is not None and not a.verifier:
        p.error("--racine ne s'emploie qu'avec --verifier : le dépôt contrôlé n'est jamais écrit")
    racine = RACINE if a.racine is None else a.racine.resolve()
    ecarts = []
    nom = lambda c: str(c.relative_to(racine)) if c.is_relative_to(racine) else str(c)  # noqa: E731
    try:
        attendues = copies(racine=None if a.racine is None else racine)
    except (OSError, ValueError, KeyError) as e:  # bootstrap absent, illisible ou invalide : échec nommé
        print(f"urls.py : bootstrap illisible ({type(e).__name__})", file=sys.stderr)
        return 1
    for chemin, contenu in attendues.items():
        actuel = chemin.read_text(encoding="utf-8") if chemin.is_file() else None
        if actuel == contenu:
            continue
        if a.verifier:
            ecarts.append(nom(chemin))
        else:
            chemin.write_text(contenu, encoding="utf-8")
            print(f"écrit : {nom(chemin)}")
    if ecarts:
        print("copies d'adresses périmées (lancer scripts/urls.py) : " + ", ".join(ecarts), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
