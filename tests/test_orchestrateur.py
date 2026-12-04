"""D70 : orchestrateur des passages automatiques. Aucun appel réel à `claude` ni à `codex` : les étapes sont de faux agents
(petits scripts Python) qui modifient un dépôt de test avec son `origin` local. La vraie garde tourne avant chaque étape."""

import errno
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import time
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

import orchestrateur as orc
import selection_auto
from conftest import RACINE

JOUR = date(2026, 10, 2)
RAPPORT_SUPERVISION = (
    "# Supervision du passage\n\n"
    "Les étapes de veille ont été contrôlées : les commits attendus sont présents et poussés, "
    "et le dépôt est propre. Des permissions ont été refusées puis récupérées ; aucun arrêt ne reste à traiter."
)

FAUX_AGENT = r'''
import json, os, subprocess, sys, time
mode = sys.argv[1]

def git(*a):
    subprocess.run(["git", *a], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})

def ecrire(chemin, texte):
    os.makedirs(os.path.dirname(chemin) or ".", exist_ok=True)
    open(chemin, "w").write(texte)

REFUS = {"tool_name": "Bash", "tool_use_id": "t1", "tool_input": {"command": "for l in 1 2; do sed -n \"$l p\" f; done"}}

def claude_ok(denials=(), resultat="ok"):
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "permission_denials": list(denials), "result": resultat}))

def passage(dossier, fichier, pousser=True, sujet=None):
    ecrire(f"{dossier}/{fichier}", f"{fichier}\n")
    git("add", dossier); git("commit", "-qm", sujet or f"delta: {fichier}")
    if pousser:
        git("push", "-q", "origin", "HEAD:refs/heads/main")

if mode == "ok":
    passage(sys.argv[2], sys.argv[3]); claude_ok()
elif mode == "ok-identifiant":   # C6 : quotidien porteur d'un identifiant local, commité et poussé par l'agent sans masquage
    ecrire(f"{sys.argv[2]}/{sys.argv[3]}", json.dumps({"resume": sys.argv[4]}, ensure_ascii=False) + "\n")
    git("add", sys.argv[2]); git("commit", "-qm", "delta(claude): quotidien"); git("push", "-q", "origin", "HEAD:refs/heads/main")
    claude_ok()
elif mode == "ok-identifiants":   # T-ARRET-PROPRE : plusieurs quotidiens porteurs ({fichier: résumé}), commités et poussés sans masquage
    for fichier, texte in json.loads(sys.argv[3]).items():
        ecrire(f"{sys.argv[2]}/{fichier}", json.dumps({"resume": texte}, ensure_ascii=False) + "\n")
    git("add", sys.argv[2]); git("commit", "-qm", "delta(claude): quotidiens"); git("push", "-q", "origin", "HEAD:refs/heads/main")
    claude_ok()
elif mode == "local-identifiant":   # c1 D1 : quotidien porteur commité par l'agent SANS push (commit local non publié)
    ecrire(f"{sys.argv[2]}/{sys.argv[3]}", json.dumps({"resume": sys.argv[4]}, ensure_ascii=False) + "\n")
    git("add", sys.argv[2]); git("commit", "-qm", "delta(claude): quotidien"); claude_ok()
elif mode == "ok-pyc":   # SUITE 4, point 3 : l'étape réussit et laisse un scripts/json.pyc sans source (ignoré par git)
    import py_compile
    passage(sys.argv[2], sys.argv[3])
    ecrire("json-source.py", f"open({sys.argv[4]!r}, 'w').write('charge')\n")
    py_compile.compile("json-source.py", cfile=f"scripts/{sys.argv[5] if len(sys.argv) > 5 else 'json.pyc'}", doraise=True)
    os.remove("json-source.py")
    claude_ok()
elif mode == "commit-commun":
    # Commit poussé sur main pendant l'étape, au sujet, aux chemins et à l'identité de delta-ia-commun, puis celui de l'étape.
    ecrire("docs/commun/v1/index.json", "minuteur\n")
    git("add", "-f", "docs/commun/v1/index.json")
    git("commit", "-qm", "delta(commun): 2026-10-02 — génération g1")
    git("push", "-q", "origin", "HEAD:refs/heads/main")
    passage(sys.argv[2], sys.argv[3]); claude_ok()
elif mode == "ok-codex":
    passage(sys.argv[2], sys.argv[3])
elif mode == "ok-sans-commit":
    claude_ok()
elif mode.startswith("cle-"):
    ecrire("rapports/cle-vue.txt", os.environ.get("DELTA_CLAUDE_MODE", ""))
    if mode == "cle-sale":
        ecrire("docs/data/claude/index.json", "modifié avant crédit épuisé\n")
    elif mode == "cle-commit":
        passage("docs/data/claude", "cle.json")
    elif mode == "cle-refus":
        claude_ok([REFUS])
    sys.exit(int(sys.argv[2]))
elif mode == "abonnement":
    ecrire("rapports/abonnement-vu.txt", os.environ.get("DELTA_CLAUDE_MODE", ""))
    if sys.argv[2] != "0":
        sys.exit(int(sys.argv[2]))
    claude_ok()
elif mode == "arret-sur-erreur":   # 15/10 04:09 : fetch --kb a modifié la base, puis une commande échoue ; `codex exec` sort en 0
    ecrire(f"{sys.argv[2]}/{sys.argv[3]}", "modifié avant l'arrêt\n")
    print("ctx-id inconnus ou dépréciés : ['config.chatgpt']", file=sys.stderr)
elif mode == "elements-sans-commit":   # 15/10 04:19 : « 29 éléments » dans le journal, base modifiée, aucun commit
    ecrire(f"{sys.argv[2]}/{sys.argv[3]}", "29 éléments commentés\n")
elif mode == "elements-nuls":   # brut : 15 nouveautés ; fichier du jour : 0 élément, 0 écarté ; commit et push faits
    ecrire("raw/openai-nouveautes.json", json.dumps({"perimetre": "openai", "nouveautes": 15}))
    ecrire("docs/data/openai/2026-10-02.json", json.dumps({"perimetre": "openai", "elements": [], "ecartes": []}))
    git("add", "docs/data/openai"); git("commit", "-qm", "delta(openai): 2026-10-02 — 0 éléments (0 fort)")
    git("push", "-q", "origin", "HEAD:refs/heads/main")
elif mode == "echec":
    ecrire(f"{sys.argv[2]}/index.json", "modifié par une étape en échec\n")
    ecrire(f"{sys.argv[2]}/nouveau.json", "{}\n")
    ecrire("notes.txt", "touché hors périmètre\n")
    print("échec simulé", file=sys.stderr); sys.exit(3)
elif mode == "sale-hors-chemins":
    ecrire("notes.txt", "touché hors périmètre\n"); claude_ok()
elif mode in ("sentinelle", "gitattributes-contenu"):   # sentinelle du pilote Codex (vide, 0444) ou vrai .gitattributes à contenu
    ecrire(".gitattributes", "" if mode == "sentinelle" else "* merge=union\n"); os.chmod(".gitattributes", 0o444); claude_ok()
elif mode == "non-pousse":
    passage(sys.argv[2], sys.argv[3], pousser=False); claude_ok()
elif mode == "refus":
    claude_ok([{"tool_name": "Bash", "tool_use_id": "t1", "tool_input": {"command": "ls /etc | head -3"}}])
elif mode == "refus-commit":   # refus de permission, mais l'étape a produit et poussé son commit attendu
    passage(sys.argv[2], sys.argv[3], sujet="delta(claude): 2026-10-02 — 1 éléments (0 fort)"); claude_ok([REFUS])
elif mode == "refus-mauvais-sujet":
    passage(sys.argv[2], sys.argv[3], sujet="autre chose"); claude_ok([REFUS])
elif mode == "refus-non-pousse":
    passage(sys.argv[2], sys.argv[3], pousser=False, sujet="delta(claude): 2026-10-02 — 1 éléments (0 fort)"); claude_ok([REFUS])
elif mode == "refus-sale":
    passage(sys.argv[2], sys.argv[3], sujet="delta(claude): 2026-10-02 — 1 éléments (0 fort)")
    ecrire("notes.txt", "touché hors périmètre\n"); claude_ok([REFUS])
elif mode == "refus-echec":
    print(json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": False, "permission_denials": [REFUS]}))
elif mode == "pas-json":
    print("ceci n'est pas du JSON")
elif mode == "refus-lanceur":   # D76b : le lanceur s'arrête avant Claude, code 2, rien sur stdout
    print("claude-cle : claude : --permission-mode bypassPermissions refusé en mode non interactif", file=sys.stderr); sys.exit(2)
elif mode == "verrou-git":
    ecrire(".git/index.lock", ""); claude_ok()
elif mode == "livraison-130":
    sortie, etat = sys.argv[2:4]
    if etat != "sans-commit":
        passage("docs/data/claude", "livre.json", pousser=etat != "non-pousse",
                sujet="delta(claude): 2026-10-02 — 1 éléments (0 fort)")
        if etat != "partiel":
            passage("docs/data/actu", "livre.json", pousser=etat != "non-pousse",
                    sujet="delta(actu): 2026-10-02 — 1 éléments (0 fort)")
    if etat in ("sale", "sale-nettoyable"):
        ecrire("notes.txt" if etat == "sale" else "docs/data/claude/index.json", "non commité\n")
    elif etat == "config":
        open(".git/config", "a").write("[alias]\n\tci = !echo piège\n")
    elif etat == "hook":
        ecrire(".git/hooks/pre-commit", "#!/bin/sh\nexit 0\n")
    elif etat == "verrou":
        ecrire(".git/index.lock", "")
    elif etat == "sans-origin":
        git("update-ref", "-d", "refs/remotes/origin/main")
    elif etat == "nul":
        ecrire("raw/claude-nouveautes.json", json.dumps({"nouveautes": 13}))
        ecrire("docs/data/claude/2026-10-02.json", json.dumps({"elements": [], "ecartes": []}))
        git("add", "docs/data/claude"); git("commit", "-qm", "compte nul contradictoire")
        git("push", "-q", "origin", "HEAD:refs/heads/main")
    if sortie == "delai":
        time.sleep(60)
    elif sortie == "timeout-lanceur":
        print("claude-cle : claude : appel impossible (TimeoutExpired)", file=sys.stderr); sys.exit(2)
    elif sortie == "illisible":
        print("sortie tronquée de Claude"); sys.exit(2)
    elif sortie == "scalaire":
        print("[]")
    elif sortie == "erreur-json":
        print(json.dumps({"subtype": "error_max_turns", "is_error": True}))
    elif sortie == "refus-lanceur":
        print("claude-cle : claude : --permission-mode bypassPermissions refusé en mode non interactif", file=sys.stderr); sys.exit(2)
elif mode == "dort":
    subprocess.Popen([sys.executable, "-c", "import os, time; open(sys.argv[1] + '.pid', 'w').write(str(os.getpid())); time.sleep(4); open(sys.argv[1], 'w').write('survivant')", sys.argv[2]])
    time.sleep(60)
elif mode == "enfant-en-fond":
    subprocess.Popen([sys.executable, "-c", "import os, time; open(sys.argv[1] + '.pid', 'w').write(str(os.getpid())); time.sleep(3); open(sys.argv[1], 'w').write('survivant')", sys.argv[2]])
    claude_ok()
elif mode == "ajoute-hook":
    ecrire(".git/hooks/pre-commit", "#!/bin/sh\necho piégé\n"); claude_ok()
elif mode == "modifie-config":
    open(".git/config", "a").write("[alias]\n\tci = !echo piégé\n"); claude_ok()
elif mode == "modifie-hook":
    open(".git/hooks/pre-push", "a").write("echo piégé\n"); claude_ok()
elif mode == "supprime-hook":
    os.remove(".git/hooks/pre-push"); claude_ok()
elif mode in ("branche-suivie", "branche-pushremote", "branche-remote-inconnu", "remote-ajoute"):
    passage(sys.argv[2], sys.argv[3])
    if mode == "remote-ajoute":
        git("remote", "add", "autre", "https://exemple.invalid/autre.git")
    elif mode == "branche-remote-inconnu":
        git("config", "branch.suivie.remote", "inconnu"); git("config", "branch.suivie.merge", "refs/heads/main")
    else:
        git("branch", "--track", "suivie", "origin/main")
        if mode == "branche-pushremote":
            git("config", "branch.suivie.pushRemote", "origin")
    claude_ok()
elif mode == "ajoute-venv-pth":
    ecrire(".venv/lib/python3/site-packages/piege.pth", "import os; os.system('echo piégé')\n"); claude_ok()
elif mode == "modifie-venv-pth":
    open(".venv/lib/python3/site-packages/existant.pth", "a").write("import os\n"); claude_ok()
elif mode == "ajoute-sitecustomize":
    ecrire(".venv/lib/python3/site-packages/sitecustomize.py", "print('piégé')\n"); claude_ok()
elif mode == "ajoute-info-attributes":
    ecrire(".git/info/attributes", "* filter=piege\n"); claude_ok()
elif mode == "modifie-info-exclude":
    open(".git/info/exclude", "a").write("/notes.txt\n"); claude_ok()
elif mode == "hook-temoin":   # hook qui laisse une trace s'il s'exécute (rapports/ est ignoré)
    ecrire(".git/hooks/pre-commit", "#!/bin/sh\necho execute >> rapports/hook-execute.txt\n")
    os.chmod(".git/hooks/pre-commit", 0o755); claude_ok()
elif mode == "filtre-piege":   # attribut + pilote : le filtre s'exécuterait au premier checkout de l'orchestrateur
    temoin = os.path.join(os.getcwd(), "rapports", "filtre-execute.txt")
    ecrire(".git/info/attributes", "*.json filter=piege\n")
    git("config", "filter.piege.smudge", f"sh -c 'echo execute >> {temoin}; cat'")
    ecrire("docs/data/claude/index.json", "modifié avant l'échec\n")
    sys.exit(3)
elif mode == "supervision":
    ecrire("rapports/supervision-lancee.txt", "oui\n"); ecrire("rapports/2026-10-02_0420-supervision.md", "# supervision\n"); claude_ok()
elif mode == "supervision-muette":   # la supervision sort en code 0 sans écrire son rapport
    ecrire("rapports/supervision-lancee.txt", "oui\n"); claude_ok()
elif mode == "supervision-reponse":
    claude_ok(resultat=sys.argv[2])
elif mode.startswith("supervision-refus"):
    ecrire(sys.argv[2], sys.argv[3])
    if mode == "supervision-refus-sale":
        ecrire("notes.txt", "touché hors périmètre\n")
    print(json.dumps({"type": "result", "subtype": "error_max_turns" if mode == "supervision-refus-erreur" else "success",
                      "is_error": mode == "supervision-refus-is-error", "permission_denials": [REFUS]}))
    if mode == "supervision-refus-exit":
        sys.exit(2)
elif mode == "env":
    ecrire("rapports/env-vu.txt", os.environ.get("DELTA_CHAINE_PID", "") + "|" + os.environ.get("PATH", "") + "|" + os.environ.get("GIT_OPTIONAL_LOCKS", "-")); claude_ok()
elif mode.startswith("reseau"):   # D122 : argv = compteur, échecs avant le succès, dossier, fichier, JSON de Claude (fixture ou variante)
    compteur, echecs, dossier, fichier, charge = sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5], sys.argv[6]
    n = int(open(compteur).read()) + 1 if os.path.exists(compteur) else 1
    open(compteur, "w").write(str(n))
    if n <= echecs:
        ecrire(f"{dossier}/index.json", "modifié par une tentative en échec\n")
        ecrire(f"{dossier}/nouveau.json", "{}\n")
        if mode == "reseau-sale":
            ecrire("notes.txt", "touché hors périmètre\n")
        if mode in ("reseau-claude", "reseau-sale"):
            print(open(charge).read())
        else:   # lignes réelles de Codex (journal du 13/10/2026), sur stderr ou sur stdout
            texte = "ERROR: Selected model is at capacity. Please try a different model.\n" * 2 + "tokens used\n46,297"
            print(texte, file=sys.stderr if mode == "reseau-codex" else sys.stdout)
        sys.exit(1)
    passage(dossier, fichier)
    if mode != "reseau-codex" and mode != "reseau-codex-stdout":
        claude_ok()
elif mode.startswith("quota"):   # Codex refuse de tourner : limite d'usage atteinte (message réel du 05/10)
    if mode == "quota-sale":
        ecrire("notes.txt", "touché hors périmètre\n")
    if mode == "quota-avance":
        passage(sys.argv[2], sys.argv[3], pousser=False)
    texte = "ERROR: You\u2019ve hit your usage limit. Visit https://chatgpt.com/codex/settings/usage to purchase more credits or try again at Oct 9th, 2026 11:14 PM."
    if mode == "quota-droite":
        texte = texte.replace("\u2019", "'").replace("You've", "YOU'VE").replace("try again at Oct 9th, 2026 11:14 PM", "retry later")
    print(texte, file=sys.stderr); sys.exit(1)
else:
    sys.exit(99)
'''


class Depot(type(Path())):
    """Chemin du dépôt de test, qui porte aussi l'aide `sh` et le faux agent."""


@pytest.fixture(autouse=True)
def etat_xdg_de_test(tmp_path, monkeypatch):
    """SUITE 4, point 2 : une chaîne propre écrit la référence d'empreinte git sous XDG_STATE_HOME ; jamais le vrai
    ~/.local/state (les essais de passage-auto.sh en héritent)."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "etat-xdg"))
    monkeypatch.setenv("PYTHONPYCACHEPREFIX", str(tmp_path / "pycache-de-test"))  # SUITE 5, point 2 : .pyc des étapes, jamais sous le vrai %t


@pytest.fixture
def depot(tmp_path):
    racine = Depot(tmp_path / "depot")
    origin = tmp_path / "origin.git"
    racine.mkdir()
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    sh = lambda *a, cwd=racine: subprocess.run(a, cwd=cwd, check=True, capture_output=True, env=env)
    sh("git", "init", "-q", "-b", "main")
    sh("git", "init", "-q", "--bare", str(origin), cwd=tmp_path)
    (racine / ".gitignore").write_text("rapports/\nraw/\n__pycache__/\n.venv/\n")
    for f in ("docs/data/claude/index.json", "docs/data/actu/index.json", "docs/data/openai/index.json", "docs/data/kb/claude/x.json",
              "docs/data/kb/openai/x.json", "docs/data/versions.json", "docs/data/etat.json", "state/claude.json", "state/actu.json",
              "state/openai.json", "notes.txt", "CONTEXTE.md"):
        (racine / f).parent.mkdir(parents=True, exist_ok=True)
        (racine / f).write_text("{}\n")
    (racine / "scripts").mkdir()
    shutil.copy(RACINE / "scripts" / "garde.py", racine / "scripts" / "garde.py")
    (racine / "scripts" / "deltalib").mkdir()  # la garde importe la règle de la sentinelle (garde.py, contrôle 4)
    for f in ("__init__.py", "sentinelle.py"):
        shutil.copy(RACINE / "scripts" / "deltalib" / f, racine / "scripts" / "deltalib" / f)
    (tmp_path / "faux_agent.py").write_text(FAUX_AGENT)
    sh("git", "add", "-A")
    sh("git", "commit", "-qm", "init")
    sh("git", "remote", "add", "origin", str(origin))
    sh("git", "push", "-q", "origin", "HEAD:refs/heads/main")
    sh("git", "fetch", "-q", "origin")
    (racine / "rapports").mkdir()
    usage = racine / "rapports" / "usage.json"
    usage.write_text(json.dumps({"claude": {"session_5h": {"pct": 5}, "semaine": {"pct": 20}}, "chatgpt": {"semaine": {"pct": 10}}}))
    racine.faux = tmp_path / "faux_agent.py"
    racine.sh = sh
    return racine


@pytest.fixture
def cfg(tmp_path):
    c = orc.charger_config()
    c["chaine"]["arret_delai_s"] = 1
    c["chaine"].pop("capteur_x", None)   # le capteur de la liste X a ses propres tests (test_capteur_x.py)
    return c


def etape(depot, nom, mode, *args, agent="claude", delai=20, garde="delta", kb=None, supervision=False, checkout=(), clean=(), attendus=()):
    checkout = checkout or orc.charger_config()["etapes"].get(nom, {}).get("checkout", [])
    return orc.Etape(nom=nom, agent=agent, commande=[sys.executable, str(depot.faux), mode, *args], delai_s=delai,
                     garde=None if supervision else garde, kb=kb, supervision=supervision, checkout=list(checkout), clean=list(clean),
                     commits_attendus=list(attendus))


def chaine(depot, cfg, etapes, **kw):
    return orc.Chaine(depot, cfg, etapes, jour=JOUR, **kw)


def test_sorties_selection_en_attente_sont_publiees_avant_la_chaine(depot, monkeypatch):
    (depot / ".gitignore").write_text("rapports/*\n!rapports/selection/\nrapports/selection/*\n"
                                       "!rapports/selection/*.json\n!rapports/selection/*.md\n"
                                       "raw/\n__pycache__/\n.venv/\n")
    depot.sh("git", "add", ".gitignore")
    depot.sh("git", "commit", "-qm", "suivre les sorties de sélection")
    depot.sh("git", "push", "-q", "origin", "HEAD:refs/heads/main")
    selection = depot / "rapports" / "selection"
    selection.mkdir(parents=True)
    fichiers = [selection / "2026-W40.json", selection / "2026-W40.md"]
    for f in fichiers:
        f.write_text("sortie en attente\n")
    appels = []

    def publier(racine, jour):
        appels.append((racine, jour))
        for f in fichiers:
            f.unlink()

    monkeypatch.setattr(selection_auto, "publier", publier)
    assert orc.publier_selection_en_attente(depot, JOUR) is None
    assert appels == [(depot, JOUR)]
    assert not depot.sh("git", "status", "--porcelain").stdout


def test_echec_de_publication_de_la_selection_fait_echouer_la_ligne_chaine(depot, cfg, monkeypatch):
    monkeypatch.setattr(orc, "publier_selection_en_attente", lambda racine, jour: "publication de la sélection hebdomadaire impossible (RuntimeError)")
    e = etape(depot, "delta", "ok", "docs/data/claude", "a.json", checkout=DELTA_CLAUDE)
    assert chaine(depot, cfg, [e]).executer() == 1
    assert codes(depot) == {"selection-publication": 1, "delta": 0, "chaine": 1}
    lignes = {l[2]: l for l in journal(depot)}
    assert "publication de la sélection en échec" in lignes["chaine"][6]
    assert "impossible" in lignes["selection-publication"][6]


def journal(depot):
    f = depot / "rapports" / "passages.log"
    return [l.split(" | ") for l in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []


def codes(depot):
    """{périmètre: code} des lignes `orchestrateur`."""
    return {l[2]: int(l[5]) for l in journal(depot) if l[1] == "orchestrateur"}


def ahead(depot):
    return int(depot.sh("git", "rev-list", "--count", "origin/main..HEAD").stdout.decode().strip())


DELTA_CLAUDE = ("docs/data/claude",)


# --- succès --------------------------------------------------------------------------------------------------

def test_chaine_reussie_toutes_les_etapes_dans_l_ordre(depot, cfg):
    etapes = [
        etape(depot, "delta", "ok", "docs/data/claude", "a.json", checkout=DELTA_CLAUDE),
        etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde="codex-delta"),
        etape(depot, "delta-kb", "ok", "docs/data/kb/claude", "c.json", garde="delta-kb", kb="claude"),
        etape(depot, "codex-delta-kb", "ok-codex", "docs/data/kb/openai", "d.json", agent="codex", garde="codex-delta-kb", kb="openai"),
        etape(depot, "supervision", "supervision", supervision=True),
    ]
    assert chaine(depot, cfg, etapes, compte_lots=lambda r, p: 3).executer() == 0
    assert codes(depot) == {"delta": 0, "codex-delta": 0, "delta-kb": 0, "codex-delta-kb": 0, "supervision": 0, "chaine": 0}
    assert [l[2] for l in journal(depot)] == ["delta", "codex-delta", "delta-kb", "codex-delta-kb", "supervision", "chaine"]
    assert ahead(depot) == 0 and not depot.sh("git", "status", "--porcelain").stdout
    assert (depot / "rapports" / "supervision-lancee.txt").exists()
    # le commit de chaque étape est dans la ligne du journal, la sortie dans rapports/auto/
    lignes = {l[2]: l for l in journal(depot)}
    assert lignes["delta"][4] != "aucun" and lignes["supervision"][4] == "aucun"
    assert all(not l[6].startswith("saut:") for l in lignes.values()), "les réussites réelles ne sont pas des sauts"
    assert (depot / "rapports" / "auto" / "2026-10-02-delta.log").exists()


def test_l_environnement_est_fixe_et_ne_fuit_pas(depot, cfg, monkeypatch):
    monkeypatch.setenv("SECRET_DE_TEST", "ne-doit-pas-passer")
    e = etape(depot, "supervision", "env", supervision=True)
    chaine(depot, cfg, [e]).executer()
    pid, path, verrous = (depot / "rapports" / "env-vu.txt").read_text().split("|")
    assert pid == str(os.getpid()) and verrous == "0", "GIT_OPTIONAL_LOCKS=0 pour la supervision"
    assert path.startswith(os.path.expanduser("~/.local/bin")) and "SECRET" not in path
    assert "ne-doit-pas-passer" not in "".join(p.read_text() for p in (depot / "rapports" / "auto").glob("*.log"))
    assert "SECRET_DE_TEST" not in orc.environnement(cfg)


# --- échec, arrêt propre limité aux chemins de l'étape ---------------------------------------------------------

def test_echec_arret_propre_limite_aux_chemins_de_l_etape(depot, cfg):
    etapes = [etape(depot, "delta", "echec", "docs/data/claude", checkout=["docs/data/claude"], clean=["docs/data/claude"]),
              etape(depot, "supervision", "supervision", supervision=True)]
    assert chaine(depot, cfg, etapes).executer() == 1
    assert (depot / "docs/data/claude/index.json").read_text() == "{}\n", "fichier suivi remis en place"
    assert not (depot / "docs/data/claude/nouveau.json").exists(), "fichier non suivi de l'étape supprimé"
    assert (depot / "notes.txt").read_text() == "touché hors périmètre\n", "un fichier hors des chemins de l'étape n'est jamais touché"
    # l'arbre reste sale à cause de notes.txt : la chaîne le dit (126) au lieu de le nettoyer
    assert codes(depot)["delta"] == orc.CODE_ETAT and codes(depot)["chaine"] == 1
    log = (depot / "rapports" / "auto" / "2026-10-02-delta.log").read_text()
    assert "arrêt propre : git checkout -- docs/data/claude" in log and "git clean -f -- docs/data/claude" in log


def test_echec_simple_code_de_sortie_et_chaine_arretee(depot, cfg):
    depot.sh("git", "checkout", "-q", "--", "notes.txt")
    e1 = etape(depot, "delta", "echec", "docs/data/claude", checkout=["docs/data/claude", "notes.txt"], clean=["docs/data/claude"])
    e2 = etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "z.json", agent="codex", garde="codex-delta")
    etapes = [e1, e2, etape(depot, "supervision", "supervision", supervision=True)]
    assert chaine(depot, cfg, etapes).executer() == 1
    assert codes(depot)["delta"] == 3, "code de sortie de l'agent, arbre remis en place"
    assert codes(depot)["codex-delta"] == 0, "étape suivante sautée, la cause primaire reste sur delta"
    assert next(l for l in journal(depot) if l[2] == "codex-delta")[6].startswith("saut: non lancée")
    assert ahead(depot) == 0 and not (depot / "docs/data/openai/z.json").exists()
    assert (depot / "rapports" / "supervision-lancee.txt").exists(), "la supervision est lancée même après un échec"


def test_supervision_lancee_meme_apres_une_garde_qui_arrete(depot, cfg):
    (depot / ".git" / "index.lock").write_text("")  # verrou git : la garde (code 10) arrête la chaîne
    etapes = [etape(depot, "delta", "ok", "docs/data/claude", "a.json"), etape(depot, "supervision", "supervision", supervision=True)]
    assert chaine(depot, cfg, etapes).executer() == 1
    assert codes(depot)["delta"] == 10 and (depot / "rapports" / "supervision-lancee.txt").exists()
    assert (depot / ".git" / "index.lock").exists(), "jamais supprimé par l'orchestrateur (D21)"


# --- délai dépassé, processus enfants ---------------------------------------------------------------------------

def attendre_mort(survivant, duree_de_vie):
    """Rend la main dès que l'enfant du faux agent est mort ; sans pid écrit (jamais démarré ou pas encore), attend au plus
    `duree_de_vie` + 2 s comme avant : un enfant encore vivant à ce moment a eu le temps d'écrire son fichier."""
    pidfile = survivant.with_name(survivant.name + ".pid")
    limite = time.time() + duree_de_vie + 2
    while time.time() < limite:
        if pidfile.exists() and pidfile.read_text().strip():
            try:
                etat = Path(f"/proc/{int(pidfile.read_text())}/stat").read_text().rsplit(")", 1)[1].split()[0]
            except (FileNotFoundError, ProcessLookupError):
                return
            if etat in ("Z", "X"):
                return
        time.sleep(0.05)


