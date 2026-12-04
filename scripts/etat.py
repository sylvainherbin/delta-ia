#!/usr/bin/env python3
"""Delta — état des outils de développement de l’équipe (D65) -> docs/data/etat.json.

Relevé sur la machine, au même endroit que versions.py dans /delta :
- Claude Code : modèle et effort des réglages de l’instance ;
- Codex : modèle, effort, niveau de service et profils configurés dans l’instance ;
- serveurs MCP et connecteurs visibles : `claude mcp list` (syntaxe vérifiée par `claude mcp list --help`) lancé dans
  les dépôts de développement, et `mcp_servers` de config.toml ;
- présence et date des instructions globales des deux CLI dans l’instance.
Chaque relevé : {valeur, source, raison} ; `raison` est renseignée quand la valeur est null (illisible, absente).
Bloc `comptes` (D93, D71, D120) : quotas lus dans `observatory-lire --json --cle quotas` (clés quotas.claude.session_5h,
quotas.claude.semaine, quotas.claude.semaine_fable, quotas.chatgpt.semaine : pct, remise_a_zero, releve_le de chaque chiffre),
seulement si `releves_machine` vaut true dans profil.yaml ; instantané absent, illisible ou d'une autre version :
`comptes: {statut: "inconnu", raison}`. Pas de copie de rapports/usage.json ici : il n'a qu'un producteur et garde.py le lit en direct.
Rien de `machine` ni de `wifi`.
Aucun secret (REGLES §5) : ni `env`, ni arguments de commande, ni paramètres d'URL.
En fin d'exécution, organisation.py écrit aussi raw/organisation.json (D77), hors --dry-run.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from deltalib import equipe, profil  # noqa: E402
from deltalib import identifiants  # noqa: E402
from deltalib.couches.config import charger as configuration_publique  # noqa: E402
from deltalib.dates import maintenant_iso  # noqa: E402
import organisation  # noqa: E402

RACINE = Path(__file__).resolve().parent.parent
MAISON = Path(os.path.expanduser("~"))
CONFIG_EQUIPE = organisation.INSTANCE_EQUIPE / "configuration"
DOSSIERS_MCP = ("discipline", "delta-desktop", "delta-ia", "orqyra-mobile", "work-methods")
MODELE_PUBLIC = re.compile(r"(?:gpt-(?:[0-9]+(?:\.[0-9]+)?(?:-(?:sol|astra|terra|luna|codex))?|daybreak-blue-latest)"
                           r"|(?:claude-)?(?:opus|sonnet|haiku|fable)(?:-\d+(?:-\d+)?)?)")
EFFORTS = {"minimal", "low", "medium", "high", "xhigh", "max", "ultra"}
_RE_LIGNE_MCP = re.compile(r"^(?P<nom>.+?): (?P<cible>\S+)(?: \((?P<transport>[A-Za-z]+)\))? - (?P<statut>.+)$")


def releve(valeur, source: str, raison: str | None = None) -> dict:
    return {"valeur": valeur, "source": source, "raison": None if valeur is not None else (raison or "valeur absente")}


def reglage(config, cle, source, raison=None):
    valeur = (config or {}).get(cle)
    if valeur is None:
        return releve(None, source, raison or f"clé `{cle}` absente")
    permis = isinstance(valeur, str) and (
        bool(MODELE_PUBLIC.fullmatch(valeur)) if cle == "model" else
        valeur in ({"default", "fast", "priority", "flex", "auto", "standard"} if cle == "service_tier" else EFFORTS))
    return releve(valeur if permis else None, source, "réglage sans libellé public reconnu")


def serveur_public(nom, transport, cible, numero):
    """Les noms libres, les commandes stdio et les adresses propres à l'installation restent locaux."""
    url = configuration_publique()["mcp_public_url"]
    publique = str(cible).split("?", 1)[0].split("#", 1)[0]
    if publique == url:
        return {"nom": "delta-ia", "transport": transport, "cible": url}
    if transport == "stdio" and nom == "node_repl" and Path(str(cible)).name == "node_repl":
        return {"nom": nom, "transport": transport, "cible": nom}
    return {"nom": f"Serveur MCP {numero}", "transport": transport, "cible": None}


