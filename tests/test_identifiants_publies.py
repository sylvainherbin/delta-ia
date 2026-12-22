"""Règle `identifiants-locaux` : garde au validateur, compte public, masquage à l'écriture, arbre publié, idempotence.

Hermétique : l'utilisateur local est un compte de fixture injecté (HOME et compte courant), aucun réseau. Aucun identifiant
réel n'est écrit ici : le compte public du dépôt est lu dans `deltalib.http.USER_AGENT`, l'utilisateur local à l'exécution.
"""

import copy
import ipaddress
import json
import os
import random
import re
import subprocess
from urllib.parse import quote

import pytest

import masquer_identifiants as mi
import valider
from conftest import FIXTURES_PROFILS, RACINE, ecrire_quotidien
from deltalib import identifiants
from deltalib import selection as sel
from deltalib.http import USER_AGENT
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
    """Compte public propriétaire du dépôt, lu dans l'adresse que Delta envoie aux sources (jamais écrit dans ce test)."""
    m = re.search(r"https://github\.com/([a-z0-9-]+)/delta-ia\b", USER_AGENT)
    assert m, "adresse du dépôt introuvable dans deltalib.http.USER_AGENT"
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
    assert mi.main(["--racine", str(depot / "docs" / "data" / "openai"), "--depot", str(depot)]) == 0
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
    assert identifiants.masquer_texte("/Users/me/.codex et /home/runner/x", (UTIL,)) == (
        "<dossier-personnel>/me/.codex et <dossier-personnel>/runner/x")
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
    assert mi.main(["--racine", str(tmp_path / "docs"), "--depot", str(tmp_path)]) == 0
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


# ------------------------------------------------------------------------------------- c1 : garde sur tout git ls-files

def _depot_git(racine):
    racine.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(racine)], check=True, capture_output=True)
    return racine


def _erreurs(racine):
    r = valider.Rapport()
    valider.verifier_chemins_personnels(racine, r)
    return [str(e) for e in r.erreurs]