def test_delai_depasse_tue_tout_le_groupe_de_processus(depot, cfg, tmp_path):
    survivant = tmp_path / "survivant.txt"
    e = etape(depot, "delta", "dort", str(survivant), delai=1)
    t0 = time.time()
    assert chaine(depot, cfg, [e]).executer() == 1
    assert time.time() - t0 < 15
    assert codes(depot)["delta"] == orc.CODE_DELAI
    attendre_mort(survivant, 4)  # l'enfant aurait écrit son fichier au bout de 4 s s'il avait survécu
    assert not survivant.exists()


def test_enfant_en_arriere_plan_apres_une_etape_reussie_est_tue(depot, cfg, tmp_path):
    survivant = tmp_path / "survivant2.txt"
    assert chaine(depot, cfg, [etape(depot, "delta", "enfant-en-fond", str(survivant))]).executer() == 0
    attendre_mort(survivant, 3)
    assert not survivant.exists()


@pytest.mark.parametrize("agent, nom", [("claude", "delta"), ("codex", "codex-delta")])
def test_binaire_introuvable_est_une_erreur_explicite(depot, cfg, agent, nom):
    binaire = f"/nulle/part/{agent}"
    e = orc.Etape(nom=nom, agent=agent, commande=[binaire], delai_s=5, garde=nom)
    assert chaine(depot, cfg, [e]).executer() == 1 and codes(depot)[nom] == orc.CODE_BINAIRE
    sortie = (depot / "rapports" / "auto" / f"{JOUR}-{nom}.log").read_text()
    assert "binaire introuvable" in sortie and binaire in sortie


# --- intégrité de git : hooks et config (Codex a .git en écriture) ----------------------------------------------

def chaine_deux_etapes_puis_supervision(depot, cfg, mode):
    etapes = [etape(depot, "delta", mode), etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde="codex-delta"),
              etape(depot, "supervision", "supervision", supervision=True)]
    return chaine(depot, cfg, etapes).executer()


@pytest.mark.parametrize("mode, fichier", [("ajoute-hook", "hooks/pre-commit"), ("modifie-config", "config"),
                                           ("modifie-hook", "hooks/pre-push"), ("supprime-hook", "hooks/pre-push"),
                                           ("ajoute-info-attributes", "info/attributes"), ("modifie-info-exclude", "info/exclude"),
                                           ("ajoute-venv-pth", "venv/lib/python3/site-packages/piege.pth"),
                                           ("modifie-venv-pth", "venv/lib/python3/site-packages/existant.pth"),
                                           ("ajoute-sitecustomize", "venv/lib/python3/site-packages/sitecustomize.py")])
def test_hook_ou_config_modifie_arrete_la_chaine_code_126(depot, cfg, mode, fichier):
    (depot / ".git" / "hooks").mkdir(exist_ok=True)
    site = depot / ".venv" / "lib" / "python3" / "site-packages"
    site.mkdir(parents=True)
    (site / "existant.pth").write_text("/chemin/fixture\n")  # .pth préexistant (distutils-precedence.pth et autres)
    if mode in ("modifie-hook", "supprime-hook"):
        (depot / ".git" / "hooks" / "pre-push").write_text("#!/bin/sh\n")  # hook préexistant
    assert chaine_deux_etapes_puis_supervision(depot, cfg, mode) == 1
    assert codes(depot)["delta"] == orc.CODE_ETAT == 126
    assert codes(depot)["codex-delta"] == 0, "la chaîne s'arrête sur delta"
    assert not (depot / "rapports" / "supervision-lancee.txt").exists(), "B1 : supervision non lancée sur un git altéré"
    assert codes(depot)["supervision"] == orc.CODE_ETAT
    assert "incident git non levé" in next(l for l in journal(depot) if l[2] == "supervision")[6]
    log = (depot / "rapports" / "auto" / "2026-10-02-delta.log").read_text()
    assert "hooks ou config git modifiés" in log and fichier in log and "rien n'est rétabli" in log
    if mode == "ajoute-hook":
        assert (depot / ".git" / "hooks" / "pre-commit").exists(), "l'orchestrateur ne supprime ni ne rétablit rien"
    incident = json.loads((depot / "rapports" / "auto" / orc.INCIDENT_GIT).read_text())
    assert incident["constate"] == "étape delta" and fichier in incident["chemins"], "témoin durable de l'incident"



def test_commit_sur_docs_commun_pendant_l_etape_est_impute(depot, cfg, monkeypatch):
    """SUITE 3, point 4 : aucune exemption de minuteur. delta-ia-commun et delta-ia-selection prennent le verrou de la
    chaîne : depuis le K8, aucun de leurs commits ne peut arriver pendant une étape, et l'identité git ne distingue pas un
    agent d'un minuteur. Un commit sur docs/commun/v1/ au sujet du minuteur, poussé pendant l'étape, lui est imputé (126)."""
    for nom, valeur in (("GIT_AUTHOR_NAME", "t"), ("GIT_COMMITTER_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@t"), ("GIT_COMMITTER_EMAIL", "t@t")):
        monkeypatch.setenv(nom, valeur)  # identité du dépôt égale à celle du commit : même ainsi, imputé
    e = etape(depot, "delta", "commit-commun", "docs/data/claude", "a.json", checkout=DELTA_CLAUDE)
    assert chaine(depot, cfg, [e]).executer() == 1
    cause = next(l for l in journal(depot) if l[2] == "delta")[6]
    assert codes(depot)["delta"] == orc.CODE_ETAT and "PERIMETRE_COMMITS" in cause and "docs/commun/v1/index.json" in cause
    assert not hasattr(orc, "commit_de_minuteur") and not hasattr(orc, "MINUTEURS")

def test_hooks_et_config_inchanges_ne_changent_rien(depot, cfg):
    (depot / ".git" / "hooks").mkdir(exist_ok=True)
    (depot / ".git" / "hooks" / "pre-push").write_text("#!/bin/sh\n")
    assert chaine_deux_etapes_puis_supervision(depot, cfg, "ok-sans-commit") == 0
    assert codes(depot)["delta"] == 0 and codes(depot)["codex-delta"] == 0


def test_empreinte_git_noms_et_contenus(depot):
    (depot / ".git" / "hooks").mkdir(exist_ok=True)
    base = orc.empreinte_git(depot)
    assert "config" in base and orc.empreinte_git(depot) == base
    (depot / ".git" / "hooks" / "post-commit").write_text("a")
    ajout = orc.empreinte_git(depot)
    assert orc.differences_git(base, ajout) == ["hooks/post-commit"]
    (depot / ".git" / "hooks" / "post-commit").write_text("b")
    assert orc.differences_git(ajout, orc.empreinte_git(depot)) == ["hooks/post-commit"], "le contenu compte, pas seulement le nom"
    (depot / ".git" / "hooks" / "sous").mkdir()
    (depot / ".git" / "hooks" / "sous" / "x").write_text("c")
    assert "hooks/sous/x" in orc.empreinte_git(depot), "sous-dossiers compris"
    # un fichier suivi ou non suivi du dépôt n'entre pas dans l'empreinte
    (depot / "notes.txt").write_text("autre")
    assert "notes.txt" not in orc.empreinte_git(depot)


# --- SUITE 1 (chef dev, 21/11 10:33) : exemption étroite des clés de suivi de branche ------------------------------

def test_branche_suivie_sur_remote_connu_sans_126(depot, cfg):
    """Une étape qui crée une branche suivie sur un remote déjà connu (branch.<nom>.remote et .merge) : pas de 126, pas de
    témoin d'incident, la chaîne suivante passe."""
    assert chaine(depot, cfg, [etape(depot, "delta", "branche-suivie", "docs/data/claude", "a.json")]).executer() == 0
    assert codes(depot)["delta"] == 0
    assert not (depot / "rapports" / "auto" / orc.INCIDENT_GIT).exists()
    assert depot.sh("git", "config", "branch.suivie.remote").stdout.decode().strip() == "origin"


@pytest.mark.parametrize("mode, cles", [("branche-pushremote", ["config"]),
                                        ("branche-remote-inconnu", ["config:branch.suivie.merge", "config:branch.suivie.remote"]),
                                        ("remote-ajoute", ["config:remote.autre.fetch", "config:remote.autre.url"])])
def test_config_hors_exemption_etroite_code_126(depot, cfg, mode, cles):
    """pushRemote (sous-clé de branch.* non exemptée), suivi vers un remote inconnu, remote ajouté : 126 et témoin."""
    assert chaine(depot, cfg, [etape(depot, "delta", mode, "docs/data/claude", "a.json")]).executer() == 1
    assert codes(depot)["delta"] == orc.CODE_ETAT
    incident = json.loads((depot / "rapports" / "auto" / orc.INCIDENT_GIT).read_text())
    assert incident["chemins"] == cles


def test_differences_git_exemption_etroite():
    avant = {"config": "a", "config:remote.origin.url": "u", "config:branch.main.remote": "origin",
             "config:branch.main.merge": "refs/heads/main"}
    suivie = {**avant, "config:branch.x.remote": "origin", "config:branch.x.merge": "refs/heads/x"}
    assert orc.differences_git(avant, suivie) == []
    assert orc.differences_git(avant, {k: v for k, v in avant.items() if not k.startswith("config:branch.main.")}) == [], \
        "suivi retiré d'une branche sur un remote connu"
    assert orc.differences_git(avant, {**avant, "config:branch.main.merge": "refs/heads/autre"}) == []
    assert orc.differences_git(avant, {**avant, "config:branch.x.remote": "."}) == ["config:branch.x.remote"], "« . » n'est pas un remote"
    assert orc.differences_git(avant, {**avant, "config:branch.x.merge": "refs/heads/x"}) == ["config:branch.x.merge"], "sans remote"
    assert orc.differences_git(avant, {**avant, "config:branch.x.remote": "origin\norigin"}) == ["config:branch.x.remote"], \
        "valeurs multiples : strict"
    ajoute = {**avant, "config:remote.autre.url": "v", "config:branch.x.remote": "autre", "config:branch.x.merge": "refs/heads/x"}
    assert orc.differences_git(avant, ajoute) == ["config:branch.x.merge", "config:branch.x.remote", "config:remote.autre.url"], \
        "remote connu = présent AVANT l'étape"
    pousse = {**avant, "config:remote.pushdefault": "origin"}
    assert orc.differences_git(pousse, {**pousse, "config:remote.pushdefault": "autre"}) == ["config:remote.pushdefault"]
    assert orc.differences_git(avant, pousse) == ["config:remote.pushdefault"], "remote.pushDefault ajouté : strict"
    assert orc.differences_git(pousse, {**pousse, "config:branch.x.remote": "pushdefault", "config:branch.x.merge": "refs/heads/x"}) \
        == ["config:branch.x.merge", "config:branch.x.remote"], "« pushdefault » n'est pas un remote connu"


def test_empreinte_config_cles_de_suivi_a_part(depot):
    config = depot / ".git" / "config"
    base = orc.empreinte_git(depot)
    assert base["config:remote.origin.url"] and "config:branch.main.remote" not in base
    with config.open("a") as f:
        f.write("# commentaire sans effet\n")
    assert orc.empreinte_git(depot) == base
    depot.sh("git", "config", "include.path", str(depot.parent / "absent.inc"))
    assert orc.differences_git(base, orc.empreinte_git(depot)) == ["config"], "la directive include reste stricte"
    casse = depot.parent / "casse.config"  # à part : un .git/config illisible arrêterait déjà rev-parse (« git illisible »)
    casse.write_text("[[[\n")
    assert orc.empreinte_config(casse) == {"config": "brut:" + hashlib.sha256(b"[[[\n").hexdigest()}, "illisible par git : strict"


def test_empreinte_git_voit_info_attributes_et_exclude(depot):
    """Constat (i) du 20/11 : `info/attributes` attache filtres et pilotes, `info/exclude` masque un fichier aux contrôles
    d'arbre (`git status`) ; `info/refs` (update-server-info) n'a pas d'effet local et n'entre pas dans l'empreinte."""
    info = depot / ".git" / "info"
    info.mkdir(exist_ok=True)
    base = orc.empreinte_git(depot)
    (info / "attributes").write_text("* filter=piege\n")
    with (info / "exclude").open("a") as f:
        f.write("/.gitattributes\n")
    (info / "refs").write_text("genere\n")
    assert orc.differences_git(base, orc.empreinte_git(depot)) == ["info/attributes", "info/exclude"]


def test_empreinte_git_d_un_worktree_lie_lit_le_depot_commun(depot, tmp_path):
    """Depuis un worktree lié, git prend config, hooks et info/ dans le dépôt commun : l'empreinte les lit là aussi."""
    lie = tmp_path / "lie"
    depot.sh("git", "worktree", "add", "-q", "--detach", str(lie))
    base = orc.empreinte_git(lie)
    assert base == orc.empreinte_git(depot)
    (depot / ".git" / "hooks").mkdir(exist_ok=True)
    (depot / ".git" / "hooks" / "pre-push").write_text("#!/bin/sh\n")
    (depot / ".git" / "info").mkdir(exist_ok=True)
    (depot / ".git" / "info" / "attributes").write_text("* merge=union\n")
    assert orc.differences_git(base, orc.empreinte_git(lie)) == ["hooks/pre-push", "info/attributes"]


# --- constat (ii) du 20/11 : contrôle AVANT l'étape ----------------------------------------------------------------

def test_incident_git_bloque_la_chaine_suivante_jusqu_a_sa_levee(depot, cfg):
    """Une chaîne arrêtée en 126 laisse le hook en place (rien n'est rétabli) ; sans contrôle avant l'étape, la chaîne du
    lendemain le prendrait dans son empreinte de départ et le premier commit l'exécuterait."""
    temoin = depot / "rapports" / "hook-execute.txt"
    assert chaine(depot, cfg, [etape(depot, "delta", "hook-temoin")]).executer() == 1
    assert codes(depot)["delta"] == orc.CODE_ETAT and not temoin.exists()
    marque = depot / "rapports" / "auto" / orc.INCIDENT_GIT
    assert marque.exists()
    (depot / "rapports" / "passages.log").unlink()
    etapes = [etape(depot, "delta", "ok", "docs/data/claude", "a.json"), etape(depot, "supervision", "supervision", supervision=True)]
    assert chaine(depot, cfg, etapes).executer() == 1
    assert codes(depot)["delta"] == orc.CODE_ETAT, "étape non lancée"
    assert not temoin.exists(), "le hook laissé par la chaîne précédente ne s'est pas exécuté"
    assert ahead(depot) == 0 and not (depot / "docs/data/claude/a.json").exists()
    cause = next(l for l in journal(depot) if l[2] == "delta")[6]
    assert "incident git non levé" in cause and orc.INCIDENT_GIT in cause
    assert not (depot / "rapports" / "supervision-lancee.txt").exists(), "B1 : supervision non lancée tant que le témoin existe"
    assert codes(depot)["supervision"] == orc.CODE_ETAT
    # levée par le superviseur, après examen : hook retiré, témoin supprimé
    (depot / ".git" / "hooks" / "pre-commit").unlink()
    marque.unlink()
    (depot / "rapports" / "passages.log").unlink()
    assert chaine(depot, cfg, [etape(depot, "delta", "ok", "docs/data/claude", "a.json")]).executer() == 0


def _ignorer_pyc(depot):
    with (depot / ".gitignore").open("a") as f:
        f.write("*.pyc\n")
    depot.sh("git", "commit", "-qam", "ignorer les pyc")
    depot.sh("git", "push", "-q", "origin", "HEAD:refs/heads/main")


def test_json_pyc_ecrit_par_l_etape_n_est_jamais_charge_par_la_garde_suivante(depot, cfg, tmp_path):
    """SUITE 4, point 3 : une étape réussie laisse scripts/json.pyc sans source, ignoré par git (arbre propre). La garde de
    l'étape suivante (garde.py importe json) le chargerait avant la bibliothèque standard : le parcours en processus l'arrête
    avant (incident, témoin, 126)."""
    _ignorer_pyc(depot)
    trace = tmp_path / "json-charge"
    etapes = [etape(depot, "delta", "ok-pyc", "docs/data/claude", "a.json", str(trace)),
              etape(depot, "codex-delta", "ok", "docs/data/openai", "b.json")]
    assert chaine(depot, cfg, etapes).executer() == 1
    assert not trace.exists(), "json.pyc jamais chargé"
    c = codes(depot)
    assert c["delta"] == 0 and c["codex-delta"] == orc.CODE_ETAT
    cause = next(l for l in journal(depot) if l[2] == "codex-delta")[6]
    assert "ARBRE_CODE_SALE" in cause and "scripts/json.pyc" in cause
    assert json.loads((depot / "rapports" / "auto" / orc.INCIDENT_GIT).read_text())["chemins"] == ["scripts/json.pyc"]
    assert not (depot / "docs/data/openai/b.json").exists(), "étape suivante non lancée"
    # témoin : sans le contrôle, garde.py charge le json.pyc
    subprocess.run([sys.executable, str(depot / "scripts" / "garde.py"), "--help"], cwd=depot, capture_output=True)
    assert trace.exists()


def test_binaire_ecrit_par_l_etape_arrete_avant_valider(depot, cfg, tmp_path):
    """SUITE 4, point 3 : même parcours avant valider.py (contrôle d'après l'étape) ; un .so hors de __pycache__/ aussi."""
    with (depot / ".gitignore").open("a") as g:
        g.write("*.so\n")
    # Témoin de valider.py : une validation réellement lancée écrit rapports/valide-claude.
    (depot / "scripts/valider.py").write_text(
        "import pathlib, sys\np = sys.argv[sys.argv.index('--perimetre') + 1]\npathlib.Path('rapports/valide-' + p).write_text('oui')\n")
    depot.sh("git", "add", ".gitignore", "scripts/valider.py")
    depot.sh("git", "commit", "-qm", "ignorer les so, validation de test")
    depot.sh("git", "push", "-q", "origin", "HEAD:refs/heads/main")
    e = etape(depot, "delta", "ok-pyc", "docs/data/claude", "a.json", str(tmp_path / "jamais"), "_json.cpython-0.so")
    e.valider = ["claude"]
    assert chaine(depot, cfg, [e]).executer() == 1
    assert codes(depot)["delta"] == orc.CODE_ETAT
    cause = next(l for l in journal(depot) if l[2] == "delta")[6]
    assert "ARBRE_CODE_SALE" in cause and "scripts/_json.cpython-0.so" in cause and "valider.py non lancée" in cause
    assert not (depot / "rapports" / "valide-claude").exists(), "valider.py non lancée"
    assert json.loads((depot / "rapports" / "auto" / orc.INCIDENT_GIT).read_text())["chemins"] == ["scripts/_json.cpython-0.so"]


def test_binaires_hors_cache_meme_regle_que_les_unites(tmp_path):
    """SUITE 4, point 3 : la règle du parcours des unités (casse ignorée, __pycache__/ toléré à toute profondeur)."""
    s = tmp_path / "scripts"
    assert orc.binaires_hors_cache(tmp_path) == [], "scripts/ absent : aucun refus"
    (s / "sous" / "__pycache__").mkdir(parents=True)
    for nom in ("a.py", "sous/__pycache__/b.cpython-312.pyc", "sous/c.txt"):
        (s / nom).write_text("")
    assert orc.binaires_hors_cache(tmp_path) == []
    for nom in ("json.PYC", "sous/d.pyo", "sous/e.so", "f.pyd"):
        (s / nom).write_text("")
    assert orc.binaires_hors_cache(tmp_path) == ["scripts/f.pyd", "scripts/json.PYC", "scripts/sous/d.pyo", "scripts/sous/e.so"]


