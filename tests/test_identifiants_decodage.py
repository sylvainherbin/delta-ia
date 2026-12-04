"""Règle `identifiants-locaux`, LOT 1 du décodage : décodage `%XX` pas à pas, lot masqué en mémoire avant écriture et
lecture des journaux JSONL.

- T-SUITE-FAUTIVE : un octet de tête UTF-8 resté en attente en fin de suite (`%C3%de`) n'a plus d'intervalle vide ; la
  suite est masquée, et une carte incohérente lève `DecodageIncoherent`, jamais un `IndexError` ni un rendu en clair.
- T-FUZZ-DECODAGE : fuzz déterministe sur octets de tête et de continuation : 0 exception non nommée, 0 résidu.
- T-SECOND-FICHIER : un lot de deux fichiers dont le second lève `DecodageIncoherent` laisse le premier intact, octet pour
  octet (`masquer_identifiants.masquer_chemins` prépare tout le lot avant d'écrire). T-ARRET-NOMME, sur la chaîne :
  tests/test_orchestrateur.py.
- T-JSONL : `valider.verifier_journal` et `catalogue.py reevaluations` découpent par `identifiants.lignes` : lignes vides,
  dernière ligne sans saut, CRLF et U+2028 brut dans une chaîne JSON.

Hermétique, sans réseau : l'utilisateur local est injecté (`utilisateur_injecte`, HOME et compte courant) et lu par la règle
elle-même (`identifiants.utilisateurs_locaux`). Les textes porteurs sont construits depuis `NOM` : aucun identifiant ni
chemin personnel n'est écrit en clair dans ce fichier.
"""

import json
import random
from pathlib import Path
from urllib.parse import quote, unquote

import pytest

import masquer_identifiants as mi
import valider
from deltalib import identifiants
from test_reglages_pont import utilisateur_injecte

NOM = "cafe"  # utilisateur local fictif, injecté ; commence par deux chiffres hexadécimaux (`%25ca` → `%ca`)
DOSSIER = f"/Users/{NOM}"  # chemin personnel construit, jamais écrit en clair
FFFD = "�"


@pytest.fixture
def noms(monkeypatch):
    """Utilisateurs locaux tels que la règle les lit, après injection de `NOM`."""
    utilisateur_injecte(monkeypatch, NOM)
    lus = identifiants.utilisateurs_locaux()
    assert lus == (NOM,), "la règle lit l'utilisateur injecté, et lui seul"
    return lus


def _encoder(texte, n):
    for _ in range(n):
        texte = quote(texte, safe="")
    return texte


def _carte_a_intervalle_vide(reel):
    """Décodeur incohérent (celui d'avant ce lot le faisait sur `%C3%de`) : chaque U+FFFD reçoit un intervalle vide."""
    def decoder(texte):
        decode, carte = reel(texte)
        return decode, [(a, a) if c == FFFD else (a, b) for c, (a, b) in zip(decode, carte)]
    return decoder


# ------------------------------------------------------------------------------------------- T-SUITE-FAUTIVE

def test_carte_d_un_octet_de_tete_en_attente_non_vide():
    """Cause : l'ancien décodeur incrémental rendait le U+FFFD de `%C3` à l'arrivée de `%de` (intervalle `%C3%de`), puis
    celui de `%de`, resté en attente, au vidage final, sans octet neuf : `(i, i)`. Chaque caractère a maintenant ses
    propres octets."""
    decode, carte = identifiants._decoder_avec_carte("p%C3%de")
    assert decode == unquote("p%C3%de") == "p" + FFFD * 2
    assert carte == [(0, 1), (1, 4), (4, 7)]
    decode, carte = identifiants._decoder_avec_carte("%E2%82%C3%A9%F0")
    assert decode == unquote("%E2%82%C3%A9%F0") == f"{FFFD}é{FFFD}"
    assert carte == [(0, 6), (6, 12), (12, 15)], "plage incomplète d'un bloc, caractère valide, tête finale"
    decode, carte = identifiants._decoder_avec_carte("%C3a%A9")
    assert decode == unquote("%C3a%A9") and carte == [(0, 3), (3, 4), (4, 7)]