def lire_json(p: Path) -> tuple[dict | None, str | None]:
    try:
        valeur = json.loads(p.read_text(encoding="utf-8"))
        return (valeur, None) if isinstance(valeur, dict) else (None, "objet JSON attendu")
    except OSError as e:
        return None, f"configuration illisible ({type(e).__name__})"
    except ValueError:
        return None, "JSON invalide"


def lire_toml(p: Path) -> tuple[dict | None, str | None]:
    try:
        return tomllib.loads(p.read_text(encoding="utf-8")), None
    except OSError as e:
        return None, f"configuration illisible ({type(e).__name__})"
    except (ValueError, UnicodeError):
        return None, "TOML invalide"


def claude_code(config: Path) -> dict:
    f = config / "claude" / "settings.json"
    s, err = lire_json(f)
    src = "settings.json de Claude Code"
    return {"modele_par_defaut": reglage(s, "model", src, err), "effort_par_defaut": reglage(s, "effortLevel", src, err)}


def codex(config: Path) -> dict:
    f = config / "codex" / "config.toml"
    c, err = lire_toml(f)
    src = "config.toml de Codex"
    res = {}
    for champ, cle in (("modele_par_defaut", "model"), ("effort_par_defaut", "model_reasoning_effort"), ("niveau_de_service", "service_tier")):
        res[champ] = reglage(c, cle, src, err)
    profils = []
    for chemin in sorted(f.parent.glob("*.config.toml")):
        pc, perr = lire_toml(chemin)
        nom = chemin.name.removesuffix(".config.toml")
        libelle = nom if nom in {"audit", "rapide", "securite"} else f"Profil {len(profils) + 1}"
        src_profil = f"configuration du profil {libelle}"
        profils.append({"nom": libelle, "fichier": src_profil,
                        "modele": reglage(pc, "model", src_profil, perr),
                        "effort": reglage(pc, "model_reasoning_effort", src_profil, perr)})
    res["profils"] = {"elements": profils, "source": "profils de Codex",
                      "raison": None if profils else "aucun fichier <nom>.config.toml"}
    serveurs = []
    reglages_mcp = (c or {}).get("mcp_servers")
    for nom, m in (reglages_mcp.items() if isinstance(reglages_mcp, dict) else ()):
        if not isinstance(m, dict):
            continue
        if m.get("url"):
            serveurs.append(serveur_public(nom, "http", m["url"], len(serveurs) + 1))
        elif m.get("command"):
            serveurs.append(serveur_public(nom, "stdio", m["command"], len(serveurs) + 1))
    res["serveurs_mcp"] = {"elements": serveurs, "source": src + " [mcp_servers]",
                          "raison": None if serveurs else (err or "aucun serveur MCP déclaré")}
    return res


def _claude_exe() -> str | None:
    return shutil.which("claude") or next((p for p in [str(MAISON / ".local" / "bin" / "claude")] if os.access(p, os.X_OK)), None)


def claude_mcp_list(dossier: Path, exe: str | None, delai: int = 120) -> dict:
    src = "claude mcp list"
    if not exe:
        return {"elements": [], "source": src, "raison": "exécutable `claude` introuvable"}
    if not dossier.is_dir():
        return {"elements": [], "source": src, "raison": "dossier absent"}
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(CONFIG_EQUIPE / "claude")}
    try:
        aide = subprocess.run([exe, "mcp", "list", "--help"], env=env, capture_output=True, text=True, timeout=30)
        if aide.returncode != 0 or "Usage: claude mcp list" not in aide.stdout:
            return {"elements": [], "source": src, "raison": "syntaxe `claude mcp list` non confirmée par --help"}
        r = subprocess.run([exe, "mcp", "list"], env=env, cwd=dossier, capture_output=True, text=True, timeout=delai)
    except subprocess.TimeoutExpired:
        return {"elements": [], "source": src, "raison": f"délai de {delai} s dépassé"}
    except (OSError, UnicodeError):
        return {"elements": [], "source": src, "raison": "lecture impossible"}
    elements = []
    for l in r.stdout.splitlines():
        m = _RE_LIGNE_MCP.match(l.strip())
        if not m or l.startswith("Checking"):
            continue
        nom = m.group("nom")
        transport = (m.group("transport") or "").lower()
        statut = m.group("statut").lstrip("✔✓✗! ").strip()
        public = serveur_public(nom, transport if transport in {"stdio", "http", "sse"} else None,
                                m.group("cible"), len(elements) + 1)
        elements.append({**public, "origine": "connecteur claude.ai" if nom.startswith("claude.ai ") else "serveur local",
                         "statut": statut if statut in {"Connected", "Needs authentication", "Failed", "Disconnected"} else None})
    raison = None if elements else (f"code {r.returncode}, aucune ligne reconnue" if r.returncode else "aucun serveur listé")
    return {"elements": elements, "source": src, "raison": raison}