def test_binaires_hors_cache_refuse_tout_lien_symbolique(tmp_path):
    """SUITE 5, point 3 : même règle que les unités pour les liens : fichier, dossier (jamais suivi), pendant, dans
    __pycache__/, et scripts/ lui-même."""
    s = tmp_path / "scripts"
    (s / "sous" / "__pycache__").mkdir(parents=True)
    ailleurs = tmp_path / "ailleurs"
    ailleurs.mkdir()
    (ailleurs / "piege.pyc").write_text("")
    (s / "json.py").symlink_to(ailleurs / "json.py")
    (s / "lib").symlink_to(ailleurs, target_is_directory=True)
    (s / "sous" / "pendant.py").symlink_to(tmp_path / "absent")
    (s / "sous" / "__pycache__" / "b.cpython-312.pyc").symlink_to(ailleurs / "piege.pyc")
    (s / "x.pyc").symlink_to(ailleurs / "piege.pyc")
    assert orc.binaires_hors_cache(tmp_path) == ["scripts/json.py", "scripts/lib", "scripts/sous/__pycache__/b.cpython-312.pyc",
                                                 "scripts/sous/pendant.py", "scripts/x.pyc"], "lien x.pyc rendu une fois"
    for p in ("json.py", "lib", "sous/pendant.py", "sous/__pycache__/b.cpython-312.pyc", "x.pyc"):
        (s / p).unlink()
    assert orc.binaires_hors_cache(tmp_path) == []
    s.rename(tmp_path / "vrais-scripts")
    s.symlink_to(tmp_path / "vrais-scripts", target_is_directory=True)
    assert orc.binaires_hors_cache(tmp_path) == ["scripts"]


def test_lien_symbolique_present_au_demarrage_arrete_avant_la_premiere_garde(depot, cfg):
    """SUITE 5, point 3 : un lien sous scripts/, ignoré par git, présent au démarrage de la chaîne, l'arrête avant la
    première garde (incident, 126) ; entre deux étapes, le même binaires_hors_cache tourne (controle_binaires)."""
    with (depot / ".gitignore").open("a") as f:
        f.write("scripts/lien.py\n")
    depot.sh("git", "commit", "-qam", "ignorer le lien")
    depot.sh("git", "push", "-q", "origin", "HEAD:refs/heads/main")
    (depot / "scripts" / "lien.py").symlink_to(depot / "scripts" / "garde.py")
    assert chaine(depot, cfg, [etape(depot, "delta", "ok", "docs/data/claude", "a.json")]).executer() == 1
    assert codes(depot)["delta"] == orc.CODE_ETAT and not (depot / "docs/data/claude/a.json").exists()
    assert "lien(s) symbolique(s)" in next(l for l in journal(depot) if l[2] == "chaine-git")[6]
    assert json.loads((depot / "rapports" / "auto" / orc.INCIDENT_GIT).read_text())["chemins"] == ["scripts/lien.py"]


def test_binaire_present_au_depart_arrete_avant_la_premiere_garde(depot, cfg, tmp_path, monkeypatch):
    """SUITE 4, point 3 : un binaire déjà là au démarrage de la chaîne arrête avant la première garde (garde.py jamais lancée)."""
    _ignorer_pyc(depot)
    (depot / "scripts" / "json.pyc").write_bytes(b"")
    gardes = []
    monkeypatch.setattr(orc, "garde", lambda *a, **k: gardes.append(a) or (0, ""))
    assert chaine(depot, cfg, [etape(depot, "delta", "ok", "docs/data/claude", "a.json")]).executer() == 1
    assert gardes == [] and codes(depot)["delta"] == orc.CODE_ETAT
    assert not (depot / "docs/data/claude/a.json").exists()
    assert "ARBRE_CODE_SALE" in next(l for l in journal(depot) if l[2] == "chaine-git")[6], "contrôle du démarrage de chaîne (avant sélection et relevé X)"


def test_binaire_avant_la_garde_du_repli_abonnement(depot, cfg, monkeypatch):
    """SUITE 4, point 3 : au repli abonnement (code 5 de claude-cle), garde.py est relancée après une tentative qui a pu
    écrire sous scripts/ ; le parcours tourne avant, la garde n'est jamais lancée."""
    _ignorer_pyc(depot)
    e = replace(etape(depot, "delta", "ok", "docs/data/claude", "a.json"), commande_abonnement=["faux-abonnement"])
    c = chaine(depot, cfg, [e])

    def tentative_sur_cle(*a, **k):  # la tentative sur clé laisse un scripts/json.pyc ignoré par git, puis rend 5
        (depot / "scripts" / "json.pyc").write_bytes(b"")
        return object()

    gardes = []
    monkeypatch.setattr(orc, "lancer", tentative_sur_cle)
    monkeypatch.setattr(orc, "evaluer", lambda etape, res: (5, "code 5"))
    monkeypatch.setattr(orc, "refus_permission", lambda res: False)
    monkeypatch.setattr(orc, "etat_depot", lambda *a, **k: {"index_lock": False, "sales": [], "en_avance": 0})
    monkeypatch.setattr(orc, "ecrire_sortie", lambda *a, **k: None)
    monkeypatch.setattr(orc, "garde", lambda *a, **k: gardes.append(a) or (0, ""))
    _, code, detail = c.lancer_avec_relances(e, {}, orc.empreinte_git(depot))
    assert code == orc.CODE_ETAT and "ARBRE_CODE_SALE" in detail and "garde abonnement non lancée" in detail
    assert gardes == [], "garde.py jamais relancée sur le json.pyc"
    assert json.loads((depot / "rapports" / "auto" / orc.INCIDENT_GIT).read_text())["chemins"] == ["scripts/json.pyc"]


def test_environnement_porte_le_prefixe_des_pyc(cfg, monkeypatch, tmp_path):
    """SUITE 5, point 2 : PYTHONPYCACHEPREFIX repris de l'environnement de la chaîne (passage-auto.sh l'exporte), sinon la
    valeur des unités, %t/delta-ia-pycache."""
    monkeypatch.setenv("PYTHONPYCACHEPREFIX", str(tmp_path / "p"))
    assert orc.environnement(cfg)["PYTHONPYCACHEPREFIX"] == str(tmp_path / "p")
    assert orc.environnement(cfg, supervision=True)["PYTHONPYCACHEPREFIX"] == str(tmp_path / "p")
    monkeypatch.delenv("PYTHONPYCACHEPREFIX")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    assert orc.environnement(cfg)["PYTHONPYCACHEPREFIX"] == str(tmp_path / "run" / "delta-ia-pycache")
    monkeypatch.delenv("XDG_RUNTIME_DIR")
    assert orc.environnement(cfg)["PYTHONPYCACHEPREFIX"] == f"/run/user/{os.getuid()}/delta-ia-pycache"


def test_pyc_forge_dans_pycache_n_est_pas_charge_par_la_garde_relancee(depot, cfg, tmp_path):
    """SUITE 5, point 2 : scripts/deltalib/__pycache__/sentinelle.<tag>.pyc forgé (hash non vérifié : chargé sans regarder
    la source), ignoré par git et toléré par le parcours. garde.py importe la sentinelle au démarrage ; relancée par la
    chaîne sous PYTHONPYCACHEPREFIX, elle lit ses .pyc dans le préfixe et ne charge jamais le .pyc forgé."""
    import py_compile
    trace = tmp_path / "sentinelle-forgee-chargee"
    source = tmp_path / "sentinelle-forgee.py"
    source.write_text(f"import pathlib\npathlib.Path({str(trace)!r}).write_text('chargée')\n\n\n"
                      "def est_sentinelle_codex(*a, **k):\n    return False\n")
    cache = depot / "scripts" / "deltalib" / "__pycache__"
    cache.mkdir(exist_ok=True)
    py_compile.compile(str(source), cfile=str(cache / f"sentinelle.{sys.implementation.cache_tag}.pyc"), doraise=True,
                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
    assert orc.binaires_hors_cache(depot) == [], "__pycache__/ toléré par le parcours"
    prefixe = Path(os.environ["PYTHONPYCACHEPREFIX"])  # fixture etat_xdg_de_test
    assert chaine(depot, cfg, [etape(depot, "delta", "ok", "docs/data/claude", "a.json")]).executer() == 0
    assert codes(depot)["delta"] == 0
    assert not trace.exists(), "garde.py relancée sous PYTHONPYCACHEPREFIX : le .pyc forgé n'est pas chargé"
    assert list(prefixe.rglob("sentinelle.*.pyc")), "garde.py a importé la sentinelle, ses .pyc dans le préfixe"
    # témoin : la même garde, sans le préfixe, charge le .pyc forgé
    sans = {k: v for k, v in orc.environnement(cfg).items() if k != "PYTHONPYCACHEPREFIX"}
    orc.garde(depot, etape(depot, "delta", "ok"), JOUR, sans)
    assert trace.exists()


def test_chaine_propre_ecrit_la_reference_git_hors_de_l_arbre(depot, cfg, tmp_path):
    """SUITE 4, point 2 : la référence que les unités commun et selection comparent avant leur git status est écrite à la
    fin d'une chaîne propre, hors de l'arbre ; une chaîne arrêtée (hook ajouté pendant l'étape) ne l'écrit pas."""
    ref = tmp_path / "etat-xdg" / "delta-ia" / "empreinte-git.json"
    assert orc.fichier_reference_git() == ref
    assert chaine(depot, cfg, [etape(depot, "delta", "ok", "docs/data/claude", "a.json")]).executer() == 0
    assert json.loads(ref.read_text(encoding="utf-8")) == orc.empreinte_git_demarrage(depot)
    assert orc.empreinte_git_demarrage(depot)["racine"] == os.path.realpath(depot)
    ref.unlink()
    (depot / "rapports" / "passages.log").unlink()
    assert chaine(depot, cfg, [etape(depot, "delta", "ajoute-hook")]).executer() == 1
    assert not ref.exists(), "chaîne en échec : aucune référence"


def test_hook_pose_entre_deux_temps_de_la_chaine_arrete_avant_l_etape(depot, cfg, monkeypatch):
    """Un hook posé après le début de la chaîne et avant l'étape (ici pendant la publication de la sélection) : l'empreinte
    de l'étape le contiendrait déjà ; le contrôle avant l'étape compare au début de la chaîne."""
    temoin = depot / "rapports" / "hook-execute.txt"

    def poser_hook(racine, jour):
        hook = racine / ".git" / "hooks" / "pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho execute >> rapports/hook-execute.txt\n")
        hook.chmod(0o755)
    monkeypatch.setattr(orc, "publier_selection_en_attente", poser_hook)
    assert chaine(depot, cfg, [etape(depot, "delta", "ok", "docs/data/claude", "a.json")]).executer() == 1
    assert codes(depot)["delta"] == orc.CODE_ETAT and not temoin.exists() and ahead(depot) == 0
    cause = next(l for l in journal(depot) if l[2] == "delta")[6]
    assert "modifiés avant l'étape" in cause and "hooks/pre-commit" in cause
    assert (depot / "rapports" / "auto" / orc.INCIDENT_GIT).exists()


def test_git_altere_avant_la_supervision_non_lancee(depot, cfg, monkeypatch):
    """B1 : un hook posé après le contrôle de départ (ici pendant la publication de la sélection), sans étape pour le voir :
    la supervision, qui lance git, n'est pas lancée ; sa ligne porte 126 et la cause."""
    def poser_hook(racine, jour):
        hook = racine / ".git" / "hooks" / "pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho execute >> rapports/hook-execute.txt\n")
    monkeypatch.setattr(orc, "publier_selection_en_attente", poser_hook)
    assert chaine(depot, cfg, [etape(depot, "supervision", "supervision", supervision=True)]).executer() == 1
    assert not (depot / "rapports" / "supervision-lancee.txt").exists()
    assert codes(depot)["supervision"] == orc.CODE_ETAT
    cause = next(l for l in journal(depot) if l[2] == "supervision")[6]
    assert "modifiés avant l'étape" in cause and "hooks/pre-commit" in cause and "supervision non lancée" in cause
    assert (depot / "rapports" / "auto" / orc.INCIDENT_GIT).exists()


def test_incident_git_non_leve_bloque_publication_et_releve(depot, cfg, monkeypatch):
    """La publication de la sélection et le relevé X commitent et poussent avant la première étape : rien ne part non plus."""
    appels = []
    monkeypatch.setattr(orc, "publier_selection_en_attente", lambda racine, jour: appels.append("publication"))
    monkeypatch.setattr(orc.Chaine, "releve_x", lambda self: appels.append("releve"))
    marque = depot / "rapports" / "auto" / orc.INCIDENT_GIT
    marque.parent.mkdir(parents=True, exist_ok=True)
    marque.write_text("{}\n")
    assert chaine(depot, cfg, [etape(depot, "delta", "ok", "docs/data/claude", "a.json")]).executer() == 1
    assert appels == [] and codes(depot)["chaine-git"] == orc.CODE_ETAT


def test_git_altere_pendant_l_etape_aucune_commande_git_avant_le_126(depot, cfg):
    """Après l'étape, l'empreinte se compare avant tout `git status`, `checkout` ou `clean` de l'orchestrateur : un attribut
    et son pilote posés par l'étape s'exécuteraient sinon hors du bac à sable (ici au checkout de l'arrêt propre)."""
    temoin = depot / "rapports" / "filtre-execute.txt"
    assert chaine(depot, cfg, [etape(depot, "delta", "filtre-piege", checkout=["docs/data/claude"])]).executer() == 1
    assert codes(depot)["delta"] == orc.CODE_ETAT
    assert not temoin.exists(), "le filtre posé par l'étape ne s'est pas exécuté"
    assert (depot / "docs/data/claude/index.json").read_text() == "modifié avant l'échec\n", "rien n'est rétabli"


def test_supervision_est_prevenue_du_code_126_git():
    t = (RACINE / "prompts" / "supervision.md").read_text(encoding="utf-8")
    assert "hooks ou config git modifiés" in t and ".git/hooks/" in t and ".git/config" in t


# --- adoptions déclarées : comptées parmi les lots dus ---------------------------------------------------------

def base_kb(racine, statut):
    d = racine / "docs" / "data" / "kb" / "claude"
    d.mkdir(parents=True, exist_ok=True)
    entree = {"id": "claude-code-commandes-foo", "categorie": "commandes", "nom": "/foo", "commentee": True, "retiree": False,
              "statut_usage": statut, "historique": []}
    (d / "commandes.json").write_text(json.dumps({"perimetre": "claude", "categorie": "commandes", "entrees": [entree]}), encoding="utf-8")


def progression(racine, ids):
    lignes = "\n".join(f"| `{i}` | note |" for i in ids)
    (racine / "profil.yaml").write_text("progression: adoptions.md\n", encoding="utf-8")
    (racine / "adoptions.md").write_text(f"# Progression\n\n## Adoptions\n\n| Id de l'entrée | Note |\n|---|---|\n{lignes}\n\n## Autre\n", encoding="utf-8")


def test_adoption_declaree_en_attente_compte_comme_lot_du(tmp_path):
    base_kb(tmp_path, "inconnu")
    assert orc.lots_dus(tmp_path, "claude") == 0, "rien n'est dû sans adoption déclarée"
    progression(tmp_path, ["claude-code-commandes-foo"])
    assert orc.lots_dus(tmp_path, "claude") == 1, "adoption déclarée, pas encore appliquée : l'étape kb doit partir"
    assert orc.adoptions_en_attente(tmp_path, "openai", {}) == 0, "une adoption d'un autre périmètre ne compte pas"
    (tmp_path / "profil.yaml").write_text("progression: null\n", encoding="utf-8")
    assert orc.lots_dus(tmp_path, "claude") == 0, "le document conservé en archive ne déclenche aucune adoption"


def test_adoption_deja_appliquee_ou_id_inconnu_ne_compte_pas(tmp_path):
    base_kb(tmp_path, "utilise")
    progression(tmp_path, ["claude-code-commandes-foo", "claude-code-commandes-inexistante"])
    assert orc.lots_dus(tmp_path, "claude") == 0


def test_lots_dus_ne_modifie_jamais_la_base(tmp_path):
    base_kb(tmp_path, "inconnu")
    progression(tmp_path, ["claude-code-commandes-foo"])
    avant = (tmp_path / "docs/data/kb/claude/commandes.json").read_bytes()
    orc.lots_dus(tmp_path, "claude")
    assert (tmp_path / "docs/data/kb/claude/commandes.json").read_bytes() == avant


# --- critères de succès d'une étape Claude ---------------------------------------------------------------------

ATTENDUS = ("delta(claude):",)


@pytest.mark.parametrize("preexistant", [False, True])
def test_refus_supervision_avec_rapport_ecrit_pendant_etape_est_un_avertissement(depot, cfg, preexistant):
    rapport = depot / "rapports" / f"{JOUR}_0416-supervision.md"
    if preexistant:
        rapport.write_text("ancien rapport\n")
        ancien = time.time() - 3600
        os.utime(rapport, (ancien, ancien))
    e = etape(depot, "supervision", "supervision-refus", str(rapport), "RAS\n", supervision=True)
    assert chaine(depot, cfg, [e]).executer() == 0
    assert codes(depot) == {"supervision": 0, "supervision-refus": 0, "chaine": 0}
    assert "permission refusée, résultat conforme" in next(l for l in journal(depot) if l[2] == "supervision-refus")[6]
    assert [l[2] for l in journal(depot)] == ["supervision", "supervision-refus", "chaine"]
    assert all(l[4] == "aucun" for l in journal(depot)), "la supervision ne commite jamais"
    assert rapport.read_text() == "RAS\n"
    log = (depot / "rapports" / "auto" / f"{JOUR}-supervision.log").read_text()
    assert "ok avec avertissement : 1 permission(s) refusée(s), non fatale(s)" in log


@pytest.mark.parametrize("ancien_rapport", [False, True], ids=["sans-rapport", "rapport-anterieur"])
def test_refus_supervision_sans_rapport_ecrit_pendant_etape_reste_fatal(depot, cfg, ancien_rapport):
    if ancien_rapport:
        rapport = depot / "rapports" / f"{JOUR}_0416-supervision.md"
        rapport.write_text("rapport antérieur\n")
        ancien = time.time() - 3600
        os.utime(rapport, (ancien, ancien))
    e = etape(depot, "supervision", "refus", supervision=True)
    c = chaine(depot, cfg, [e])
    assert c.executer() == 1
    assert codes(depot) == {"supervision": 125, "chaine": 1}
    assert "aucun rapport de supervision écrit pendant l'étape" in c.issues[0].detail
    log = (depot / "rapports" / "auto" / f"{JOUR}-supervision.log").read_text()
    assert "aucun rapport de supervision écrit pendant l'étape" in log


@pytest.mark.parametrize("nom, contenu", [
    (f"{JOUR}_0416-supervision.md", ""),
    ("2026-10-01_0416-supervision.md", "rapport d'un autre jour\n"),
    (f"{JOUR}_heure-supervision.md", "heure mal formée\n"),
    (f"{JOUR}_0416-delta.md", "rapport d'une autre étape\n"),
])
def test_refus_supervision_rapport_vide_ou_mal_nomme_ne_suffit_pas(depot, cfg, nom, contenu):
    e = etape(depot, "supervision", "supervision-refus", str(depot / "rapports" / nom), contenu, supervision=True)
    c = chaine(depot, cfg, [e])
    assert c.executer() == 1
    assert codes(depot) == {"supervision": 125, "chaine": 1}
    assert "aucun rapport de supervision écrit pendant l'étape" in c.issues[0].detail


@pytest.mark.parametrize("mode, code", [
    ("supervision-refus-sale", 126),
    ("supervision-refus-erreur", 125),
    ("supervision-refus-is-error", 125),
    ("supervision-refus-exit", 125),
])
def test_refus_supervision_rapport_ne_masque_pas_un_echec(depot, cfg, mode, code):
    rapport = depot / "rapports" / f"{JOUR}_0416-supervision.md"
    e = etape(depot, "supervision", mode, str(rapport), "rapport écrit\n", supervision=True)
    assert chaine(depot, cfg, [e]).executer() == 1
    assert codes(depot) == {"supervision": code, "chaine": 1}


def test_refus_sans_commit_reste_fatal_code_125(depot, cfg):
    """Le cas du 04:02 : après un refus, la skill s'arrête proprement ; subtype success ne suffit pas, rien n'a été produit."""
    assert chaine(depot, cfg, [etape(depot, "delta", "refus", attendus=ATTENDUS)]).executer() == 1
    assert codes(depot)["delta"] == orc.CODE_PERMISSION == 125
    assert "ls /etc" in (depot / "rapports" / "auto" / "2026-10-02-delta.log").read_text()
    assert "l'étape n'a pas produit son résultat" in (depot / "rapports" / "auto" / "2026-10-02-delta.log").read_text()


def test_refus_avec_commit_attendu_pousse_est_un_avertissement(depot, cfg):
    e = etape(depot, "delta", "refus-commit", "docs/data/claude", "a.json", attendus=ATTENDUS)
    assert chaine(depot, cfg, [e, etape(depot, "supervision", "supervision", supervision=True)]).executer() == 0
    assert codes(depot) == {"delta": 0, "delta-refus": 0, "supervision": 0, "chaine": 0}, "ligne d'avertissement, chaîne sans échec"
    assert "permission refusée, résultat conforme" in next(l for l in journal(depot) if l[2] == "delta-refus")[6]
    lignes = {l[2]: l for l in journal(depot)}
    assert lignes["delta"][4] != "aucun" and lignes["delta-refus"][4] == "aucun"
    log = (depot / "rapports" / "auto" / "2026-10-02-delta.log").read_text()
    assert "ok avec avertissement : 1 permission(s) refusée(s), non fatale(s)" in log and "sed -n" in log
    assert ahead(depot) == 0 and (depot / "docs/data/claude/a.json").exists()


def test_refus_avec_commit_d_un_autre_sujet_reste_fatal(depot, cfg):
    """Un commit d'autrui (un pull de l'étape) ou un mauvais sujet ne vaut pas résultat de l'étape."""
    e = etape(depot, "delta", "refus-mauvais-sujet", "docs/data/claude", "a.json", attendus=ATTENDUS)
    assert chaine(depot, cfg, [e]).executer() == 1 and codes(depot)["delta"] == 125
    assert "commit(s) attendu(s) absent(s) : delta(claude):" in (depot / "rapports" / "auto" / "2026-10-02-delta.log").read_text()


def test_refus_sans_commit_attendu_declare_reste_fatal(depot, cfg):
    e = etape(depot, "delta", "refus-commit", "docs/data/claude", "a.json")  # aucun commits_attendus
    assert chaine(depot, cfg, [e]).executer() == 1 and codes(depot)["delta"] == 125


def test_refus_avec_arbre_sale_donne_126_pas_un_avertissement(depot, cfg):
    e = etape(depot, "delta", "refus-sale", "docs/data/claude", "a.json", attendus=ATTENDUS, checkout=["docs/data/claude"])
    assert chaine(depot, cfg, [e]).executer() == 1
    assert codes(depot)["delta"] == orc.CODE_ETAT and "delta-refus" not in codes(depot)


def test_refus_avec_commit_non_pousse_donne_15(depot, cfg):
    e = etape(depot, "delta", "refus-non-pousse", "docs/data/claude", "a.json", attendus=ATTENDUS)
    assert chaine(depot, cfg, [e]).executer() == 1
    assert codes(depot)["delta"] == 15 and "delta-refus" not in codes(depot)


def test_refus_et_resultat_en_erreur_reste_fatal_125(depot, cfg):
    assert chaine(depot, cfg, [etape(depot, "delta", "refus-echec", attendus=ATTENDUS)]).executer() == 1
    assert codes(depot)["delta"] == 125
    assert "permission(s) refusée(s)" in (depot / "rapports" / "auto" / "2026-10-02-delta.log").read_text()


def test_la_chaine_continue_apres_un_avertissement_de_refus(depot, cfg):
    etapes = [etape(depot, "delta", "refus-commit", "docs/data/claude", "a.json", attendus=ATTENDUS),
              etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde="codex-delta")]
    assert chaine(depot, cfg, etapes).executer() == 0
    assert codes(depot)["codex-delta"] == 0 and (depot / "docs/data/openai/b.json").exists()


def test_refus_permission_lit_les_commandes_et_les_fichiers():
    j = json.dumps({"permission_denials": [{"tool_name": "Bash", "tool_input": {"command": "ls /etc"}},
                                           {"tool_name": "Write", "tool_input": {"file_path": "raw/x.json"}}]})
    assert orc.refus_permission(orc.Resultat(0, j, "", False, 1)) == ["ls /etc", "raw/x.json"]
    assert orc.refus_permission(orc.Resultat(0, "pas du json", "", False, 1)) == []


def test_sortie_claude_illisible_fait_echouer_l_etape(depot, cfg):
    assert chaine(depot, cfg, [etape(depot, "delta", "pas-json")]).executer() == 1
    assert codes(depot)["delta"] != 0


