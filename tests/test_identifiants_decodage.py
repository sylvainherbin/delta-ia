"""Règle `identifiants-locaux`, ticket successeur de r2 : décodage `%XX` pas à pas et lecture des journaux JSONL.

- T-SUITE-FAUTIVE : un octet de tête UTF-8 resté en attente en fin de suite (`%C3%de`) n'a plus d'intervalle vide ; la
  suite est masquée, et une carte incohérente lève `DecodageIncoherent`, jamais un `IndexError` ni un rendu en clair.
- T-FUZZ-DECODAGE : fuzz déterministe sur octets de tête et de continuation : 0 exception non nommée, 0 résidu.
- Masquage d'un dossier tout ou rien (`masquer_identifiants.masquer_chemins`), appui de T-ARRET-PROPRE
  (tests/test_orchestrateur.py).
- T-JSONL : `valider.verifier_journal` et `catalogue.py reevaluations` lisent un U+2028 brut dans une chaîne JSON.

Hermétique : les utilisateurs locaux sont passés en argument (noms fictifs), aucun réseau. Les textes porteurs sont
construits depuis `NOM` : aucun identifiant ni chemin personnel n'est écrit en clair dans ce fichier.
"""

import json
import random
from pathlib import Path
from urllib.parse import quote, unquote

import pytest

import masquer_identifiants as mi
import valider
from deltalib import identifiants

NOM = "cafe"  # utilisateur local fictif ; commence par deux chiffres hexadécimaux (`%25ca` → `%ca`)
NOMS = (NOM,)
DOSSIER = f"/Users/{NOM}"  # chemin personnel construit, jamais écrit en clair


def _encoder(texte, n):
    for _ in range(n):
        texte = quote(texte, safe="")
    return texte


# ------------------------------------------------------------------------------------------- T-SUITE-FAUTIVE

def test_carte_d_un_octet_de_tete_en_attente_non_vide():
    """Cause : l'ancien décodeur incrémental rendait le U+FFFD de `%C3` à l'arrivée de `%de` (intervalle `%C3%de`), puis
    celui de `%de`, resté en attente, au vidage final, sans octet neuf : `(i, i)`. Chaque caractère a maintenant ses
    propres octets."""
    decode, carte = identifiants._decoder_avec_carte("p%C3%de")
    assert decode == unquote("p%C3%de") == "p��"
    assert carte == [(0, 1), (1, 4), (4, 7)]
    decode, carte = identifiants._decoder_avec_carte("%E2%82%C3%A9%F0")
    assert decode == unquote("%E2%82%C3%A9%F0") == "�é�"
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
def test_suite_fautive_masquee_jamais_index_error(texte, fautive, niveau):
    """T-SUITE-FAUTIVE : la garde refuse le texte d'origine ; le masquage rend un texte qu'elle accepte, sans exception, au
    même niveau d'encodage, la suite fautive gardée octet pour octet ; un second masquage ne change rien."""
    brut = _encoder(texte, niveau)
    assert identifiants.motifs(brut, NOMS), "la garde refuse le texte d'origine"
    masque = identifiants.masquer_texte(brut, NOMS)
    assert identifiants.motifs(masque, NOMS) == []
    assert all(NOM not in f.lower() for f in identifiants.formes(masque))
    assert _encoder(fautive, niveau) in masque, "le reste de la suite est gardé à son niveau d'encodage"
    assert identifiants.masquer_texte(masque, NOMS) == masque
    valeur = {"lien": brut}
    masque_json = identifiants.masquer_json(json.dumps(valeur) + "\n", NOMS)
    assert identifiants.motifs_json(masque_json.rstrip("\n"), NOMS) == [] and json.loads(masque_json)["lien"] == masque


@pytest.mark.parametrize("texte", ["/srv/p%C3%de", "p%E2%C3%DE", _encoder("/srv/p%F0%E2%C3", 2)])
def test_suite_fautive_sans_motif_inchangee(texte):
    """T-SUITE-FAUTIVE, sans motif : rien à masquer, le texte est rendu tel quel."""
    assert identifiants.motifs(texte, NOMS) == [] and identifiants.masquer_texte(texte, NOMS) == texte


