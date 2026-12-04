"""Règle `identifiants-locaux` : garde au validateur, compte public, masquage à l'écriture, arbre publié, idempotence.

Hermétique : l'utilisateur local est un compte de fixture injecté (HOME et compte courant), aucun réseau. Aucun identifiant
réel n'est écrit ici : le compte public du dépôt est lu dans `docs/assets/config.js`, l'utilisateur local à l'exécution.
"""

import json
import os
import re
import subprocess

import pytest

import masquer_identifiants as mi
import valider
from conftest import FIXTURES_PROFILS, RACINE, ecrire_quotidien
from deltalib import identifiants
from deltalib import selection as sel
from deltalib.kb import catalogue as cat
from deltalib.kb.modeles import EntreeExtraite

UTIL = "dupont"  # utilisateur local de fixture


@pytest.fixture
def util(tmp_path, monkeypatch):
    """Injecte l'utilisateur local : HOME (son nom de dossier) et compte courant (getpass)."""
    maison = tmp_path / UTIL
    maison.mkdir()
    monkeypatch.setenv("HOME", str(maison))
    for var in ("LOGNAME", "USER", "LNAME", "USERNAME"):
        monkeypatch.setenv(var, UTIL)
    assert identifiants.utilisateurs_locaux() == (UTIL,)
    return UTIL


@pytest.fixture
def depot(tmp_path):
    racine = tmp_path / "depot"
    racine.mkdir()
    (racine / "CONTEXTE.md").write_text((FIXTURES_PROFILS / "camille" / "CONTEXTE.md").read_text(encoding="utf-8"),
                                        encoding="utf-8")
    ecrire_quotidien(racine, "openai", {}, "2026-10-04")
    return racine


def args(racine, *options):
    return ["--racine", str(racine), "--perimetre", "openai", *options]


def proprietaire() -> str:
    """Compte public propriétaire du dépôt, lu dans la configuration du site (jamais écrit dans ce test)."""
    m = re.search(r"https://([a-z0-9-]+)\.github\.io/", (RACINE / "docs" / "assets" / "config.js").read_text(encoding="utf-8"))
    assert m, "adresse du site introuvable dans docs/assets/config.js"
    return m.group(1)


# ----------------------------------------------------------------------------------------------------------- T-GARDE

@pytest.mark.parametrize("contenu, motif", [
    (f"codex exec -C /home/{UTIL}/projets/veille", "chemin personnel"),
    (f"lancer claude doctor depuis {UTIL}-mint", "nom de machine"),
    (f"rapports NEXT-{UTIL.upper()}-TRADING-*", "nom de machine"),
    (f"executant claude:dev-{UTIL}-hp", "nom de machine"),
    (f"tmux attach -t {UTIL}", "nom d'utilisateur"),
    (f"compte {UTIL.capitalize()} sur la machine", "nom d'utilisateur"),
], ids=["chemin", "session", "session-majuscules", "executant", "utilisateur", "utilisateur-capitale"])
@pytest.mark.parametrize("fichier", ["docs/data/openai/2026-10-03.json", "docs/data/kb/claude/parametres.json",
                                     "docs/data/etat.json", "rapports/selection/2026-W50.md"])
def test_garde_refuse_chemin_et_nom_de_session_avec_le_motif_nomme(util, depot, capsys, fichier, contenu, motif):
    """T-GARDE : un fichier publié qui porte un identifiant local est refusé ; l'erreur nomme la règle, le motif, le
    fichier et la ligne, sans recopier l'identifiant."""
    assert valider.main(args(depot)) == 0
    cible = depot / fichier
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text("ligne neutre\n" + json.dumps({"texte": contenu}) + "\n", encoding="utf-8")
    assert valider.main(args(depot)) == 1
    err = capsys.readouterr().err
    assert f"{fichier}:2: {motif} interdit dans un fichier publié (règle {identifiants.REGLE}" in err
    assert UTIL not in err.lower(), "l'identifiant n'est pas recopié"
    assert identifiants.motifs(contenu, (UTIL,))[0] == motif