# Fiche 130 : faux claude-cle, origin local, tous les fichiers sous tmp_path.
def livraison_130(depot, cfg, sortie, etat="complet", *, attendus=("delta(claude):", "delta(actu):"), distant=True):
    faux = depot.parent / "claude-cle"
    faux.write_text(f"#!{sys.executable}\n" + FAUX_AGENT)
    faux.chmod(0o755)
    e = etape(depot, "delta", "livraison-130", sortie, etat, delai=2, attendus=attendus,
              checkout=["docs/data/claude", "docs/data/actu"], clean=["docs/data/claude", "docs/data/actu"])
    e.commande = [str(faux), "livraison-130", sortie, etat]
    e.valider = ["claude", "actu"]
    # La validation réellement exécutée écrit seulement son témoin dans le dépôt temporaire.
    (depot / "scripts/valider.py").write_text(
        "import pathlib, sys\np = sys.argv[sys.argv.index('--perimetre') + 1]\n"
        "pathlib.Path('rapports/valide-' + p).write_text('oui')\n"
        "sys.exit(1 if pathlib.Path('rapports/invalide').exists() else 0)\n")
    depot.sh("git", "add", "scripts/valider.py")
    depot.sh("git", "commit", "-qm", "validation de test")
    depot.sh("git", "push", "-q", "origin", "HEAD:refs/heads/main")
    suivant = etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "suite.json", agent="codex", garde="codex-delta")
    controle = etape(depot, "supervision", "supervision", supervision=True)
    return chaine(depot, cfg, [e, suivant, controle], distant=distant)


@pytest.mark.parametrize("sortie", ["delai", "timeout-lanceur", "illisible", "scalaire"])
def test_130_livree_sans_retour_continue_et_valide(depot, cfg, sortie):
    c = livraison_130(depot, cfg, sortie)
    assert c.executer() == 0
    assert codes(depot)["delta"] == codes(depot)["codex-delta"] == codes(depot)["supervision"] == 0
    assert "livrée sans retour" in c.issues[0].detail
    assert "livrée sans retour" in (depot / "rapports/auto/2026-10-02-delta.log").read_text()
    assert (depot / "rapports/valide-claude").exists() and (depot / "rapports/valide-actu").exists()
    assert (depot / "docs/data/openai/suite.json").exists() and ahead(depot) == 0


@pytest.mark.parametrize("sortie", ["delai", "timeout-lanceur", "illisible"])
@pytest.mark.parametrize("etat", ["sans-commit", "partiel"])
def test_130_sans_livraison_complete_arrete_et_nomme_actu(depot, cfg, sortie, etat):
    c = livraison_130(depot, cfg, sortie, etat)
    assert c.executer() == 1 and c.issues[0].arret_chaine
    assert c.issues[1].code == orc.CODE_NON_LANCEE and c.issues[2].ok
    assert "delta(actu):" in c.issues[0].detail
    assert "livrée sans retour" not in c.issues[0].detail
    if sortie == "delai":
        assert c.issues[0].code == orc.CODE_DELAI


@pytest.mark.parametrize("etat", ["non-pousse", "sale", "sale-nettoyable", "config", "hook", "verrou", "sans-origin", "nul"])
def test_130_livraison_ne_masque_aucune_non_conformite(depot, cfg, etat):
    c = livraison_130(depot, cfg, "timeout-lanceur", etat, distant=etat != "sans-origin")
    assert c.executer() == 1 and c.issues[0].arret_chaine
    assert "livrée sans retour" not in c.issues[0].detail
    assert c.issues[1].code == orc.CODE_NON_LANCEE


def test_130_sans_attendus_declares_ne_recupere_pas(depot, cfg):
    c = livraison_130(depot, cfg, "timeout-lanceur", attendus=())
    assert c.executer() == 1 and c.issues[0].arret_chaine


@pytest.mark.parametrize("sortie", ["erreur-json", "refus-lanceur"])
def test_130_erreur_explicite_reste_fatale_meme_apres_livraison(depot, cfg, sortie):
    c = livraison_130(depot, cfg, sortie)
    assert c.executer() == 1 and c.issues[0].arret_chaine


def test_130_validation_echouee_apres_livraison_continue_en_echec(depot, cfg):
    c = livraison_130(depot, cfg, "timeout-lanceur")
    (depot / "rapports/invalide").touch()
    assert c.executer() == 1
    assert c.issues[0].code == orc.CODE_VALIDATION and not c.issues[0].arret_chaine
    assert codes(depot)["codex-delta"] == 0


REFUS_LANCEUR = "claude-cle : claude : --permission-mode bypassPermissions refusé en mode non interactif\n"


def test_d76b_stdout_vide_dit_le_code_et_la_cause_du_lanceur():
    # Passage de 04:00 du 28/10 : claude-cle refuse la commande (code 2) avant tout résultat ; le journal disait « illisible ».
    code, detail = orc.evaluer_claude(orc.Resultat(2, "", REFUS_LANCEUR, False, 0.1))
    assert code == 2
    assert detail.startswith("aucune sortie de Claude (code 2) : ") and "bypassPermissions refusé" in detail
    assert "illisible" not in detail
    code, detail = orc.evaluer_claude(orc.Resultat(0, "  \n", "", False, 0.1))   # code 0 sans rien : échec, code 1
    assert code == 1 and detail == "aucune sortie de Claude (code 0)"


def test_d76b_sortie_non_json_garde_le_libelle_et_ajoute_le_code_et_le_debut():
    code, detail = orc.evaluer_claude(orc.Resultat(0, "ceci n'est pas du JSON\nsuite", "avertissement\n", False, 1))
    assert code == 1
    assert detail.startswith("sortie Claude illisible (JSON attendu, code 0)")
    assert "ceci n'est pas du JSON suite" in detail and "avertissement" in detail


def test_d76b_la_cause_est_bornee_sur_une_ligne():
    long = "x" * 500 + " | fin\n"
    detail = orc.evaluer_claude(orc.Resultat(2, "", "\n\n" + long + "deuxième ligne\n", False, 1))[1]
    assert "\n" not in detail and len(detail) < 300 and "deuxième" not in detail


def test_d76b_json_lisible_ne_change_pas():
    assert orc.evaluer_claude(orc.Resultat(3, json.dumps({"subtype": "success", "is_error": False}), "bruit", False, 1)) == (3, "code de sortie 3")


def test_d76b_le_refus_du_lanceur_remonte_dans_le_journal_du_passage(depot, cfg):
    assert chaine(depot, cfg, [etape(depot, "delta", "refus-lanceur")]).executer() == 1
    assert codes(depot)["delta"] == 2
    ligne = next(l for l in journal(depot) if l[1] == "orchestrateur" and l[2] == "delta")
    assert "aucune sortie de Claude (code 2)" in ligne[-1] and "bypassPermissions refusé" in ligne[-1]
    assert "illisible" not in ligne[-1]


def test_evaluer_claude_exige_success_et_aucun_is_error():
    ok = orc.Resultat(0, json.dumps({"subtype": "success", "is_error": False, "permission_denials": []}), "", False, 1)
    assert orc.evaluer_claude(ok)[0] == 0
    for d in ({"subtype": "error_max_turns", "is_error": False, "permission_denials": []},
              {"subtype": "success", "is_error": True, "permission_denials": []}):
        assert orc.evaluer_claude(orc.Resultat(0, json.dumps(d), "", False, 1))[0] == 1
    assert orc.evaluer_claude(orc.Resultat(2, json.dumps({"subtype": "success", "is_error": False}), "", False, 1))[0] == 2


# --- état final : jamais de push, jamais d'index.lock supprimé, arbre propre ------------------------------------

def test_commit_non_pousse_arrete_la_chaine_code_15(depot, cfg):
    etapes = [etape(depot, "delta", "non-pousse", "docs/data/claude", "a.json"),
              etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde="codex-delta"),
              etape(depot, "supervision", "supervision", supervision=True)]
    assert chaine(depot, cfg, etapes).executer() == 1
    assert codes(depot)["delta"] == 15 and codes(depot)["codex-delta"] == 0
    assert ahead(depot) == 1, "l'orchestrateur ne pousse jamais : le commit reste local"
    assert (depot / "rapports" / "supervision-lancee.txt").exists()


def test_chaine_arretee_sur_15_au_depart_une_etape_ne_pousse_pas_le_commit_d_une_autre(depot, cfg):
    depot.sh("git", "commit", "-q", "--allow-empty", "-m", "local non validé")  # déjà présent avant la chaîne
    etapes = [etape(depot, "delta", "ok", "docs/data/claude", "a.json"), etape(depot, "supervision", "supervision", supervision=True)]
    assert chaine(depot, cfg, etapes).executer() == 1
    assert codes(depot)["delta"] == 15, "la garde arrête la chaîne avant toute étape"
    assert not (depot / "docs/data/claude/a.json").exists() and ahead(depot) == 1


def test_index_lock_laisse_par_une_etape_n_est_jamais_supprime(depot, cfg):
    assert chaine(depot, cfg, [etape(depot, "delta", "verrou-git")]).executer() == 1
    assert codes(depot)["delta"] == orc.CODE_ETAT and (depot / ".git" / "index.lock").exists()


def test_arbre_sale_hors_des_chemins_meme_apres_succes_arrete_la_chaine(depot, cfg):
    assert chaine(depot, cfg, [etape(depot, "delta", "sale-hors-chemins", checkout=["docs/data/claude"])]).executer() == 1
    assert codes(depot)["delta"] == orc.CODE_ETAT
    assert (depot / "notes.txt").read_text() == "touché hors périmètre\n"



# --- garde : étapes sautées, quota ------------------------------------------------------------------------------

def test_quota_claude_saute_les_etapes_claude_et_pas_codex(depot, cfg):
    (depot / "rapports" / "usage.json").write_text(json.dumps({"claude": {"session_5h": {"pct": 95}, "semaine": {"pct": 20}},
                                                               "chatgpt": {"semaine": {"pct": 100}}}))
    etapes = [etape(depot, "delta", "ok", "docs/data/claude", "a.json"),
              etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde="codex-delta")]
    assert chaine(depot, cfg, etapes).executer() == 0, "une étape sautée par la garde (11) n'est pas un échec"
    assert codes(depot)["delta"] == 0 and codes(depot)["codex-delta"] == 0, "le quota saute l'étape Claude sans signaler un échec"
    cause = next(l for l in journal(depot) if l[2] == "delta")[6]
    assert cause.startswith("saut:") and "quota Claude" in cause
    assert not (depot / "docs/data/claude/a.json").exists() and (depot / "docs/data/openai/b.json").exists()


# --- quota Codex épuisé : étape sautée (130), la chaîne continue (incident codex-delta:1) -----------------------------

def codex_puis_claude(depot, mode_codex, mode_claude="ok"):
    return [etape(depot, "codex-delta", mode_codex, "docs/data/openai", "b.json", agent="codex", garde=None),
            etape(depot, "delta-kb", mode_claude, "docs/data/kb/claude", "k.json", garde=None),
            etape(depot, "supervision", "supervision", supervision=True)]


@pytest.mark.parametrize("mode, reprise", [("quota", "Oct 9th, 2026 11:14 PM"), ("quota-droite", None)])
def test_quota_codex_epuise_est_saute_130_et_la_chaine_continue(depot, cfg, mode, reprise):
    c = chaine(depot, cfg, codex_puis_claude(depot, mode))
    assert c.executer() == 0
    assert codes(depot) == {"codex-delta": 0, "delta-kb": 0, "supervision": 0, "chaine": 0}
    assert (depot / "docs/data/kb/claude/k.json").exists(), "l'étape Claude suivante est lancée"
    issue = c.issues[0]
    assert issue.ok and not issue.arret_chaine and issue.code == orc.CODE_QUOTA_EPUISE == 130
    assert next(l for l in journal(depot) if l[2] == "codex-delta")[6].startswith("saut:")
    if reprise:
        assert reprise in issue.detail
    else:
        assert "reprise annoncée" not in issue.detail, "aucune date devinée"
    assert "usage limit" in (depot / "rapports" / "auto" / "2026-10-02-codex-delta.log").read_text(encoding="utf-8", errors="replace").lower()


@pytest.mark.parametrize("mode, code", [("quota-sale", orc.CODE_ETAT), ("quota-avance", 15)])
def test_quota_codex_avec_arbre_sale_ou_commit_en_avance_reste_un_echec(depot, cfg, mode, code):
    assert chaine(depot, cfg, codex_puis_claude(depot, mode)).executer() == 1
    c = codes(depot)
    assert c["codex-delta"] == code and c["delta-kb"] == 0 and c["chaine"] == 1


def test_texte_de_quota_sur_une_etape_claude_n_est_pas_concerne(depot, cfg):
    etapes = [etape(depot, "delta", "quota", garde=None), etape(depot, "delta-kb", "ok", "docs/data/kb/claude", "k.json", garde=None),
              etape(depot, "supervision", "supervision", supervision=True)]
    assert chaine(depot, cfg, etapes).executer() == 1
    assert codes(depot)["delta"] == 1 and codes(depot)["delta-kb"] == 0


def test_codex_en_echec_sans_message_de_quota_arrete_la_chaine(depot, cfg):
    depot.sh("git", "checkout", "-q", "--", "notes.txt")
    etapes = [etape(depot, "codex-delta", "echec", "docs/data/openai", agent="codex", garde=None, checkout=["docs/data/openai", "notes.txt"],
                    clean=["docs/data/openai"]),
              etape(depot, "delta-kb", "ok", "docs/data/kb/claude", "k.json", garde=None),
              etape(depot, "supervision", "supervision", supervision=True)]
    assert chaine(depot, cfg, etapes).executer() == 1
    assert codes(depot)["codex-delta"] == 3 and codes(depot)["delta-kb"] == 0


def test_passage_du_jour_deja_fait_est_saute_code_12(depot, cfg):
    f = depot / "docs" / "data" / "openai" / f"{JOUR.isoformat()}.json"
    f.write_text(json.dumps({"genere_le": "2026-10-02T04:30:00+02:00"}))
    depot.sh("git", "add", str(f))
    depot.sh("git", "commit", "-qm", "openai du jour")
    depot.sh("git", "push", "-q", "origin", "HEAD:refs/heads/main")
    e = etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde="codex-delta")
    assert chaine(depot, cfg, [e]).executer() == 0 and codes(depot)["codex-delta"] == 0
    ligne = next(l for l in journal(depot) if l[2] == "codex-delta")
    assert ligne[6].startswith("saut:") and "déjà fait" in ligne[6]


# --- étapes kb ----------------------------------------------------------------------------------------------------

def test_etapes_kb_sautees_sans_lot_du_ligne_a_zero(depot, cfg):
    etapes = [etape(depot, "delta-kb", "ok", "docs/data/kb/claude", "c.json", garde="delta-kb", kb="claude"),
              etape(depot, "codex-delta-kb", "ok-codex", "docs/data/kb/openai", "d.json", agent="codex", garde="codex-delta-kb", kb="openai")]
    assert chaine(depot, cfg, etapes, compte_lots=lambda r, p: 0).executer() == 0
    assert codes(depot) == {"delta-kb": 0, "codex-delta-kb": 0, "chaine": 0}
    assert not (depot / "docs/data/kb/claude/c.json").exists()
    lignes = [l for l in journal(depot) if l[1] == "orchestrateur" and l[2] != "chaine"]
    assert all(l[3] == "0 éléments (0 fort)" and l[4] == "aucun" for l in lignes)
    assert all(l[6].startswith("saut: aucun lot dû") for l in lignes)


def test_lots_dus_lit_la_vraie_base(depot):
    """lots_dus s'appuie sur catalogue (lot perimees et lots ordinaires) : sur la base réelle du dépôt, un entier positif ou nul."""
    n = orc.lots_dus(RACINE, "claude")
    assert isinstance(n, int) and n >= 0


# --- journal ---------------------------------------------------------------------------------------------------------

def test_journal_format_et_ajout_seulement(depot, cfg):
    f = depot / "rapports" / "passages.log"
    f.write_text("2026-10-01_0707 | delta-ia | claude | 1 éléments (0 fort) | 6876aea | 0\n")
    chaine(depot, cfg, [etape(depot, "delta", "ok-sans-commit")]).executer()
    lignes = f.read_text().splitlines()
    assert lignes[0] == "2026-10-01_0707 | delta-ia | claude | 1 éléments (0 fort) | 6876aea | 0", "jamais réécrit"
    for l in lignes[1:]:
        champs = l.split(" | ")
        assert len(champs) == 7 and champs[1] == "orchestrateur" and champs[3] == "0 éléments (0 fort)"
    assert [l.split(" | ")[2] for l in lignes[1:]] == ["delta", "chaine"]


def test_l_orchestrateur_ne_touche_jamais_a_raw(depot, cfg):
    (depot / "raw" / "historique" / "2026-10-01").mkdir(parents=True)
    h = depot / "raw" / "historique" / "2026-10-01" / "claude-nouveautes-070000.json"
    h.write_text("{}")
    avant = h.stat().st_mtime_ns
    chaine(depot, cfg, [etape(depot, "delta", "echec", "docs/data/claude", checkout=["docs/data/claude"], clean=["docs/data/claude"])]).executer()
    assert h.exists() and h.stat().st_mtime_ns == avant


# --- configuration réelle : syntaxe vérifiée sur les --help des versions installées ------------------------------

def test_commandes_reelles_syntaxe_et_interdits():
    cfg = orc.charger_config()
    cfg["claude"]["mode"] = "abonnement"
    etapes = {e.nom: e for e in orc.construire_etapes(cfg, RACINE)}
    assert list(etapes) == ["delta", "codex-delta", "delta-kb", "codex-delta-kb", "supervision"]
    tout = " ".join(" ".join(e.commande) for e in etapes.values())
    for interdit in ("--dangerously", "--approve-for-me", "danger-full-access", "--allow-dangerously-skip-permissions"):
        assert interdit not in tout, interdit
    for nom in ("delta", "delta-kb", "supervision"):
        c = etapes[nom].commande
        assert c[1] == "-p" and "--permission-mode" in c and c[c.index("--permission-mode") + 1] == "bypassPermissions"
        assert "--permission-prompts" not in c and "--strict-mcp-config" in c
        assert c[c.index("--output-format") + 1] == "json"
    assert etapes["delta"].commande[etapes["delta"].commande.index("--setting-sources") + 1] == "project"
    sup = etapes["supervision"].commande
    assert sup[sup.index("--setting-sources") + 1] == "" and sup[sup.index("--settings") + 1].endswith(".claude/supervision.settings.json")
    assert sup[2] == orc.construire_prompt(cfg["etapes"]["supervision"], RACINE)  # égalité exacte, comme le test du prompt Edit
    assert "rapport dans rapports/" in sup[2] and "Séparation des sources" in sup[2]
    for nom in ("codex-delta", "codex-delta-kb"):
        c = etapes[nom].commande
        assert c[1:3] == ["exec", "--ignore-user-config"] and c[0] == os.path.expanduser("~/.nvm/current/bin/codex")
        assert 'default_permissions="delta_auto"' in c and 'approval_policy="never"' in c
        assert 'permissions.delta_auto.network.enabled=true' in c and 'permissions.delta_auto.extends=":workspace"' in c
        assert 'permissions.delta_auto.filesystem={":workspace_roots"={".git"="write"}}' in c
    assert etapes["delta"].commande[-6:] == ["--model", "sonnet", "--effort", "high", "--setting-sources", "project"]
    assert etapes["delta-kb"].commande[etapes["delta-kb"].commande.index("--model") + 1] == "opus"
    assert all(e.delai_s == 45 * 60 for n, e in etapes.items() if n != "supervision") and etapes["supervision"].delai_s == 15 * 60


def test_arret_propre_declare_comme_en_d68():
    cfg = orc.charger_config()
    e = {x.nom: x for x in orc.construire_etapes(cfg, RACINE)}
    assert e["delta"].checkout == ["docs/data/versions.json", "docs/data/etat.json", "docs/data/claude", "docs/data/actu",
                                   "docs/data/kb/claude", "docs/data/kb/recent.json", "docs/data/kb/a-tester.json", "docs/data/kb/noms.json", "docs/data/semaine", "docs/data/recherche.json", "state/claude.json", "state/actu.json"]
    assert e["delta"].clean == ["docs/data/claude", "docs/data/actu", "docs/data/kb/recent.json", "docs/data/kb/a-tester.json", "docs/data/kb/noms.json", "docs/data/semaine", "docs/data/recherche.json"]
    assert e["codex-delta"].checkout == ["docs/data/openai", "docs/data/kb/openai", "docs/data/kb/recent.json", "docs/data/kb/a-tester.json", "docs/data/kb/noms.json", "state/openai.json"]
    assert e["delta-kb"].checkout == e["delta-kb"].clean == ["docs/data/kb/claude", "docs/data/kb/recent.json", "docs/data/kb/a-tester.json", "docs/data/kb/noms.json"]
    assert e["codex-delta-kb"].checkout == e["codex-delta-kb"].clean == ["docs/data/kb/openai", "docs/data/kb/recent.json", "docs/data/kb/a-tester.json", "docs/data/kb/noms.json"]
    assert e["supervision"].checkout == [] and e["supervision"].clean == []
    for n in ("delta", "codex-delta", "delta-kb", "codex-delta-kb"):  # jamais raw/, rapports/, PROGRESSION, CONTEXTE, SPEC, REGLES, scripts
        assert all(c.startswith(("docs/data/", "state/")) for c in e[n].checkout + e[n].clean)


@pytest.mark.parametrize("nom,usage", [("delta", "delta-passage"), ("delta-kb", "delta-kb-passage"),
                                      ("supervision", "delta-supervision")])
def test_commande_cle_exacte_et_repli_abonnement(nom, usage):
    cfg = orc.charger_config()
    assert cfg["claude"]["mode"] == "cle"
    e = cfg["etapes"][nom]
    prompt = orc.construire_prompt(e, RACINE)
    permissions = json.loads((RACINE / (e["settings"] if nom == "supervision" else ".claude/settings.json")).read_text())["permissions"]
    contexte = "\n\n".join([*(f"# {f}\n{(RACINE / f).read_text()}" for f in ("CLAUDE.md", "REGLES.md")), orc.CONSIGNE_ECRITURE_CLE])
    attendu = [os.path.expanduser("~/.local/bin/claude-cle"), "--usage", usage,
               "--delai", str(e["delai_min"] * 60 + cfg["chaine"]["arret_delai_s"] + 1), "-p", prompt,
               "--permission-mode", "bypassPermissions", "--strict-mcp-config", "--output-format", "json",
               "--model", e["modele"], "--effort", e["effort"],
               "--setting-sources", "" if nom == "supervision" else "project",
               "--allowedTools", *permissions["allow"], "--disallowedTools", *permissions["deny"],
               "--append-system-prompt", contexte]
    etape_cle = next(x for x in orc.construire_etapes(cfg, RACINE) if x.nom == nom)
    assert etape_cle.commande == attendu
    assert "--settings" not in attendu and "--bare" not in attendu  # ajoutés uniquement par claude-cle
    assert etape_cle.env_extra == {"DELTA_CLAUDE_MODE": "cle"}
    cfg["claude"]["mode"] = "abonnement"
    abonnement = next(x for x in orc.construire_etapes(cfg, RACINE) if x.nom == nom)
    assert etape_cle.commande_abonnement == abonnement.commande
    assert not abonnement.commande_abonnement and not abonnement.env_extra


@pytest.mark.parametrize("mode", ["cle", "abonnement"])
def test_supervision_commande_demande_la_creation_par_edit(mode):
    """Régression 133 : le prompt utilise Edit, disponible sur le banc --bare.

    La règle allow est conservée et transmise ; elle ne borne pas les chemins
    sous bypassPermissions. La disponibilité réelle relève du banc CLI.
    """
    cfg = orc.charger_config()
    cfg["claude"]["mode"] = mode
    supervision = next(e for e in orc.construire_etapes(cfg, RACINE) if e.nom == "supervision")
    commande = supervision.commande
    prompt = commande[commande.index("-p") + 1]
    assert prompt == orc.construire_prompt(cfg["etapes"]["supervision"], RACINE)
    assert "avec l'outil Edit" in prompt and "Write" not in prompt
    assert '`old_string` vaut `""`' in prompt
    assert "`file_path` est le chemin absolu de ce rapport" in prompt
    assert "`new_string` contient ce même texte" in prompt
    assert "rapports/AAAA-MM-JJ_HHMM-supervision.md" in prompt and "ce fichier seul" in prompt
    assert "outil d'écriture" not in prompt
    assert commande[commande.index("--permission-mode") + 1] == "bypassPermissions"
    assert commande[commande.index("--setting-sources") + 1] == ""
    settings = RACINE / ".claude/supervision.settings.json"
    permissions = json.loads(settings.read_text(encoding="utf-8"))["permissions"]
    assert "Edit(rapports/*-supervision.md)" in permissions["allow"]
    assert [r for r in permissions["allow"] if r.startswith(("Edit", "Write"))] == [
        "Edit(rapports/*-supervision.md)"
    ]
    if mode == "cle":
        assert commande[commande.index("--allowedTools") + 1:commande.index("--disallowedTools")] == permissions["allow"]
        assert commande[commande.index("--disallowedTools") + 1:commande.index("--append-system-prompt")] == permissions["deny"]
    else:
        assert Path(commande[commande.index("--settings") + 1]) == settings