QUOTAS_COMPTES = (("claude", "session_5h"), ("claude", "semaine"), ("claude", "semaine_fable"), ("chatgpt", "semaine"))
DELAI_LIRE_S = 30
RAISON_QUOTA_ABSENT = "absent ou hors de 0 à 100 dans l'instantané OBSERVATORY"
_RE_REMISE = re.compile(r"remise à zéro (\S+)")


class LectureObservatory(ValueError):
    """Raison contrôlée : jamais de sortie brute du lanceur."""


def _lanceur_lire() -> str | None:
    return shutil.which("observatory-lire") or next((p for p in [str(MAISON / ".local" / "bin" / "observatory-lire")] if os.access(p, os.X_OK)), None)


def lire_observatory(cles: tuple[str, ...] = ("quotas",)) -> dict:
    """`observatory-lire --json --cle <préfixe>` (OBSERVATORY, contrat v3). Codes : 0 frais, 3 périmé (rendu quand même), 4 absent."""
    exe = _lanceur_lire()
    if not exe:
        raise LectureObservatory("exécutable observatory-lire introuvable")
    instantane = organisation.INSTANCE_EQUIPE / "etat/observatory/instantane.json"
    args = [exe, "--json", "--instantane", str(instantane)] + [x for c in cles for x in ("--cle", c)]
    try:
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", timeout=DELAI_LIRE_S, shell=False)
    except subprocess.TimeoutExpired:
        raise LectureObservatory(f"observatory-lire : délai de {DELAI_LIRE_S} s dépassé") from None
    except (OSError, UnicodeError):
        raise LectureObservatory("observatory-lire : exécution impossible") from None
    try:
        d = json.loads(r.stdout)
    except ValueError:
        raise LectureObservatory(f"observatory-lire : sortie illisible (code {r.returncode})") from None
    if not isinstance(d, dict) or not isinstance(d.get("indicateurs"), dict):
        raise LectureObservatory("observatory-lire : structure JSON invalide")
    if r.returncode not in (0, 3) or d.get("erreur"):
        raise LectureObservatory(f"observatory-lire : instantané indisponible (code de sortie {r.returncode})")
    return d


def _pct_entier(v) -> int | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not 0 <= v <= 100:
        return None
    return int(round(v))


def _horodatage(v) -> str | None:
    if not isinstance(v, str) or "T" not in v:
        return None
    try:
        datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    return v