def _carte_a_intervalle_vide(reel):
    """Décodeur incohérent (celui d'avant ce ticket le faisait sur `%C3%de`) : chaque U+FFFD reçoit un intervalle vide."""
    def decoder(texte):
        decode, carte = reel(texte)
        return decode, [(a, a) if c == "�" else (a, b) for c, (a, b) in zip(decode, carte)]
    return decoder


def test_carte_incoherente_erreur_nommee_jamais_index_error(monkeypatch):
    """T-SUITE-FAUTIVE : une incohérence qui resterait lève `DecodageIncoherent`, sous-classe de l'exception de masquage
    (`MasquageIncomplet`), que l'étape de la chaîne attrape ; jamais un `IndexError`, jamais un rendu en clair."""
    assert issubclass(identifiants.DecodageIncoherent, identifiants.MasquageIncomplet)
    monkeypatch.setattr(identifiants, "_decoder_avec_carte", _carte_a_intervalle_vide(identifiants._decoder_avec_carte))
    with pytest.raises(identifiants.DecodageIncoherent):
        identifiants.masquer_texte(f"{DOSSIER}/p%C3%de", NOMS)
    with pytest.raises(identifiants.DecodageIncoherent):
        identifiants.masquer_json(json.dumps({"lien": f"p%C3%de{DOSSIER}/x"}), NOMS)


# ------------------------------------------------------------------------------------------- T-FUZZ-DECODAGE

TETES = ("%C3", "%c3", "%DE", "%de", "%E2", "%F0", "%F4", "%ED", "%C0", "%FF")
CONTINUATIONS = ("%80", "%82", "%A9", "%ac", "%BF")
AUTRES = ("%25", "%2F", "%2f", "/", "p", "-", "x", "ca", "%25C3", "%25de", "%41", NOM, f"{NOM}-mint")
MOTIFS_FUZZ = (DOSSIER, f"/home/{NOM}", f"%2FUsers%2F{NOM}", f"%252Fhome%252F{NOM}", NOM, f"{NOM}-mint")
GRAINE_FUZZ, CAS_FUZZ, MORCEAUX_MAX = 4122026, 3000, 10


def test_fuzz_decodage_zero_exception_non_nommee_zero_residu():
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
            masque = identifiants.masquer_texte(texte, NOMS)
        except identifiants.DecodageIncoherent:
            incoherents.append(i)
            continue
        except identifiants.MasquageIncomplet:
            continue  # nommée, jamais rendue : admise
        except Exception as exc:  # noqa: BLE001 — c'est l'objet du témoin
            non_nommees.append((i, type(exc).__name__))
            continue
        if identifiants.motifs(masque, NOMS) or identifiants.masquer_texte(masque, NOMS) != masque:
            residus.append(i)
        if masque != texte and any("�" in f for f in identifiants.formes(texte)):
            exerces += 1
    assert non_nommees == [], "exception non nommée"
    assert incoherents == [], "le décodage pas à pas doit rendre exactement unquote"
    assert residus == [], "résidu pour la garde ou masquage non idempotent"
    assert exerces >= CAS_FUZZ // 5, "le fuzz doit masquer des suites qui décodent en U+FFFD"


# ------------------------------------------------------------------- masquage d'un dossier : tout ou rien

def _deux_fichiers(racine: Path):
    dossier = racine / "docs" / "data" / "claude"
    dossier.mkdir(parents=True)
    a, b = dossier / "a.json", dossier / "b.json"
    a.write_text(json.dumps({"resume": f"lancé par {NOM}-mint"}) + "\n", encoding="utf-8")
    b.write_text(json.dumps({"lien": f"{DOSSIER}/p%C3%de"}) + "\n", encoding="utf-8")
    return a, b