# (texte porteur, suite fautive qu'il contient) : 2 ou 3 octets de tête, en fin de suite ou suivis d'un texte, avant ou
# après le motif, chemin ou jeton
SUITES_FAUTIVES = [
    (f"{DOSSIER}/p%C3%de", "%C3%de"),            # cas du constat
    (f"{DOSSIER}/p%C3%C3", "%C3%C3"),
    (f"{DOSSIER}/p%E2%C3%DE", "%E2%C3%DE"),
    (f"{DOSSIER}/p%F0%E2%C3", "%F0%E2%C3"),
    (f"{DOSSIER}/p%C3%dex", "%C3%de"),           # suivie d'un texte : l'ancien intervalle débordait sur la suite
    (f"p%C3%de{DOSSIER}/x", "%C3%de"),           # avant le motif
    (f"x%E2%C3%de{NOM}-mint", "%E2%C3%de"),      # jeton de session collé à la suite fautive
    (f"%C3%de{NOM}", "%C3%de"),                  # nom d'utilisateur seul
]


@pytest.mark.parametrize("niveau", [0, 1, 2], ids=["clair", "encode-1", "encode-2"])
@pytest.mark.parametrize("texte, fautive", SUITES_FAUTIVES, ids=[f"cas{i}" for i in range(len(SUITES_FAUTIVES))])
def test_suite_fautive_masquee_jamais_index_error(noms, texte, fautive, niveau):
    """T-SUITE-FAUTIVE : la garde refuse le texte d'origine ; le masquage rend un texte qu'elle accepte, sans exception, au
    même niveau d'encodage, la suite fautive gardée octet pour octet ; un second masquage ne change rien."""
    brut = _encoder(texte, niveau)
    assert identifiants.motifs(brut, noms), "la garde refuse le texte d'origine"
    masque = identifiants.masquer_texte(brut, noms)
    assert identifiants.motifs(masque, noms) == []
    assert all(NOM not in f.lower() for f in identifiants.formes(masque))
    assert _encoder(fautive, niveau) in masque, "le reste de la suite est gardé à son niveau d'encodage"
    assert identifiants.masquer_texte(masque, noms) == masque
    masque_json = identifiants.masquer_json(json.dumps({"lien": brut}) + "\n", noms)
    assert identifiants.motifs_json(masque_json.rstrip("\n"), noms) == [] and json.loads(masque_json)["lien"] == masque


@pytest.mark.parametrize("texte", ["/srv/p%C3%de", "p%E2%C3%DE", _encoder("/srv/p%F0%E2%C3", 2)])
def test_suite_fautive_sans_motif_inchangee(noms, texte):
    """T-SUITE-FAUTIVE, sans motif : rien à masquer, le texte est rendu tel quel."""
    assert identifiants.motifs(texte, noms) == [] and identifiants.masquer_texte(texte, noms) == texte


def test_carte_incoherente_erreur_nommee_jamais_index_error(noms, monkeypatch):
    """T-SUITE-FAUTIVE : une incohérence qui resterait lève `DecodageIncoherent`, sous-classe de l'exception de masquage
    (`MasquageIncomplet`), que l'étape de la chaîne attrape ; jamais un `IndexError`, jamais un rendu en clair."""
    assert issubclass(identifiants.DecodageIncoherent, identifiants.MasquageIncomplet)
    monkeypatch.setattr(identifiants, "_decoder_avec_carte", _carte_a_intervalle_vide(identifiants._decoder_avec_carte))
    with pytest.raises(identifiants.DecodageIncoherent):
        identifiants.masquer_texte(f"{DOSSIER}/p%C3%de", noms)
    with pytest.raises(identifiants.DecodageIncoherent):
        identifiants.masquer_json(json.dumps({"lien": f"p%C3%de{DOSSIER}/x"}), noms)


# ------------------------------------------------------------------------------------------- T-FUZZ-DECODAGE

TETES = ("%C3", "%c3", "%DE", "%de", "%E2", "%F0", "%F4", "%ED", "%C0", "%FF")
CONTINUATIONS = ("%80", "%82", "%A9", "%ac", "%BF")
AUTRES = ("%25", "%2F", "%2f", "/", "p", "-", "x", "ca", "%25C3", "%25de", "%41", NOM, f"{NOM}-mint")
MOTIFS_FUZZ = (DOSSIER, f"/home/{NOM}", f"%2FUsers%2F{NOM}", f"%252Fhome%252F{NOM}", NOM, f"{NOM}-mint")
GRAINE_FUZZ, CAS_FUZZ, MORCEAUX_MAX = 4122026, 3000, 10


