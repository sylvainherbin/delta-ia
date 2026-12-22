"""Règle `noms-proteges` (D139) : politique hors du dépôt, garde de valider.py, migration des données, titre des modèles.

Les noms sont fictifs. La vraie liste n'est jamais lue ici : `conftest.noms_de_test` pose une politique synthétique."""

import json
import re
import shutil

import pytest

import noms_proteges as migration
import valider
from conftest import FIXTURES_PROFILS, NOM_DE_TEST, RACINE, ecrire_quotidien
from deltalib import noms_proteges
from deltalib.kb import catalogue as cat
from deltalib.kb import fiches_modeles as fm

NOM = NOM_DE_TEST  # « Prénom Nom »
COLLE = NOM.replace(" ", "").lower()


def _poser(monkeypatch, tmp_path, texte: str):
    f = tmp_path / "noms.txt"
    f.write_text(texte, encoding="utf-8")
    monkeypatch.setenv(noms_proteges.VARIABLE, str(f))
    return f


def _erreurs(racine) -> list[str]:
    r = valider.Rapport()
    valider.verifier_noms_proteges(racine, r)
    return r.erreurs


def _ecrire(racine, chemin: str, contenu) -> None:
    f = racine / chemin
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(contenu if isinstance(contenu, str) else json.dumps(contenu, ensure_ascii=False, indent=1) + "\n",
                 encoding="utf-8")


def _sans_nom(texte: str) -> bool:
    return not any(mot.lower() in texte.lower() for mot in [*NOM.split(), COLLE])


# ----------------------------------------------------------------------------------------------------- politique

def test_politique_lue_dans_le_fichier_de_la_variable():
    politique = noms_proteges.charger()
    assert politique.trouve(f"demande de {NOM} ce matin")
    assert not politique.trouve("demande du propriétaire de l'instance ce matin")
    assert _sans_nom(repr(politique))


def test_politique_par_defaut_dans_le_dossier_personnel(monkeypatch, tmp_path):
    monkeypatch.delenv(noms_proteges.VARIABLE)
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(noms_proteges.PolitiqueAbsente):
        noms_proteges.charger()
    _ecrire(tmp_path, ".config/delta/noms-proteges.txt", NOM + "\n")
    assert noms_proteges.charger().trouve(NOM)


def test_politique_avec_bom_garde_son_premier_nom(monkeypatch, tmp_path):
    f = _poser(monkeypatch, tmp_path, "")
    f.write_bytes(b"\xef\xbb\xbf" + "Alphonse\nExemple\n".encode())
    politique = noms_proteges.charger()
    assert politique.trouve("demande d'Alphonse") and politique.trouve("demande d'Exemple")


@pytest.mark.parametrize("cas", ["introuvable", "vide", "illisible"])
def test_politique_absente_fait_echouer_la_garde_et_la_migration(cas, monkeypatch, tmp_path, capsys):
    f = _poser(monkeypatch, tmp_path, NOM + "\n")
    racine = tmp_path / "depot"
    _ecrire(racine, "docs/data/actu/2026-01-01.json", {"synthese": "Rien."})
    assert _erreurs(racine) == [], "témoin vert : politique présente"
    if cas == "introuvable":
        f.unlink()
    elif cas == "vide":
        f.write_text(" \n\n", encoding="utf-8")
    else:
        f.write_bytes(b"\xff\xfe\xff")
    erreurs = _erreurs(racine)
    assert len(erreurs) == 1 and f"politique noms-proteges absente : fichier {cas}" in erreurs[0]
    assert str(tmp_path) not in erreurs[0], "chemin de la machine recopié"
    assert migration.main(["--racine", str(racine)]) == 2
    assert "politique noms-proteges absente" in capsys.readouterr().err