def test_masquer_chemins_suite_non_masquable_rien_d_ecrit(tmp_path, monkeypatch):
    """Tout ou rien : `a.json` (masquable, lu en premier) n'est pas réécrit quand `b.json` lève l'exception nommée ;
    aucun temporaire ne reste."""
    a, b = _deux_fichiers(tmp_path)
    avant = {f: f.read_bytes() for f in (a, b)}
    monkeypatch.setattr(identifiants, "_decoder_avec_carte", _carte_a_intervalle_vide(identifiants._decoder_avec_carte))
    with pytest.raises(identifiants.DecodageIncoherent):
        mi.masquer_chemins(tmp_path, ["docs/data/claude"], NOMS)
    assert {f: f.read_bytes() for f in (a, b)} == avant
    assert not list(a.parent.glob("*.tmp"))
    assert not mi.masquage_etat.marqueur(tmp_path).exists(), "erreur de la règle : aucun marqueur, rien n'a commencé"


def test_masquer_chemins_echec_d_ecriture_retablit(tmp_path, monkeypatch):
    """Tout ou rien : un remplacement en échec (OSError) au second fichier rétablit le premier et retire les temporaires."""
    a, b = _deux_fichiers(tmp_path)
    avant = {f: f.read_bytes() for f in (a, b)}
    reel, appels = type(a).replace, []

    def remplacer(self, cible):
        appels.append(Path(cible).name)
        if len(appels) == 2:
            raise OSError("disque plein (simulé)")
        return reel(self, cible)

    monkeypatch.setattr(type(a), "replace", remplacer)
    with pytest.raises(OSError):
        mi.masquer_chemins(tmp_path, ["docs/data/claude"], NOMS)
    assert appels[:2] == ["a.json", "b.json"] and appels[2:] == ["a.json"], "a.json remplacé, puis rétabli"
    assert {f: f.read_bytes() for f in (a, b)} == avant
    assert not list(a.parent.glob("*.tmp"))
    assert not mi.masquage_etat.marqueur(tmp_path).exists(), "rétablissement vérifié : marqueur retiré"


def test_masquer_chemins_masque_la_suite_fautive(tmp_path):
    """Sans incohérence, les deux fichiers sont masqués, la suite fautive gardée."""
    a, b = _deux_fichiers(tmp_path)
    assert mi.masquer_chemins(tmp_path, ["docs/data/claude"], NOMS) == (["docs/data/claude/a.json", "docs/data/claude/b.json"], [])
    assert json.loads(a.read_text(encoding="utf-8")) == {"resume": "lancé par session-mint"}
    assert json.loads(b.read_text(encoding="utf-8")) == {"lien": "~/p%C3%de"}
    assert not mi.masquage_etat.marqueur(tmp_path).exists(), "lot vérifié : marqueur retiré"


# ------------------------------------------------------------------------------------------- T-JSONL

LIGNE_U2028 = {"date": "2026-10-01", "id": "claude:commandes:exemple", "verdict_avant": "tester", "verdict_apres": "ignorer",
               "motif": "rejugement demandé (avant après)"}


def _jsonl_u2028(chemin: Path) -> str:
    texte = json.dumps(LIGNE_U2028, ensure_ascii=False) + "\n"
    assert " " in texte and len(texte.splitlines()) == 2, "U+2028 brut : `splitlines` couperait la ligne"
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte, encoding="utf-8")
    return texte


def test_jsonl_journal_u2028_brut_lu_sans_faux_json_invalide(tmp_path):
    """T-JSONL : `valider.verifier_journal` découpe sur `\\n` seul (`identifiants.lignes`)."""
    f = tmp_path / "reevaluations.jsonl"
    _jsonl_u2028(f)
    r = valider.Rapport()
    valider.verifier_journal(f, "reevaluations.jsonl", {LIGNE_U2028["id"]}, r)
    assert r.erreurs == []


def test_jsonl_reevaluations_u2028_brut_lu(tmp_path, capsys):
    """T-JSONL : `catalogue.py reevaluations` découpe sur `\\n` seul (`identifiants.lignes`)."""
    import catalogue as cli
    _jsonl_u2028(tmp_path / "docs" / "data" / "kb" / "claude" / "reevaluations.jsonl")
    assert cli.main(["reevaluations", "--perimetre", "claude", "--depuis", "2026-01-01", "--racine", str(tmp_path)]) == 0
    sortie = capsys.readouterr().out
    assert "réévaluations depuis le 2026-01-01 : 1, verdicts changés : 1 (100 %)" in sortie
    assert "rejugement demandé (avant après) : 1" in sortie