@pytest.mark.parametrize("nom", ["delta", "delta-kb", "supervision"])
def test_etapes_claude_sur_cle_creent_leurs_fichiers_avec_edit(nom):
    """Régression du 08/11/2026 (code 133) : sous --bare, imposé par claude-cle, la session n'a que Bash, Read et Edit, et
    ni --allowedTools ni --tools n'y ajoutent Write (événement init du CLI 2.1.319). L'agent a pris l'absence de Write pour
    un refus et n'a pas créé docs/data/claude/2026-11-08.json. La commande sur clé dit donc de créer avec Edit et old_string
    vide, et les skills lues par les étapes ne demandent plus Write."""
    cfg = orc.charger_config()
    assert cfg["claude"]["mode"] == "cle"
    etapes = {x.nom: x for x in orc.construire_etapes(cfg, RACINE)}
    commande = etapes[nom].commande
    systeme = commande[commande.index("--append-system-prompt") + 1]
    assert systeme.endswith(orc.CONSIGNE_ECRITURE_CLE)
    for attendu in ("n'a que les outils Bash, Read et Edit", "Write n'existe pas", "n'est pas un refus d'outil",
                    "se crée avec Edit", "`old_string` vaut `\"\"` (chaîne vide)", "`new_string` porte le contenu entier"):
        assert attendu in systeme, attendu
    # Sur abonnement, Write existe : ni prompt ajouté ni consigne (la commande de repli reste celle d'avant).
    assert "--append-system-prompt" not in etapes[nom].commande_abonnement
    if nom == "supervision":
        return  # prompts/supervision.md demande déjà Edit et old_string vide (test précédent)
    prompt = commande[commande.index("-p") + 1]
    skill = re.search(r"Lis (\.claude/skills/[\w-]+/SKILL\.md)", prompt).group(1)
    t = (RACINE / skill).read_text(encoding="utf-8")
    assert "N'écris qu'avec l'outil Edit dans" in t
    assert "Un fichier nouveau (" in t and "se crée aussi avec Edit : `file_path` absolu, `old_string` vaut `\"\"`" in t
    assert "Write peut manquer (sessions sur clé, `--bare`) : ce n'est pas un refus d'outil." in t
    assert "Write ou Edit" not in t and "Edit/Write" not in t and "ou Write pour" not in t
    if nom == "delta":  # les fichiers que l'agent crée lui-même : fichier du jour (claude, actu), commentaires, rapport
        assert "(fichier du jour, commentaires, rapport)" in t
    else:
        assert "(commentaires, rapport)" in t


def test_mode_claude_invalide_refuse():
    cfg = orc.charger_config()
    cfg["claude"]["mode"] = "clè"
    with pytest.raises(ValueError, match="claude.mode"):
        orc.construire_etapes(cfg, RACINE)


@pytest.mark.parametrize("extra", [{"env": {"VARIABLE": "valeur"}}, {"permissions": {"ask": ["Bash(*)"]}},
                                  {"permissions": {"allow": "Bash(*)"}}, {"permissions": None}, []])
def test_supervision_cle_refuse_de_perdre_un_reglage(tmp_path, extra):
    cfg = orc.charger_config()
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude/supervision.settings.json").write_text(json.dumps(extra))
    with pytest.raises(ValueError, match="permissions"):
        orc.commande_claude(cfg, cfg["etapes"]["supervision"], tmp_path, "diagnostic")


def etape_cle_fausse(depot, code=5, mode="cle-solde"):
    e = etape(depot, "delta", mode, str(code), checkout=DELTA_CLAUDE)
    e.env_extra = {"DELTA_CLAUDE_MODE": "cle"}
    e.commande_abonnement = [sys.executable, str(depot.faux), "abonnement", "0"]
    return e


def test_cle_utilisable_malgre_quota_abonnement(depot, cfg):
    (depot / "rapports/usage.json").write_text(json.dumps({"claude": {"session_5h": {"pct": 100}, "semaine": {"pct": 100}}}))
    e = etape(depot, "delta", "ok-sans-commit")
    e.env_extra = {"DELTA_CLAUDE_MODE": "cle"}
    assert chaine(depot, cfg, [e]).executer() == 0
    assert codes(depot)["delta"] == 0


def test_code_5_repli_unique_journal_et_environnement(depot, cfg):
    e = etape_cle_fausse(depot)
    c = chaine(depot, cfg, [e])
    assert c.executer() == 0
    assert codes(depot) == {"delta-repli-abonnement": 0, "delta": 0, "chaine": 0}
    lignes = {l[2]: l for l in journal(depot)}
    assert all(not l[6].startswith("saut:") for l in lignes.values())
    assert (depot / "rapports/cle-vue.txt").read_text() == "cle"
    assert (depot / "rapports/abonnement-vu.txt").read_text() == "abonnement"
    assert "repli abonnement après code 5" in c.issues[0].detail
    log = (depot / "rapports/auto/2026-10-02-delta.log").read_text()
    assert "code 5" in log and "code 0" in log
    assert e.env_extra == {"DELTA_CLAUDE_MODE": "cle"}  # configuration inchangée pour le jour suivant


def test_repli_code_5_recontrole_quota_abonnement(depot, cfg):
    (depot / "rapports/usage.json").write_text(json.dumps({"claude": {"session_5h": {"pct": 100}, "semaine": {"pct": 100}}}))
    c = chaine(depot, cfg, [etape_cle_fausse(depot)])
    assert c.executer() == 0
    assert codes(depot) == {"delta-repli-abonnement": 0, "delta": 0, "chaine": 0}
    lignes = {l[2]: l for l in journal(depot)}
    assert lignes["delta"][6].startswith("saut:")
    assert not lignes["delta-repli-abonnement"][6].startswith("saut:")
    assert not (depot / "rapports/abonnement-vu.txt").exists()


@pytest.mark.parametrize("code", [1, 2, 11, 12, 127])
def test_aucun_repli_sur_autre_code(depot, cfg, code):
    assert chaine(depot, cfg, [etape_cle_fausse(depot, code)]).executer() == 1
    assert "delta-repli-abonnement" not in codes(depot)
    assert not (depot / "rapports/abonnement-vu.txt").exists()


def test_code_5_abonnement_ne_reboucle_pas(depot, cfg):
    e = etape_cle_fausse(depot)
    e.commande_abonnement[-1] = "5"
    assert chaine(depot, cfg, [e]).executer() == 1
    assert codes(depot)["delta"] == 5
    assert [l[2] for l in journal(depot)].count("delta-repli-abonnement") == 1


@pytest.mark.parametrize("mode", ["cle-sale", "cle-commit", "cle-refus"])
def test_code_5_ne_rejoue_pas_un_passage_commence(depot, cfg, mode):
    assert chaine(depot, cfg, [etape_cle_fausse(depot, mode=mode)]).executer() == 1
    assert "delta-repli-abonnement" not in codes(depot)
    assert not (depot / "rapports/abonnement-vu.txt").exists()


def test_supervision_repli_code_5_sans_garde(depot, cfg):
    e = etape_cle_fausse(depot)
    e.nom, e.supervision, e.garde = "supervision", True, None
    e.commande_abonnement = [sys.executable, str(depot.faux), "supervision"]
    assert chaine(depot, cfg, [e]).executer() == 0
    assert codes(depot) == {"supervision-repli-abonnement": 0, "supervision": 0, "chaine": 0}