@pytest.mark.parametrize("options", [[], ["--kb"]])
def test_cli_appelle_la_garde_pour_chaque_perimetre(options, monkeypatch, tmp_path, capsys):
    racine = tmp_path / "depot"
    racine.mkdir()
    shutil.copyfile(FIXTURES_PROFILS / "camille" / "CONTEXTE.md", racine / "CONTEXTE.md")
    ecrire_quotidien(racine, "openai", {}, "2026-10-04")
    if "--kb" in options:
        cat.ecrire(racine, "openai", {})  # base vide valide : `--kb` exige les sept catégories
    args = ["--racine", str(racine), "--perimetre", "openai", *options]
    assert valider.main(args) == 0, capsys.readouterr().err
    _ecrire(racine, "docs/index.html", f"<p>\nVeille de {NOM}</p>\n")
    assert valider.main(args) == 1
    err = capsys.readouterr().err
    assert "docs/index.html:2: nom protégé interdit" in err and "règle noms-proteges" in err
    assert NOM.split()[0].lower() not in err.lower(), "nom recopié dans le diagnostic"
    (racine / "docs/index.html").unlink()
    monkeypatch.setenv(noms_proteges.VARIABLE, str(tmp_path / "aucun.txt"))
    assert valider.main(args) == 1
    assert "politique noms-proteges absente" in capsys.readouterr().err


# --------------------------------------------------------------------------------------------------- ce qui est gardé

@pytest.mark.parametrize("chemin", [
    "docs/index.html", "docs/fr/index.html", "docs/assets/textes.js", "docs/assets/config.js", "mcp/lib/textes.js",
    ".claude/skills/delta/SKILL.md", ".agents/skills/delta/SKILL.md", "prompts/codex-delta.md", "REGLES.md",
    "docs/commun/v1/index.json", "docs/data/etat.json"])
def test_nom_refuse_dans_chaque_famille_gardee(chemin, tmp_path):
    neutre = "Texte du propriétaire de l'instance"
    _ecrire(tmp_path, chemin, {"texte": neutre} if chemin.endswith(".json") else neutre + "\n")
    assert _erreurs(tmp_path) == [], "témoin vert"
    fautif = f"Texte de {NOM}"
    _ecrire(tmp_path, chemin, {"texte": fautif} if chemin.endswith(".json") else f"\n{fautif}\n")
    erreurs = _erreurs(tmp_path)
    assert len(erreurs) == 1 and erreurs[0].startswith(chemin) and "règle noms-proteges" in erreurs[0]
    assert ("`texte`" in erreurs[0]) if chemin.endswith(".json") else erreurs[0].startswith(f"{chemin}:2:")
    assert _sans_nom(erreurs[0]), "le nom ne se recopie pas dans le diagnostic"


@pytest.mark.parametrize("chemin", ["SPEC.md", "scripts/outil.py", "tests/test_x.py", "mcp/RELECTURE.md"])
def test_hors_des_familles_gardees_rien_n_est_lu(chemin, tmp_path):
    _ecrire(tmp_path, chemin, f"Texte de {NOM}\n")
    assert _erreurs(tmp_path) == []


@pytest.mark.parametrize("ecrit", [NOM, NOM.upper(), NOM.lower(), COLLE, NOM.replace(" ", "-"), NOM.replace(" ", "_"),
                                   f"https://{COLLE}.exemple.test/x", f"x{COLLE}2b"])
def test_nom_complet_trouve_sous_toutes_ses_formes(ecrit):
    assert noms_proteges.charger().trouve(ecrit)


def test_noms_d_un_mot_en_mot_entier_et_colles_entre_eux(monkeypatch, tmp_path):
    _poser(monkeypatch, tmp_path, "Alphonse\nExemple\n")
    politique = noms_proteges.charger()
    for trouve in ("Alphonse", "alphonse-poste", "alphonse_x", "d'Alphonse", "alphonseexemple", "ExempleAlphonse"):
        assert politique.trouve(trouve), "témoin en échec : nom non trouvé"
    for libre in ("Alphonsette", "exemples", "contreexemple", "propriétaire"):
        assert not politique.trouve(libre), libre