def test_fuzz_decodage_zero_exception_non_nommee_zero_residu(noms):
    """T-FUZZ-DECODAGE : graine fixe, nombre de cas borné. Suites d'octets de tête et de continuation `%XX` (et de quelques
    morceaux qui ajoutent un niveau, un `/` encodé ou le nom), un motif inséré dans un cas sur deux, encodées de 0 à 2
    niveaux de plus. Aucune exception hors des exceptions nommées de la règle, aucune incohérence de décodage (le décodeur
    pas à pas rend exactement `unquote`), aucun résidu pour la garde, masquage idempotent."""
    alea = random.Random(GRAINE_FUZZ)
    non_nommees, incoherents, residus, exerces = [], [], [], 0
    for i in range(CAS_FUZZ):
        morceaux = [alea.choice(TETES if r < 0.4 else CONTINUATIONS if r < 0.6 else AUTRES)
                    for r in (alea.random() for _ in range(alea.randint(1, MORCEAUX_MAX)))]
        if i % 2:
            morceaux.insert(alea.randint(0, len(morceaux)), alea.choice(MOTIFS_FUZZ))
        texte = _encoder("".join(morceaux), alea.randint(0, 2))
        try:
            masque = identifiants.masquer_texte(texte, noms)
        except identifiants.DecodageIncoherent:
            incoherents.append(i)
            continue
        except identifiants.MasquageIncomplet:
            continue  # nommée, jamais rendue : admise
        except Exception as exc:  # noqa: BLE001 — c'est l'objet du témoin
            non_nommees.append((i, type(exc).__name__))
            continue
        if identifiants.motifs(masque, noms) or identifiants.masquer_texte(masque, noms) != masque:
            residus.append(i)
        if masque != texte and any(FFFD in f for f in identifiants.formes(texte)):
            exerces += 1
    assert non_nommees == [], "exception non nommée"
    assert incoherents == [], "le décodage pas à pas doit rendre exactement unquote"
    assert residus == [], "résidu pour la garde ou masquage non idempotent"
    assert exerces >= CAS_FUZZ // 5, "le fuzz doit masquer des suites qui décodent en U+FFFD"


# ------------------------------------------------------------------------------------------- T-SECOND-FICHIER

def _deux_fichiers(racine: Path):
    """Lot de deux fichiers, lus dans cet ordre : `a.json` (jeton de session, sans `%XX`) puis `b.json` (chemin personnel
    suivi de la suite fautive `%C3%de`)."""
    dossier = racine / "docs" / "data" / "claude"
    dossier.mkdir(parents=True)
    a, b = dossier / "a.json", dossier / "b.json"
    a.write_text(json.dumps({"resume": f"lancé par {NOM}-mint"}) + "\n", encoding="utf-8")
    b.write_text(json.dumps({"lien": f"{DOSSIER}/p%C3%de"}) + "\n", encoding="utf-8")
    return a, b


def test_second_fichier_incoherent_premier_intact(noms, tmp_path, monkeypatch):
    """T-SECOND-FICHIER : le premier fichier du lot est masquable ; le second lève `DecodageIncoherent` (décodeur incohérent
    injecté). L'arrêt est nommé, et le premier fichier est intact, octet pour octet : aucun fichier n'est écrit avant que
    tout le lot soit masqué en mémoire. Aucun temporaire ne reste."""
    a, b = _deux_fichiers(tmp_path)
    avant = {f: f.read_bytes() for f in (a, b)}
    reel, lus = mi._masquage, []

    def masquage_note(f, *args, **kw):
        lus.append(f.name)
        return reel(f, *args, **kw)

    monkeypatch.setattr(mi, "_masquage", masquage_note)
    monkeypatch.setattr(identifiants, "_decoder_avec_carte", _carte_a_intervalle_vide(identifiants._decoder_avec_carte))
    with pytest.raises(identifiants.DecodageIncoherent):
        mi.masquer_chemins(tmp_path, ["docs/data/claude"])  # utilisateur lu par la règle : l'injecté
    assert lus == ["a.json", "b.json"], "le premier fichier est masqué en mémoire, le second lève"
    assert a.read_bytes() == avant[a], "le premier fichier est intact, octet pour octet"
    assert b.read_bytes() == avant[b]
    assert not list(a.parent.glob("*.tmp"))