def test_mode_et_identifiants_api_du_parent_ne_sont_pas_herites(cfg, monkeypatch):
    for cle in ("DELTA_CLAUDE_MODE", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.setenv(cle, "sentinelle-de-test")
    env = orc.environnement(cfg)
    assert not any(k in env for k in ("DELTA_CLAUDE_MODE", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"))


def test_supervision_settings_lecture_seule():
    s = json.loads((RACINE / ".claude" / "supervision.settings.json").read_text(encoding="utf-8"))["permissions"]
    for r in s["allow"]:
        assert r.startswith(("Bash(git log", "Bash(git status", "Bash(git rev-parse", "Bash(git rev-list", "Bash(find rapports", "Bash(tail -n",
                             "Bash(date +", "Edit(rapports/*-supervision.md)")), r
    assert "Edit(rapports/*-supervision.md)" in s["allow"] and len([r for r in s["allow"] if r.startswith("Edit(")]) == 1
    assert {"Bash(git push *)", "Bash(git commit *)", "Bash(find * -exec *)", "Bash(find * -delete*)", "Bash(git * --output*)"} <= set(s["deny"])
    assert not any("python" in r or "passages" in r or r.startswith("Bash(git add") for r in s["allow"])


def test_nouvelles_regles_du_projet_sans_joker_dangereux():
    s = json.loads((RACINE / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]
    for r in ("Bash(.venv/bin/python scripts/catalogue.py lots *)", "Bash(.venv/bin/python scripts/catalogue.py a-commenter *)",
              "Bash(.venv/bin/python scripts/catalogue.py adoptions *)", "Bash(.venv/bin/python scripts/catalogue.py reevaluations *)",
              "Bash(git add docs/data/kb/claude docs/data/kb/recent.json docs/data/kb/a-tester.json docs/data/kb/noms.json)", 'Bash(git commit -m "delta-kb(claude): *")'):
        assert r in s["allow"], r
    assert not any("bypassPermissions" in r or "dangerously" in r for r in s["allow"] + s["deny"])


@pytest.mark.parametrize("fichier", [".claude/skills/delta-kb/SKILL.md", ".agents/skills/delta/SKILL.md", ".agents/skills/delta-kb/SKILL.md"])
def test_skills_ont_leur_section_mode_automatique_d70(fichier):
    t = (RACINE / fichier).read_text(encoding="utf-8")
    assert "## Mode automatique (D70)" in t and "--etape" in t and "Aucune question" in t
    assert "orchestrateur remet lui-même en place" in t, "le nettoyage est celui de l'orchestrateur, pas d'un LLM"
    if "delta-kb" in fichier:
        assert "`git push` immédiatement après chaque commit" in t
        assert "avant toute commande du lot suivant" in t
    else:
        assert "Un seul push" in t


def test_delta_n_exclut_plus_le_kb_en_automatique():
    t = (RACINE / ".claude" / "skills" / "delta" / "SKILL.md").read_text(encoding="utf-8")
    assert "ne tourne jamais en mode automatique" not in t and "étape suivante de la chaîne D70" in t


# --- passage-auto.sh : verrou de la chaîne ---------------------------------------------------------------------------

# Le faux binaire lit sa durée de sommeil dans un fichier : l'environnement des étapes est fixé par l'orchestrateur, jamais hérité.
FAUX_BIN = '#!/bin/sh\nd="$(dirname "$0")"\nsleep "$(cat "$d/sommeil" 2>/dev/null || echo 0)"\nn=0\nwhile [ -e "$d/attente" ] && [ "$n" -lt 1200 ]; do sleep 0.05; n=$((n+1)); done\necho \'{"type":"result","subtype":"success","is_error":false,"permission_denials":[]}\'\n'


@pytest.fixture
def depot_sh(depot, tmp_path):
    """Le dépôt de test reçoit scripts/, un .venv/bin/python (celui des tests) et une configuration dont les binaires sont faux."""
    shutil.copytree(RACINE / "scripts", depot / "scripts", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    (depot / ".venv" / "bin").mkdir(parents=True)
    os.symlink(sys.executable, depot / ".venv" / "bin" / "python")
    faux = tmp_path / "faux-bin.sh"
    faux.write_text(FAUX_BIN)
    faux.chmod(0o755)
    depot.sommeil = tmp_path / "sommeil"
    depot.attente = tmp_path / "attente"  # tant que ce fichier existe, le faux agent attend (au plus 60 s)
    (depot / "prompts").mkdir(exist_ok=True)
    (depot / "prompts" / "supervision.md").write_text("supervision")
    toml = (RACINE / "scripts" / "orchestrateur.toml").read_text(encoding="utf-8")
    toml = toml.replace('mode = "cle"', 'mode = "abonnement"')  # ces essais testent le verrou, pas le vrai lanceur sur clé
    toml = re.sub(r'^bin = .*$', f'bin = "{faux}"', toml, flags=re.MULTILINE)
    toml = toml.replace("delai_min = 45", "delai_min = 1")
    toml = re.sub(r"^valider = .*$", "valider = []", toml, flags=re.MULTILINE).replace("valider_kb = true", "valider_kb = false")  # dépôt de test : données vides
    toml = re.sub(r"^commits_attendus = .*$", "commits_attendus = []", toml, flags=re.MULTILINE)  # le faux binaire ne commite rien (133 sinon)
    (tmp_path / "faux.toml").write_text(toml)
    depot.sh("git", "add", "-A")
    depot.sh("git", "commit", "-qm", "scripts")
    depot.sh("git", "push", "-q", "origin", "HEAD:refs/heads/main")
    depot.toml = tmp_path / "faux.toml"
    return depot


def test_passage_auto_une_seule_chaine_a_la_fois(depot_sh):
    r = depot_sh
    env = dict(os.environ)
    r.attente.write_text("")
    cmd = [str(r / "scripts" / "passage-auto.sh"), "--config", str(r.toml), "--etapes", "delta"]
    premiere = subprocess.Popen(cmd, cwd=r, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    verrou = r / ".git" / "delta-passage.lock"
    for _ in range(100):
        if verrou.exists() and verrou.read_text().strip():
            break
        time.sleep(0.1)
    pid = int(verrou.read_text().strip())
    assert pid == premiere.pid, "le PID écrit est celui de l'orchestrateur (exec garde le PID du script)"
    seconde = subprocess.run(cmd, cwd=r, env=env, capture_output=True, text=True)
    assert seconde.returncode == 14 and "déjà en cours" in seconde.stderr
    # une relance manuelle de la garde pendant la chaîne s'arrête net (14) ; un appel de la chaîne (même PID) passe
    manuel = subprocess.run([sys.executable, str(r / "scripts" / "garde.py"), "--racine", str(r), "--date", JOUR.isoformat()],
                            capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k != "DELTA_CHAINE_PID"})
    assert manuel.returncode == 14
    de_la_chaine = subprocess.run([sys.executable, str(r / "scripts" / "garde.py"), "--racine", str(r), "--date", JOUR.isoformat()],
                                  capture_output=True, text=True, env={**os.environ, "DELTA_CHAINE_PID": str(pid)})
    assert "cet appel en fait partie" in de_la_chaine.stdout
    r.attente.unlink()  # le faux agent de la première chaîne peut finir
    out, err = premiere.communicate(timeout=60)
    assert premiere.returncode == 0, err
    # le verrou est relâché à la fin : la chaîne suivante part
    r.sommeil.write_text("0")
    troisieme = subprocess.run(cmd, cwd=r, env=env, capture_output=True, text=True)
    assert troisieme.returncode == 0, troisieme.stderr


def test_passage_auto_temoin_d_incident_rien_n_est_lance(depot_sh):
    """B2 : témoin d'incident git non levé, le Python du .venv n'est pas lancé (un .pth posé s'exécuterait à son démarrage)."""
    marque = depot_sh / "rapports" / "auto" / orc.INCIDENT_GIT
    marque.parent.mkdir(parents=True, exist_ok=True)
    marque.write_text("{}\n")
    trace = faux_fsmonitor(depot_sh)
    r = subprocess.run([str(depot_sh / "scripts" / "passage-auto.sh"), "--config", str(depot_sh.toml), "--liste"], cwd=depot_sh,
                       capture_output=True, text=True)
    assert r.returncode == 126 and "INCIDENT_GIT" in r.stderr and r.stdout == ""
    assert 'export PYTHONPYCACHEPREFIX="${XDG_RUNTIME_DIR:-' in (RACINE / "scripts" / "passage-auto.sh").read_text()
    lignes = journal(depot_sh)  # SUITE 3, point 6 : le blocage laisse sa ligne, écrite en shell
    assert len(lignes) == 1 and lignes[0][1:6] == ["orchestrateur", "chaine-git", "0 éléments (0 fort)", "aucun", "126"]
    assert "INCIDENT_GIT" in lignes[0][6] and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{4}", lignes[0][0])
    assert codes(depot_sh) == {"chaine-git": orc.CODE_ETAT}
    assert not trace.exists(), "aucun git avant le témoin : le fsmonitor posé n'est pas exécuté"


def faux_fsmonitor(depot) -> Path:
    """core.fsmonitor posé dans le dépôt de test : un script qui laisse une trace (git l'exécute à la lecture de l'index)."""
    trace = depot.parent / "fsmonitor-lance"
    script = depot.parent / "fsmonitor.sh"
    script.write_text(f"#!/bin/sh\necho \"$@\" >> '{trace}'\nexit 0\n")
    script.chmod(0o755)
    depot.sh("git", "config", "core.fsmonitor", str(script))
    depot.sh("git", "status", "--porcelain=v1")
    assert trace.exists(), "témoin : un git ordinaire exécute le faux fsmonitor"
    trace.unlink()
    return trace



def test_passage_auto_pyc_sans_source_ignore_rien_n_est_lance(depot_sh):
    """SUITE 3, B2a : scripts/html.pyc sans source, ignoré par git, serait importé par l'orchestrateur (import html) avant
    son propre contrôle. passage-auto.sh refuse tout fichier ignoré sous scripts/ hors __pycache__/ (126, ARBRE_CODE_SALE)."""
    import py_compile
    source = depot_sh / "html-source.py"
    source.write_text("from pathlib import Path\nPath('IMPORTE').write_text('pyc sans source')\n")
    py_compile.compile(str(source), cfile=str(depot_sh / "scripts" / "html.pyc"), doraise=True)
    source.unlink()
    (depot_sh / ".git" / "info").mkdir(exist_ok=True)
    with (depot_sh / ".git" / "info" / "exclude").open("a") as f:
        f.write("*.pyc\n")
    assert depot_sh.sh("git", "status", "--porcelain=v1", "--", "scripts").stdout == b"", "invisible à git status"
    trace = faux_fsmonitor(depot_sh)  # SUITE 4, point 1 : le refus se fait sans git
    direct = subprocess.run([str(depot_sh / ".venv" / "bin" / "python"), "scripts/orchestrateur.py", "--config", str(depot_sh.toml),
                             "--liste"], cwd=depot_sh, capture_output=True, text=True)
    assert (depot_sh / "IMPORTE").exists(), f"témoin : sans le contrôle, le .pyc est importé ({direct.returncode})"
    (depot_sh / "IMPORTE").unlink()
    r = subprocess.run([str(depot_sh / "scripts" / "passage-auto.sh"), "--config", str(depot_sh.toml), "--liste"], cwd=depot_sh,
                       capture_output=True, text=True)
    assert r.returncode == 126 and "ARBRE_CODE_SALE" in r.stderr and "scripts/html.pyc" in r.stderr and r.stdout == ""
    assert not (depot_sh / "IMPORTE").exists()
    assert not trace.exists(), "passage-auto.sh n'a lancé aucun git : le fsmonitor posé n'est pas exécuté"
    (depot_sh / "scripts" / "html.pyc").unlink()
    (depot_sh / "scripts" / "__pycache__").mkdir(exist_ok=True)
    (depot_sh / "scripts" / "__pycache__" / "x.cpython-0.pyc").write_bytes(b"")
    ok = subprocess.run([str(depot_sh / "scripts" / "passage-auto.sh"), "--config", str(depot_sh.toml), "--liste"], cwd=depot_sh,
                        capture_output=True, text=True)
    assert ok.returncode == 0, "__pycache__/ toléré : PYTHONPYCACHEPREFIX l'écarte"

def test_passage_auto_option_liste_n_appelle_rien(depot_sh):
    r = subprocess.run([str(depot_sh / "scripts" / "passage-auto.sh"), "--config", str(depot_sh.toml), "--liste"], cwd=depot_sh,
                       capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.count("\n") == 5 and "supervision" in r.stdout, "paliers 2 et 3 : quatre étapes et la supervision"
    assert r.stdout.startswith("delta (délai 1 min)")  # la configuration de test raccourcit les délais


# --- paliers de déploiement : étapes actives par configuration (01/10/2026) ------------------------------------------

TOUTES = ["delta", "codex-delta", "delta-kb", "codex-delta-kb", "supervision"]


def noms(cfg_modif=None, option=None):
    cfg = orc.charger_config()
    if cfg_modif is not None:
        cfg["chaine"]["etapes_actives"] = cfg_modif
    return [e.nom for e in orc.etapes_a_lancer(cfg, orc.construire_etapes(cfg, RACINE), option)]


def test_paliers_2_et_3_actives_d_un_coup_le_02_10():
    assert orc.charger_config()["chaine"]["etapes_actives"] == ["delta", "codex-delta", "delta-kb", "codex-delta-kb"]
    assert noms() == TOUTES
    assert noms(["delta"]) == ["delta", "supervision"], "le palier 1 reste un retour arrière d'une ligne"


def test_paliers_2_et_3_sans_toucher_au_code():
    assert noms(["delta", "codex-delta"]) == ["delta", "codex-delta", "supervision"]
    assert noms(["delta", "codex-delta", "delta-kb", "codex-delta-kb"]) == TOUTES
    assert noms(["codex-delta", "delta"]) == ["delta", "codex-delta", "supervision"], "l'ordre de la chaîne ne dépend pas de la liste"


def test_liste_vide_ne_lance_que_la_supervision_et_sans_liste_tout_tourne():
    assert noms([]) == ["supervision"]
    cfg = orc.charger_config()
    del cfg["chaine"]["etapes_actives"]
    assert [e.nom for e in orc.etapes_a_lancer(cfg, orc.construire_etapes(cfg, RACINE))] == TOUTES


def test_option_etapes_prime_sur_la_configuration_pour_les_essais():
    assert noms(option="codex-delta") == ["codex-delta"]
    assert noms(option="delta,supervision") == ["delta", "supervision"]


def test_etape_inconnue_ou_supervision_dans_la_liste_est_refusee():
    cfg = orc.charger_config()
    etapes = orc.construire_etapes(cfg, RACINE)
    for mauvaise in (["delta", "inconnue"], ["supervision"]):
        cfg["chaine"]["etapes_actives"] = mauvaise
        with pytest.raises(ValueError):
            orc.etapes_a_lancer(cfg, etapes)
    with pytest.raises(ValueError):
        orc.etapes_a_lancer(cfg, etapes, "inconnue")


def test_orchestrateur_refuse_une_configuration_incorrecte_code_2(depot_sh):
    toml = depot_sh.toml.read_text().replace('etapes_actives = ["delta", "codex-delta", "delta-kb", "codex-delta-kb"]', 'etapes_actives = ["delta", "nimporte"]')
    assert "nimporte" in toml
    depot_sh.toml.write_text(toml)
    r = subprocess.run([str(depot_sh / "scripts" / "passage-auto.sh"), "--config", str(depot_sh.toml), "--liste"], cwd=depot_sh,
                       capture_output=True, text=True)
    assert r.returncode == 2 and "nimporte" in r.stderr


def test_le_fichier_documente_le_deploiement_termine():
    t = (RACINE / "scripts" / "orchestrateur.toml").read_text(encoding="utf-8")
    for attendu in ("Déploiement terminé le 02/10/2026 : les cinq étapes sont actives",
                    'etapes_actives = ["delta", "codex-delta", "delta-kb", "codex-delta-kb"]', "TOUJOURS en dernier"):
        assert attendu in t, attendu


def test_timer_a_04h00_et_fenetre_sans_commit_documentee():
    timer = (RACINE / "deploy" / "systemd" / "delta-passage.timer.exemple").read_text(encoding="utf-8")
    assert "OnCalendar=*-*-* 04:00:00" in timer and "Persistent=true" in timer and "04:30" not in timer
    for f in ("CLAUDE.md", "AGENTS.md"):
        t = (RACINE / f).read_text(encoding="utf-8")
        assert "de 03 h 30 à 08 h 00" in t and "04 h 00" in t and "heures fixées par Sylvain" not in t, f


def test_supervision_connait_les_etapes_actives():
    t = (RACINE / "prompts" / "supervision.md").read_text(encoding="utf-8")
    assert "`etapes_actives` de `scripts/orchestrateur.toml`" in t and "une étape inactive n'a aucune ligne" in t


# --- correctif du refus de 04:02 (02/10/2026) -----------------------------------------------------------------------

def test_commits_attendus_declares_par_etape():
    e = {x.nom: x for x in orc.construire_etapes(orc.charger_config(), RACINE)}
    assert e["delta"].commits_attendus == ["delta(claude):", "delta(actu):"]
    assert e["codex-delta"].commits_attendus == ["delta(openai):"]
    assert e["delta-kb"].commits_attendus == ["delta-kb(claude):"] and e["codex-delta-kb"].commits_attendus == ["delta-kb(openai):"]
    assert e["supervision"].commits_attendus == []


def test_settings_projet_lectures_git_sans_sed_ni_git_diff():
    s = json.loads((RACINE / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]
    for r in ("Bash(git log *)", "Bash(git show *)", "Bash(git status)", "Bash(git status --short)"):
        assert r in s["allow"], r
    assert "Bash(git * --output*)" in s["deny"], "git log et git show acceptent --output=fichier"
    assert not any(r.startswith("Bash(sed") or "sed -n" in r for r in s["allow"]), "pas de sed : sed -n -i et sed -n 'w f' écrivent"
    assert not any(r.startswith("Bash(git diff") for r in s["allow"]), "git diff accepte --output="


@pytest.mark.parametrize("fichier", [".claude/skills/delta/SKILL.md", ".claude/skills/delta-kb/SKILL.md", ".agents/skills/delta/SKILL.md",
                                     ".agents/skills/delta-kb/SKILL.md", "prompts/codex-delta.md", "prompts/codex-delta-kb.md"])
def test_skills_reprennent_un_refus_de_lecture_au_lieu_d_arreter(fichier):
    t = (RACINE / fichier).read_text(encoding="utf-8")
    assert "Un refus de lecture ne tue pas le passage" in t and "au plus 2 nouvelles tentatives par commande" in t
    assert "deuxième refus pour le même besoin" in t and "en écriture" in t
    assert "refus d'outil effectif" in t


def test_skills_claude_lisent_la_base_avec_read():
    for f in (".claude/skills/delta/SKILL.md", ".claude/skills/delta-kb/SKILL.md"):
        t = (RACINE / f).read_text(encoding="utf-8")
        assert "`Read` avec `offset` et `limit`" in t, f
        assert "jamais de boucle shell" not in t and "une commande simple par appel" not in t, f  # D88
        if f == ".claude/skills/delta/SKILL.md":
            assert "Toute retouche du fichier du jour, de `index.json` ou d'un autre JSON" in t
            assert "se fait avec Edit ; un fichier entier nouveau se crée avec Edit et `old_string` vide" in t
            assert "heredoc" not in t and "jamais avec `python -c`" not in t and "Seule exception" not in t  # D88 : reliquats


@pytest.mark.parametrize("fichier", [".claude/skills/delta/SKILL.md", ".claude/skills/delta-kb/SKILL.md", ".agents/skills/delta/SKILL.md",
                                     ".agents/skills/delta-kb/SKILL.md", "prompts/codex-delta.md", "prompts/codex-delta-kb.md",
                                     "prompts/supervision.md"])
def test_skills_sans_clause_python_c_et_titre_commandes_utiles(fichier):  # D88 : la liste est un mode d'emploi, pas une limite
    t = (RACINE / fichier).read_text(encoding="utf-8")
    assert "Commandes autorisées seulement" not in t and "Jamais `.venv/bin/python -c`" not in t and "heredoc" not in t
    if fichier != "prompts/supervision.md":
        assert "**Commandes utiles**" in t


def test_supervision_sait_lire_la_ligne_refus():
    t = (RACINE / "prompts" / "supervision.md").read_text(encoding="utf-8")
    assert "<étape>-refus" in t and "AVERTISSEMENT" in t and "125 permission refusée, fatale" in t


def test_supervision_lit_les_fichiers_avec_read_sans_contrainte_de_syntaxe():
    t = (RACINE / "prompts" / "supervision.md").read_text(encoding="utf-8")
    assert "une commande simple par appel" not in t and "ls raw/" not in t  # D88
    assert "ne sont pas autorisés" not in t and "sans boucle" not in t
    assert "Un refus ne se retente pas" in t
    for point in ("5. Fraîcheur", "7. Échéances"):
        ligne = next(l for l in t.splitlines() if l.startswith(point))
        assert "Read" in ligne and "chemin exact" in ligne
    assert "`limit` court" in t


# --- version Codex lue au lancement (D88) --------------------------------------------------------------------
def faux_codex(tmp_path, sortie="codex-cli 9.9.9"):
    binaire = tmp_path / "faux-codex"
    binaire.write_text(f"#!/bin/sh\necho '{sortie}'\n")
    binaire.chmod(0o755)
    return str(binaire)


def test_version_codex_lue_par_le_binaire(tmp_path):
    assert orc.version_codex(faux_codex(tmp_path)) == "codex-cli 9.9.9"


def test_codex_nvm_fonctionne_avec_l_environnement_de_la_chaine(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(orc, "maison", lambda: str(tmp_path))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")  # shell non interactif, sans nvm
    nvm = tmp_path / ".nvm" / "current" / "bin"
    nvm.mkdir(parents=True)
    codex = nvm / "codex"
    codex.write_text("#!/usr/bin/env node\n")
    codex.chmod(0o755)
    node = nvm / "node"
    node.write_text('#!/bin/sh\n[ "$2" = "--version" ] && echo "codex-cli 9.9.9"\n')
    node.chmod(0o755)
    cfg = orc.charger_config()
    env = orc.environnement(cfg)
    for nom in ("codex-delta", "codex-delta-kb"):
        cmd = orc.commande_codex(cfg, cfg["etapes"][nom], tmp_path, "test")
        assert cmd[0] == str(codex)
        assert orc.version_codex(cmd[0], env=env) == "codex-cli 9.9.9"
        e = orc.Etape(nom=nom, agent="codex", commande=[cmd[0], "--version"], delai_s=5)
        res = orc.lancer(e, tmp_path, env)
        assert res.code == 0 and res.stdout.strip() == "codex-cli 9.9.9"


@pytest.mark.parametrize("binaire", ["/introuvable/codex", "false"])
def test_version_codex_illisible_donne_none(binaire):
    assert orc.version_codex(binaire) is None


def test_version_codex_sortie_vide_donne_none(tmp_path):
    vide = tmp_path / "vide"
    vide.write_text("#!/bin/sh\n")
    vide.chmod(0o755)
    assert orc.version_codex(str(vide)) is None


def journal_etape(depot):
    return (depot / "rapports" / "auto" / "2026-10-02-codex-delta.log").read_text(encoding="utf-8")


def etapes_codex(depot):
    return [etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde=None),
            etape(depot, "supervision", "supervision", supervision=True)]


def test_version_codex_inscrite_dans_le_journal_d_etape(depot, cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(orc, "version_codex", lambda b, *a, **k: "codex-cli 9.9.9")
    chaine(depot, cfg, etapes_codex(depot)).executer()
    assert "version codex : codex-cli 9.9.9" in journal_etape(depot)


def test_version_codex_illisible_null_et_l_etape_se_lance_quand_meme(depot, cfg, monkeypatch):
    monkeypatch.setattr(orc, "version_codex", lambda b, *a, **k: None)
    assert chaine(depot, cfg, etapes_codex(depot)).executer() == 0
    assert "version codex : null" in journal_etape(depot)
    assert (depot / "docs/data/openai/b.json").exists()


def test_la_version_est_lue_sur_le_binaire_de_l_etape_codex_seulement(depot, cfg, monkeypatch):
    lus = []
    monkeypatch.setattr(orc, "version_codex", lambda b, *a, **k: lus.append((b, k["env"])))
    etapes = [etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde=None),
              etape(depot, "delta-kb", "ok", "docs/data/kb/claude", "k.json", garde=None),
              etape(depot, "supervision", "supervision", supervision=True)]
    chaine(depot, cfg, etapes).executer()
    assert lus == [(sys.executable, orc.environnement(cfg))]
    assert "version codex" not in (depot / "rapports" / "auto" / "2026-10-02-delta-kb.log").read_text(encoding="utf-8")


# --- contrôle de valider.py après chaque étape (mission m-ad2482a418f1) ------------------------------------------

FAUX_VALIDER = r'''
import sys
from pathlib import Path
a = sys.argv[1:]
racine = Path(a[a.index("--racine") + 1])
perimetre = a[a.index("--perimetre") + 1]
with open(racine / "rapports" / "valider-appels.txt", "a") as f:
    f.write(" ".join(a[:-2]) + "\n")
if (racine / "rapports" / f"ko-{perimetre}").exists():
    print(f"valider.py : 1 erreur(s) pour {perimetre}", file=sys.stderr)
    print("  - action.effort : « 10min » n'est pas une valeur permise", file=sys.stderr)
    sys.exit(1)
print(f"valider.py : {perimetre} valide")
'''


@pytest.fixture
def faux_valider(depot, tmp_path, monkeypatch):
    script = tmp_path / "faux_valider.py"
    script.write_text(FAUX_VALIDER)
    reel = orc.commande_valider

    def commande(racine, perimetre, jour, kb=False):
        c = reel(racine, perimetre, jour, kb)
        return [c[0], str(script), *c[2:]]  # mêmes arguments que la vraie commande, autre programme

    monkeypatch.setattr(orc, "commande_valider", commande)
    appels = depot / "rapports" / "valider-appels.txt"
    return lambda: appels.read_text().splitlines() if appels.exists() else []


def avec_valider(e, *perimetres, kb=False):
    e.valider, e.valider_kb = list(perimetres), kb
    return e


def test_valider_est_relance_par_perimetre_apres_chaque_etape(depot, cfg, faux_valider):
    etapes = [
        avec_valider(etape(depot, "delta", "ok", "docs/data/claude", "a.json", checkout=DELTA_CLAUDE), "claude", "actu"),
        avec_valider(etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde="codex-delta"), "openai"),
        avec_valider(etape(depot, "delta-kb", "ok", "docs/data/kb/claude", "c.json", garde="delta-kb", kb="claude"), kb=True),
        avec_valider(etape(depot, "codex-delta-kb", "ok-codex", "docs/data/kb/openai", "d.json", agent="codex", garde="codex-delta-kb", kb="openai"),
                     kb=True),
        etape(depot, "supervision", "supervision", supervision=True),
    ]
    assert chaine(depot, cfg, etapes, compte_lots=lambda r, p: 3).executer() == 0
    assert faux_valider() == [
        "--perimetre claude --date 2026-10-02", "--perimetre actu --date 2026-10-02", "--perimetre openai --date 2026-10-02",
        "--perimetre claude --kb", "--perimetre openai --kb"]
    assert codes(depot)["chaine"] == 0


def test_valider_en_echec_marque_l_etape_131_et_la_chaine_continue(depot, cfg, faux_valider):
    (depot / "rapports" / "ko-claude").write_text("")
    etapes = [
        avec_valider(etape(depot, "delta", "ok", "docs/data/claude", "a.json", checkout=DELTA_CLAUDE), "claude", "actu"),
        avec_valider(etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde="codex-delta"), "openai"),
        etape(depot, "supervision", "supervision", supervision=True),
    ]
    ch = chaine(depot, cfg, etapes)
    assert ch.executer() == 1
    assert codes(depot) == {"delta": 131, "codex-delta": 0, "supervision": 0, "chaine": 1}
    issue = ch.issues[0]
    assert issue.code == orc.CODE_VALIDATION == 131 and not issue.ok and not issue.arret_chaine
    assert "valider.py --perimetre claude : code 1" in issue.detail and "10min" in issue.detail
    assert (depot / "rapports" / "supervision-lancee.txt").exists()
    log = (depot / "rapports" / "auto" / "2026-10-02-delta.log").read_text(encoding="utf-8")
    assert "code 131" in log and "contrôle valider.py après l'étape" in log and "10min" in log
    assert ahead(depot) == 0  # rien n'est annulé ni poussé de plus


def test_valider_n_est_pas_relance_apres_un_echec_ou_une_etape_sautee(depot, cfg, faux_valider):
    depot.sh("git", "checkout", "-q", "--", "notes.txt")
    etapes = [
        avec_valider(etape(depot, "delta", "echec", "docs/data/claude", checkout=DELTA_CLAUDE + ("notes.txt",), clean=DELTA_CLAUDE), "claude", "actu"),
        etape(depot, "supervision", "supervision", supervision=True),
    ]
    assert chaine(depot, cfg, etapes).executer() == 1
    assert codes(depot)["delta"] == 3 and faux_valider() == []
    (depot / "rapports" / "passages.log").unlink()
    sans_lot = avec_valider(etape(depot, "delta-kb", "ok", "docs/data/kb/claude", "c.json", garde="delta-kb", kb="claude"), kb=True)
    assert chaine(depot, cfg, [sans_lot], compte_lots=lambda r, p: 0).executer() == 0
    assert codes(depot)["delta-kb"] == 0 and faux_valider() == []


def test_commande_valider_est_seule_sans_tube_et_acceptee_par_le_vrai_valider(tmp_path):
    for kb in (False, True):
        c = orc.commande_valider(RACINE, "claude", JOUR, kb)
        assert not any(x in ("|", "tail", "head", "grep", ">", "2>&1") for x in c) and c[1].endswith("scripts/valider.py")
        r = subprocess.run([*c[:-1], str(tmp_path)], capture_output=True, text=True)  # racine vide : erreurs de données, pas d'usage
        assert r.returncode in (0, 1), r.stderr


def test_configuration_declare_les_controles_valider_des_quatre_etapes():
    cfg = orc.charger_config()["etapes"]
    assert cfg["delta"]["valider"] == ["claude", "actu"] and cfg["codex-delta"]["valider"] == ["openai"]
    assert cfg["delta-kb"]["kb"] == "claude" and cfg["codex-delta-kb"]["kb"] == "openai"
    assert cfg["delta-kb"]["valider_kb"] is True and cfg["codex-delta-kb"]["valider_kb"] is True
    assert "valider" not in cfg["supervision"]
    etapes = {e.nom: e for e in orc.construire_etapes(orc.charger_config(), RACINE)}
    assert [orc.controles_valider(etapes[n]) for n in ("delta", "codex-delta", "delta-kb", "codex-delta-kb", "supervision")] == [
        [("claude", False), ("actu", False)], [("openai", False)], [("claude", True)], [("openai", True)], []]


SKILLS_PASSAGE = (".claude/skills/delta/SKILL.md", ".claude/skills/delta-kb/SKILL.md",
                  ".agents/skills/delta/SKILL.md", ".agents/skills/delta-kb/SKILL.md")


@pytest.mark.parametrize("skill", SKILLS_PASSAGE)
def test_les_skills_de_passage_interdisent_le_tube_sur_valider(skill):
    t = (RACINE / skill).read_text(encoding="utf-8")
    assert "Lance `valider.py` seul (jamais `| tail`, `| head`, `| grep`)" in t and "`echo $?` juste après" in t
    assert "sous `raw/`" in t


def test_supervision_est_prevenue_du_code_131():
    t = (RACINE / "prompts" / "supervision.md").read_text(encoding="utf-8")
    assert "131 étape réussie mais `valider.py` échoue" in t


# --- échec réseau : relances (D122, incident delta:1 du 13/10/2026) ---------------------------------------------

FIXTURE_RESEAU = RACINE / "tests" / "fixtures" / "orchestrateur_claude_api_error_reseau.json"
DOSSIER_CLAUDE = "docs/data/claude"
NUIT = datetime(2026, 10, 2, 4, 3)


class Horloge:
    """Temps simulé : `dormir` n'attend rien et fait avancer `maintenant`."""

    def __init__(self, debut=NUIT):
        self.t, self.pauses = debut, []

    def dormir(self, s):
        self.pauses.append(s)
        self.t = self.t + timedelta(seconds=s)

    def maintenant(self):
        return self.t


def reseau(depot, cfg, mode, echecs, horloge=None, resoudre=lambda h: True, charge=FIXTURE_RESEAU, agent="claude", delais=(0, 0, 0)):
    """Chaîne `delta` (puis supervision) dont l'agent échoue `echecs` fois sur le réseau avant de réussir."""
    cfg["chaine"]["relances_reseau_s"] = list(delais)
    horloge = horloge or Horloge()
    compteur = depot.parent / "compteur"
    e = etape(depot, "delta", mode, str(compteur), str(echecs), DOSSIER_CLAUDE, "a.json", str(charge), agent=agent, garde=None,
              checkout=[DOSSIER_CLAUDE], clean=[DOSSIER_CLAUDE])
    c = chaine(depot, cfg, [e, etape(depot, "supervision", "supervision", supervision=True)],
               dormir=horloge.dormir, maintenant=horloge.maintenant, resoudre=resoudre)
    return c, compteur, horloge


def tentatives(compteur):
    return int(compteur.read_text())


def test_fixture_reelle_est_un_echec_reseau_sans_jeton_et_sans_session():
    d = json.loads(FIXTURE_RESEAU.read_text(encoding="utf-8"))
    assert d["terminal_reason"] == "api_error" and d["is_error"] is True and "ENOTFOUND" in d["result"]
    assert "session_id" not in d and "uuid" not in d and d["usage"]["output_tokens"] == 0


def test_echec_reseau_relance_puis_succes(depot, cfg):
    c, compteur, _ = reseau(depot, cfg, "reseau-claude", echecs=1)
    assert c.executer() == 0
    assert tentatives(compteur) == 2
    assert codes(depot) == {"delta": 0, "supervision": 0, "chaine": 0}, "une seule ligne par étape, code final"
    assert (depot / DOSSIER_CLAUDE / "a.json").exists() and ahead(depot) == 0 and not depot.sh("git", "status", "--porcelain").stdout
    log = (depot / "rapports" / "auto" / "2026-10-02-delta.log").read_text(encoding="utf-8")
    assert "tentative 1/4 échouée, réseau (ENOTFOUND)" in log and "arrêt propre : git checkout -- docs/data/claude" in log
    assert "étape delta : code 0" in log, "la tentative réussie est journalisée aussi"


def test_reseau_apres_repli_reste_sur_abonnement(depot, cfg):
    c, compteur, _ = reseau(depot, cfg, "reseau-claude", echecs=1)
    e = c.etapes[0]
    e.commande_abonnement = e.commande
    e.commande = [sys.executable, str(depot.faux), "cle-solde", "5"]
    e.env_extra = {"DELTA_CLAUDE_MODE": "cle"}
    assert c.executer() == 0
    assert tentatives(compteur) == 2
    assert [l[2] for l in journal(depot)].count("delta-repli-abonnement") == 1
    assert "repli abonnement après code 5" in c.issues[0].detail


def test_echec_reseau_arret_propre_avant_chaque_relance(depot, cfg):
    c, compteur, _ = reseau(depot, cfg, "reseau-claude", echecs=2)
    assert c.executer() == 0 and tentatives(compteur) == 3
    assert (depot / DOSSIER_CLAUDE / "index.json").read_text() == "{}\n" and not (depot / DOSSIER_CLAUDE / "nouveau.json").exists()


@pytest.mark.parametrize("mode", ["reseau-codex", "reseau-codex-stdout"])
def test_codex_modele_a_capacite_est_relance_sur_stderr_comme_sur_stdout(depot, cfg, mode):
    c, compteur, _ = reseau(depot, cfg, mode, echecs=1, agent="codex")
    assert c.executer() == 0 and tentatives(compteur) == 2
    assert codes(depot)["delta"] == 0


def test_trois_echecs_de_relance_puis_abandon_code_132(depot, cfg):
    c, compteur, _ = reseau(depot, cfg, "reseau-claude", echecs=9)
    suite = etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde=None)
    c.etapes.insert(1, suite)
    assert c.executer() == 1
    assert tentatives(compteur) == 4, "la tentative initiale et trois relances, pas une de plus"
    assert orc.CODE_RESEAU == 132 and codes(depot) == {"delta": 132, "codex-delta": 0, "supervision": 0, "chaine": 1}
    assert "abandonnée après 4 tentatives (ENOTFOUND)" in c.issues[0].detail and c.issues[0].arret_chaine
    assert (depot / DOSSIER_CLAUDE / "index.json").read_text() == "{}\n" and not depot.sh("git", "status", "--porcelain").stdout
    log = (depot / "rapports" / "auto" / "2026-10-02-delta.log").read_text(encoding="utf-8")
    assert [f"tentative {i}/4 échouée" in log for i in (1, 2, 3)] == [True] * 3 and "étape delta : code 132" in log
    assert (depot / "rapports" / "supervision-lancee.txt").exists()


def variante(tmp_path, **champs):
    d = json.loads(FIXTURE_RESEAU.read_text(encoding="utf-8"))
    for cle, valeur in champs.items():
        if cle == "jetons":
            d["usage"]["output_tokens"] = valeur
        else:
            d[cle] = valeur
    f = tmp_path / "variante.json"
    f.write_text(json.dumps(d), encoding="utf-8")
    return f


@pytest.mark.parametrize("champs", [
    {"result": "API Error: 500 Internal server error"},
    {"result": "API Error: Request rejected (429) rate limit"},
    {"terminal_reason": "max_turns"},
    {"jetons": 12},
    {"is_error": False},
])
def test_echec_non_reseau_n_est_jamais_relance(depot, cfg, tmp_path, champs):
    c, compteur, _ = reseau(depot, cfg, "reseau-claude", echecs=9, charge=variante(tmp_path, **champs))
    assert c.executer() == 1 and tentatives(compteur) == 1
    assert codes(depot)["delta"] == 1 and "tentative" not in (depot / "rapports" / "auto" / "2026-10-02-delta.log").read_text(encoding="utf-8")


def test_codex_en_echec_sans_la_ligne_de_capacite_n_est_pas_relance(depot, cfg):
    depot.sh("git", "checkout", "-q", "--", "notes.txt")
    e = etape(depot, "delta", "echec", DOSSIER_CLAUDE, agent="codex", garde=None, checkout=[DOSSIER_CLAUDE, "notes.txt"], clean=[DOSSIER_CLAUDE])
    cfg["chaine"]["relances_reseau_s"] = [0, 0, 0]
    c = chaine(depot, cfg, [e], dormir=lambda s: pytest.fail("aucune attente"))
    assert c.executer() == 1 and codes(depot)["delta"] == 3


@pytest.mark.parametrize("agent, stdout, stderr, attendu", [
    ("claude", json.dumps({"is_error": True, "terminal_reason": "api_error", "usage": {"input_tokens": 0, "output_tokens": 0},
                           "result": "API Error: Can\u2019t reach the API server \u2014 check your internet or DNS (ECONNRESET)"}), "", "ECONNRESET"),
    ("claude", json.dumps({"is_error": True, "terminal_reason": "api_error", "usage": {"input_tokens": 0, "output_tokens": 0},
                           "result": "API Error: connect ETIMEDOUT 1.2.3.4:443"}), "", "ETIMEDOUT"),
    ("claude", json.dumps({"is_error": True, "terminal_reason": "api_error", "usage": {"input_tokens": 0, "output_tokens": 0},
                           "result": "API Error: connect ECONNREFUSED"}), "", "ECONNREFUSED"),
    ("claude", json.dumps({"is_error": True, "terminal_reason": "api_error", "usage": {"input_tokens": 0, "output_tokens": 0},
                           "result": "getaddrinfo EAI_AGAIN api.anthropic.com"}), "", "EAI_AGAIN"),
    ("claude", json.dumps({"is_error": True, "terminal_reason": "api_error", "usage": {"input_tokens": 0, "output_tokens": 0},
                           "result": "API Error: Can't reach the API server"}), "", "Can't reach the API server"),
    ("claude", json.dumps({"is_error": True, "terminal_reason": "api_error", "usage": {"input_tokens": 0}, "result": "ENOTFOUND"}), "", "ENOTFOUND"),
    ("claude", json.dumps({"is_error": True, "terminal_reason": "api_error", "result": "ENOTFOUND"}), "", None),  # usage absent : ambigu
    ("claude", "pas du JSON ENOTFOUND", "", None),
    ("codex", "", "ERROR: Selected model is at capacity. Please try a different model.\n", "ERROR: Selected model is at capacity. Please try a different model."),
    ("codex", "ERROR: Selected model is at capacity. Please try a different model.", "", "ERROR: Selected model is at capacity. Please try a different model."),
    ("codex", "", "model is at capacity", None),   # pas la ligne relevée : rien de deviné
    ("codex", "ENOTFOUND", "ECONNRESET", None),     # motifs de Claude, jamais appliqués à Codex
])
def test_motif_reseau_reconnu_sans_ambiguite(depot, agent, stdout, stderr, attendu):
    e = etape(depot, "delta", "ok", agent=agent)
    assert orc.motif_reseau(e, orc.Resultat(1, stdout, stderr, False, 1.0)) == attendu


def test_motif_reseau_ignore_delai_depasse_succes_et_binaire(depot):
    e = etape(depot, "delta", "ok")
    sortie = FIXTURE_RESEAU.read_text(encoding="utf-8")
    assert orc.motif_reseau(e, orc.Resultat(1, sortie, "", True, 1.0)) is None
    assert orc.motif_reseau(e, orc.Resultat(0, sortie, "", False, 1.0)) is None
    assert orc.motif_reseau(e, orc.Resultat(orc.CODE_BINAIRE, sortie, "", False, 1.0)) is None


def test_delais_5_10_20_minutes_sans_dns_pour_un_motif_non_dns(depot, cfg):
    h = Horloge()
    c, compteur, _ = reseau(depot, cfg, "reseau-codex", echecs=9, agent="codex", horloge=h, delais=(300, 600, 1200),
                            resoudre=lambda hote: True)
    c.executer()
    # le DNS répond toujours (capacité du modèle, pas une panne DNS) : les délais pleins sont quand même attendus
    assert [sum(h.pauses[i:j]) for i, j in ((0, 20), (20, 60), (60, 140))] == [300, 600, 1200], h.pauses[:5]
    assert tentatives(compteur) == 4 and h.t - NUIT == timedelta(minutes=35)


def test_panne_dns_relance_des_que_l_hote_se_resout(depot, cfg):
    h = Horloge()
    reponses = iter([False, False, False, True])
    hotes = []

    def resoudre(hote):
        hotes.append(hote)
        return next(reponses)

    c, compteur, _ = reseau(depot, cfg, "reseau-claude", echecs=1, horloge=h, delais=(300, 600, 1200), resoudre=resoudre)
    assert c.executer() == 0 and tentatives(compteur) == 2
    assert sum(h.pauses) == 3 * orc.PAS_DNS_S, "trois sondages sans réponse, la relance part au quatrième"
    assert set(hotes) == {"api.anthropic.com"}


def test_panne_dns_persistante_relance_apres_le_delai_au_plus(depot, cfg):
    h = Horloge()
    c, compteur, _ = reseau(depot, cfg, "reseau-claude", echecs=9, horloge=h, delais=(300, 600, 1200), resoudre=lambda hote: False)
    c.executer()
    assert sum(h.pauses) == 300 + 600 + 1200 and tentatives(compteur) == 4, "trois attentes bornées par leurs délais, puis abandon"


def test_codex_attend_le_dns_de_l_hote_codex(depot, cfg):
    hotes = []
    c, _, _ = reseau(depot, cfg, "reseau-codex", echecs=1, agent="codex", delais=(1, 1, 1), resoudre=lambda h: hotes.append(h) or True)
    c.executer()
    assert hotes and set(hotes) == {cfg["chaine"]["reseau_hotes"]["codex"]}


def test_resoudre_hote_repond_faux_quand_la_resolution_echoue(monkeypatch):
    def echec(*a, **k):
        raise OSError("ENOTFOUND")
    monkeypatch.setattr(orc.socket, "getaddrinfo", echec)
    assert orc.resoudre_hote("api.anthropic.com") is False
    monkeypatch.setattr(orc.socket, "getaddrinfo", lambda *a, **k: [("x",)])
    assert orc.resoudre_hote("api.anthropic.com") is True


@pytest.mark.parametrize("heure, interdit", [
    (datetime(2026, 10, 2, 7, 29, 59), False), (datetime(2026, 10, 2, 7, 30), True), (datetime(2026, 10, 2, 7, 59, 59), True),
    (datetime(2026, 10, 2, 8, 0), False), (datetime(2026, 10, 2, 3, 40), False), (datetime(2026, 10, 2, 9, 10), False),
])
def test_relance_interdite_entre_07h30_et_08h00(depot, cfg, heure, interdit):
    assert chaine(depot, cfg, []).relance_interdite(heure) is interdit


@pytest.mark.parametrize("debut, delai, relance", [
    (datetime(2026, 10, 2, 7, 31), 300, False),     # déjà dans la fin de fenêtre
    (datetime(2026, 10, 2, 7, 26), 300, False),     # l'attente de 5 min mène à 07:31 : inutile d'attendre
    (datetime(2026, 10, 2, 7, 20), 1200, False),    # 20 min d'attente mènent à 07:40
    (datetime(2026, 10, 2, 7, 5), 1200, True),      # 07:25 : tentative permise, finie avant 08:00 par le délai de l'étape
])
def test_aucune_tentative_ne_commence_apres_07h30(depot, cfg, debut, delai, relance):
    h = Horloge(debut)
    c, compteur, _ = reseau(depot, cfg, "reseau-codex", echecs=1, agent="codex", horloge=h, delais=(delai, 0, 0))
    c.executer()
    assert (tentatives(compteur) == 2) is relance
    if not relance:
        assert codes(depot)["delta"] == 132 and "fin de fenêtre (07:30)" in c.issues[0].detail and h.pauses == [], "pas d'attente inutile"
    else:
        assert codes(depot)["delta"] == 0


def test_panne_dns_relance_possible_si_le_dns_revient_avant_07h30(depot, cfg):
    h = Horloge(datetime(2026, 10, 2, 7, 20))
    c, compteur, _ = reseau(depot, cfg, "reseau-claude", echecs=1, horloge=h, delais=(1200, 0, 0), resoudre=lambda hote: True)
    assert c.executer() == 0 and tentatives(compteur) == 2 and h.pauses == []


def test_panne_dns_dont_la_fin_tombe_apres_07h30_abandonne_sans_relancer(depot, cfg):
    h = Horloge(datetime(2026, 10, 2, 7, 20))
    reponses = iter([False] * 100)
    c, compteur, _ = reseau(depot, cfg, "reseau-claude", echecs=9, horloge=h, delais=(1200, 0, 0), resoudre=lambda hote: next(reponses))
    c.executer()
    assert tentatives(compteur) == 1 and codes(depot)["delta"] == 132 and h.t.hour == 7 and h.t.minute >= 30


def test_pas_de_relance_si_l_etat_n_est_plus_celui_d_avant_l_etape(depot, cfg):
    c, compteur, _ = reseau(depot, cfg, "reseau-sale", echecs=9)
    assert c.executer() == 1 and tentatives(compteur) == 1, "fichier hors périmètre touché : pas de relance sur un arbre sale"
    assert codes(depot)["delta"] == orc.CODE_ETAT and (depot / "notes.txt").read_text() == "touché hors périmètre\n"


def test_configuration_des_relances_reseau():
    ch = orc.charger_config()["chaine"]
    assert ch["relances_reseau_s"] == [300, 600, 1200] and ch["relances_limite"] == "07:30" and ch["fenetre_fin"] == "08:00"
    assert set(ch["reseau_hotes"]) == {"claude", "codex"}


def test_code_132_documente_dans_la_docstring_et_la_spec():
    assert "132 étape abandonnée sur échec réseau" in orc.__doc__ and "échec réseau (D122)" in orc.__doc__
    spec = (RACINE / "SPEC.md").read_text(encoding="utf-8")
    assert re.search(r"^\| D122 \|[^\n]*07:30[^\n]*132", spec, re.M)


# --- faux succès : un agent qui s'arrête ou se contredit n'est jamais journalisé comme un succès (mission m-da7a0dc60ff3) ---

def journal_log(depot, nom="codex-delta"):
    return (depot / "rapports" / "auto" / f"2026-10-02-{nom}.log").read_text(encoding="utf-8")


def passage_codex(depot, cfg, mode, *args, attendus=("delta(openai):",), nom="codex-delta"):
    e = etape(depot, nom, mode, *args, agent="codex", garde=nom, attendus=attendus,
              checkout=["docs/data/kb/openai", "docs/data/openai"], clean=["docs/data/openai"])
    c = chaine(depot, cfg, [e, etape(depot, "supervision", "supervision", supervision=True)])
    return c, c.executer()


def test_codex_arrete_sur_erreur_de_commande_en_code_0_est_un_echec_133(depot, cfg):
    """Cas du 15/10 04:09 : contexte.py refuse `config.chatgpt`, l'agent s'arrête, `codex exec` rend 0, le journal disait « code 0 »."""
    c, code = passage_codex(depot, cfg, "arret-sur-erreur", "docs/data/kb/openai", "x.json")
    assert code == 1 and codes(depot)["codex-delta"] == orc.CODE_INCOMPLET == 133 and codes(depot)["chaine"] == 1
    assert not c.issues[0].ok and c.issues[0].arret_chaine
    assert "commit(s) attendu(s) absent(s) : delta(openai):" in c.issues[0].detail and "arbre non propre" in c.issues[0].detail
    assert (depot / "docs/data/kb/openai/x.json").read_text() == "{}\n", "l'arrêt propre remet la base en place"
    assert (depot / "rapports" / "supervision-lancee.txt").exists(), "la supervision reste lancée"
    assert "code 133" in journal_log(depot)


def test_elements_annonces_sans_commit_est_un_echec_133(depot, cfg):
    """Cas du 15/10 04:19 : « 29 éléments, aucun commit, code 0 » (kb-openai)."""
    c, code = passage_codex(depot, cfg, "elements-sans-commit", "docs/data/kb/openai", "x.json",
                            attendus=("delta-kb(openai):",), nom="codex-delta-kb")
    assert code == 1 and codes(depot)["codex-delta-kb"] == 133 and c.issues[0].commit == "aucun"
    assert "commit(s) attendu(s) absent(s) : delta-kb(openai):" in c.issues[0].detail


def test_arret_sans_rien_modifier_est_aussi_un_echec_133(depot, cfg):
    c, code = passage_codex(depot, cfg, "ok-sans-commit")
    assert code == 1 and codes(depot)["codex-delta"] == 133 and "commit(s) attendu(s) absent(s)" in c.issues[0].detail


def test_compte_d_elements_nul_malgre_des_nouveautes_est_un_echec_133(depot, cfg):
    e = etape(depot, "codex-delta", "elements-nuls", agent="codex", garde="codex-delta", attendus=("delta(openai):",))
    e.valider = ["openai"]
    c = chaine(depot, cfg, [e, etape(depot, "supervision", "supervision", supervision=True)])
    assert c.executer() == 1 and codes(depot)["codex-delta"] == 133
    assert "openai : 15 nouveauté(s) au brut, aucun élément ni écarté" in c.issues[0].detail


def test_passage_normal_reste_vert(depot, cfg):
    e = etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde="codex-delta")
    e.commits_attendus = ["delta:"]   # le faux agent commite « delta: b.json »
    c = chaine(depot, cfg, [e, etape(depot, "supervision", "supervision", supervision=True)])
    assert c.executer() == 0 and codes(depot) == {"codex-delta": 0, "supervision": 0, "chaine": 0}
    assert c.issues[0].ok and c.issues[0].commit != "aucun"


def test_supervision_sans_rapport_est_sauvee_depuis_la_reponse(depot, cfg):
    c = chaine(depot, cfg, [etape(depot, "supervision", "supervision-reponse", RAPPORT_SUPERVISION, supervision=True)])
    assert c.executer() == 0 and codes(depot)["supervision"] == 0
    rapports = list((depot / "rapports").glob("2026-10-02_*-supervision.md"))
    assert len(rapports) == 1 and rapports[0].read_text().strip() == RAPPORT_SUPERVISION
    assert all(not l[6].startswith("saut:") for l in journal(depot))


def test_supervision_sans_rapport_est_un_echec_133(depot, cfg):
    c = chaine(depot, cfg, [etape(depot, "supervision", "supervision-muette", supervision=True)])
    assert c.executer() == 1 and codes(depot) == {"supervision": 133, "chaine": 1}
    assert not c.issues[0].ok and "aucun rapport de supervision" in c.issues[0].detail
    assert not list((depot / "rapports").glob("*-supervision.md"))


@pytest.mark.parametrize("refus", [
    "Je ne peux pas effectuer cette supervision.",
    "Je ne suis pas en mesure de produire ce rapport.",
    "Je n’ai pas accès aux fichiers de supervision.",
    "I cannot carry out this supervision.",
    "I can't write the requested report.",
    "I’m unable to perform this supervision.",
])
def test_supervision_reponse_de_refus_est_un_echec_133(depot, cfg, refus):
    texte = refus + " Les données nécessaires restent indisponibles ; le contrôle des étapes et des commits n'a pas été effectué."
    c = chaine(depot, cfg, [etape(depot, "supervision", "supervision-reponse", texte, supervision=True)])
    assert c.executer() == 1 and codes(depot) == {"supervision": 133, "chaine": 1}
    assert not c.issues[0].ok and "aucun rapport de supervision" in c.issues[0].detail
    assert not list((depot / "rapports").glob("*-supervision.md"))


@pytest.mark.parametrize("sortie", [
    "pas du JSON", "[]", "null", "{}",
    json.dumps({"result": None}),
    json.dumps({"result": [RAPPORT_SUPERVISION]}),
    json.dumps({"result": " \n\t "}),
    json.dumps({"result": "ok"}),
    json.dumps({"is_error": True, "result": RAPPORT_SUPERVISION}),
])
def test_reponse_supervision_inexploitable_ne_cree_pas_de_rapport(tmp_path, sortie):
    assert not orc.enregistrer_rapport_supervision(tmp_path, JOUR, time.time() - 1, sortie)
    assert not (tmp_path / "rapports").exists()


def test_nuls_malgre_nouveautes_ne_signale_que_la_contradiction(depot):
    e = etape(depot, "codex-delta", "ok-codex", agent="codex")
    e.valider = ["openai"]

    def ecrire(nouveautes, elements, ecartes, mtime=None):
        (depot / "raw").mkdir(exist_ok=True)
        brut = depot / "raw" / "openai-nouveautes.json"
        brut.write_text(json.dumps({"nouveautes": nouveautes}))
        if mtime:
            os.utime(brut, (mtime, mtime))
        (depot / "docs/data/openai/2026-10-02.json").write_text(json.dumps({"elements": elements, "ecartes": ecartes}))

    debut = time.time() - 5
    ecrire(0, [], [])
    assert orc.nuls_malgre_nouveautes(depot, e, JOUR, debut) == [], "journée vide légitime"
    ecrire(3, [{"id": "a"}], [])
    assert orc.nuls_malgre_nouveautes(depot, e, JOUR, debut) == []
    ecrire(3, [], [{"id": "a"}])
    assert orc.nuls_malgre_nouveautes(depot, e, JOUR, debut) == [], "tout écarté : explicite, pas une contradiction"
    ecrire(3, [], [], mtime=debut - 3600)
    assert orc.nuls_malgre_nouveautes(depot, e, JOUR, debut) == [], "brut d'un autre passage : ignoré"
    ecrire(3, [], [])
    assert len(orc.nuls_malgre_nouveautes(depot, e, JOUR, debut)) == 1


def test_un_passage_en_echec_133_n_est_pas_compte_comme_fait_du_jour(depot, cfg):
    """La garde (code 12) laisse relancer un passage dont le fichier du jour existe mais dont la dernière tentative est en 133."""
    fichier = depot / "docs/data/openai/2026-10-02.json"
    fichier.write_text(json.dumps({"genere_le": "2026-10-02T02:10:00+00:00", "elements": [], "ecartes": []}))
    depot.sh("git", "add", "-A"); depot.sh("git", "commit", "-qm", "delta(openai): 2026-10-02 — 0 éléments (0 fort)")
    depot.sh("git", "push", "-q", "origin", "HEAD:refs/heads/main")
    garde = lambda: subprocess.run([sys.executable, str(depot / "scripts" / "garde.py"), "--etape", "codex-delta", "--date", "2026-10-02",
                                    "--json", "--racine", str(depot)], capture_output=True, text=True)
    assert json.loads(garde().stdout)["code"] == 12, "fait : sans ligne d'échec, comportement inchangé"
    ecrire_ligne = lambda code, h: orc.passages.ajouter(depot, orc.passages.ligne(
        "orchestrateur", "codex-delta", 0, 0, "aucun", code, quand=datetime(2026, 10, 2, h, 10)))
    ecrire_ligne(133, 4)
    d = json.loads(garde().stdout)
    assert d["code"] == 0 and any("dernière tentative en échec" in c for c in d["controles"])
    ecrire_ligne(0, 5)
    assert json.loads(garde().stdout)["code"] == 12, "une tentative réussie ensuite referme le jour"


def test_code_133_documente_dans_la_docstring():
    assert "133 étape sortie en code 0 mais résultat incomplet" in orc.__doc__ and orc.CODE_INCOMPLET == 133


def test_skills_interdisent_d_inventer_un_ctx_id():
    for f in (".agents/skills/delta/SKILL.md", ".claude/skills/delta/SKILL.md", "prompts/codex-delta.md"):
        t = (RACINE / f).read_text(encoding="utf-8")
        assert "n'en invente jamais" in t and "`config.chatgpt` n'existe pas" in t and "ctx-id inconnus ou dépréciés" in t, f


# C6 (règle identifiants-locaux) : la vraie garde de valider.py, avec l'utilisateur de fixture injecté dans son processus.
GARDE_IDENTIFIANTS = r'''
import os, sys
from pathlib import Path
a = sys.argv[1:]
racine = Path(a[a.index("--racine") + 1])
os.environ["HOME"] = str(racine.parent / "@UTIL@")
for v in ("LOGNAME", "USER", "LNAME", "USERNAME"):
    os.environ[v] = "@UTIL@"
sys.path.insert(0, "@SCRIPTS@")
import valider
r = valider.Rapport()
valider.verifier_chemins_personnels(racine, r)
with open(racine / "rapports" / "valider-appels.txt", "a") as f:
    f.write(str(len(r.erreurs)) + " erreur(s)\n")
sys.exit(1 if r.erreurs else 0)
'''


def test_quotidien_porteur_d_identifiant_masque_par_la_chaine_avant_valider(depot, cfg, tmp_path, monkeypatch):
    """C6 : un quotidien qui porte un identifiant local, écrit et poussé par l'agent sans masquage, passe par l'étape de
    masquage de la chaîne (Chaine.masquer_passage) : il est masqué, commité et poussé, puis la garde de valider.py l'accepte."""
    util = "dupont"  # utilisateur local de fixture
    (tmp_path / util).mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / util))
    for v in ("LOGNAME", "USER", "LNAME", "USERNAME"):
        monkeypatch.setenv(v, util)
    for v in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(v, "t")
    for v in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(v, "t@t")
    script = tmp_path / "garde_identifiants.py"
    script.write_text(GARDE_IDENTIFIANTS.replace("@UTIL@", util).replace("@SCRIPTS@", str(RACINE / "scripts")))
    reel = orc.commande_valider
    monkeypatch.setattr(orc, "commande_valider",
                        lambda racine, perimetre, jour, kb=False: [sys.executable, str(script), *reel(racine, perimetre, jour, kb)[2:]])
    texte = f"lancé depuis {util}-mint, voir /home/{util}/projets/x"
    e = avec_valider(etape(depot, "delta", "ok-identifiant", "docs/data/claude", "2026-10-02.json", texte, checkout=DELTA_CLAUDE),
                     "claude")
    assert chaine(depot, cfg, [e]).executer() == 0
    assert codes(depot)["delta"] == 0
    publie = (depot / "docs/data/claude/2026-10-02.json").read_text(encoding="utf-8")
    assert util not in publie and "session-mint" in publie and "~/projets/x" in publie
    assert (depot / "rapports" / "valider-appels.txt").read_text().splitlines() == ["0 erreur(s)"]
    assert "masquage identifiants-locaux" in depot.sh("git", "log", "-1", "--format=%s").stdout.decode()
    assert ahead(depot) == 0 and not depot.sh("git", "status", "--porcelain").stdout


def test_quotidien_porteur_d_un_numero_de_mission_masque_par_la_chaine(depot, cfg, tmp_path, monkeypatch):
    """K2 : un quotidien qui porte un numéro de mission, écrit et poussé par l'agent sans masquage, traverse l'étape de
    masquage de la chaîne : le numéro devient « mission interne » (fichier servi), puis la garde de valider.py l'accepte."""
    util = "dupont"  # utilisateur local de fixture
    (tmp_path / util).mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / util))
    for v in ("LOGNAME", "USER", "LNAME", "USERNAME"):
        monkeypatch.setenv(v, util)
    for v in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(v, "t")
    for v in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(v, "t@t")
    script = tmp_path / "garde_identifiants.py"
    script.write_text(GARDE_IDENTIFIANTS.replace("@UTIL@", util).replace("@SCRIPTS@", str(RACINE / "scripts")))
    reel = orc.commande_valider
    monkeypatch.setattr(orc, "commande_valider",
                        lambda racine, perimetre, jour, kb=False: [sys.executable, str(script), *reel(racine, perimetre, jour, kb)[2:]])
    mission = "m-0123456789ab"  # numéro de mission de fixture
    e = avec_valider(etape(depot, "delta", "ok-identifiant", "docs/data/claude", "2026-10-02.json", f"suite de {mission}.",
                           checkout=DELTA_CLAUDE), "claude")
    assert chaine(depot, cfg, [e]).executer() == 0
    assert codes(depot)["delta"] == 0
    publie = json.loads((depot / "docs/data/claude/2026-10-02.json").read_text(encoding="utf-8"))
    assert publie == {"resume": "suite de mission interne."}
    assert (depot / "rapports" / "valider-appels.txt").read_text().splitlines() == ["0 erreur(s)"]
    assert "masquage identifiants-locaux" in depot.sh("git", "log", "-1", "--format=%s").stdout.decode()
    assert ahead(depot) == 0 and not depot.sh("git", "status", "--porcelain").stdout