# --------------------------------------------------------------------------------------------------- T-COMPTE-PUBLIC

def test_compte_public_non_refuse(util, depot):
    """T-COMPTE-PUBLIC : un nom qui contient l'utilisateur sans en être un jeton entier passe la garde (borne de mot)."""
    cible = depot / "docs" / "data" / "kb" / "openai" / "notes.json"
    cible.parent.mkdir(parents=True)
    cible.write_text(json.dumps({"site": f"https://jean{UTIL}.github.io/delta-ia/", "depot": f"github.com/jean{UTIL}/x",
                                 "role": "session-mint", "qui": "utilisateur", "suffixe": f"{UTIL}ette"}) + "\n",
                     encoding="utf-8")
    assert valider.main(args(depot)) == 0
    assert identifiants.masquer_texte(cible.read_text(encoding="utf-8"), (UTIL,)) == cible.read_text(encoding="utf-8")


def test_compte_public_du_depot_jamais_pris_pour_un_utilisateur_local():
    """Témoin sur le compte réel : pour chaque utilisateur local plausible qui en serait un préfixe ou un suffixe, ni la
    garde ni le masquage ne le touchent."""
    compte = proprietaire()
    url = f"https://{compte}.github.io/delta-ia/ et https://github.com/{compte}/delta-ia"
    morceaux = {compte[:i] for i in range(3, len(compte))} | {compte[i:] for i in range(1, len(compte) - 2)}
    noms = [m for m in morceaux if identifiants.est_nom_local(m)]
    assert noms
    for nom in noms:
        assert identifiants.motifs(url, (nom,)) == [], f"découpe de longueur {len(nom)}"
        assert identifiants.masquer_texte(url, (nom,)) == url


# ----------------------------------------------------------------------------------------------------------- T-MASQUE