def comptes(lire=lire_observatory) -> dict:
    """D120 : quotas de l'instantané d'OBSERVATORY (clés quotas.*), chacun avec le `releve_le` de sa donnée ; un `non_mesure`,
    un champ absent ou invalide vaut `null` (`pct` null avec `raison`), jamais une valeur devinée. L'âge n'est pas figé ici :
    le site le calcule à l'affichage (relevé de plus de 30 min : « ancien »)."""
    try:
        d = lire()
    except LectureObservatory as err:
        return {"statut": "inconnu", "raison": str(err)}
    ind = d["indicateurs"]
    quotas = {}
    for produit, nom in QUOTAS_COMPTES:
        brut = ind.get(f"quotas.{produit}.{nom}")
        brut = brut if isinstance(brut, dict) else {}
        pct = _pct_entier(brut.get("valeur")) if brut.get("statut") != "non_mesure" else None
        remise = _RE_REMISE.search(brut["note"]) if isinstance(brut.get("note"), str) else None
        q = {"pct": pct, "remise_a_zero": _horodatage(remise.group(1)) if remise else None, "releve_le": _horodatage(brut.get("releve_le"))}
        if pct is None:
            raison = "source non mesurée" if brut.get("statut") == "non_mesure" else RAISON_QUOTA_ABSENT
            q["raison"] = f"quotas.{produit}.{nom} : {raison}"
        quotas[f"{produit}_{nom}"] = q
    if all(q["pct"] is None for q in quotas.values()):
        return {"statut": "inconnu", "raison": "aucun quota lisible dans l'instantané OBSERVATORY"}
    releves = [q["releve_le"] for q in quotas.values() if q["releve_le"]]
    return {"statut": "ok", "source": "observatory-lire --json (quotas.*)",
            "releve_le": max(releves, key=lambda x: datetime.fromisoformat(x.replace("Z", "+00:00"))) if releves else None, "quotas": quotas}


def instructions_globales(config: Path) -> list[dict]:
    res = []
    for nom, chemin in (("CLAUDE.md global", config / "claude" / "CLAUDE.md"), ("AGENTS.md global", config / "codex" / "AGENTS.md")):
        if chemin.exists():
            date = datetime.fromtimestamp(chemin.stat().st_mtime, tz=timezone.utc).replace(microsecond=0).isoformat()
            res.append({"nom": nom, "fichier": chemin.name, "present": True, "modifie_le": releve(date, "date du fichier")})
        else:
            res.append({"nom": nom, "fichier": chemin.name, "present": False,
                        "modifie_le": releve(None, "date du fichier", "fichier absent")})
    return res


def relever(config: Path = CONFIG_EQUIPE, lister_mcp=claude_mcp_list) -> dict:
    exe = _claude_exe()
    return {
        "releve_le": maintenant_iso(),
        "outils": {"Claude Code": claude_code(config), "Codex": codex(config)},
        "mcp_claude_code": {nom: lister_mcp(organisation.INSTANCE_EQUIPE / "projets" / nom, exe) for nom in DOSSIERS_MCP},
        "instructions_globales": instructions_globales(config),
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="etat.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--racine", type=Path, default=RACINE, help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    configuration = profil.charger(a.racine)
    etat = {"pertinent_pour_profil": configuration["releves_machine"], **relever()}  # D79 : false sans profil.yaml
    if etat["pertinent_pour_profil"]:
        etat["comptes"] = comptes()  # D93, D120 : même condition que les relevés de la machine
    if profil.debut_equipe(a.racine):  # SPEC §7.7 : à partir du premier quotidien sous contrat
        etat["conseils_roles"] = equipe.conseils(a.racine)
    chemin = a.racine / "docs" / "data" / "etat.json"
    if a.dry_run:  # règle identifiants-locaux : même texte que celui qui serait écrit (copie masquée, `etat` intact)
        print(json.dumps(identifiants.masquer_valeur(etat, servi=identifiants.servi_par(chemin, a.racine)), ensure_ascii=False,
                         indent=2))
        return 0
    identifiants.ecrire_json_masque(chemin, etat, racine=a.racine, indent=2)  # etat.json est publié ; seule la copie écrite est masquée
    o = etat["outils"]
    print(f"Claude Code : {o['Claude Code']['modele_par_defaut']['valeur']} | Codex : {o['Codex']['modele_par_defaut']['valeur']} "
          f"({len(o['Codex']['profils']['elements'])} profils) | MCP : "
          + ", ".join(f"{d} {len(v['elements'])}" for d, v in etat["mcp_claude_code"].items()) + f" -> {chemin}")
    try:
        organisation.ecrire_releve(a.racine)
    except Exception as err:
        print(f"! AVERTISSEMENT : organisation OPÉRER non écrite ({err})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