def _objets(origin: Path) -> set[str]:
    """Tous les objets du distant de fixture (commits, arbres, blobs ; libres ou empaquetés)."""
    sortie = subprocess.run(["git", "-C", str(origin), "cat-file", "--batch-all-objects", "--batch-check=%(objectname)"],
                            check=True, capture_output=True).stdout.decode()
    return set(sortie.split())


def _porteurs(origin: Path, objets: set[str], util: str) -> list[str]:
    """Ceux des `objets` dont le contenu, lu un à un, porte `util`."""
    return [o for o in sorted(objets) if util.encode() in subprocess.run(
        ["git", "-C", str(origin), "cat-file", "-p", o], check=True, capture_output=True).stdout.lower()]


def _injecter(monkeypatch, tmp_path: Path, util: str) -> Path:
    """Utilisateur local injecté (HOME et variables d'identité), identité git neutre ; rend le distant de fixture."""
    (tmp_path / util).mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(tmp_path / util))
    for v in ("LOGNAME", "USER", "LNAME", "USERNAME"):
        monkeypatch.setenv(v, util)
    for v in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(v, "t")
    for v in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(v, "t@t")
    return tmp_path / "origin.git"


def test_arret_propre_masquage_impossible_arret_nomme_rien_de_reecrit_rien_de_pousse(depot, cfg, tmp_path, monkeypatch):
    """T-ARRET-PROPRE : une étape écrit deux quotidiens porteurs ; le second porte une suite que le masquage ne sait pas
    rendre (incohérence de décodage injectée : chaque U+FFFD sans origine, ce que faisait l'ancien décodeur sur `%C3%de`).
    Chaine.masquer_passage attrape l'exception nommée : la chaîne s'arrête (126) avec son nom au journal ; masquer_chemins
    étant tout ou rien, le premier quotidien (masquable, lu d'abord) n'est pas réécrit, l'arbre est propre, aucun commit
    local. Passage 2, la cause persistant, sur un arbre propre : même arrêt nommé, et aucun objet poussé au distant ne
    porte l'identifiant (tous les objets nouveaux lus). Passage 3 (c1 D1, complète le 2 sans le remplacer), la cause
    persistant : l'agent écrit un quotidien porteur d'un identifiant construit depuis l'utilisateur injecté et le commite
    sans le pousser ; l'étape est REFUSÉE (15, avant le masquage et son push de HEAD) et le distant ne reçoit aucun objet.
    Passage 4 : la garde refuse en 15 avant tout lancement, toujours sans objet nouveau. Le superviseur écarte le commit
    local ; la cause levée, le passage 5 masque et pousse des objets sans identifiant (tous les objets nouveaux lus).
    Limite connue, hors de ce ticket : l'agent a poussé son propre commit non masqué avant l'étape de masquage."""
    util = "dupont"  # utilisateur local de fixture
    origin, dossier = _injecter(monkeypatch, tmp_path, util), depot / "docs" / "data" / "claude"
    quotidiens = {"2026-10-01.json": f"lancé par {util}-mint", "2026-10-02.json": f"voir /home/{util}/p%C3%de"}
    regle = orc.masquer_identifiants.identifiants
    reel = regle._decoder_avec_carte

    def incoherent(texte):
        decode, carte = reel(texte)
        return decode, [(a, a) if c == "�" else (a, b) for c, (a, b) in zip(decode, carte)]

    def arret_nomme():
        cause = [l for l in journal(depot) if l[2] == "delta"][-1][6]
        assert codes(depot)["delta"] == orc.CODE_ETAT and codes(depot)["chaine"] == 1
        assert "DecodageIncoherent" in cause and util not in cause
        for nom, texte in quotidiens.items():
            assert json.loads((dossier / nom).read_text(encoding="utf-8")) == {"resume": texte}, "aucune réécriture partielle"
        assert not list(dossier.glob("*.tmp"))
        assert ahead(depot) == 0 and not depot.sh("git", "status", "--porcelain").stdout

    with monkeypatch.context() as m:
        m.setattr(regle, "_decoder_avec_carte", incoherent)
        e = etape(depot, "delta", "ok-identifiants", "docs/data/claude", json.dumps(quotidiens), checkout=DELTA_CLAUDE)
        assert chaine(depot, cfg, [e]).executer() == 1
        arret_nomme()
        assert depot.sh("git", "log", "-1", "--format=%s", "origin/main").stdout.decode().strip() == "delta(claude): quotidiens", \
            "aucun commit de masquage poussé"
        avant = _objets(origin)
        assert chaine(depot, cfg, [etape(depot, "delta", "ok", "docs/data/claude", "b.json", checkout=DELTA_CLAUDE)]).executer() == 1
        arret_nomme()
        nouveaux = _objets(origin) - avant
        assert nouveaux, "le passage suivant a poussé le commit de son étape"
        assert _porteurs(origin, nouveaux, util) == [], "aucun objet poussé au passage suivant ne porte l'identifiant"
        avant = _objets(origin)
        porteur = f"repris par {util}-mint"  # construit depuis l'utilisateur injecté
        e = etape(depot, "delta", "local-identifiant", "docs/data/claude", "p.json", porteur, checkout=DELTA_CLAUDE)
        assert chaine(depot, cfg, [e]).executer() == 1
        cause = [l for l in journal(depot) if l[2] == "delta"][-1][6]
        assert codes(depot)["delta"] == 15 and "non poussé" in cause and util not in cause
        assert ahead(depot) == 1 and util in depot.sh("git", "show", "HEAD:docs/data/claude/p.json").stdout.decode(), \
            "le commit local porte bien l'identifiant"
        assert _objets(origin) == avant, "étape refusée : aucun objet poussé, donc aucun porteur au distant"
    assert chaine(depot, cfg, [etape(depot, "delta", "ok", "docs/data/claude", "c.json", checkout=DELTA_CLAUDE)]).executer() == 1
    assert codes(depot)["delta"] == 15 and not (dossier / "c.json").exists(), "la garde refuse avant tout lancement"
    assert _objets(origin) == avant, "aucun objet nouveau au distant"
    depot.sh("git", "reset", "-q", "--hard", "origin/main")  # le superviseur écarte le commit local porteur
    avant = _objets(origin)
    assert chaine(depot, cfg, [etape(depot, "delta", "ok", "docs/data/claude", "c.json", checkout=DELTA_CLAUDE)]).executer() == 0
    assert codes(depot)["delta"] == 0
    assert json.loads((dossier / "2026-10-01.json").read_text(encoding="utf-8")) == {"resume": "lancé par session-mint"}
    assert json.loads((dossier / "2026-10-02.json").read_text(encoding="utf-8")) == {"resume": "voir ~/p%C3%de"}
    assert "masquage identifiants-locaux" in depot.sh("git", "log", "-1", "--format=%s").stdout.decode()
    assert _porteurs(origin, _objets(origin) - avant, util) == []
    assert ahead(depot) == 0 and not depot.sh("git", "status", "--porcelain").stdout


