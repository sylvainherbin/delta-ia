"""c2 E2 et E3 : état durable du masquage (`deltalib.masquage_etat`) et contrôle unique partagé.

E2 : un marqueur déjà présent (masquage antérieur non constaté) n'est jamais écrasé, et rien n'est réécrit.
E3 : pour chaque lanceur autonome (selection_auto, commun_auto, capteur_x), avec le SEUL signal (marqueur, témoin ou
temporaire, invisibles pour git : l'arbre est propre) et sans commit en avance, aucun add, commit ni push, et le distant
nu local est inchangé ; le signal retiré (levée par le superviseur), le même lanceur publie : le signal était la seule
cause du refus. Témoins de chaîne (crashs, marqueur non écrit, garde E4) : tests/test_orchestrateur.py."""

import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

import commun_auto
import masquer_identifiants as mi
import selection_auto as auto
from deltalib import capteur_x, masquage_etat
from test_capteur_x import depot_publication  # noqa: F401  (fixture)
from test_orchestrateur import _objets
from test_selection_auto import LUNDI, publication  # noqa: F401  (fixture)

SIGNAUX = ("marqueur", "temoin", "temporaire")


@pytest.fixture(autouse=True)
def neutre(monkeypatch):
    """Ni configuration git personnelle (hooks, signature) ni réseau ; identité de commit neutre."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for v in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(v, "t")
    for v in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(v, "t@t")


def git(racine: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(racine), *args], check=True, capture_output=True, text=True).stdout.strip()


def poser_signal(racine: Path, signal: str) -> Path:
    """Pose un seul signal, invisible pour git (exclusion locale) : seul le contrôle partagé peut refuser."""
    with (Path(git(racine, "rev-parse", "--path-format=absolute", "--git-common-dir")) / "info" / "exclude").open("a") as f:
        f.write("rapports/\n*" + masquage_etat.SUFFIXE_TEMPORAIRE + "\n")
    contenu = json.dumps({"chemins": ["docs/data/claude/a.json"]}) + "\n"
    if signal == "temporaire":
        chemin = racine / "docs/data/claude" / ("a.json" + masquage_etat.SUFFIXE_TEMPORAIRE)
    else:
        chemin = masquage_etat.marqueur(racine) if signal == "marqueur" else masquage_etat.temoin(racine)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(contenu)
    assert git(racine, "status", "--porcelain", "--untracked-files=all") == "", "le signal seul, arbre propre"
    assert git(racine, "rev-list", "--count", "origin/main..HEAD") == "0", "aucun commit en avance"
    return chemin


class Etat:
    """Index, tête et objets du distant : rien n'est ajouté, commité ni poussé tant qu'ils sont égaux."""

    def __init__(self, racine: Path, distant: Path):
        self.racine, self.distant = racine, distant
        self.index, self.tete, self.objets = git(racine, "ls-files", "-s"), git(racine, "rev-parse", "HEAD"), _objets(distant)

    def inchange(self) -> None:
        assert git(self.racine, "ls-files", "-s") == self.index and git(self.racine, "diff", "--cached", "--name-only") == "", \
            "aucun git add"
        assert git(self.racine, "rev-parse", "HEAD") == self.tete, "aucun commit"
        assert _objets(self.distant) == self.objets, "aucun push : distant nu inchangé"


def refus_nomme(message: str, signal: str) -> None:
    assert message.startswith(masquage_etat.PREFIXE), message
    attendu = {"marqueur": "marqueur de masquage en cours rapports/auto/masquage-en-cours.json (docs/data/claude/a.json)",
               "temoin": "témoin rapports/auto/masquage-incomplet.json (docs/data/claude/a.json)",
               "temporaire": "temporaire(s) restant(s) docs/data/claude/a.json.masque.tmp"}[signal]
    assert attendu in message and "/home" not in message, message


@pytest.mark.parametrize("signal", SIGNAUX)
def test_selection_auto_refuse_sur_le_seul_signal(publication, signal):  # noqa: F811
    racine, distant = publication
    chemin = poser_signal(racine, signal)
    etat = Etat(racine, distant)
    with pytest.raises(RuntimeError) as exc:
        auto.executer(racine, LUNDI)
    refus_nomme(str(exc.value), signal)
    etat.inchange()
    chemin.unlink()  # levée par le superviseur, après constat
    auto.executer(racine, LUNDI)
    assert _objets(distant) != etat.objets, "sans le signal, la sélection est publiée"


@pytest.mark.parametrize("signal", SIGNAUX)
def test_commun_auto_refuse_sur_le_seul_signal(tmp_path, monkeypatch, signal):
    """`commun_auto.publier` est remplacé par une publication minimale (ajout, commit, push de la route) : le contrôle se
    tient dans `executer`, sous le verrou et avant `publier`, que la vraie route soit importable ou non."""
    racine, distant = tmp_path / "depot", tmp_path / "origin.git"
    racine.mkdir()
    git(racine, "init", "-q", "-b", "main")
    (racine / "notes.txt").write_text("intact\n")
    git(racine, "add", "notes.txt")
    git(racine, "commit", "-qm", "initial")
    subprocess.run(["git", "init", "--bare", "-q", str(distant)], check=True, capture_output=True)
    git(racine, "remote", "add", "origin", str(distant))
    git(racine, "push", "-q", "-u", "origin", "main")
    appels = []

    def publier(r, maintenant):
        appels.append(r)
        route = r / "docs/commun/v1/index.json"
        route.parent.mkdir(parents=True, exist_ok=True)
        route.write_text("{}\n")
        git(r, "add", "--", "docs/commun/v1/index.json")
        git(r, "commit", "-qm", "delta(commun): essai")
        git(r, "push", "-q", "origin", "HEAD:refs/heads/main")
        return "publié"

    monkeypatch.setattr(commun_auto, "publier", publier)
    chemin = poser_signal(racine, signal)
    etat, maintenant = Etat(racine, distant), datetime(2026, 10, 3, 4, 30, tzinfo=timezone.utc)
    with pytest.raises(RuntimeError) as exc:
        commun_auto.executer(racine, maintenant)
    refus_nomme(str(exc.value), signal)
    assert appels == [], "publier jamais atteint"
    etat.inchange()
    chemin.unlink()
    assert commun_auto.executer(racine, maintenant) == "publié" and _objets(distant) != etat.objets


@pytest.mark.parametrize("signal", SIGNAUX)
def test_capteur_x_refuse_sur_le_seul_signal(depot_publication, signal):  # noqa: F811
    racine, _ = depot_publication
    distant = racine / "raw" / "distant.git"
    git(racine, "init", "--bare", "-q", str(distant))
    git(racine, "remote", "add", "origin", str(distant))
    git(racine, "push", "-q", "origin", "main")
    git(racine, "fetch", "-q", "origin")
    chemin = poser_signal(racine, signal)
    etat = Etat(racine, distant)
    code, commit, message = capteur_x.publier_ids(racine)
    assert (code, commit) == (1, "aucun")
    refus_nomme(message, signal)
    etat.inchange()
    chemin.unlink()
    assert capteur_x.publier_ids(racine)[0] == 0 and _objets(distant) != etat.objets, "sans le signal, le relevé est publié"


def test_controle_sans_signal_rend_none(tmp_path):
    (tmp_path / "docs/data/claude").mkdir(parents=True)
    assert masquage_etat.controle(tmp_path, "essai") is None


def test_marqueur_deja_present_jamais_ecrase_rien_n_est_reecrit(tmp_path):
    """Un marqueur présent (masquage antérieur non constaté) : création exclusive refusée, `MarqueurNonEcrit`, le
    marqueur d'origine est intact et aucune cible n'est réécrite."""
    dossier = tmp_path / "docs/data/claude"
    dossier.mkdir(parents=True)
    a = dossier / "a.json"
    a.write_text(json.dumps({"resume": "lancé par dupont-mint"}) + "\n", encoding="utf-8")
    m = masquage_etat.marqueur(tmp_path)
    m.parent.mkdir(parents=True)
    m.write_text('{"chemins": ["docs/data/claude/b.json"]}\n')
    avant, origine = a.read_bytes(), m.read_bytes()
    with pytest.raises(mi.MarqueurNonEcrit):
        mi.masquer_chemins(tmp_path, ["docs/data/claude"], ("dupont",))
    assert a.read_bytes() == avant and m.read_bytes() == origine and not list(dossier.glob("*.tmp"))