def test_nom_echappe_dans_le_json_et_cle_json(tmp_path):
    echappe = "".join(f"\\u{ord(c):04x}" for c in NOM)
    _ecrire(tmp_path, "docs/data/a.json", f'{{"resume": "{echappe}"}}')
    _ecrire(tmp_path, "docs/data/b.json", {NOM: "valeur"})
    _ecrire(tmp_path, "docs/data/c.jsonl", f'{{"a": 1}}\n{{"resume": "vu par {NOM}"}}\n')
    erreurs = _erreurs(tmp_path)
    assert len(erreurs) == 3 and all(map(_sans_nom, erreurs))
    assert "`resume`" in erreurs[0] and f"`{noms_proteges.MASQUE}`" in erreurs[1]
    assert erreurs[2].startswith("docs/data/c.jsonl:2:")


# ------------------------------------------------------------------------------------- texte de l'éditeur, exceptions

@pytest.mark.parametrize("cle", ["sources", "description_source", "url", "id"])
def test_texte_de_l_editeur_admis(cle, tmp_path):
    cite = [{"titre": f"Billet de {NOM}", "url": f"https://exemple.test/{COLLE}"}] if cle == "sources" else f"cité : {NOM}"
    _ecrire(tmp_path, "docs/data/actu/2026-01-01.json", {"elements": [{cle: cite, "resume": "Neutre."}]})
    assert _erreurs(tmp_path) == []
    _ecrire(tmp_path, "docs/data/actu/2026-01-01.json", {"elements": [{cle: cite, "resume": f"Pour {NOM}."}]})
    erreurs = _erreurs(tmp_path)
    assert len(erreurs) == 1 and "`elements[0].resume`" in erreurs[0]


def test_historique_admis_dans_la_base_seulement(tmp_path):
    fiche = {"historique": [{"pourquoi": f"Avis de {NOM}"}], "recommandation": {"pourquoi": "Neutre."}}
    _ecrire(tmp_path, "docs/data/kb/claude/skills.json", {"entrees": [fiche]})
    assert _erreurs(tmp_path) == []
    _ecrire(tmp_path, "docs/data/semaine/2026-W01.json", {"entrees": [fiche]})
    assert len(_erreurs(tmp_path)) == 1, "exception bornée à docs/data/kb/"
    fiche["recommandation"]["pourquoi"] = f"Avis de {NOM}"
    _ecrire(tmp_path, "docs/data/kb/claude/skills.json", {"entrees": [fiche]})
    assert any("`entrees[0].recommandation.pourquoi`" in e for e in _erreurs(tmp_path))


def test_exceptions_bornees():
    """La liste ne s'allonge pas en silence : au plus l'historique de la base et le titre des modèles."""
    assert set(noms_proteges.EXCEPTIONS) <= {
        ("docs/data/kb/", ("entrees", "*", "historique")),
        ("docs/data/kb/modeles.json", ("modeles", "*", "description_commune"))}


# --------------------------------------------------------------------------------------------------------- migration

@pytest.mark.parametrize("avant, apres", [
    ("Demande de {n}.", "Demande du propriétaire de l'instance."),
    ("De {n}, rien.", "Du propriétaire de l'instance, rien."),
    ("Proposé à {n} hier", "Proposé au propriétaire de l'instance hier"),
    ("À {n} de voir", "Au propriétaire de l'instance de voir"),
    ("adopté par {n} (D67)", "adopté par le propriétaire de l'instance (D67)"),
    ("Pour {n} : rien", "Pour le propriétaire de l'instance : rien"),
    ("ce que {n} fait", "ce que le propriétaire de l'instance fait"),
    ("le jour où {n} teste", "le jour où le propriétaire de l'instance teste"),
    ("l'équipe et {n}", "l'équipe et le propriétaire de l'instance"),
    ("sans effet ; {n} décide", "sans effet ; le propriétaire de l'instance décide"),
    ("déjà fait, {n} le sait", "déjà fait, le propriétaire de l'instance le sait"),
    ("{n} utilise Codex.", "Le propriétaire de l'instance utilise Codex."),
    ("Fini. {n} valide.", "Fini. Le propriétaire de l'instance valide."),
    ("De {n} à {n}", "Du propriétaire de l'instance au propriétaire de l'instance"),
])
def test_chaque_regle_de_migration(avant, apres):
    politique = noms_proteges.charger()
    assert migration.neutraliser(avant.format(n=NOM), politique) == apres
    assert migration.neutraliser(apres, politique) == apres, "idempotence"