def test_garde_couvre_les_fichiers_suivis_hors_docs(util, tmp_path):
    """C1 : la garde lit tout `git ls-files` ; un fichier suivi hors docs/ (deploy/, racine) qui porte un identifiant est
    refusé, motif nommé, identifiant non recopié."""
    racine = _depot_git(tmp_path / "depot-git")
    (racine / "deploy").mkdir()
    (racine / "deploy" / "lancer.sh").write_text(f"cd /home/{UTIL}/projets/veille\n", encoding="utf-8")
    (racine / "NOTES.md").write_text(f"# Notes\nsession {UTIL}-mint\n", encoding="utf-8")
    (racine / "propre.md").write_text("rien à signaler\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(racine), "add", "deploy/lancer.sh", "NOTES.md", "propre.md"], check=True)
    erreurs = _erreurs(racine)
    assert any(e.startswith("deploy/lancer.sh:1: chemin personnel interdit") for e in erreurs), erreurs
    assert any(e.startswith("NOTES.md:2: nom de machine interdit") for e in erreurs), erreurs
    assert not any(e.startswith("propre.md") for e in erreurs)
    assert UTIL not in " ".join(erreurs).lower()


def test_exemptions_par_fichier_et_par_motif_seulement(util, tmp_path):
    """C1 : une exemption vaut pour un fichier et un motif nommés dans identifiants.EXEMPTIONS, jamais pour un dossier ni
    pour un autre motif."""
    assert all(motifs and all(isinstance(m, str) and m for m in motifs.values())
               for motifs in identifiants.EXEMPTIONS.values()), "chaque exemption porte son motif"
    assert all((RACINE / f).is_file() for f in identifiants.EXEMPTIONS), "une exemption nomme un fichier suivi, jamais un dossier"
    racine = _depot_git(tmp_path / "depot-git")
    temoin = "tests/test_identifiants_publies.py"
    adresse = str(ipaddress.IPv4Network("10.0.0.0/8").network_address + 7)
    (racine / "tests").mkdir()
    (racine / temoin).write_text(f"A = '{adresse}'\nB = '/home/{UTIL}/x'\n", encoding="utf-8")
    (racine / "tests" / "autre.py").write_text(f"A = '{adresse}'\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(racine), "add", "tests"], check=True)
    erreurs = _erreurs(racine)
    assert not any(e.startswith(f"{temoin}:1:") for e in erreurs), "adresse exemptée dans le fichier témoin"
    assert any(e.startswith(f"{temoin}:2: chemin personnel interdit") for e in erreurs), "autre motif : refusé"
    assert any(e.startswith("tests/autre.py:1: adresse IP privée interdit") for e in erreurs), "autre fichier : refusé"


# ------------------------------------------------------------------------------------- c1 : formes encodées (C2)

def _encoder(texte, n):
    for _ in range(n):
        texte = quote(texte, safe="")
    return texte


@pytest.mark.parametrize("contenu, motif", [
    (f"lien=%2Fhome%2F{UTIL}%2Fprojets", "chemin personnel"),
    (f"lien=%252Fhome%252F{UTIL}%252Fprojets", "chemin personnel"),
    (f"a=%3D{UTIL}-mint", "nom de machine"),
], ids=["%2F", "%252F", "jeton-derriere-%3D"])
def test_formes_encodees_refusees_et_masquees(util, depot, capsys, contenu, motif):
    """C2 : la garde et le masquage décodent jusqu'à stabilité (même normalisation : identifiants.formes)."""
    cible = depot / "docs" / "data" / "kb" / "openai" / "liens.json"
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text(json.dumps({"lien": contenu}) + "\n", encoding="utf-8")
    assert valider.main(args(depot)) == 1
    err = capsys.readouterr().err
    assert f"docs/data/kb/openai/liens.json:1: {motif} interdit" in err and UTIL not in err.lower()
    masque = identifiants.masquer_texte(cible.read_text(encoding="utf-8"), (UTIL,))
    assert identifiants.motifs(masque, (UTIL,)) == [] and UTIL not in masque.lower()
    json.loads(masque)
    assert mi.main(["--racine", str(depot / "docs" / "data" / "kb" / "openai"), "--depot", str(depot)]) == 0
    capsys.readouterr()
    assert valider.main(args(depot)) == 0


def test_compte_public_encode_accepte(util):
    """C2 : le compte public (nom qui contient l'utilisateur sans en être un jeton) reste accepté sous encodage."""
    url = f"https%3A%2F%2Fjean{UTIL}.github.io%2Fdelta-ia%2F"
    assert identifiants.motifs(url, (UTIL,)) == [] and identifiants.masquer_texte(url, (UTIL,)) == url
    assert identifiants.motifs(_encoder(f"https://jean{UTIL}.github.io/", 2), (UTIL,)) == []


def test_decodage_borne_nommee(util):
    """C2 : la borne DECODAGES_MAX est nommée ; un texte encodé à cette profondeur est encore lu en clair ; au-delà, le
    décodage s'arrête à la borne (aucune boucle sans fin)."""
    chemin = f"/home/{UTIL}/projets"
    assert identifiants.DECODAGES_MAX == 3
    assert identifiants.chemin_personnel(_encoder(chemin, identifiants.DECODAGES_MAX))
    assert len(identifiants.formes(_encoder(chemin, 10))) == identifiants.DECODAGES_MAX + 1
    assert identifiants.formes("sans échappement") == ("sans échappement",)
    assert identifiants.formes("100%25") == ("100%25", "100%")


# ------------------------------------------------------------------------------------- c1 : numéros de mission (C3)

def test_numero_de_mission_refuse_dans_un_fichier_servi(util, depot, capsys):
    """C3 : un fichier servi sous docs/ ne cite aucune mission ; hors docs/ (sélection publiée), le motif ne s'applique pas."""
    (depot / "docs" / "assets").mkdir(parents=True)
    (depot / "docs" / "assets" / "app.js").write_text("// décision m-0123456789ab\n", encoding="utf-8")
    assert valider.main(args(depot)) == 1
    assert "docs/assets/app.js:1: numéro de mission interdit" in capsys.readouterr().err
    (depot / "docs" / "assets" / "app.js").write_text("// décision interne ; sha m-0123456789abc ; xm-0123456789ab\n",
                                                       encoding="utf-8")
    assert valider.main(args(depot)) == 0
    (depot / "rapports" / "selection").mkdir(parents=True)
    (depot / "rapports" / "selection" / "2026-W50.md").write_text("mission m-0123456789ab\n", encoding="utf-8")
    assert valider.main(args(depot)) == 0


# ------------------------------------------------------------------------------------- c1 : adresses privées (C4)

RESEAUX_REFUSES = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16")


@pytest.mark.parametrize("reseau", RESEAUX_REFUSES)
def test_adresse_privee_partagee_ou_lien_local_refusee_et_masquee(util, depot, capsys, reseau):
    """C4 : une adresse de chaque plage (première et dernière adresse d'hôte) est refusée par la garde et masquée."""
    n = ipaddress.IPv4Network(reseau)
    for adresse in (str(n.network_address + 1), str(n.broadcast_address - 1)):
        cible = depot / "docs" / "data" / "kb" / "openai" / "machine.json"
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_text(json.dumps({"hote": f"machine {adresse}:8080"}) + "\n", encoding="utf-8")
        assert valider.main(args(depot)) == 1, reseau
        err = capsys.readouterr().err
        assert "docs/data/kb/openai/machine.json:1: adresse IP privée interdit" in err and adresse not in err
        masque = identifiants.masquer_texte(cible.read_text(encoding="utf-8"), ())
        assert adresse not in masque and json.loads(masque) == {"hote": "machine adresse-privee:8080"}
        cible.unlink()


@pytest.mark.parametrize("texte", [
    "127.0.0.1", "192.0.2.10", "198.51.100.7", "203.0.113.9", "10.0.0.0/8", "192.168.1.0/24", "172.16.0.0",
    "172.32.0.1", "100.128.0.1", "169.255.0.1", "version 10.1.2.3.4", "256.1.1.1",
])
def test_adresses_admises(util, texte):
    """C4 : boucle locale, plages de documentation, adresse de réseau (x.x.x.0, avec ou sans /n) et adresses publiques
    voisines des plages refusées restent admises."""
    assert identifiants.motifs(texte, (UTIL,)) == [] and identifiants.masquer_texte(texte, (UTIL,)) == texte


# ------------------------------------------------------------------------------------- c1 : écrivains masqués (C7)

def test_ecrivain_des_methodes_masque_sa_sortie(util, tmp_path):
    """C7 : une fiche source kb-methodes/*.md qui porte un identifiant donne une sortie publiée masquée, que la validation
    de la base accepte (elle compare à l'attendu masqué)."""
    from deltalib.kb import methodes
    from test_kb_methodes import ENTETE
    (tmp_path / "kb-methodes").mkdir()
    (tmp_path / "kb-methodes" / "une-methode.md").write_text(
        ENTETE.format(id="une-methode").replace("Texte de la méthode.", f"Lancé depuis {UTIL}-mint par {UTIL}."),
        encoding="utf-8")
    doc = methodes.ecrire_methodes(tmp_path)
    texte = methodes.chemin_methodes(tmp_path).read_text(encoding="utf-8")
    assert UTIL not in texte.lower() and "session-mint par utilisateur" in texte
    assert UTIL in json.dumps(doc).lower(), "le document rendu à l'appelant n'est pas réaffecté"
    r = valider.Rapport()
    valider.verifier_methodes(tmp_path, r)
    assert r.erreurs == []


def test_ecrivain_des_modeles_masque_sa_sortie(util, tmp_path):
    """C7 : une fiche source kb-modeles/*.yaml qui porte un jeton local donne une vue publique masquée ; la validation
    l'accepte."""
    import shutil
    from deltalib.kb import fiches_modeles as fm
    shutil.copytree(RACINE / "kb-modeles", tmp_path / "kb-modeles")
    source = tmp_path / "kb-modeles" / "claude.yaml"
    texte = source.read_text(encoding="utf-8")
    assert "Défaut Claude Code sans surcharge" in texte
    source.write_text(texte.replace("Défaut Claude Code sans surcharge", f"Défaut Claude Code sans surcharge, relevé sur {UTIL}-mint", 1),
                      encoding="utf-8")
    fm.ecrire_modeles(tmp_path)
    publie = fm.chemin_kb_modeles(tmp_path).read_text(encoding="utf-8")
    assert UTIL not in publie.lower() and "relevé sur session-mint" in publie
    r = valider.Rapport()
    valider.verifier_modeles(tmp_path, r)
    assert r.erreurs == []


# ------------------------------------------------------------------------------------- c1 : données de l'appelant (C8)

def test_ecrire_ne_modifie_pas_les_donnees_de_l_appelant(util, depot):
    """C8 : catalogue.ecrire et selection.ecrire masquent la seule copie écrite ; le dict passé reste identique."""
    e = cat.nouvelle_entree(EntreeExtraite(
        produit="claude-code", categorie="commandes", nom="add-dir", usage=f"claude --add-dir /home/{UTIL}/projets",
        description_source=f"Lancé depuis {UTIL}-mint.", url="https://example.org/doc", libelle="Doc",
        origine="test", usage_nature="syntaxe"), "2026-10-05")
    entrees = {e["id"]: e}
    avant = copy.deepcopy(e)
    cat.ecrire(depot, "claude", entrees)
    # Même objet (l'appelant continue de le modifier : tests/test_kb.py:851) et aucune valeur masquée ; seuls les champs
    # absents reçoivent leur défaut null, normalisation antérieure (D64-bis).
    assert entrees[e["id"]] is e
    assert {k: e[k] for k in avant} == avant and all(e[k] is None for k in set(e) - set(avant))
    assert UTIL not in (depot / "docs" / "data" / "kb" / "claude" / "commandes.json").read_text(encoding="utf-8").lower()
    doc = {"semaine": "2026-W50", "entrees": [{"id": "x", "nom": f"Essai sur {UTIL}-mint", "pourquoi": f"/home/{UTIL}/p"}]}
    avant = copy.deepcopy(doc)
    sel.ecrire(depot / "rapports" / "selection", doc)
    assert doc == avant


# ------------------------------------------------------------------- c2 : chaînes JSON décodées (K1)

MISSION = "m-0123456789ab"  # numéro de mission de fixture (forme `m-` et 12 chiffres hexadécimaux)


@pytest.mark.parametrize("sep", ["\n", "\t"], ids=["saut-de-ligne", "tabulation"])
def test_jeton_et_mission_apres_echappement_masques_a_l_ecriture(util, depot, sep):
    """K1 : une description multiligne (ou tabulée) porte un jeton et un numéro de mission juste après le séparateur ;
    sérialisés, `\\n` et `\\t` collent une lettre au motif. L'écrivain masque les valeurs décodées, sur une copie."""
    e = cat.nouvelle_entree(EntreeExtraite(
        produit="claude-code", categorie="commandes", nom="add-dir", usage="claude --add-dir ../autre",
        description_source=f"a{sep}{UTIL}-mint et b{sep}{MISSION}", url="https://example.org/doc", libelle="Doc",
        origine="test", usage_nature="syntaxe"), "2026-10-05")
    avant = copy.deepcopy(e)
    cat.ecrire(depot, "claude", {e["id"]: e})
    texte = (depot / "docs" / "data" / "kb" / "claude" / "commandes.json").read_text(encoding="utf-8")
    assert UTIL not in texte.lower() and MISSION not in texte
    publiee = json.loads(texte)["entrees"][0]["description_source"]
    assert publiee == f"a{sep}session-mint et b{sep}mission interne", "séparateur gardé, motifs masqués"
    assert e["description_source"] == avant["description_source"], "C8 : la valeur de l'appelant reste intacte"
    r = valider.Rapport()
    valider.verifier_chemins_personnels(depot, r)
    assert r.erreurs == []


@pytest.mark.parametrize("sep", ["\n", "\t"], ids=["saut-de-ligne", "tabulation"])
def test_jeton_et_mission_apres_echappement_refuses_par_la_garde(util, depot, capsys, sep):
    """K1 : un fichier écrit à la main porte, juste après `\\n` ou `\\t` sérialisés, un jeton dans une valeur et un numéro
    de mission dans une clé : la garde lit les chaînes décodées et refuse les deux ; le masquage du dossier les retire."""
    cible = depot / "docs" / "data" / "kb" / "openai" / "notes.json"
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text(json.dumps({"texte": f"a{sep}{UTIL}-mint", f"cle{sep}{MISSION}": "x"}) + "\n", encoding="utf-8")
    assert f"{sep}{UTIL}" not in cible.read_text(encoding="utf-8"), "le séparateur est bien sérialisé en échappement"
    assert valider.main(args(depot)) == 1
    err = capsys.readouterr().err
    assert "docs/data/kb/openai/notes.json:1: nom de machine interdit" in err
    assert "docs/data/kb/openai/notes.json:1: numéro de mission interdit" in err
    assert UTIL not in err.lower() and MISSION not in err
    assert mi.main(["--racine", str(depot / "docs" / "data" / "kb" / "openai"), "--depot", str(depot)]) == 0
    capsys.readouterr()
    assert json.loads(cible.read_text(encoding="utf-8")) == {"texte": f"a{sep}session-mint", f"cle{sep}mission interne": "x"}
    assert valider.main(args(depot)) == 0


def test_json_illisible_refuse_par_la_garde(util, depot, capsys):
    """K1 : un fichier JSON publié qui ne se lit pas est refusé, motif nommé : la règle ne s'y contrôlerait pas sur les
    chaînes décodées."""
    cible = depot / "docs" / "data" / "kb" / "openai" / "casse.json"
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text('{"texte": "neutre",\n', encoding="utf-8")
    assert valider.main(args(depot)) == 1
    assert "docs/data/kb/openai/casse.json: JSON illisible" in capsys.readouterr().err


# ------------------------------------------------------------------- c2 : missions d'un fichier servi (K2)

def test_quotidien_porteur_d_un_numero_de_mission_masque_par_l_etape(util, depot, capsys):
    """K2 : l'étape de la chaîne (masquer_chemins, appelée par Chaine.masquer_passage) masque aussi les numéros de mission
    d'un fichier servi sous docs/data ; la garde accepte ensuite le quotidien."""
    quotidien = depot / "docs" / "data" / "openai" / "2026-10-04.json"
    q = json.loads(quotidien.read_text(encoding="utf-8"))
    q["synthese"] = f"Suite de {MISSION}, sans effet."
    quotidien.write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")
    assert valider.main(args(depot)) == 1
    assert "docs/data/openai/2026-10-04.json:" in capsys.readouterr().err
    masques, invalides = mi.masquer_chemins(depot, ["docs/data/openai"], (UTIL,))
    assert masques == ["docs/data/openai/2026-10-04.json"] and invalides == []
    assert json.loads(quotidien.read_text(encoding="utf-8"))["synthese"] == "Suite de mission interne, sans effet."
    assert valider.main(args(depot)) == 0


# ------------------------------------------------------------------- c2 : vues légères par l'écriture masquée (K3)

def test_recent_a_tester_et_noms_ecrits_masques(util, depot, monkeypatch):
    """K3 : recent.json, a-tester.json et noms.json passent par l'écriture masquée (copie masquée, clés comprises) ; les
    fichiers restent du JSON valide et gardent leur forme."""
    e = cat.nouvelle_entree(EntreeExtraite(
        produit="claude-code", categorie="commandes", nom=f"{UTIL}-mint", usage=f"a\n{UTIL}-mint",
        description_source="neutre", url="https://example.org/doc", libelle="Doc", origine="test",
        usage_nature="syntaxe"), "2026-10-05")
    e.update(commentee=True, recommandation={"verdict": "tester", "pourquoi": f"essai\n{UTIL}-mint, voir {MISSION}"})
    avant = copy.deepcopy(e)
    monkeypatch.setattr(cat, "_toutes_les_entrees", lambda racine: [e])
    docs = {"recent": cat.ecrire_recent(depot, jour="2026-10-06"), "a-tester": cat.ecrire_a_tester(depot, jour="2026-10-06"),
            "noms": cat.ecrire_noms(depot)}
    assert docs["recent"]["total"] == 1 and docs["a-tester"]["total"] == 1 and len(docs["noms"]) == 1
    for nom in docs:
        texte = (depot / "docs" / "data" / "kb" / f"{nom}.json").read_text(encoding="utf-8")
        assert UTIL not in texte.lower() and MISSION not in texte, nom
        json.loads(texte)
    a_tester = json.loads((depot / "docs" / "data" / "kb" / "a-tester.json").read_text(encoding="utf-8"))
    assert a_tester["entrees"][0]["pourquoi"] == "essai\nsession-mint, voir mission interne"
    assert list(json.loads((depot / "docs" / "data" / "kb" / "noms.json").read_text(encoding="utf-8"))) == ["session-mint"]
    assert e == avant, "les entrées de la base ne sont pas modifiées"


# ------------------------------------------------------------------- c2 : niveau d'encodage gardé (K5)

@pytest.mark.parametrize("brut, attendu", [
    (f"p=%2Fhome%2F{UTIL}%2Frepo%2Fx&y=1", "p=~%2Frepo%2Fx&y=1"),
    (f"p=%252Fhome%252F{UTIL}%252Frepo", "p=~%252Frepo"),
    (f"p=/home/{UTIL}/repo", "p=~/repo"),
    (f"q=%2Fsrv%2F{UTIL}-mint%2Fa", "q=%2Fsrv%2Fsession-mint%2Fa"),
], ids=["%2F", "%252F", "non-encode", "jeton-encode"])
def test_masquage_garde_le_niveau_d_encodage(util, brut, attendu):
    """K5 : le motif se détecte sur la forme décodée et se remplace dans le texte d'origine, à son niveau d'encodage ; le
    reste de la valeur est gardé octet pour octet, et un second masquage ne change rien."""
    assert identifiants.masquer_texte(brut, (UTIL,)) == attendu
    assert identifiants.masquer_texte(attendu, (UTIL,)) == attendu
    assert identifiants.motifs(attendu, (UTIL,)) == []


def test_masquage_encode_d_une_mission_servie_reste_encode(util):
    """K5 : un remplaçant qui porte un caractère à encoder (l'espace de `mission interne`) est encodé au niveau de la
    suite : l'URL garde sa forme."""
    brut = f"u=%2Fm%2F{MISSION}%2Fx"
    masque = identifiants.masquer_texte(brut, (UTIL,), servi=True)
    assert masque == "u=%2Fm%2Fmission%20interne%2Fx"
    assert identifiants.motifs(masque, (UTIL,), servi=True) == []


# ------------------------------------------------------------------- r2 : fins de ligne Unicode dans un JSON (R1)

SEPARATEURS_UNICODE = "  \u0085"  # fins de ligne pour str.splitlines, admises brutes dans une chaîne JSON


def _json_a_separateurs() -> str:
    """Une ligne JSON dont la chaîne porte chaque séparateur brut, puis un jeton juste après un `\\n` échappé."""
    return '{"texte": "a b c\u0085d\\n' + UTIL + '-mint"}\n'


def test_r1_separateurs_unicode_refuses_par_la_garde(util, depot, capsys):
    """R1 : la garde découpe un JSON sur "\\n" seulement (`identifiants.lignes`) : U+2028, U+2029 et U+0085 bruts dans une
    chaîne ne la coupent pas, et le jeton qui suit un `\\n` échappé de la même chaîne est refusé, motif nommé."""
    texte = _json_a_separateurs()
    assert all(s in texte for s in SEPARATEURS_UNICODE) and len(texte.splitlines()) == 4, "splitlines y couperait"
    assert json.loads(texte)["texte"] == f"a b c\u0085d\n{UTIL}-mint"
    cible = depot / "docs" / "data" / "kb" / "openai" / "notes.json"
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text(texte, encoding="utf-8")
    assert valider.main(args(depot)) == 1
    err = capsys.readouterr().err
    assert "docs/data/kb/openai/notes.json:1: nom de machine interdit" in err and UTIL not in err.lower()
    assert "JSON illisible" not in err


def test_r1_separateurs_unicode_comptes_et_masques(util, depot, capsys):
    """R1 : le compte (`masquer_identifiants.compter`) et le masquage (`masquer_fichier`) lisent la même ligne que la
    garde ; seule la valeur masquée change, les séparateurs restent bruts, puis la garde accepte le fichier."""
    texte = _json_a_separateurs()
    assert mi.compter(texte, (UTIL,), servi=True, json_=True) == 1
    cible = depot / "docs" / "data" / "kb" / "openai" / "notes.json"
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text(texte, encoding="utf-8")
    assert mi.masquer_fichier(cible, (UTIL,), ecrire=True, servi=True) == ("masque", 1, 0)
    masque = cible.read_text(encoding="utf-8")
    assert json.loads(masque)["texte"] == "a b c\u0085d\nsession-mint"
    assert all(s in masque for s in SEPARATEURS_UNICODE) and UTIL not in masque.lower()
    assert valider.main(args(depot)) == 0


def test_r1_jsonl_lu_ligne_a_ligne_sur_le_seul_saut_de_ligne():
    """R1 : un `.jsonl` dont une chaîne porte U+2028 reste lisible ; `lignes` ne coupe un JSON que sur "\\n"."""
    texte = '{"a": "x y"}\n{"b": 1}\n'
    assert identifiants.lignes(texte, True) == ['{"a": "x y"}', '{"b": 1}', ""]
    assert identifiants.json_lisible(texte, "flux.jsonl")
    assert identifiants.lignes("a b", False) == ["a", "b"], "un texte non JSON garde splitlines"


# ------------------------------------------------------------------- r2 : tuples et types inconnus (R2)

def test_r2_tuple_ecrit_masque(util, depot):
    """R2 : un tuple (sérialisé en liste par json.dumps) qui porte un jeton et un chemin personnel est écrit masqué par
    `ecrire_json_masque` ; la valeur de l'appelant reste intacte."""
    valeur = {"t": (f"{UTIL}-mint", f"/home/{UTIL}/p", 3, None, True, 1.5)}
    avant = copy.deepcopy(valeur)
    chemin = depot / "docs" / "data" / "tuple.json"
    texte = identifiants.ecrire_json_masque(chemin, valeur, (UTIL,), racine=depot)
    assert UTIL not in texte.lower() and texte == chemin.read_text(encoding="utf-8")
    assert json.loads(texte) == {"t": ["session-mint", "~/p", 3, None, True, 1.5]}
    assert valeur == avant
    assert identifiants.masquer_valeur((f"{UTIL}-mint",), (UTIL,)) == ("session-mint",)


@pytest.mark.parametrize("inconnu", [{1, 2}, b"octets", object(), {(1, 2): "x"}],
                         ids=["ensemble", "octets", "objet", "cle-tuple"])
def test_r2_type_inconnu_erreur_nommee_rien_d_ecrit(util, tmp_path, inconnu):
    """R2 : un type que le masquage ne parcourt pas (valeur ou clé) lève `TypeNonMasquable` ; rien n'est écrit."""
    valeur = {"cle": [f"/home/{UTIL}/p", inconnu]}
    with pytest.raises(identifiants.TypeNonMasquable):
        identifiants.masquer_valeur(valeur, (UTIL,))
    chemin = tmp_path / "docs" / "x.json"
    with pytest.raises(identifiants.TypeNonMasquable):
        identifiants.ecrire_json_masque(chemin, valeur, (UTIL,), racine=tmp_path)
    assert not chemin.exists()


# ------------------------------------------------------------------- r2 : chaque niveau de décodage (R3)

NOM_HEX = "camille"  # nom fictif (profil de fixture) qui commence par deux chiffres hexadécimaux : `%25ca` → `%ca` → U+FFFD


@pytest.fixture
def util_hex(tmp_path, monkeypatch):
    """Comme `util`, avec `NOM_HEX` pour utilisateur local injecté."""
    maison = tmp_path / NOM_HEX
    maison.mkdir()
    monkeypatch.setenv("HOME", str(maison))
    for var in ("LOGNAME", "USER", "LNAME", "USERNAME"):
        monkeypatch.setenv(var, NOM_HEX)
    assert identifiants.utilisateurs_locaux() == (NOM_HEX,)
    return NOM_HEX


def test_r3_nom_vu_au_premier_decodage_seulement_masque(util_hex, depot):
    """R3 : `u=%25<nom>` se lit `u=%<nom>` au premier décodage (la garde y voit le nom), puis le second décodage le
    détruit (`%ca` → U+FFFD). Le masquage remplace au niveau où le motif se lit, encodé à ce niveau ; la garde accepte."""
    brut = f"u=%25{NOM_HEX}"
    assert identifiants.motifs(brut, (NOM_HEX,)) == [identifiants.NOM_D_UTILISATEUR]
    assert identifiants.formes(brut)[2] == "u=�mille"
    masque = identifiants.masquer_texte(brut, (NOM_HEX,))
    assert masque == "u=%25utilisateur"
    assert identifiants.motifs(masque, (NOM_HEX,)) == []
    cible = depot / "docs" / "data" / "kb" / "openai" / "liens.json"
    cible.parent.mkdir(parents=True, exist_ok=True)
    valeur = {"lien": f"https://example.org/?{brut}&v=1"}
    cible.write_text(json.dumps(valeur) + "\n", encoding="utf-8")
    assert any(f"liens.json:1: {identifiants.NOM_D_UTILISATEUR} interdit" in e for e in _erreurs(depot))
    identifiants.ecrire_json_masque(cible, valeur, racine=depot)
    assert json.loads(cible.read_text(encoding="utf-8")) == {"lien": "https://example.org/?u=%25utilisateur&v=1"}
    assert _erreurs(depot) == []


MORCEAUX_FUZZ = (NOM_HEX, f"{NOM_HEX}-mint", f"/home/{NOM_HEX}/x", "/", "home", "%", "%2", "5", "%25", "%2F", "%252F",
                 "%2525", "%3D", "%41", "%63", "%2563", "ca", "%C3%A9", "%C3", "=", "&", " ", "x", "-", ".", "%2E",
                 MISSION, "%6D-", "0123456789ab", "10.1.2.3")
GRAINE_FUZZ, CAS_FUZZ, MORCEAUX_MAX = 20261204, 2000, 12


def test_r3_fuzz_deterministe_zero_residu():
    """R3 : graine fixe et nombre de cas borné. Chaque texte, formé de morceaux qui croisent encodages `%XX` (jusqu'à trois
    niveaux), nom, session, chemin, mission et adresse, est masqué comme un fichier servi : la garde (`motifs`, mêmes
    formes décodées) n'y lit plus aucun motif, et un second masquage ne change rien."""
    alea = random.Random(GRAINE_FUZZ)
    noms = (NOM_HEX,)
    for i in range(CAS_FUZZ):
        texte = "".join(alea.choice(MORCEAUX_FUZZ) for _ in range(alea.randint(1, MORCEAUX_MAX)))
        masque = identifiants.masquer_texte(texte, noms, servi=True)
        assert identifiants.motifs(masque, noms, servi=True) == [], f"cas {i}"
        assert identifiants.masquer_texte(masque, noms, servi=True) == masque, f"cas {i}"


# ------------------------------------------------------------------- r2 : une seule définition de « servi » (R4)

def test_r4_servi_se_juge_relativement_a_la_racine(tmp_path):
    """R4 : « servi » = chemin RELATIF à la racine du dépôt qui commence par `docs/` ; un dossier `docs` au-dessus de la
    racine, ou plus bas dans le chemin, ne compte pas ; un chemin absolu sans racine lève une erreur nommée."""
    racine = tmp_path / "docs" / "depot"
    assert identifiants.servi_par("docs/data/x.json") and identifiants.servi_par("./docs/x")
    assert not identifiants.servi_par("state/x.json") and not identifiants.servi_par("../docs/x")
    assert not identifiants.servi_par("rapports/docs/x.md")
    with pytest.raises(identifiants.CheminSansRacine):
        identifiants.servi_par(racine / "state" / "x.json")
    assert not identifiants.servi_par(racine / "state" / "x.json", racine)
    assert identifiants.servi_par(racine / "docs" / "data" / "x.json", racine)
    assert not identifiants.servi_par(tmp_path / "docs" / "x.json", racine), "hors de la racine"


def test_r4_fichier_d_etat_sous_un_ancetre_docs_non_servi(util, tmp_path):
    """R4 : un fichier `state/` d'un dépôt rangé sous un dossier `docs` n'est pas servi : l'écrivain et
    `masquer_identifiants.py` y gardent le numéro de mission (comme la garde) et masquent le chemin personnel ; sous
    `docs/` du dépôt, le numéro est masqué. Sans `.git` ni `--depot`, le script refuse."""
    racine = _depot_git(tmp_path / "docs" / "depot")
    etat = racine / "state" / "x.json"
    identifiants.ecrire_json_masque(etat, {"suite": MISSION, "dossier": f"/home/{UTIL}/p"}, racine=racine)
    assert json.loads(etat.read_text(encoding="utf-8")) == {"suite": MISSION, "dossier": "~/p"}
    servi = racine / "docs" / "data" / "x.json"
    identifiants.ecrire_json_masque(servi, {"suite": MISSION}, racine=racine)
    assert json.loads(servi.read_text(encoding="utf-8")) == {"suite": "mission interne"}
    etat.write_text(json.dumps({"suite": MISSION, "dossier": f"/home/{UTIL}/p"}) + "\n", encoding="utf-8")
    assert mi.main(["--racine", str(racine / "state")]) == 0
    assert json.loads(etat.read_text(encoding="utf-8")) == {"suite": MISSION, "dossier": "~/p"}
    sans_git = tmp_path / "docs" / "sans-git" / "state"
    sans_git.mkdir(parents=True)
    assert mi.main(["--racine", str(sans_git)]) == 2