def test_lot_coherent_les_deux_fichiers_masques(noms, tmp_path):
    """Sans incohérence, le même lot est masqué en entier, la suite fautive gardée : le premier fichier serait donc bien
    réécrit si l'écriture précédait la préparation du second."""
    a, b = _deux_fichiers(tmp_path)
    assert mi.masquer_chemins(tmp_path, ["docs/data/claude"]) == (["docs/data/claude/a.json", "docs/data/claude/b.json"], [])
    assert json.loads(a.read_text(encoding="utf-8")) == {"resume": "lancé par session-mint"}
    assert json.loads(b.read_text(encoding="utf-8")) == {"lien": "~/p%C3%de"}
    assert not list(a.parent.glob("*.tmp"))


# ------------------------------------------------------------------------------------------- T-JSONL

LIGNES_JOURNAL = [
    {"date": "2026-10-01", "id": "claude:commandes:exemple", "verdict_avant": "tester", "verdict_apres": "ignorer",
     "motif": "adoption"},
    {"date": "2026-10-02", "id": "claude:commandes:exemple", "verdict_avant": "tester", "verdict_apres": "ignorer",
     "motif": "rejugement demandé (avant après)"},  # séparateur Unicode brut dans une chaîne JSON
    {"date": "2026-10-03", "id": "claude:commandes:autre", "verdict_avant": "tester", "verdict_apres": "tester",
     "motif": "section:essais"},
]
IDS = {l["id"] for l in LIGNES_JOURNAL}


def _journal(chemin: Path) -> str:
    """CRLF, ligne vide CRLF, U+2028 brut, ligne vide, ligne de blancs, dernière ligne sans saut."""
    l1, l2, l3 = (json.dumps(l, ensure_ascii=False) for l in LIGNES_JOURNAL)
    texte = f"{l1}\r\n\r\n{l2}\n\n  \n{l3}"
    assert " " in texte and len(texte.splitlines()) > len(texte.split("\n")), "`splitlines` couperait la ligne"
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(texte.encode("utf-8"))
    return texte


def test_jsonl_lignes_meme_lecture_que_splitlines_hors_separateur_unicode():
    """T-JSONL, sans changement de comportement : sans séparateur Unicode, `lignes(…, json_=True)` donne les mêmes lignes
    non vides, lues en JSON, et les mêmes numéros que `splitlines` (lignes vides, dernière ligne sans saut, CRLF)."""
    l1, l3 = json.dumps(LIGNES_JOURNAL[0]), json.dumps(LIGNES_JOURNAL[2])
    for texte in (f"{l1}\r\n\r\n{l3}", f"{l1}\n\n  \n{l3}\n", f"\r\n{l1}\r\n{l3}\r\n"):
        nouveau = [(n, json.loads(l)) for n, l in enumerate(identifiants.lignes(texte, json_=True), 1) if l.strip()]
        ancien = [(n, json.loads(l)) for n, l in enumerate(texte.splitlines(), 1) if l.strip()]
        assert nouveau == ancien


def test_jsonl_journal_lu_par_lignes(tmp_path):
    """T-JSONL : `valider.verifier_journal` découpe par `identifiants.lignes` : U+2028 brut lu sans faux « JSON invalide »,
    et une ligne fautive garde le numéro qu'elle avait (CRLF, lignes vides)."""
    f = tmp_path / "reevaluations.jsonl"
    _journal(f)
    r = valider.Rapport()
    valider.verifier_journal(f, "reevaluations.jsonl", IDS, r)
    assert r.erreurs == []
    f.write_bytes(f"{json.dumps(LIGNES_JOURNAL[0])}\r\n\r\n{{pas du json\r\n{json.dumps(LIGNES_JOURNAL[2])}".encode("utf-8"))
    r = valider.Rapport()
    valider.verifier_journal(f, "reevaluations.jsonl", IDS, r)
    assert r.erreurs == ["reevaluations.jsonl:3: JSON invalide"]


def test_jsonl_reevaluations_lu_par_lignes(tmp_path, capsys):
    """T-JSONL : `catalogue.py reevaluations` découpe par `identifiants.lignes` : trois réévaluations, aucune coupée."""
    import catalogue as cli
    _journal(tmp_path / "docs" / "data" / "kb" / "claude" / "reevaluations.jsonl")
    assert cli.main(["reevaluations", "--perimetre", "claude", "--depuis", "2026-01-01", "--racine", str(tmp_path)]) == 0
    sortie = capsys.readouterr().out
    assert "réévaluations depuis le 2026-01-01 : 3, verdicts changés : 2 (67 %)" in sortie
    assert "rejugement demandé (avant après) : 1" in sortie