@pytest.mark.parametrize("texte", ["chez {n}", "l'{n}", "de {n}-poste", "@{n}", "le compte {n}"])
def test_contexte_inconnu_refuse(texte):
    with pytest.raises(migration.ContexteNonCouvert) as e:
        migration.neutraliser(texte.format(n=NOM), noms_proteges.charger())
    assert _sans_nom(str(e.value))


def test_champ_borne_prend_la_forme_courte():
    politique = noms_proteges.charger()
    champ = ("entrees", 0, "contexte_sections", 0, "pourquoi")
    borne = migration.longueur_max(champ)
    assert borne == 160
    fin = f" de {NOM}"
    longue, courte = " du propriétaire de l'instance", " du propriétaire"
    tient = "x" * (borne - len(longue))
    assert migration.neutraliser(tient + fin, politique, borne) == tient + longue
    deborde = tient + "x"
    assert migration.neutraliser(deborde + fin, politique, borne) == deborde + courte
    with pytest.raises(migration.ContexteNonCouvert):
        migration.neutraliser("x" * (borne - len(courte) + 1) + fin, politique, borne)
    assert migration.longueur_max(("synthese",)) is None


FICHE = {"id": "a", "historique": [{"pourquoi": f"Avis de {NOM}"}], "sources": [{"titre": f"Billet de {NOM}"}],
         "recommandation": {"pourquoi": f"Utile à {NOM}."}}


def _depot_a_migrer(racine):
    # Mise en forme volontairement irrégulière : seule la valeur visée peut changer.
    fiche = json.dumps(FICHE, ensure_ascii=False)
    _ecrire(racine, "docs/data/kb/claude/skills.json", f'{{ "entrees" :[\n\t{fiche}  ],"n": 1.50}}')
    _ecrire(racine, "docs/data/actu/2026-01-01.json", {"ecartes": [{"id": "b", "raison": f"sans rapport pour {NOM}"}]})
    _ecrire(racine, "docs/data/neutre.json", {"a": "é"})
    return {f: f.read_bytes() for f in (racine / "docs/data").rglob("*.json")}


def test_migration_change_les_seules_valeurs_visees_puis_plus_rien(tmp_path, capsys):
    avant = _depot_a_migrer(tmp_path)
    assert len(_erreurs(tmp_path)) == 2, "témoin en échec : la garde voit les deux champs"
    assert migration.main(["--racine", str(tmp_path), "--dry-run"]) == 0
    assert {f: f.read_bytes() for f in avant} == avant, "essai à blanc : rien d'écrit"
    assert migration.main(["--racine", str(tmp_path)]) == 0
    sortie = capsys.readouterr()
    assert _sans_nom(sortie.out + sortie.err)
    attendu = {f: b.replace(f"Utile à {NOM}".encode(), "Utile au propriétaire de l'instance".encode())
               .replace(f"pour {NOM}".encode(), "pour le propriétaire de l'instance".encode()) for f, b in avant.items()}
    apres = {f: f.read_bytes() for f in (tmp_path / "docs/data").rglob("*") if f.is_file()}
    assert apres == attendu, "octets hors des valeurs visées, `historique` et `sources` inchangés"
    assert _erreurs(tmp_path) == []
    assert migration.main(["--racine", str(tmp_path)]) == 0
    assert {f: f.read_bytes() for f in apres} == apres, "relancé : rien ne change"
    assert "0 champ(s) dans 0 fichier(s)" in capsys.readouterr().out


def test_migration_masque_le_nom_de_fichier_affiche(tmp_path, capsys):
    _ecrire(tmp_path, f"docs/data/{COLLE}.json", {"resume": f"Avis de {NOM}."})
    assert migration.main(["--racine", str(tmp_path), "--dry-run"]) == 0
    sortie = capsys.readouterr()
    assert f"docs/data/{noms_proteges.MASQUE}.json : 1 champ(s)" in sortie.out and _sans_nom(sortie.out + sortie.err)