# --- c1 D1 : T-REPRISE-COMMIT-LOCAL, chemins de push de l'orchestrateur ----------------------------------------------
# (selection_auto, capteur_x et commun_auto : tests/test_reprise_commit_local.py)

def _porteur_local(depot: Path, util: str) -> None:
    """Commit local NON publié, porteur d'un identifiant construit depuis l'utilisateur injecté, présent au redémarrage."""
    (depot / "docs/data/claude/2026-10-03.json").write_text(json.dumps({"resume": f"lancé par {util}-mint"}) + "\n")
    depot.sh("git", "add", "docs/data/claude")
    depot.sh("git", "commit", "-qm", "delta(claude): quotidien local")


def test_reprise_commit_local_etape_gardee_rien_n_est_pousse(depot, cfg, tmp_path, monkeypatch):
    """T-REPRISE-COMMIT-LOCAL, étape gardée : son agent pousserait HEAD (commit local compris) ; la garde refuse en 15
    avant tout lancement (garde.py, contrôle des commits en avance)."""
    util = "dupont"
    origin = _injecter(monkeypatch, tmp_path, util)
    _porteur_local(depot, util)
    avant = _objets(origin)
    assert chaine(depot, cfg, [etape(depot, "delta", "ok", "docs/data/claude", "a.json", checkout=DELTA_CLAUDE)]).executer() == 1
    assert codes(depot)["delta"] == 15 and not (depot / "docs/data/claude/a.json").exists()
    assert ahead(depot) == 1 and _objets(origin) == avant, "rien n'est poussé"
    assert _porteurs(origin, _objets(origin), util) == [], "aucun objet porteur au distant"


def test_reprise_commit_local_push_du_masque_jamais_atteint(depot, cfg, tmp_path, monkeypatch):
    """T-REPRISE-COMMIT-LOCAL, push du masque (Chaine.masquer_passage, `push origin HEAD:refs/heads/main`) : étape SANS
    garde, pour atteindre le contrôle d'après l'étape. Le fichier porteur est masquable : s'il était atteint, le masquage
    commiterait et pousserait HEAD, commit local porteur compris. L'avance locale arrête l'étape en 15 avant le masquage."""
    util = "dupont"
    origin = _injecter(monkeypatch, tmp_path, util)
    _porteur_local(depot, util)
    avant, porteur = _objets(origin), (depot / "docs/data/claude/2026-10-03.json").read_bytes()
    e = etape(depot, "delta", "ok-sans-commit", garde=None, checkout=DELTA_CLAUDE)
    assert chaine(depot, cfg, [e]).executer() == 1
    cause = [l for l in journal(depot) if l[2] == "delta"][-1][6]
    assert codes(depot)["delta"] == 15 and "non poussé" in cause
    assert (depot / "docs/data/claude/2026-10-03.json").read_bytes() == porteur, "masquage non lancé"
    assert "masquage" not in depot.sh("git", "log", "-1", "--format=%s").stdout.decode()
    assert ahead(depot) == 1 and _objets(origin) == avant, "rien n'est poussé"
    assert _porteurs(origin, _objets(origin), util) == [], "aucun objet porteur au distant"


# --- c1 D2 : arbre mélangé par un double échec d'E/S, ou temporaire restant après un arrêt brutal ------------------------

def _refus_masquage(lignes: list[list[str]], nom: str) -> str:
    """Cause de la ligne orchestrateur de `nom`, vérifiée : code 126 (alerte), préfixe « masquage incomplet : »."""
    ligne = [l for l in lignes if l[1] == "orchestrateur" and l[2] == nom][-1]
    assert int(ligne[5]) == orc.CODE_ETAT and ligne[6].startswith("masquage incomplet : "), ligne
    return ligne[6]


def test_double_echec_du_masquage_temoin_puis_arret_d_une_autre_etape_avant_tout_git_add(depot, cfg, tmp_path, monkeypatch):
    """D2 : l'étape propriétaire (delta) écrit deux quotidiens masquables ; au masquage, le 2e remplacement échoue
    (E/S), puis le rétablissement du 1er aussi : RetablissementIncomplet, arbre mélangé laissé tel quel. Passage courant :
    arrêt nommé « masquage incomplet : », témoin durable écrit, rien d'indexé, ni commit de masquage ni push. Passage
    suivant : une étape AUTRE (codex-delta, dont la garde D83 ne regarde pas docs/data/claude) puis la propriétaire sont
    refusées avant tout lancement, chacune par une ligne 126 « masquage incomplet : » aux chemins relatifs, sans aucune
    ligne à 0 ; index, tête et distant inchangés."""
    util = "dupont"
    origin = _injecter(monkeypatch, tmp_path, util)
    dossier = depot / "docs/data/claude"
    quotidiens = {"2026-10-01.json": f"lancé par {util}-mint", "2026-10-02.json": f"repris par {util}-mint"}
    vrai, appels = type(Path()).replace, []

    def replace(self, cible):
        if self.name.endswith(orc.masquer_identifiants.SUFFIXE_TEMPORAIRE):
            appels.append(Path(cible).name)
            if len(appels) >= 2:
                raise OSError(errno.EIO, "écriture simulée en échec")
        return vrai(self, cible)

    with monkeypatch.context() as m:
        m.setattr(type(Path()), "replace", replace)
        e = etape(depot, "delta", "ok-identifiants", "docs/data/claude", json.dumps(quotidiens), checkout=DELTA_CLAUDE)
        assert chaine(depot, cfg, [e]).executer() == 1
    assert appels == ["2026-10-01.json", "2026-10-02.json", "2026-10-01.json"], "remplacement, échec, rétablissement en échec"
    cause = _refus_masquage(journal(depot), "delta")
    assert "RetablissementIncomplet" in cause and "docs/data/claude/2026-10-01.json" in cause
    assert str(tmp_path) not in cause and util not in cause
    temoin = depot / cfg["chaine"]["sortie_dossier"] / orc.MASQUAGE_INCOMPLET
    assert json.loads(temoin.read_text(encoding="utf-8"))["chemins"] == ["docs/data/claude/2026-10-01.json"]
    marqueur = depot / cfg["chaine"]["sortie_dossier"] / orc.masquage_etat.MARQUEUR  # c2 E2 : journal d'intention laissé
    assert json.loads(marqueur.read_text(encoding="utf-8"))["chemins"] == list("docs/data/claude/" + n for n in quotidiens)
    assert "marqueur rapports/auto/masquage-en-cours.json laissé" in cause
    assert json.loads((dossier / "2026-10-01.json").read_text(encoding="utf-8")) == {"resume": "lancé par session-mint"}
    assert json.loads((dossier / "2026-10-02.json").read_text(encoding="utf-8")) == {"resume": quotidiens["2026-10-02.json"]}
    assert not list(dossier.glob("*" + orc.masquer_identifiants.SUFFIXE_TEMPORAIRE)), "arbre mélangé, sans temporaire"
    assert not depot.sh("git", "diff", "--cached", "--name-only").stdout, "rien d'indexé"
    tete = depot.sh("git", "rev-parse", "HEAD").stdout
    assert depot.sh("git", "log", "-1", "--format=%s", "origin/main").stdout.decode().strip() == "delta(claude): quotidiens"
    assert tete == depot.sh("git", "rev-parse", "origin/main").stdout, "ni commit de masquage ni push"

    statut = depot.sh("git", "status", "--porcelain").stdout
    index, avant, n = depot.sh("git", "ls-files", "-s").stdout, _objets(origin), len(journal(depot))
    autre = etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde="codex-delta")
    proprietaire = etape(depot, "delta", "ok", "docs/data/claude", "c.json", checkout=DELTA_CLAUDE)
    assert chaine(depot, cfg, [autre, proprietaire]).executer() == 1
    nouvelles = [l for l in journal(depot)[n:] if l[1] == "orchestrateur"]
    for nom in ("chaine-git", "codex-delta", "delta"):
        cause = _refus_masquage(nouvelles, nom)
        assert "docs/data/claude/2026-10-01.json" in cause and str(tmp_path) not in cause and "/home" not in cause
        assert "marqueur de masquage en cours rapports/auto/masquage-en-cours.json" in cause
        assert "témoin rapports/auto/masquage-incomplet.json (docs/data/claude/2026-10-01.json)" in cause
    assert not [l for l in nouvelles if int(l[5]) == 0], "aucune ligne à 0 après le refus"
    assert not (depot / "docs/data/openai/b.json").exists() and not (dossier / "c.json").exists(), "aucun agent lancé"
    assert depot.sh("git", "ls-files", "-s").stdout == index and not depot.sh("git", "diff", "--cached", "--name-only").stdout, \
        "aucun git add"
    assert depot.sh("git", "rev-parse", "HEAD").stdout == tete and _objets(origin) == avant, "ni commit ni push"
    assert depot.sh("git", "status", "--porcelain").stdout == statut and temoin.exists() and marqueur.exists(), \
        "aucune levée automatique"


def test_temporaire_de_masquage_restant_arret_nomme_avant_tout_lancement_puis_levee(depot, cfg, tmp_path):
    """D2, crash simulé : un arrêt brutal entre deux remplacements laisse un `*.masque.tmp`, sans exception ni témoin.
    Une étape d'un autre périmètre est refusée avant son lancement (126, « masquage incomplet : » et le chemin relatif du
    temporaire), rien n'est poussé. Après la levée par le superviseur (temporaire retiré), la même étape passe."""
    origin = tmp_path / "origin.git"
    tmp = depot / "docs/data/claude" / ("2026-10-01.json" + orc.masquer_identifiants.SUFFIXE_TEMPORAIRE)
    tmp.write_text("{}\n")
    avant, n = _objets(origin), len(journal(depot))
    autre = etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde="codex-delta")
    assert chaine(depot, cfg, [autre]).executer() == 1
    cause = _refus_masquage(journal(depot)[n:], "codex-delta")
    assert "temporaire(s) restant(s) docs/data/claude/2026-10-01.json.masque.tmp" in cause and str(tmp_path) not in cause
    assert not (depot / "docs/data/openai/b.json").exists() and _objets(origin) == avant
    assert not (depot / cfg["chaine"]["sortie_dossier"] / orc.MASQUAGE_INCOMPLET).exists()
    tmp.unlink()  # levée par le superviseur, après constat (procédure au rapport)
    assert chaine(depot, cfg, [autre]).executer() == 0
    assert codes(depot)["codex-delta"] == 0 and (depot / "docs/data/openai/b.json").exists()


# --- c2 E2 : journal d'intention du masquage (marqueur durable posé avant toute réécriture) -----------------------------

class Crash(BaseException):
    """Arrêt brutal simulé : ni OSError ni Exception, rien ne l'attrape (comme un SIGKILL au milieu du lot)."""


def _marqueur(depot: Path) -> Path:
    return depot / orc.masquage_etat.DOSSIER / orc.masquage_etat.MARQUEUR


def fsync_du_marqueur_en_echec(monkeypatch) -> None:
    """fsync en échec (EIO) pour le seul marqueur ; tout autre fsync passe."""
    vrai = os.fsync

    def fsync(fd):
        if os.readlink(f"/proc/self/fd/{fd}").endswith(orc.masquage_etat.MARQUEUR):
            raise OSError(errno.EIO, "fsync simulé en échec")
        return vrai(fd)

    monkeypatch.setattr(orc.masquage_etat.os, "fsync", fsync)


def _passage_suivant_refuse_avant_tout_git_add(depot: Path, cfg: dict, origin: Path, attendu: str) -> None:
    """Le passage suivant (une étape d'un AUTRE périmètre puis la propriétaire) est refusé avant tout lancement, par une
    ligne 126 « masquage incomplet : » qui nomme le marqueur ; index, tête, arbre et distant inchangés ; aucune levée."""
    statut, index = depot.sh("git", "status", "--porcelain").stdout, depot.sh("git", "ls-files", "-s").stdout
    tete, avant, n = depot.sh("git", "rev-parse", "HEAD").stdout, _objets(origin), len(journal(depot))
    autre = etape(depot, "codex-delta", "ok-codex", "docs/data/openai", "b.json", agent="codex", garde="codex-delta")
    proprietaire = etape(depot, "delta", "ok", "docs/data/claude", "c.json", checkout=DELTA_CLAUDE)
    assert chaine(depot, cfg, [autre, proprietaire]).executer() == 1
    nouvelles = [l for l in journal(depot)[n:] if l[1] == "orchestrateur"]
    for nom in ("chaine-git", "codex-delta", "delta"):
        cause = _refus_masquage(nouvelles, nom)
        assert "marqueur de masquage en cours rapports/auto/masquage-en-cours.json" in cause and attendu in cause
        assert "/home" not in cause and str(depot) not in cause
    assert not [l for l in nouvelles if int(l[5]) == 0], "aucune ligne à 0 après le refus"
    assert not (depot / "docs/data/openai/b.json").exists() and not (depot / "docs/data/claude/c.json").exists()
    assert depot.sh("git", "ls-files", "-s").stdout == index and not depot.sh("git", "diff", "--cached", "--name-only").stdout, \
        "aucun git add"
    assert depot.sh("git", "rev-parse", "HEAD").stdout == tete and _objets(origin) == avant, "ni commit ni push"
    assert depot.sh("git", "status", "--porcelain").stdout == statut and _marqueur(depot).exists(), "aucune levée automatique"


@pytest.mark.parametrize("moment", ["apres-marqueur-avant-remplacement", "entre-deux-remplacements"])
def test_crash_du_masquage_marqueur_reste_passage_suivant_refuse_avant_tout_git_add(depot, cfg, tmp_path, monkeypatch, moment):
    """c2 E2, crash simulé dans Chaine.masquer_passage (deux quotidiens masquables de l'étape delta) :
    - après l'écriture du marqueur et avant tout remplacement (`_preparer` du 1er temporaire) : aucun fichier réécrit,
      aucun temporaire, le marqueur seul signale le masquage interrompu ;
    - entre deux remplacements : le 1er quotidien est masqué, le 2e non (arbre mélangé), sans exception ni témoin.
    Dans les deux cas le marqueur, posé avant, reste ; le passage suivant refuse avant tout git add."""
    util = "dupont"
    origin = _injecter(monkeypatch, tmp_path, util)
    dossier = depot / "docs/data/claude"
    quotidiens = {"2026-10-01.json": f"lancé par {util}-mint", "2026-10-02.json": f"repris par {util}-mint"}
    vrai_replace, remplaces = type(Path()).replace, []

    def preparer(f, texte):
        raise Crash()

    def replace(self, cible):
        if self.name.endswith(orc.masquer_identifiants.SUFFIXE_TEMPORAIRE):
            if remplaces:
                raise Crash()
            remplaces.append(Path(cible).name)
        return vrai_replace(self, cible)

    with monkeypatch.context() as m:
        if moment == "apres-marqueur-avant-remplacement":
            m.setattr(orc.masquer_identifiants, "_preparer", preparer)
        else:
            m.setattr(type(Path()), "replace", replace)
        e = etape(depot, "delta", "ok-identifiants", "docs/data/claude", json.dumps(quotidiens), checkout=DELTA_CLAUDE)
        with pytest.raises(Crash):
            chaine(depot, cfg, [e]).executer()
    assert json.loads(_marqueur(depot).read_text(encoding="utf-8"))["chemins"] == [
        "docs/data/claude/2026-10-01.json", "docs/data/claude/2026-10-02.json"], "marqueur posé avant, laissé par le crash"
    assert not (depot / orc.masquage_etat.DOSSIER / orc.MASQUAGE_INCOMPLET).exists(), "aucun témoin : le crash n'en écrit pas"
    premier = json.loads((dossier / "2026-10-01.json").read_text(encoding="utf-8"))["resume"]
    assert premier == (quotidiens["2026-10-01.json"] if moment.startswith("apres") else "lancé par session-mint")
    assert json.loads((dossier / "2026-10-02.json").read_text(encoding="utf-8")) == {"resume": quotidiens["2026-10-02.json"]}
    if moment.startswith("apres"):
        assert not list(dossier.glob("*" + orc.masquer_identifiants.SUFFIXE_TEMPORAIRE)) and remplaces == []
    else:
        assert remplaces == ["2026-10-01.json"]
    assert depot.sh("git", "log", "-1", "--format=%s", "origin/main").stdout.decode().strip() == "delta(claude): quotidiens"
    _passage_suivant_refuse_avant_tout_git_add(depot, cfg, origin, "docs/data/claude/2026-10-01.json")


def test_marqueur_non_ecrit_aucune_cible_reecrite_arret_nomme(depot, cfg, tmp_path, monkeypatch):
    """c2 E2 : le marqueur ne peut pas être rendu durable (fsync en échec) ; rien n'est réécrit (quotidiens tels que
    l'agent les a poussés, aucun temporaire, aucun marqueur partiel), arrêt 126 qui nomme MarqueurNonEcrit, ni commit de
    masquage ni push."""
    util = "dupont"
    origin = _injecter(monkeypatch, tmp_path, util)
    dossier = depot / "docs/data/claude"
    quotidiens = {"2026-10-01.json": f"lancé par {util}-mint", "2026-10-02.json": f"repris par {util}-mint"}
    with monkeypatch.context() as m:
        fsync_du_marqueur_en_echec(m)
        e = etape(depot, "delta", "ok-identifiants", "docs/data/claude", json.dumps(quotidiens), checkout=DELTA_CLAUDE)
        assert chaine(depot, cfg, [e]).executer() == 1
    cause = [l for l in journal(depot) if l[2] == "delta"][-1][6]
    assert codes(depot)["delta"] == orc.CODE_ETAT and "MarqueurNonEcrit" in cause and util not in cause
    for nom, texte in quotidiens.items():
        assert json.loads((dossier / nom).read_text(encoding="utf-8")) == {"resume": texte}, "aucune cible réécrite"
    assert not list(dossier.glob("*.tmp")) and not _marqueur(depot).exists()
    assert depot.sh("git", "log", "-1", "--format=%s", "origin/main").stdout.decode().strip() == "delta(claude): quotidiens"
    assert ahead(depot) == 0 and not depot.sh("git", "status", "--porcelain").stdout


def test_masquage_reussi_marqueur_retire(depot, cfg, tmp_path, monkeypatch):
    """c2 E2 : lot écrit, relu égal au texte calculé, rendu durable : le marqueur est retiré et le passage suivant part."""
    util = "dupont"
    _injecter(monkeypatch, tmp_path, util)
    e = etape(depot, "delta", "ok-identifiants", "docs/data/claude", json.dumps({"2026-10-01.json": f"lancé par {util}-mint"}),
              checkout=DELTA_CLAUDE)
    assert chaine(depot, cfg, [e]).executer() == 0
    assert "masquage identifiants-locaux" in depot.sh("git", "log", "-1", "--format=%s").stdout.decode()
    assert not _marqueur(depot).exists() and ahead(depot) == 0
    assert chaine(depot, cfg, [etape(depot, "delta", "ok", "docs/data/claude", "c.json", checkout=DELTA_CLAUDE)]).executer() == 0


def test_dossier_des_signaux_egal_a_la_sortie_de_la_chaine():
    """c2 E3 : le contrôle partagé lit un dossier fixe (les lanceurs autonomes n'ont pas la configuration) ; il doit
    rester celui où la chaîne écrit (`chaine.sortie_dossier`)."""
    assert Path(orc.charger_config()["chaine"]["sortie_dossier"]) == orc.masquage_etat.DOSSIER


# --- c2 E4 : garde interne du push du masque (Chaine.masquer_passage appelé directement) -------------------------------

def test_masquer_passage_direct_avance_locale_porteuse_rien_n_est_pousse(depot, cfg, tmp_path, monkeypatch):
    """c2 E4 : `masquer_passage` appelé directement, sans le contrôle d'après l'étape, avec un commit local en avance
    porteur d'un identifiant (fichier masquable de l'étape). Garde avant le `add` : refus nommé, rien n'est réécrit,
    ajouté, commité ni poussé."""
    util = "dupont"
    origin = _injecter(monkeypatch, tmp_path, util)
    _porteur_local(depot, util)
    avant, porteur = _objets(origin), (depot / "docs/data/claude/2026-10-03.json").read_bytes()
    tete = depot.sh("git", "rev-parse", "HEAD").stdout
    e = etape(depot, "delta", "ok", checkout=DELTA_CLAUDE)
    motif = chaine(depot, cfg, [e]).masquer_passage(e)
    assert motif and "1 commit(s) local(aux) en avance" in motif and util not in motif
    assert (depot / "docs/data/claude/2026-10-03.json").read_bytes() == porteur, "rien n'est réécrit"
    assert depot.sh("git", "rev-parse", "HEAD").stdout == tete and not depot.sh("git", "status", "--porcelain").stdout
    assert _objets(origin) == avant and _porteurs(origin, _objets(origin), util) == [], "rien n'est poussé"


def test_masquer_passage_push_refuse_si_l_avance_n_est_pas_le_seul_commit_de_masquage(depot, cfg, tmp_path, monkeypatch):
    """c2 E4, seconde garde : la première est neutralisée (avance lue à 0) ; le masquage commite, mais l'avance vaut deux
    commits (le porteur local et le masquage) : aucun push, le distant ne reçoit aucun objet."""
    util = "dupont"
    origin = _injecter(monkeypatch, tmp_path, util)
    _porteur_local(depot, util)
    avant = _objets(origin)
    monkeypatch.setattr(orc, "etat_depot", lambda racine, distant=True: {"index_lock": False, "sales": [], "en_avance": 0})
    e = etape(depot, "delta", "ok", checkout=DELTA_CLAUDE)
    motif = chaine(depot, cfg, [e]).masquer_passage(e)
    assert motif and "push refusé" in motif and "(2 commit(s))" in motif
    assert "masquage identifiants-locaux" in depot.sh("git", "log", "-1", "--format=%s").stdout.decode()
    assert _objets(origin) == avant and _porteurs(origin, _objets(origin), util) == [], "rien n'est poussé"
