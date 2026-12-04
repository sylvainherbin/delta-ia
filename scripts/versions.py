#!/usr/bin/env python3
"""Delta — versions des CLI de développement (D54 à D56) -> docs/data/versions.json.

Détection sur la machine, sans chemin supposé :
- Claude Code : `claude --version` (exécutable trouvé dans le PATH ou via ~/.local/bin, emplacement de l'installateur natif) ;
- Codex CLI autonome (terminal) : `codex` du PATH, sinon ~/.nvm/current/bin/codex, puis les installations globales npm de nvm
  (~/.nvm/versions/node/*/bin/codex, absentes du PATH des shells non interactifs), hors exécutable du paquet de bureau
  `chatgpt` s'il est installé (ce n'est pas la CLI). D75 : suivi normal, comparée à la dernière
  stable de codex-cli-releases (à jour ou en retard). Elle se met à jour par npm : un retard ne se rattrape pas tout
  seul, d'où l'alerte.
ORQYRA n'utilise que les deux CLI : Claude Desktop, ChatGPT Desktop et le Codex embarqué dans l'app ChatGPT ne sont plus
suivis (décision de Sylvain, 08/11/2026) ; `deltalib.modeles.OUTILS_SUIVIS` fixe la liste, `docs/data/versions.json` n'en contient pas d'autre.
Une version introuvable vaut null, avec la raison.

Dernière version publiée : seulement si une source de Delta la fournit (état, fichiers quotidiens, fichier brut) :
claude-code-changelog pour Claude Code, codex-cli-releases pour Codex CLI.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from deltalib.dates import maintenant_iso  # noqa: E402
from deltalib import identifiants  # noqa: E402
from deltalib import profil as profil_mod  # noqa: E402
from deltalib.modeles import OUTILS_SUIVIS, cle_version  # noqa: E402
from deltalib.versions_evenements import ajouter_evenements, lire_precedent  # noqa: E402

RACINE = Path(__file__).resolve().parent.parent
_SEMVER = r"[0-9]+\.[0-9]+\.[0-9]+(?:-(?:alpha|beta|rc)(?:\.[0-9]+)*)?"


def _executer(cmd: list[str], delai: int = 20) -> tuple[str | None, str | None]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=delai)
    except (OSError, UnicodeError, subprocess.TimeoutExpired) as e:
        return None, f"exécution impossible ({type(e).__name__})"
    if r.returncode != 0:
        return None, f"code de sortie {r.returncode}"
    return r.stdout.strip(), None


def claude_code() -> tuple[str | None, str, str | None]:
    exe = shutil.which("claude") or next((p for p in [os.path.expanduser("~/.local/bin/claude")] if os.access(p, os.X_OK)), None)
    if not exe:
        return None, "claude --version", "exécutable `claude` introuvable"
    sortie, err = _executer([exe, "--version"])
    m = re.fullmatch(rf"({_SEMVER})(?: \(Claude Code\))?", sortie or "")
    return (m[1], "claude --version", None) if m else (None, "claude --version", err or "sortie non reconnue")


def _exe_codex_app() -> str | None:
    if not shutil.which("dpkg"):
        return None
    fichiers, _ = _executer(["dpkg", "-L", "chatgpt"])
    return next((f for f in (fichiers or "").splitlines() if f.endswith("/codex") and os.access(f, os.X_OK)), None)


def _version_codex(exe: str) -> tuple[str | None, str, str | None]:
    cmd = [exe, "--version"]
    voisin = os.path.join(os.path.dirname(exe), "node")  # script npm `#!/usr/bin/env node`, node de nvm hors du PATH
    if not shutil.which("node") and os.access(voisin, os.X_OK):
        cmd = [voisin, exe, "--version"]
    sortie, err = _executer(cmd)
    m = re.fullmatch(rf"codex-cli ({_SEMVER})", sortie or "")
    return (m[1], "codex --version", None) if m else (None, "codex --version", err or "sortie non reconnue")


def codex_terminal() -> tuple[str | None, str, str | None]:
    app = _exe_codex_app()
    du_path = shutil.which("codex")
    candidats = [du_path, os.path.expanduser("~/.nvm/current/bin/codex")] + sorted(glob.glob(os.path.expanduser("~/.nvm/versions/node/*/bin/codex")), reverse=True)
    for exe in candidats:
        if exe and os.access(exe, os.X_OK) and (not app or os.path.realpath(exe) != os.path.realpath(app)):
            return _version_codex(exe)
    return None, "codex --version", "CLI `codex` autonome introuvable"


# ----------------------------------------------------------------------------------------------- dernière version publiée

def _lire(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def publications(racine: Path, source_id: str, motif: str, perimetre: str) -> dict[str, set[str]]:
    """Versions stables vues dans la source, et identifiants publiés des éléments de veille qui les documentent."""
    rx = re.compile(motif)
    par_version: dict[str, set[str]] = {}
    etat = _lire(racine / "state" / f"{perimetre}.json") or {}
    for ident, v in (etat.get("vus") or {}).items():
        m = rx.fullmatch(ident)
        if m and m.groups() and v.get("source_id") in (source_id, None):  # la version figure dans l'identifiant
            par_version.setdefault(m[1], set())
    brut = _lire(racine / "raw" / f"{perimetre}-nouveautes.json") or {}
    for n in brut.get("nouveautes", []):
        if n.get("source_id") == source_id and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", n.get("version") or ""):
            par_version.setdefault(n["version"], set())
    for f in glob.glob(str(racine / "docs" / "data" / perimetre / "????-??-??.json")):
        for e in (_lire(Path(f)) or {}).get("elements", []):
            for ident in e.get("ids_bruts") or []:
                m = rx.fullmatch(ident)
                if m:
                    ids = par_version.setdefault(m[1], set())
                    if e.get("id"):
                        ids.add(e["id"])
    return dict(sorted(par_version.items(), key=lambda paire: cle_version(paire[0])))


def versions_publiees(racine: Path, source_id: str, motif: str, perimetre: str) -> list[str]:
    return list(publications(racine, source_id, motif, perimetre))


def comparer(installee: str | None, publiee: str | None, composantes: int | None = None) -> str:
    if not installee or not publiee:
        return "inconnu"
    a, b = installee, publiee
    if composantes:
        a = ".".join(a.split(".")[:composantes])
        b = ".".join(b.split(".")[:composantes])
    return "a_jour" if cle_version(a if re.fullmatch(r"\d+(\.\d+)*(-.*)?", a) else "0") >= cle_version(b) else "en_retard"


def detecter(racine: Path, client=None) -> list[dict]:
    horodatage = maintenant_iso()
    res = []

    def ligne(outil, trouve, publiees, source, note=None):
        version, methode, raison = trouve
        derniere = next(reversed(publiees), None)
        ecart = None
        if version and derniere:
            ecart = [{"version": v, "ids_nouveautes": sorted(ids) or None} for v, ids in publiees.items()
                     if cle_version(v) > cle_version(version)]
        d = {"outil": outil, "version": version, "detectee_le": horodatage, "methode": methode,
             "derniere_publiee": derniere, "source_derniere": source if derniere else None,
             "statut": comparer(version, derniere), "ecart": ecart}
        if raison:
            d["raison"] = raison
        if note:
            d["note"] = note
        res.append(d)

    ligne("Claude Code", claude_code(),
          publications(racine, "claude-code-changelog", r"claude-code-(\d+\.\d+\.\d+)", "claude"),
          "claude-code-changelog")
    stables_cli = publications(racine, "codex-cli-releases", r"rust-v(\d+\.\d+\.\d+)", "openai")
    ligne("Codex CLI (terminal)", codex_terminal(), stables_cli, "codex-cli-releases",
          note="CLI autonome de l’équipe, mise à jour par npm : un retard ne se rattrape pas tout seul. "
               + (f"Comparée à la dernière stable publiée {next(reversed(stables_cli))}." if stables_cli else
                  "Aucune stable publiée connue d'ORQYRA AI : pas de comparaison."))
    return res


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="versions.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--racine", type=Path, default=RACINE, help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    lignes = detecter(a.racine)
    pertinent = profil_mod.charger(a.racine)["releves_machine"]  # D79 : false sans profil.yaml
    lignes = [{"pertinent_pour_profil": pertinent, **l} for l in lignes]
    # Règle identifiants-locaux : raisons d’échec sans chemin ni compte, à l’écran (copie masquée) comme dans le fichier
    # (ecrire_json_masque) ; `lignes` reste intact.
    for l in identifiants.masquer_valeur(lignes):
        print(f"{l['outil']:<16} {str(l['version']):<22} dernière publiée {str(l['derniere_publiee']):<10} {l['statut']:<9} "
              f"| {l['methode']}" + (f" | {l['raison']}" if l.get("raison") else ""))
    if not a.dry_run:
        chemin = a.racine / "docs" / "data" / "versions.json"
        precedent = lire_precedent(chemin)
        anciennes = {l["outil"]: l.get("version") for l in precedent} if isinstance(precedent, list) else {}
        changements = [{"outil": l["outil"], "avant": anciennes[l["outil"]], "apres": l["version"]}
                       for l in lignes if anciennes.get(l["outil"]) is not None
                       and l["version"] is not None and anciennes[l["outil"]] != l["version"]]
        identifiants.ecrire_json_masque(chemin, lignes, racine=a.racine, indent=2)
        ajouter_evenements(a.racine, changements)
        print(f"-> {chemin}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