@pytest.mark.parametrize("fautif", [{"resume": f"chez {NOM}"}, {NOM: "clé"}])
def test_migration_s_arrete_sans_rien_ecrire(fautif, tmp_path, capsys):
    _depot_a_migrer(tmp_path)
    _ecrire(tmp_path, "docs/data/zz.json", fautif)
    avant = {f: f.read_bytes() for f in (tmp_path / "docs/data").rglob("*.json")}
    assert migration.main(["--racine", str(tmp_path)]) == 1
    sortie = capsys.readouterr()
    assert "docs/data/zz.json" in sortie.err and "rien d'écrit" in sortie.err and _sans_nom(sortie.out + sortie.err)
    assert {f: f.read_bytes() for f in avant} == avant


# ------------------------------------------------------------------------------------------------ titre des modèles

ANCIEN, NOUVEAU = f"### Coût en quota sur les forfaits de {NOM}", noms_proteges.TITRE_FORFAITS
RE_TITRE = re.compile(r"^### Coût en quota sur les forfaits de .*$", re.M)


def _avec_titre(document: dict, titre: str) -> dict:
    copie = json.loads(json.dumps(document))
    n = 0
    for modele in copie["modeles"].values():
        modele["description_commune"], k = RE_TITRE.subn(titre, modele["description_commune"])
        n += k
    assert n, "aucun titre de forfaits dans les catalogues"
    return copie


@pytest.fixture
def modeles(tmp_path, monkeypatch):
    """`ecrire(produit, publie)` : le générateur rend le titre `produit`, les deux catalogues portent `publie`."""
    shutil.copytree(RACINE / "kb-modeles", tmp_path / "kb-modeles")
    reel = fm.construire_modeles(tmp_path)

    def ecrire(produit: str, publie: str) -> None:
        monkeypatch.setattr(fm, "construire_modeles", lambda racine: _avec_titre(reel, publie))
        fm.ecrire_modeles(tmp_path)
        monkeypatch.setattr(fm, "construire_modeles", lambda racine: _avec_titre(reel, produit))
    ecrire.racine = tmp_path
    return ecrire


def _erreurs_modeles(racine) -> list[str]:
    r = valider.Rapport()
    valider.verifier_modeles(racine, r)
    return r.erreurs


@pytest.mark.parametrize("produit, publie", [(ANCIEN, ANCIEN), (ANCIEN, NOUVEAU), (NOUVEAU, ANCIEN), (NOUVEAU, NOUVEAU)])
def test_ancien_et_nouveau_titre_des_forfaits_acceptes(produit, publie, modeles):
    modeles(produit, publie)
    assert _erreurs_modeles(modeles.racine) == []


@pytest.mark.parametrize("publie", ["### Coût en quota sur les forfaits de quelqu'un", NOUVEAU + " bis", ANCIEN + " bis",
                                    f"{NOUVEAU}\n\nLigne ajoutée"])
def test_autre_titre_refuse(publie, modeles):
    modeles(ANCIEN, publie)
    erreurs = _erreurs_modeles(modeles.racine)
    assert len(erreurs) == 2 and all("catalogue.py modeles" in e for e in erreurs)


@pytest.mark.parametrize("fichier", ["docs/data/kb/modeles.json", fm.CATALOGUE_LOCAL])
def test_autre_difference_refusee_dans_chaque_catalogue(fichier, modeles):
    modeles(ANCIEN, NOUVEAU)
    f = modeles.racine / fichier
    document = json.loads(f.read_text(encoding="utf-8"))
    premier = next(iter(document["modeles"].values()))
    premier["description_commune"] += " ajout"
    f.write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")
    assert len(_erreurs_modeles(modeles.racine)) == 1


def test_titre_reconnu_dans_description_commune_seulement():
    politique = noms_proteges.charger()
    document = {"modeles": {"m": {"description_commune": ANCIEN, "note": ANCIEN}}, "titre": ANCIEN}
    assert noms_proteges.titre_forfaits_neutre(document, politique) == {
        "modeles": {"m": {"description_commune": NOUVEAU, "note": ANCIEN}}, "titre": ANCIEN}