def test_masquage_a_l_ecriture_d_un_quotidien_puis_validation(util, depot, capsys):
    """T-MASQUE (veille) : le fichier du jour écrit par l'agent est masqué par le script du passage, puis accepté."""
    element = {"pour_toi": f"Lancer depuis {UTIL}-mint (dossier /home/{UTIL}/projets/veille), compte {UTIL}."}
    chemin = ecrire_quotidien(depot, "openai", {}, "2026-10-05")
    q = json.loads(chemin.read_text(encoding="utf-8"))
    q["synthese"] = element["pour_toi"]
    chemin.write_text(json.dumps(q, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert valider.main(args(depot)) == 1
    capsys.readouterr()
    assert mi.main(["--racine", str(depot / "docs" / "data" / "openai")]) == 0
    texte = chemin.read_text(encoding="utf-8")
    assert UTIL not in texte.lower()
    assert "session-mint" in texte and "~/projets/veille" in texte and "compte utilisateur" in texte
    assert json.loads(texte)["elements"] == q["elements"], "seuls les identifiants changent"
    assert valider.main(args(depot)) == 0


def test_masquage_a_l_ecriture_de_la_base(util, depot):
    """T-MASQUE (base) : `catalogue.ecrire` écrit `~` et le rôle ; la garde accepte la base écrite."""
    e = cat.nouvelle_entree(EntreeExtraite(
        produit="claude-code", categorie="commandes", nom="add-dir", usage=f"claude --add-dir /home/{UTIL}/projets",
        description_source=f"Lancé depuis {UTIL}-mint par {UTIL}.", url="https://example.org/doc", libelle="Doc",
        origine="test", usage_nature="syntaxe"), "2026-10-05")
    cat.ecrire(depot, "claude", {e["id"]: e})
    texte = (depot / "docs" / "data" / "kb" / "claude" / "commandes.json").read_text(encoding="utf-8")
    assert UTIL not in texte.lower()
    assert "claude --add-dir ~/projets" in texte and "session-mint par utilisateur" in texte
    r = valider.Rapport()
    valider.verifier_chemins_personnels(depot, r)
    assert r.erreurs == []


def test_masquage_a_l_ecriture_de_la_selection_publiee(util, depot):
    """T-MASQUE (sélection) : `rapports/selection/` est publié ; son JSON et son Markdown sont masqués à l'écriture."""
    dossier = depot / "rapports" / "selection"
    doc = {"semaine": "2026-W50", "entrees": [{"id": "x", "nom": f"Essai sur {UTIL}-mint",
                                              "pourquoi": f"dossier /home/{UTIL}/projets, compte {UTIL}"}]}
    sel.ecrire(dossier, doc)
    for f in ("2026-W50.json", "2026-W50.md"):
        texte = (dossier / f).read_text(encoding="utf-8")
        assert UTIL not in texte.lower() and "session-mint" in texte and "~/projets" in texte, f
    assert json.loads((dossier / "2026-W50.json").read_text(encoding="utf-8"))["entrees"][0]["id"] == "x"
    r = valider.Rapport()
    valider.verifier_chemins_personnels(depot, r)
    assert r.erreurs == []


def test_regle_casse_mots_composes_et_comptes_generiques(util):
    assert identifiants.masquer_texte(f"{UTIL.upper()}-MINT {UTIL.capitalize()}-trading {UTIL.upper()}", (UTIL,)) \
        == "SESSION-MINT session-trading UTILISATEUR"
    assert identifiants.masquer_texte(f"dev-{UTIL}-hp et {UTIL}_x et {UTIL}- fin", (UTIL,)) \
        == f"dev-session-hp et {UTIL}_x et utilisateur- fin"
    assert identifiants.masquer_valeur({f"/home/{UTIL}/a": [f"{UTIL}-mint", 3, None]}, (UTIL,)) == {"~/a": ["session-mint", 3, None]}
    assert identifiants.masquer_texte("/Users/me/.codex et /home/runner/x", (UTIL,)) == "/Users/me/.codex et /home/runner/x"
    for generique in ("runner", "root", "session", "utilisateur", "me", "ab"):
        assert not identifiants.est_nom_local(generique)
    assert identifiants.utilisateurs_locaux(compte="runner") == (UTIL,)


# ----------------------------------------------------------------------------------------------------------- T-ARBRE

def test_arbre_publie_passe_la_garde():
    """T-ARBRE : à la tête, aucun fichier publié de docs/ ni de rapports/ ne porte d'identifiant local (utilisateur de la
    machine qui joue le test, lu à l'exécution ; en CI, chemins seuls)."""
    r = valider.Rapport()
    valider.verifier_chemins_personnels(RACINE, r)
    assert r.erreurs == []


def test_aucun_fichier_suivi_ne_porte_un_jeton_de_l_utilisateur_local():
    """Le stock suivi (docs/ et hors docs/) est nettoyé par la même règle : aucun jeton de l'utilisateur local."""
    utilisateurs = tuple(valider.utilisateurs_publies())  # vide en CI (compte générique) : rien à chercher
    suivis = subprocess.run(["git", "-C", str(RACINE), "ls-files", "-z"], capture_output=True, check=True).stdout
    fautes = []
    for nom in filter(None, suivis.decode("utf-8").split("\0")):
        f = RACINE / nom
        if f.is_file() and not f.is_symlink():
            texte = f.read_bytes().decode("utf-8", errors="replace")
            fautes += [f"{nom}:{n}" for n, ligne in enumerate(texte.splitlines(), 1)
                       if identifiants.jeton_local(ligne, utilisateurs)]
    assert fautes == []


# ------------------------------------------------------------------------------------------------------ T-IDEMPOTENT

def _instantane(racine):
    return {p.relative_to(racine).as_posix(): p.read_bytes() for p in sorted(racine.rglob("*")) if p.is_file() and not p.is_symlink()}


def test_masquage_de_raw_kb_idempotent(util, tmp_path, capsys):
    """T-IDEMPOTENT : deux lancements sur un raw/kb/ de fixture donnent le même résultat ; le JSON reste valide, le binaire,
    les liens et .git ne sont pas touchés."""
    raw = tmp_path / "raw" / "kb"
    (raw / "pages").mkdir(parents=True)
    (raw / ".git").mkdir()
    (raw / "pages" / "doc.json").write_text(json.dumps(
        {"texte": f"cd /home/{UTIL}/src && tmux -t {UTIL}-dev", "cle": "valeur", "n": 3}, indent=1) + "\n", encoding="utf-8")
    (raw / "pages" / "doc.md").write_text(f"# Page\n\nPar {UTIL}, dans C:\\Users\\{UTIL}\\x.\n", encoding="utf-8")
    (raw / "image.bin").write_bytes(b"\xff\xfe" + UTIL.encode() + b"-mint\x00")
    (raw / ".git" / "config").write_text(f"[user]\nname = {UTIL}\n", encoding="utf-8")
    (raw / "lien.json").symlink_to(raw / "pages" / "doc.json")
    garde = {k: v for k, v in _instantane(raw).items() if k.startswith((".git/", "image.bin"))}

    assert mi.main(["--racine", str(raw), "--json"]) == 0
    bilan = json.loads(capsys.readouterr().out)
    assert bilan["masques"] == 2 and bilan["json_invalides"] == 0 and UTIL not in json.dumps(bilan)
    apres1 = _instantane(raw)
    assert mi.main(["--racine", str(raw), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["masques"] == 0
    assert _instantane(raw) == apres1, "deux lancements, même résultat"

    doc = json.loads((raw / "pages" / "doc.json").read_text(encoding="utf-8"))
    assert doc == {"texte": "cd ~/src && tmux -t session-dev", "cle": "valeur", "n": 3}
    assert (raw / "pages" / "doc.md").read_text(encoding="utf-8") == "# Page\n\nPar utilisateur, dans ~\\x.\n"
    assert {k: v for k, v in apres1.items() if k.startswith((".git/", "image.bin"))} == garde
    assert os.path.islink(raw / "lien.json")


def test_masquage_refuse_la_route_commune_et_un_dossier_absent(util, tmp_path):
    commun = tmp_path / "docs" / "commun" / "v1"
    commun.mkdir(parents=True)
    assert mi.main(["--racine", str(commun)]) == 2
    assert mi.main(["--racine", str(tmp_path / "absent")]) == 2
    (commun / "a.json").write_text(json.dumps({"c": f"/home/{UTIL}/x"}), encoding="utf-8")
    (tmp_path / "docs" / "b.json").write_text(json.dumps({"c": f"/home/{UTIL}/x"}), encoding="utf-8")
    assert mi.main(["--racine", str(tmp_path / "docs")]) == 0
    assert UTIL in (commun / "a.json").read_text(encoding="utf-8"), "copie à empreintes jamais masquée à la main"
    assert UTIL not in (tmp_path / "docs" / "b.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("consigne, perimetre", [(".claude/skills/delta/SKILL.md", "p"), (".agents/skills/delta/SKILL.md", "openai"),
                                                 ("prompts/codex-delta.md", "openai")])
def test_passage_masque_avant_la_validation(consigne, perimetre):
    """La nuit n'est pas bloquée : le passage masque ses fichiers du jour avant `valider.py`, qui reste le dernier rempart."""
    texte = (RACINE / consigne).read_text(encoding="utf-8")
    masquer = texte.index(f"scripts/masquer_identifiants.py --racine docs/data/{perimetre}`")
    assert masquer < texte.index(f"scripts/valider.py --perimetre {perimetre}", masquer)
    allow = json.loads((RACINE / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]["allow"]
    assert "Bash(.venv/bin/python scripts/masquer_identifiants.py *)" in allow
