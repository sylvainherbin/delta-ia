"""Catalogue docs/data/kb/<perimetre>/<categorie>.json : extraction, fusion avec l'existant, lots, commentaires.

Fusion (D40, D44) :
- entrée nouvelle : ajoutée avec `commentee: false` ;
- `usage` ou `description_source` changé (D48) : mis à jour, `commentee` repasse à false (le commentaire précédent
  reste lisible) ;
- autre changement de la source (URL, groupe, nature de l'usage) : mis à jour sans toucher au commentaire ;
- entrée absente d'une page extraite avec succès : `retiree: true` (jamais supprimée) ; elle reparaît si la page
  la décrit de nouveau. Les pages non extraites (échec, pas de copie) ne retirent rien.
- entrée que la page liste encore mais dit retirée (D118, option `retiree_si` de l'extracteur `tableau`) :
  `retiree: true`, historique « retirée dans la documentation ».
"""

from __future__ import annotations

import json
import re
import shlex
import tomllib
import unicodedata
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import yaml

from ..dates import maintenant_iso
from .. import identifiants
from .. import profil
from ..couches import classement
from ..couches.sentinelles import (chemin_personnel, nom_de_machine, nom_instance, reduire_chemins_personnels,
                                   reduire_noms_de_machine)
from ..equipe import erreur_impact
from ..contexte import deprecies as deprecies_contexte, empreintes as empreintes_sections, format_valide, sections_perimees
from ..modeles import FormatInattendu, empreinte_contexte
from .documentation import DocSource, lire_cache
from . import extracteurs, systemes
from .extracteurs import EXTRACTEURS
from .modeles import (CATEGORIES, PRODUITS_PAR_PERIMETRE, STATUTS_USAGE, VERDICTS, EntreeExtraite, gabarit_de)

SEUIL_DEMI = {"complet": 60, "court": 150}  # au-delà, une catégorie est coupée en deux lots (D46)


def dossier(racine: Path, perimetre: str) -> Path:
    return racine / "docs" / "data" / "kb" / perimetre


def charger(racine: Path, perimetre: str) -> dict[str, dict]:
    entrees: dict[str, dict] = {}
    for cat in CATEGORIES:
        p = dossier(racine, perimetre) / f"{cat}.json"
        if p.exists():
            for e in json.loads(p.read_text(encoding="utf-8")).get("entrees", []):
                entrees[e["id"]] = e
    return entrees


_CHAMPS_DOCUMENTAIRES = {chemin.removeprefix("entrees[].").split(".", 1)[0].removesuffix("[]")
                         for chemin, classe in classement.TABLE["kb_catalogue"].items()
                         if classe == classement.COMMUN and chemin.startswith("entrees[].")}


def _faits_documentaires(entree: dict) -> dict:
    champs = {k: v for k, v in entree.items() if k in _CHAMPS_DOCUMENTAIRES}
    return {tuple(chemin): valeur for norme, chemin, valeur in classement.feuilles("kb_catalogue", champs, "entrees[]")
            if classement.classer("kb_catalogue", norme) == classement.COMMUN}


def _date_documentation(fichier: Path, liste: list[dict], jour: str) -> str:
    """Une catégorie garde sa date publiée quand seuls l'avis, l'exemple ou le profil ont changé."""
    if not fichier.exists():
        return jour
    ancien = json.loads(fichier.read_text(encoding="utf-8"))
    avant = {e["id"]: e for e in ancien.get("entrees", [])}
    if avant.keys() != {e["id"] for e in liste}:
        return jour
    for e in liste:
        precedente = avant[e["id"]]
        if any((k in e) != (k in precedente) or e.get(k) != precedente.get(k) for k in _CHAMPS_DOCUMENTAIRES):
            if _faits_documentaires(e) != _faits_documentaires(precedente):
                return jour
    return ancien.get("maj_le") or jour


def ecrire(racine: Path, perimetre: str, entrees: dict[str, dict]) -> None:
    d = dossier(racine, perimetre)
    d.mkdir(parents=True, exist_ok=True)
    horodatage = maintenant_iso()
    ctx = empreinte_contexte(racine)  # D60 : empreinte du fichier entier (historique)
    courantes = empreintes_sections(racine)  # D64-bis : empreintes par ctx-id, base de la péremption
    # Règle identifiants-locaux : seule la copie sérialisée est masquée, au moment où elle est écrite (ecrire_json_masque) ;
    # les entrées de l'appelant ne sont ni masquées ni réaffectées (la base est publiée ; valider.py reste la dernière défense).
    utilisateurs = identifiants.utilisateurs_locaux()
    for cat in CATEGORIES:
        liste = sorted((e for e in entrees.values() if e["categorie"] == cat), key=lambda e: e["id"])
        for e in liste:
            e.setdefault("impact_equipe", None)
            e.setdefault("contexte_empreinte", None)
            # D64-bis : un format antérieur (liste ou {clé: sha1} de ae895e6) n'a pas de correspondance : null
            if e.get("contexte_sections") is not None and not format_valide(e["contexte_sections"]):
                e["contexte_sections"] = None
            e.setdefault("contexte_sections", None)
        fichier = d / f"{cat}.json"
        # Le fichier déjà publié est masqué : la date se compare sur une copie masquée des entrées, jamais sur les entrées.
        publiee = identifiants.masquer_valeur(liste, utilisateurs, servi=identifiants.servi_par(fichier, racine))
        doc = {"perimetre": perimetre, "categorie": cat, "maj_le": _date_documentation(fichier, publiee, horodatage[:10]),
               "contexte_empreinte": ctx, "contexte_sections": courantes, "contexte_deprecies": sorted(deprecies_contexte(racine)),
               "total": len(liste), "commentees": sum(1 for e in liste if e.get("commentee")), "entrees": liste}
        identifiants.ecrire_json_masque(fichier, doc, utilisateurs, racine=racine, indent=1)
    ecrire_recent(racine)  # D99 : vue légère des ajouts récents, des deux périmètres réunis
    ecrire_a_tester(racine)  # D103 : essais de la base (verdicts tester et utiliser) pour l'onglet « À tester »
    ecrire_noms(racine)  # D105 : index nom → id pour les liens de la veille vers les fiches


MENTION_ADOPTION = "adoption déclarée"


def adoptions(racine: Path) -> list[str]:
    """Identifiants déclarés dans la section Adoptions du document désigné par le profil."""
    chemin = profil.charger(racine)["progression"]
    if chemin is None:
        return []
    f = racine / chemin
    if not f.exists():
        return []
    ids, dedans = [], False
    for ligne in f.read_text(encoding="utf-8").splitlines():
        if ligne.startswith("## "):
            dedans = ligne.strip() == "## Adoptions"
            continue
        if dedans and ligne.startswith("|"):
            cellule = ligne.strip("|").split("|")[0].strip().strip("`").strip()
            if cellule and not set(cellule) <= set("-: ") and cellule != "Id de l'entrée":
                ids.append(cellule)
    return ids


def appliquer_adoptions(entrees: dict[str, dict], ids: list[str], jour: str | None = None) -> list[str]:
    """Passe `statut_usage` à `utilise` pour les entrées adoptées (D67), avec une ligne d'historique ; idempotent."""
    jour = jour or date.today().isoformat()
    changees = []
    for k in ids:
        e = entrees.get(k)
        if e is None or e.get("statut_usage") == "utilise":
            continue
        e["statut_usage"] = "utilise"
        e["maj_le"] = jour
        e["historique"] = e.get("historique", []) + [{"date": jour, "changement": f"statut_usage : utilise ({MENTION_ADOPTION})"}]
        changees.append(k)
    return changees


def retirer_avis(entrees: dict[str, dict], demandes: dict, jour: str) -> int:
    """Dissocie les avis relus de leur ancien profil. La syntaxe et les faits de l'éditeur restent présents."""
    if not isinstance(demandes, dict):
        raise ValueError("un objet indexé par identifiant de fiche est requis")
    changements = 0
    for ident, demande in demandes.items():
        if ident not in entrees or not isinstance(demande, dict) or set(demande) != {"contexte_empreinte", "retirer"}:
            raise ValueError(f"{ident} : fiche, empreinte du commentaire et champs locaux à retirer requis")
        empreinte = demande["contexte_empreinte"]
        champs = demande["retirer"]
        if not isinstance(empreinte, str) or not re.fullmatch(r"[a-f0-9]{40}", empreinte):
            raise ValueError(f"{ident} : empreinte du commentaire invalide")
        if not isinstance(champs, list) or any(c not in ("exemple", "exemple_impossible", "description", "disponibilite") for c in champs):
            raise ValueError(f"{ident} : champ local inconnu")
        e = entrees[ident]
        if not e.get("contexte_empreinte") and not e.get("commentee") and not e.get("recommandation"):
            continue
        if e.get("contexte_empreinte") != empreinte:
            raise ValueError(f"{ident} : le profil du commentaire a changé")
        technique_valide = bool(e.get("commentee"))
        for champ in champs:
            if champ == "exemple":
                e.pop("exemple_origine", None)
            if champ == "exemple_impossible":
                e.pop(champ, None)
            else:
                e[champ] = None
        e.pop("provenance", None)
        e.update(commentee=False, statut_usage="inconnu", recommandation=None, impact_equipe=None,
                 contexte_empreinte=None, contexte_sections=None, maj_le=jour)
        e["historique"].append({"date": jour, "changement": "avis du profil précédent retiré", "technique_valide": technique_valide})
        changements += 1
    return changements


def extraire(racine: Path, docs: list[DocSource], surcharge: dict | None = None, avertissements: list | None = None,
             ecartees: list | None = None) -> tuple[list[EntreeExtraite], set[str], list[dict]]:
    """Rend (entrées, docs extraites avec succès, échecs). Une doc sans copie locale est ignorée.
    D108 : les entrées propres à un système exclu (`profil.yaml`) sont écartées après l'extraction, versées dans `ecartees`
    sous forme (système, entrée) ; absentes de l'extraction, elles sont retirées (`retiree`) par `fusionner`.
    Doc à pages : une page en échec est signalée à part et ne bloque pas les autres ; la doc n'est alors pas
    « extraite avec succès », donc rien n'est retiré. Les replis HTML vont dans `avertissements`."""
    entrees: list[EntreeExtraite] = []
    ok: set[str] = set()
    echecs: list[dict] = []
    for d in docs:
        fichiers = lire_cache(racine, d, surcharge)
        if not fichiers:
            echecs.append({"doc": d.id, "erreur": "aucune copie locale (lancer fetch.py --kb)"})
            continue
        try:
            extraites = EXTRACTEURS[d.extracteur](d, fichiers)
        except FormatInattendu as e:
            echecs.append({"doc": d.id, "erreur": f"FormatInattendu: {e}"})
            continue
        echecs_pages, replis_html = getattr(extraites, "echecs_pages", []), getattr(extraites, "replis_html", [])
        gardees, ecart = systemes.ecarter(extraites, extracteurs.systemes_exclus())
        if not gardees:
            echecs.append({"doc": d.id, "erreur": f"FormatInattendu: les {len(ecart)} entrées extraites sont toutes propres à un système exclu"})
            continue
        if ecartees is not None:
            ecartees.extend(ecart)
        entrees.extend(gardees)
        for chemin, err in echecs_pages:
            echecs.append({"doc": d.id, "page": chemin, "erreur": f"FormatInattendu: {err}"})
        if avertissements is not None:
            avertissements.extend({"doc": d.id, "page": c, "avertissement": "page servie en HTML, lue en repli"}
                                  for c in replis_html)
        if echecs_pages:
            continue  # une page en échec : ses entrées restent inchangées, aucune entrée n'est retirée
        if d.extracteur != "pages" or len(fichiers) == len(d.fichiers()):
            ok.add(d.id)  # une doc à pages partiellement récupérée ne retire rien
    return _dedoublonner(entrees), ok, echecs


def _dedoublonner(entrees: list[EntreeExtraite]) -> list[EntreeExtraite]:
    """Même identifiant deux fois : le second prend le groupe dans son identifiant ; s'il collisionne encore, il est ignoré."""
    from .modeles import slug
    vus: dict[str, EntreeExtraite] = {}
    res = []
    for e in entrees:
        if e.id in vus:
            if vus[e.id].usage == e.usage:
                continue
            e.id = f"{e.produit}-{e.categorie}-{slug((e.groupe or e.origine) + '-' + (e.cle or e.nom))}"
            if e.id in vus:
                continue
        vus[e.id] = e
        res.append(e)
    return res


LIGNE_AJOUT = "ajoutée à l'inventaire"


def date_ajout(entree: dict) -> str | None:
    """Date d'ajout d'une entrée : ligne « ajoutée à l'inventaire » de l'historique, à défaut la plus ancienne
    date de l'historique, à défaut None (jamais devinée). Miroir de `dateAjout` dans docs/assets/app.js."""
    historique = entree.get("historique") if isinstance(entree, dict) else None
    lignes = [l for l in historique if isinstance(l, dict) and isinstance(l.get("date"), str)
              and re.fullmatch(r"\d{4}-\d{2}-\d{2}", l["date"])] if isinstance(historique, list) else []
    ajout = sorted(l["date"] for l in lignes
                   if isinstance(l.get("changement"), str) and unicodedata.normalize("NFC", l["changement"]).strip() == LIGNE_AJOUT)
    return ajout[0] if ajout else (min(l["date"] for l in lignes) if lignes else None)


RECENT_JOURS = 30  # D99 : fenêtre du fichier léger des ajouts récents
RECENT_MAX = 150  # D99 : plafond d'entrées (≈ 35 Ko) ; au-delà, les plus anciennes sont coupées et `tronque` vaut true


def chemin_recent(racine: Path) -> Path:
    return racine / "docs" / "data" / "kb" / "recent.json"


def construire_recent(entrees: list[dict], jour: str | None = None) -> dict:
    """D99 : entrées non retirées ajoutées depuis RECENT_JOURS jours (aujourd'hui compris), date d'ajout décroissante,
    nom puis id à égalité, au plus RECENT_MAX. `total` = entrées de la fenêtre avant coupe ; `plus_ancienne` = date
    d'ajout la plus ancienne des entrées gardées (null si aucune)."""
    jour = jour or date.today().isoformat()
    seuil = (date.fromisoformat(jour) - timedelta(days=RECENT_JOURS)).isoformat()
    fenetre = []
    for e in entrees:
        d = date_ajout(e)
        if e.get("retiree") or not d or not seuil <= d <= jour:
            continue
        reco = e.get("recommandation") if e.get("commentee") else None
        verdict = reco.get("verdict") if isinstance(reco, dict) else None
        fenetre.append({"id": e["id"], "produit": e.get("produit"), "categorie": e.get("categorie"), "nom": e.get("nom"),
                        "usage": e.get("usage"), "usage_nature": e.get("usage_nature"), "exemple": e.get("exemple"),
                        "verdict": verdict, "date_ajout": d})
        if e.get("impact_equipe") is not None:
            fenetre[-1]["impact_equipe"] = e["impact_equipe"]
    fenetre.sort(key=lambda x: (str(x["nom"]), x["id"]))
    fenetre.sort(key=lambda x: x["date_ajout"], reverse=True)  # tri stable : nom puis id gardés à égalité de date
    gardees = fenetre[:RECENT_MAX]
    return {"genere_le": jour, "fenetre_jours": RECENT_JOURS, "total": len(fenetre), "tronque": len(fenetre) > len(gardees),
            "plus_ancienne": gardees[-1]["date_ajout"] if gardees else None, "entrees": gardees}


def _serialiser_leger(doc: dict) -> str:
    # une entrée par ligne : un diff git d'une mise à jour ne montre que les entrées changées
    entete = json.dumps({k: v for k, v in doc.items() if k != "entrees"}, ensure_ascii=False, separators=(",", ":"))[:-1]
    lignes = ",\n".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) for e in doc["entrees"])
    return f'{entete},"entrees":[\n{lignes}\n]}}\n' if lignes else f'{entete},"entrees":[]}}\n'


def _ecrire_fichier_leger(racine: Path, chemin: Path, doc: dict) -> None:
    # K3, règle identifiants-locaux : voie d'écriture unique ; une copie de `doc` est masquée, puis sérialisée et écrite
    identifiants.ecrire_json_masque(chemin, doc, racine=racine, serialiser=_serialiser_leger)


def _toutes_les_entrees(racine: Path) -> list[dict]:
    return [e for per in PRODUITS_PAR_PERIMETRE for e in charger(racine, per).values()]


def ecrire_recent(racine: Path, jour: str | None = None) -> dict:
    """Écrit docs/data/kb/recent.json depuis la base des deux périmètres telle qu'elle est sur disque."""
    doc = construire_recent(_toutes_les_entrees(racine), jour)
    _ecrire_fichier_leger(racine, chemin_recent(racine), doc)
    return doc


A_TESTER_MAX = 300  # D103 : plafond d'entrées (≈ 140 Ko) ; au-delà, les `utiliser` puis les plus anciennes sont coupées
A_TESTER_VERDICTS = ("tester", "utiliser")  # ordre d'affichage : `tester` d'abord


def chemin_a_tester(racine: Path) -> Path:
    return racine / "docs" / "data" / "kb" / "a-tester.json"


ESSAIS_FICHIER = "kb-essais.yaml"  # D119 : essais déclarés par les missions, lus à chaque écriture de a-tester.json
RE_PAR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$")  # identifiant de mission OPÉRER ou nom de session, sans espace


def lire_essais(racine: Path) -> dict[str, dict]:
    """D119 : {id: {date, par, rapport}} depuis kb-essais.yaml (liste de déclarations {date, id, par, rapport?}) ; le même id
    déclaré deux fois garde la déclaration la plus récente. Absent ou vide : {}. Mal formé : ValueError (valider.py le refuse)."""
    chemin = racine / ESSAIS_FICHIER
    if not chemin.exists():
        return {}
    try:
        decl = yaml.safe_load(chemin.read_text(encoding="utf-8"))
    except yaml.YAMLError as err:
        raise ValueError(f"{ESSAIS_FICHIER} : YAML invalide : {err}") from err
    if decl is None:
        return {}
    if not isinstance(decl, list):
        raise ValueError(f"{ESSAIS_FICHIER} : liste de déclarations {{date, id, par, rapport}} attendue")
    res: dict[str, dict] = {}
    for n, d in enumerate(decl, 1):
        ou = f"{ESSAIS_FICHIER} : déclaration {n}"
        if not isinstance(d, dict) or set(d) - {"date", "id", "par", "rapport"}:
            raise ValueError(f"{ou} : {{date, id, par, rapport}} attendu")
        jour = str(d.get("date", ""))  # safe_load accepte aussi les dates YAML non citées
        try:
            if date.fromisoformat(jour).isoformat() != jour:
                raise ValueError
        except ValueError as err:
            raise ValueError(f"{ou} : date AAAA-MM-JJ attendue") from err
        ident, par, rapport = d.get("id"), d.get("par"), d.get("rapport")
        if not isinstance(ident, str) or not re.fullmatch(r"[a-z0-9-]+", ident):
            raise ValueError(f"{ou} : id de fiche attendu")
        if not isinstance(par, str) or not RE_PAR.match(par):
            raise ValueError(f"{ou} : `par` (mission ou session, sans espace) attendu")
        if rapport is not None and (not isinstance(rapport, str) or not rapport.strip() or "\n" in rapport or len(rapport) > 200):
            raise ValueError(f"{ou} : `rapport` = chemin sur une ligne (200 car. au plus) ou absent")
        if ident not in res or jour >= res[ident]["date"]:
            res[ident] = {"date": jour, "par": par, "rapport": rapport}
    return res


def construire_a_tester(entrees: list[dict], jour: str | None = None, essais: dict[str, dict] | None = None,
                       debut_equipe: str | None = None) -> dict:
    """D103 : essais de la base pour l'onglet « À tester ». Entrées commentées non retirées au verdict `tester`, puis au
    verdict `utiliser` quand l'usage n'est pas déjà `utilise` (pas encore essayées) ; verdict `tester` d'abord, puis date
    d'ajout décroissante (inconnue en dernier), nom puis id ; au plus A_TESTER_MAX. `total` = entrées retenues avant coupe.
    D119 : `essai` = date de la déclaration de kb-essais.yaml pour cet id, sinon null ; ni mission ni rapport (D77 : aucun
    identifiant OPÉRER dans docs/data) ; la fiche n'en change pas."""
    jour = jour or date.today().isoformat()
    essais = essais or {}
    if debut_equipe is not None:
        essais = {ident: e for ident, e in essais.items() if e["date"] >= debut_equipe}
    retenues = []
    for e in entrees:
        reco = e.get("recommandation") if e.get("commentee") and not e.get("retiree") else None
        verdict = reco.get("verdict") if isinstance(reco, dict) else None
        if verdict not in A_TESTER_VERDICTS or (verdict == "utiliser" and e.get("statut_usage") == "utilise"):
            continue
        retenues.append({"id": e["id"], "produit": e.get("produit"), "categorie": e.get("categorie"), "nom": e.get("nom"),
                         "usage": e.get("usage"), "usage_nature": e.get("usage_nature"), "exemple": e.get("exemple"),
                         "verdict": verdict, "pourquoi": reco.get("pourquoi"), "date_ajout": date_ajout(e),
                         "essai": (essais.get(e["id"]) or {}).get("date")})
        if e.get("impact_equipe") is not None:
            retenues[-1]["impact_equipe"] = e["impact_equipe"]
    retenues.sort(key=lambda x: (str(x["nom"]), x["id"]))
    retenues.sort(key=lambda x: x["date_ajout"] or "", reverse=True)  # tri stable : nom puis id gardés à égalité de date
    retenues.sort(key=lambda x: A_TESTER_VERDICTS.index(x["verdict"]))
    gardees = retenues[:A_TESTER_MAX]
    doc = {"genere_le": jour, "total": len(retenues), "tronque": len(retenues) > len(gardees), "entrees": gardees}
    if debut_equipe is not None:
        doc["debut_equipe"] = debut_equipe
    return doc


def ecrire_a_tester(racine: Path, jour: str | None = None) -> dict:
    """Écrit docs/data/kb/a-tester.json depuis la base des deux périmètres telle qu'elle est sur disque."""
    entrees = _toutes_les_entrees(racine)
    try:
        essais = lire_essais(racine)
    except ValueError as err:  # une déclaration mal formée n'arrête pas le passage : valider.py la refuse en mission
        print(f"! {err} ; a-tester.json écrit sans les essais déclarés", file=sys.stderr)
        essais = {}
    inconnus = set(essais) - {e["id"] for e in entrees}
    if inconnus:
        print(f"! {ESSAIS_FICHIER} : id inconnus dans la base : {', '.join(sorted(inconnus))}", file=sys.stderr)
    doc = construire_a_tester(entrees, jour, essais, profil.debut_equipe(racine))
    _ecrire_fichier_leger(racine, chemin_a_tester(racine), doc)
    return doc


NOMS_CATEGORIES_USAGE = ("commandes", "parametres", "skills")  # D105 : catégories dont le premier mot de `usage` est aussi un nom
NOMS_MAX_MOTS, NOMS_MAX_CAR = 5, 80  # au-delà, ce n'est plus un nom qu'on met entre accents graves
NOMS_MIN_CAR = 2  # exclut les raccourcis d'une lettre (« a », « 0 »), trop banals pour devenir des liens


def chemin_noms(racine: Path) -> Path:
    return racine / "docs" / "data" / "kb" / "noms.json"


def normaliser_nom(s: str | None) -> str:
    """D105 : forme de comparaison d'un nom, identique à `normaliserNom` de docs/assets/app.js : NFKC, espaces réduits à
    un seul, minuscules."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s or "")).strip().lower()


def noms_de(e: dict) -> set[str]:
    """Les clés d'une entrée : son nom, et pour les commandes, skills et paramètres le premier mot de `usage` quand c'est
    une commande (« /add-dir ») ou une option (« --add-dir »)."""
    candidats = [e.get("nom")]
    if e.get("categorie") in NOMS_CATEGORIES_USAGE:
        mots = (e.get("usage") or "").split()
        if mots and mots[0][:1] in ("/", "-"):
            candidats.append(mots[0])
    cles = set()
    for c in candidats:
        n = normaliser_nom(c)
        if NOMS_MIN_CAR <= len(n) <= NOMS_MAX_CAR and len(n.split(" ")) <= NOMS_MAX_MOTS:
            cles.add(n)
    return cles


def construire_noms(entrees: list[dict]) -> dict[str, list[str]]:
    """D105 : {nom normalisé → [id]} des entrées non retirées. Plusieurs ids = nom ambigu (l'onglet renvoie alors à la
    recherche). Sans date ni horodatage : le fichier ne change que si un nom change."""
    index: dict[str, set[str]] = {}
    for e in entrees:
        if e.get("retiree") or not e.get("id"):
            continue
        for cle in noms_de(e):
            index.setdefault(cle, set()).add(e["id"])
    return {cle: sorted(index[cle]) for cle in sorted(index)}


def ecrire_noms(racine: Path) -> dict[str, list[str]]:
    """Écrit docs/data/kb/noms.json depuis la base des deux périmètres telle qu'elle est sur disque."""
    doc = construire_noms(_toutes_les_entrees(racine))
    # K3, règle identifiants-locaux : voie d'écriture unique (copie masquée, clés comprises, puis sérialisée)
    identifiants.ecrire_json_masque(chemin_noms(racine), doc, racine=racine, serialiser=_serialiser_noms)
    return doc


def _serialiser_noms(doc: dict) -> str:
    # une clé par ligne, triées (une clé masquée reprend sa place dans l'ordre)
    lignes = ",\n".join(f"{json.dumps(k, ensure_ascii=False)}:{json.dumps(v, ensure_ascii=False, separators=(',', ':'))}"
                         for k, v in sorted(doc.items()))
    return f"{{\n{lignes}\n}}\n" if lignes else "{}\n"


def nouvelle_entree(x: EntreeExtraite, jour: str) -> dict:
    return {
        "id": x.id, "produit": x.produit, "categorie": x.categorie, "nom": x.nom, "gabarit": gabarit_de(x.categorie),
        "description": None, "description_source": x.description_source, "usage": x.usage,
        "usage_nature": x.usage_nature, "exemple": None,
        "disponibilite": None, "statut_usage": "inconnu", "recommandation": None, "impact_equipe": None,
        "sources": [{"url": x.url, "libelle": x.libelle, "officielle": True}],
        "commentee": False, "contexte_empreinte": None, "contexte_sections": None, "retiree": False, "origine": x.origine, "groupe": x.groupe,
        "maj_le": jour, "historique": [{"date": jour, "changement": "ajoutée à l'inventaire"}],
    }


def _noter_source_modifiee(e: dict, jour: str, changement: str, avant, recommandait: bool) -> None:
    """D127 : la documentation a changé sous une fiche qui recommandait. L'historique garde l'ancienne valeur et la raison ;
    la provenance, fondée sur l'ancienne page, part dans `historique` aussi et la fiche redevient due au lot `provenance`."""
    h = {"date": jour, "changement": changement}
    if recommandait:
        h.update({"avant": avant, "raison": "modifié dans la documentation"})
    e["historique"] = e.get("historique", []) + [h]
    if recommandait and e.get(CHAMP_PROVENANCE):
        noter_correction(e, jour, "provenance", e.pop(CHAMP_PROVENANCE), "documentation modifiée : provenance à refaire")


def fusionner(existantes: dict[str, dict], extraites: list[EntreeExtraite], docs_ok: set[str],
              jour: str | None = None, docs_desactives: frozenset[str] | set[str] = frozenset()) -> tuple[dict[str, dict], dict]:
    jour = jour or date.today().isoformat()
    utilisateurs = identifiants.utilisateurs_locaux()

    def forme_publiee(valeur):
        return identifiants.masquer_valeur(valeur, utilisateurs, servi=True)

    def differe(avant, apres):
        return forme_publiee(avant) != forme_publiee(apres)

    res = {}
    for k, entree in existantes.items():
        ident = forme_publiee(k)
        res[ident] = dict(entree, id=ident)
    origines_ok = {forme_publiee(origine) for origine in docs_ok}
    origines_desactivees = {forme_publiee(origine) for origine in docs_desactives}
    modif = {"ajoutees": [], "usage_modifie": [], "description_source_modifiee": [], "retirees": [], "reapparues": []}
    presentes = set()
    for x in extraites:
        ident = forme_publiee(x.id)
        presentes.add(ident)
        e = res.get(ident)
        if e is None:
            e = nouvelle_entree(x, jour)
            e.update(id=ident, retiree=x.retiree)
            res[ident] = e
            modif["ajoutees"].append(ident)
            continue
        if e.get("retiree") and not x.retiree:
            e["retiree"] = False
            e["historique"] = e.get("historique", []) + [{"date": jour, "changement": "de nouveau dans la documentation"}]
            e["maj_le"] = jour
            modif["reapparues"].append(ident)
        recommandait = recommande(e)  # D127 : seules les fiches qui recommandent gardent l'ancienne valeur et la raison
        usage_avant = e.get("usage")
        if differe(usage_avant, x.usage):
            _noter_source_modifiee(e, jour, "usage modifié dans la documentation", usage_avant, recommandait)
            e["usage"] = x.usage
            e["commentee"] = False
            e["maj_le"] = jour
            modif["usage_modifie"].append(ident)
        description_avant = e.get("description_source")
        if differe(description_avant, x.description_source):  # D48
            _noter_source_modifiee(e, jour, "description d'origine modifiée dans la documentation", description_avant, recommandait)
            e["description_source"] = x.description_source
            e["commentee"] = False
            e["maj_le"] = jour
            modif["description_source_modifiee"].append(ident)
        e["usage_nature"] = x.usage_nature
        e["sources"] = [{"url": x.url, "libelle": x.libelle, "officielle": True}] + [
            s for s in e.get("sources", [])[1:] if differe(s.get("url"), x.url)]
        e["nom"], e["groupe"], e["origine"] = x.nom, x.groupe, x.origine
        if x.retiree and not e.get("retiree"):  # D118 : listée, mais dite retirée par la page
            e["retiree"] = True
            e["historique"] = e.get("historique", []) + [{"date": jour, "changement": "retirée dans la documentation"}]
            e["maj_le"] = jour
            modif["retirees"].append(ident)
    for k, e in res.items():
        if k not in presentes and forme_publiee(e.get("origine")) in origines_ok and not e.get("retiree"):
            e["retiree"] = True
            e["historique"] = e.get("historique", []) + [{"date": jour, "changement": "absente de la documentation"}]
            e["maj_le"] = jour
            modif["retirees"].append(k)
    for k, e in res.items():  # source passée `desactive` (ex. app de bureau, CLI seulement) : ses fiches sont retirées, jamais supprimées
        if forme_publiee(e.get("origine")) in origines_desactivees and not e.get("retiree"):
            e["retiree"] = True
            e["historique"] = e.get("historique", []) + [{"date": jour, "changement": "source désactivée (hors du périmètre suivi)"}]
            e["maj_le"] = jour
            modif["retirees"].append(k)
        impact = e.get("impact_equipe")
        if impact and (e.get("retiree") or not e.get("commentee")
                       or all(differe(impact["url"], s["url"]) for s in e["sources"])):
            e["impact_equipe"] = None
    return res, modif


def sujet_d71(entrees: dict[str, dict], modif: dict) -> list[str]:
    """D71, étape 2a : ids des entrées ajoutées ou modifiées (usage, description d'origine) dont le nom, l'usage ou la
    description d'origine touche au compte et aux quotas (mots-clés de `deltalib.sujet_d71`). Aucun jugement."""
    from ..sujet_d71 import correspond_base
    ids = []
    for cle in ("ajoutees", "usage_modifie", "description_source_modifiee"):
        for i in modif.get(cle, []):
            e = entrees.get(i) or {}
            if i not in ids and correspond_base(e.get("nom"), e.get("usage"), e.get("description_source")):
                ids.append(i)
    return sorted(ids)


SEUIL_AJOUTS_PAR_LIGNE = 30  # étape 2c : au-delà, fetch.py n'imprime qu'un décompte par catégorie


def ajouts_par_categorie(ids: list[str], entrees: dict[str, dict]) -> dict[str, int]:
    """Nombre d'ajouts par catégorie de la base (champ `categorie` de l'entrée), du plus fourni au moins fourni."""
    n: dict[str, int] = {}
    for i in ids:
        cat = (entrees.get(i) or {}).get("categorie") or "autre"
        n[cat] = n.get(cat, 0) + 1
    return dict(sorted(n.items(), key=lambda kv: (-kv[1], kv[0])))


def ajouts_a_citer(modif: dict, deja_cites: list[str], base_existante: bool) -> list[str]:
    """Étape 2c : ids des entrées ajoutées à la base (réglages, commandes, raccourcis, etc.) à citer chacun en une ligne
    dans la veille du jour, sans jugement. Hors `sujet_d71` (déjà cités avec l'impact de D71) ; vide quand la base n'existait
    pas encore : la création initiale de l'inventaire n'est pas une nouveauté."""
    if not base_existante:
        return []
    return sorted(i for i in modif.get("ajoutees", []) if i not in deja_cites)


def resume_ecartees(ecartees: list, gardees: int, premieres: int = 10) -> dict:
    """D108 : compte avant/après et par système des entrées écartées d'un périmètre, avec les premières pour juger les faux positifs."""
    par_systeme: dict[str, int] = {}
    for s, _ in ecartees:
        par_systeme[s] = par_systeme.get(s, 0) + 1
    return {"avant": gardees + len(ecartees), "apres": gardees, "par_systeme": par_systeme,
            "premieres": [{"systeme": s, "id": e.id} for s, e in ecartees[:premieres]]}


def ids_docs_desactivees(racine: Path, perimetre: str) -> set[str]:
    """Identifiants des documentations du périmètre au statut `desactive` dans sources.yaml (absent ou illisible : aucune)."""
    from .documentation import ErreurDocumentation, charger_documentation
    try:
        return {d.id for d in charger_documentation(racine / "sources.yaml") if d.perimetre == perimetre and d.statut == "desactive"}
    except (ErreurDocumentation, OSError):
        return set()


def mettre_a_jour(racine: Path, perimetre: str, docs: list[DocSource], ecrire_fichiers: bool = True,
                  surcharge: dict | None = None) -> dict:
    docs = [d for d in docs if d.perimetre == perimetre and d.active]
    desactivees = ids_docs_desactivees(racine, perimetre)
    avertissements: list[dict] = []
    ecartees: list = []
    extraites, ok, echecs = extraire(racine, docs, surcharge, avertissements, ecartees)
    existantes = charger(racine, perimetre)
    entrees, modif = fusionner(existantes, extraites, ok, docs_desactives=desactivees)
    if ecrire_fichiers:
        ecrire(racine, perimetre, entrees)
    d71 = sujet_d71(entrees, modif)
    ajouts = ajouts_a_citer(modif, d71, bool(existantes))
    return {"perimetre": perimetre, "genere_le": maintenant_iso(), "docs_extraites": sorted(ok), "echecs": echecs,
            "avertissements": avertissements, "systemes_ecartes": resume_ecartees(ecartees, len(extraites)),
            "sujet_d71": d71, "ajouts_a_citer": ajouts,
            "ajouts_par_categorie": ajouts_par_categorie(ajouts, entrees),
            "total": len(entrees), "a_commenter": sorted(k for k, e in entrees.items() if not e.get("commentee") and not e.get("retiree")),
            **modif}


# ----------------------------------------------------------------------------------------------- lots et commentaires

ORDRE_LOTS = ("commandes", "fonctionnalites", "skills", "plugins", "mcp", "raccourcis", "parametres")  # D51
QUARTS = ("parametres",)  # D50 : paramètres coupés en quarts
GROUPES = {"openai": {("skills", "plugins", "mcp"): "skills+plugins+mcp"}}  # D50 : lots regroupés


PERIMEES_MAX = 10  # D64-bis (amendée le 29/09/2026) : réévaluations prioritaires par lancement, en plus des lots
# Lot `perimees` : passer à True pour le suspendre (il l'a été du 24/09 jusqu'à la livraison de D64-bis).
PERIMEES_SUSPENDU = False


def lire_demandes(racine: Path) -> list[dict]:
    """D78 : demandes validées du YAML, dans l'ordre, avec `ids` sans doublon ; [] si absent ou vide."""
    chemin = racine / "kb-rejugements.yaml"
    if not chemin.exists():
        return []
    try:
        demandes = yaml.safe_load(chemin.read_text(encoding="utf-8"))
    except yaml.YAMLError as err:
        raise ValueError(f"kb-rejugements.yaml : YAML invalide : {err}") from err
    if demandes is None:
        return []
    if not isinstance(demandes, list):
        raise ValueError("kb-rejugements.yaml : liste de demandes {date, motif, ids} attendue")
    res = []
    for n, demande in enumerate(demandes, 1):
        ou = f"kb-rejugements.yaml : demande {n}"
        if not isinstance(demande, dict):
            raise ValueError(f"{ou} : {{date, motif, ids}} attendu")
        jour = str(demande.get("date", ""))  # safe_load accepte aussi les dates YAML non citées
        try:
            if date.fromisoformat(jour).isoformat() != jour:
                raise ValueError
        except ValueError as err:
            raise ValueError(f"{ou} : date AAAA-MM-JJ attendue") from err
        motif, ids = demande.get("motif"), demande.get("ids")
        if not isinstance(motif, str) or not motif.strip() or "\n" in motif or "\r" in motif:
            raise ValueError(f"{ou} : motif non vide sur une ligne attendu")
        if not isinstance(ids, list) or not all(isinstance(k, str) and k.strip() for k in ids):
            raise ValueError(f"{ou} : liste d'ids attendue")
        plafond = demande.get("plafond", PERIMEES_MAX)
        if type(plafond) is not int or not 10 <= plafond <= 50:
            raise ValueError(f"{ou} : plafond entier de 10 à 50 attendu")
        res.append({"date": jour, "motif": motif.strip(), "plafond": plafond, "ids": list(dict.fromkeys(ids))})
    return res


def _indexer_demandes(demandes: list[dict], connus: set[str]) -> tuple[dict[str, list[dict]], set[str]]:
    res, inconnus = {}, set()
    for demande in demandes:
        for k in demande["ids"]:
            if k not in connus:
                inconnus.add(k)
            else:
                res.setdefault(k, []).append({"date": demande["date"], "motif": demande["motif"], "plafond": demande["plafond"]})
    return res, inconnus


def _ids_connus(racine: Path) -> set[str]:
    return {k for per in PRODUITS_PAR_PERIMETRE for k in charger(racine, per)}


def charger_rejugements(racine: Path) -> dict[str, list[dict]]:
    """D78 : demandes par id, tous périmètres confondus ; un id inconnu est seulement signalé.
    Toutes les demandes sont conservées pour éteindre leurs plafonds indépendamment."""
    demandes = lire_demandes(racine)
    if not demandes:
        return {}
    res, inconnus = _indexer_demandes(demandes, _ids_connus(racine))
    if inconnus:
        print(f"! kb-rejugements.yaml : id inconnus dans la base : {', '.join(sorted(inconnus))}", file=sys.stderr)
    return res


def _perimetre_du_prefixe(ident: str) -> str | None:
    return next((per for per, prods in PRODUITS_PAR_PERIMETRE.items() if any(ident.startswith(f"{p}-") for p in prods)), None)


def suivi_rejugements(racine: Path, perimetres: list[str], courantes: dict[str, str],
                      deprecies_: set[str] = frozenset()) -> dict:
    """Vue de suivi D78, lecture seule : par périmètre, le plafond effectif, les fiches dues (toutes catégories)
    et une estimation du nombre de passages ; par demande, ids listés, dus, recommentés et inconnus.
    Un id inconnu de toutes les bases est rattaché au périmètre de son préfixe produit, sinon à tous."""
    demandes = lire_demandes(racine)
    bases = {per: charger(racine, per) for per in PRODUITS_PAR_PERIMETRE}
    tous = {k for b in bases.values() for k in b}
    rejugements, _ = _indexer_demandes(demandes, tous)
    sortie = {}
    for per in perimetres:
        entrees = bases[per]
        plafond = plafond_perimees(entrees, rejugements)
        dus_total = len(perimees_detail(entrees, courantes, deprecies_, maximum=None, rejugements=rejugements))
        lignes = []
        for d in demandes:
            listes = [k for k in d["ids"] if k in entrees]
            dus = [k for k in listes if motif_rejugement(entrees[k], {k: [d]}) is not None]
            recommentes = [k for k in listes if k not in dus and entrees[k].get("commentee") and not entrees[k].get("retiree")]
            inconnus = [k for k in d["ids"] if k not in tous and _perimetre_du_prefixe(k) in (None, per)]
            lignes.append({"date": d["date"], "motif": d["motif"], "plafond": d["plafond"], "active": bool(dus),
                           "ids_listes": listes, "ids_dus": dus, "ids_recommentes": recommentes, "ids_inconnus": inconnus})
        sortie[per] = {"plafond_effectif": plafond, "dus_total_perimees": dus_total,
                       "passages_restants_estimes": -(-dus_total // plafond), "estimation": True, "demandes": lignes}
    return sortie


def motif_rejugement(e: dict, rejugements: dict | None) -> str | None:
    """D78 : seule la date du dernier commentaire éteint la demande, jamais `maj_le` (adoption, source…)."""
    # À date égale, la dernière demande du YAML prévaut pour le motif.
    demande = max(reversed((rejugements or {}).get(e.get("id"), [])), key=lambda d: d["date"], default=None)
    if not demande or not e.get("commentee") or e.get("retiree"):
        return None
    dernier = max((h["date"] for h in e.get("historique", [])
                   if h.get("changement") in ("commentée", "commentaire révisé", "réévaluée")), default="")
    if dernier < demande["date"]:
        return f"rejugement demandé ({demande['motif']})"
    return None


def plafond_perimees(entrees: dict[str, dict], rejugements: dict | None = None) -> int:
    """Plafond D78 des demandes encore dues dans le périmètre, même si la section est aussi périmée."""
    plafond = PERIMEES_MAX
    for k, e in entrees.items():
        for demande in (rejugements or {}).get(k, []):
            if motif_rejugement(e, {k: [demande]}) is not None:
                plafond = max(plafond, demande.get("plafond", PERIMEES_MAX))
    return plafond


def adoptee_non_revue(e: dict) -> bool:
    """D67 : adoption déclarée (statut_usage `utilise`) sur un verdict `ignorer`, sans commentaire postérieur."""
    if e.get("statut_usage") != "utilise" or (e.get("recommandation") or {}).get("verdict") != "ignorer":
        return False
    for h in reversed(e.get("historique") or []):
        if MENTION_ADOPTION in str(h.get("changement", "")):
            return True
        if h.get("changement") in ("commentée", "commentaire révisé", "réévaluée"):
            return False
    return False


def classer(e: dict, courantes: dict[str, str], deprecies_: set[str] = frozenset(),
            rejugements: dict | None = None) -> tuple[str, str] | None:
    """(catégorie a|adoption|rejugement, motif du journal) si l'entrée est à réévaluer, sinon None.
    a) section citée modifiée, disparue ou dépréciée ; adoption) `ignorer` adopté par le propriétaire de l'instance (D67) ; demande D78.
    Une entrée antérieure à D64 (null) ou sans section citée ({}) n'est jamais reprise pour un changement de CONTEXTE."""
    if not e.get("commentee") or e.get("retiree"):
        return None
    cs = e.get("contexte_sections")
    touchees = sections_perimees(cs, courantes, deprecies_) if cs else []
    if touchees:
        return "a", f"section:{touchees[0]}"
    if adoptee_non_revue(e):
        return "adoption", "adoption"
    motif = motif_rejugement(e, rejugements)
    if motif:
        return "rejugement", motif
    return None


def perimees_detail(entrees: dict[str, dict], courantes: dict[str, str], deprecies_: set[str] = frozenset(),
                    maximum: int | None | Literal["auto"] = "auto", *, rejugements: dict | None = None) -> list[dict]:
    """D64-bis et D78 : lot `perimees`, ordonné `utiliser`, `tester`, adoption, puis `ignorer`
    (une adoption déclarée par le propriétaire de l'instance est le signal le plus fiable) ; plafond effectif par défaut,
    `maximum=None` pour compter toutes les entrées dues."""
    if maximum == "auto":
        maximum = plafond_perimees(entrees, rejugements)
    rang = {"utiliser": 0, "tester": 1, "ignorer": 2}
    res = []
    for k, e in entrees.items():
        if courantes:
            c = classer(e, courantes, deprecies_, rejugements)
        else:  # sans CONTEXTE, D64-bis reste inactif ; une demande explicite D78 reste exploitable
            motif = motif_rejugement(e, rejugements)
            c = ("rejugement", motif) if motif else None
        if c:
            res.append({"id": k, "categorie": c[0], "motif": c[1]})
    def cle(x):
        if x["categorie"] == "adoption":
            return (2, 0, x["id"])
        v = rang.get((entrees[x["id"]].get("recommandation") or {}).get("verdict"), 3)
        return (v if v < 2 else v + 1, 0, x["id"])
    res.sort(key=cle)
    return res if maximum is None else res[:maximum]


def perimees(entrees: dict[str, dict], courantes: dict[str, str] | None, deprecies_: set[str] = frozenset(),
             maximum: int | None | Literal["auto"] = "auto", *, rejugements: dict | None = None) -> list[str]:
    return [x["id"] for x in perimees_detail(entrees, courantes or {}, deprecies_, maximum, rejugements=rejugements)]


# D127 : provenance et caducité des fiches qui recommandent (verdict `utiliser` ou `tester`). Les fiches `ignorer` n'en portent pas.
VERDICTS_RECOMMANDANTS = ("utiliser", "tester")
CHAMP_PROVENANCE = "provenance"
CHAMPS_PROVENANCE_SEULE = {CHAMP_PROVENANCE, "raison_correction"}
PROVENANCE_MAX = 25  # D127 : fiches à reprendre par lancement, en plus de `perimees`, `exemples` et des lots ordinaires
AFFIRMATIONS_MAX = 8
CHAMPS_AFFIRMATION = {"affirmation", "source", "releve_le", "caduc_si", "revoir_le"}
LONGUEUR_AFFIRMATION, LONGUEUR_CADUC, LONGUEUR_RAISON = 300, 200, 200
RE_SOURCE_CONTEXTE = re.compile(r"contexte:([a-z0-9][a-z0-9._-]*)")
RE_SOURCE_ESSAI = re.compile(r"essai:([a-z0-9-]+)")


def recommande(e: dict) -> bool:
    """D127 : fiche commentée dont le verdict recommande quelque chose (`utiliser` ou `tester`)."""
    return bool(e.get("commentee")) and (e.get("recommandation") or {}).get("verdict") in VERDICTS_RECOMMANDANTS


def provenance_due(e: dict) -> bool:
    """D127 : fiche qui recommande, non retirée, sans provenance."""
    return recommande(e) and not e.get("retiree") and not e.get(CHAMP_PROVENANCE)


def provenance_detail(entrees: dict[str, dict], maximum: int | None | Literal["auto"] = "auto") -> list[str]:
    """D127 : lot `provenance`. Fiches dues, `utiliser` avant `tester`, puis catégorie dans l'ordre de ORDRE_LOTS, puis identifiant.
    Plafond PROVENANCE_MAX par défaut, `maximum=None` pour compter toutes les fiches dues."""
    if maximum == "auto":
        maximum = PROVENANCE_MAX
    rang = {v: n for n, v in enumerate(VERDICTS_RECOMMANDANTS)}
    dues = [k for k, e in entrees.items() if provenance_due(e)]
    dues.sort(key=lambda k: (rang[entrees[k]["recommandation"]["verdict"]],
                             ORDRE_LOTS.index(entrees[k]["categorie"]) if entrees[k]["categorie"] in ORDRE_LOTS else 99, k))
    return dues if maximum is None else dues[:maximum]


def _date_iso(v) -> bool:
    try:
        return isinstance(v, str) and date.fromisoformat(v).isoformat() == v
    except ValueError:
        return False


def verifier_provenance(prov, sections: set[str] | None, jour: str | None = None, essais: set[str] | None = None) -> str | None:
    """D127 : message d'erreur, ou None si `provenance` est valide. Liste de 1 à AFFIRMATIONS_MAX affirmations
    {affirmation, source, releve_le, caduc_si, revoir_le?} :
    - `source` : URL http(s) de la documentation, `contexte:<ctx-id>` (section de CONTEXTE.md citée par la fiche, `sections`),
      ou `essai:<id>` (essai déclaré dans kb-essais.yaml, `essais` quand il est connu) ;
    - `releve_le` : jour où la source a été lue, jamais après `jour` quand il est fourni ;
    - `caduc_si` : ce qui rendrait l'affirmation fausse ou périmée ; `revoir_le` : jour facultatif de revérification."""
    if not isinstance(prov, list) or not 1 <= len(prov) <= AFFIRMATIONS_MAX:
        return f"`provenance` : liste de 1 à {AFFIRMATIONS_MAX} affirmations {{affirmation, source, releve_le, caduc_si}} (D127)"
    for n, a in enumerate(prov, 1):
        ou = f"`provenance` affirmation {n}"
        if not isinstance(a, dict) or not {"affirmation", "source", "releve_le", "caduc_si"} <= set(a) or set(a) - CHAMPS_AFFIRMATION:
            return f"{ou} : {{affirmation, source, releve_le, caduc_si, revoir_le?}} attendu"
        for champ, maxi in (("affirmation", LONGUEUR_AFFIRMATION), ("caduc_si", LONGUEUR_CADUC)):
            v = a[champ]
            if not isinstance(v, str) or not v.strip() or len(v.strip()) > maxi:
                return f"{ou} : `{champ}` en texte non vide de {maxi} caractères au plus"
        src = a["source"]
        if not isinstance(src, str):
            return f"{ou} : `source` en texte"
        if src.startswith(("http://", "https://")):
            if " " in src:
                return f"{ou} : `source` URL sans espace"
        elif (m := RE_SOURCE_CONTEXTE.fullmatch(src)):
            if sections is None or m.group(1) not in sections:
                return f"{ou} : `source` {src} : section non citée par `contexte_sections` de la fiche"
        elif (m := RE_SOURCE_ESSAI.fullmatch(src)):
            if essais is not None and m.group(1) not in essais:
                return f"{ou} : `source` {src} : essai absent de {ESSAIS_FICHIER}"
        else:
            return f"{ou} : `source` = URL http(s), `contexte:<ctx-id>` ou `essai:<id>` ({src!r})"
        if not _date_iso(a["releve_le"]):
            return f"{ou} : `releve_le` doit être AAAA-MM-JJ"
        if jour and a["releve_le"] > jour:
            return f"{ou} : `releve_le` {a['releve_le']} postérieur au {jour} (jour de lecture de la source, jamais deviné)"
        if "revoir_le" in a and not (_date_iso(a["revoir_le"]) and a["revoir_le"] > a["releve_le"]):
            return f"{ou} : `revoir_le` doit être une date AAAA-MM-JJ postérieure à `releve_le`"
    return None


def revoir_echu(prov, jour: str) -> bool:
    """D127 : vrai quand une affirmation porte un `revoir_le` atteint (avertissement de valider.py)."""
    return isinstance(prov, list) and any(isinstance(a, dict) and isinstance(a.get("revoir_le"), str) and a["revoir_le"] <= jour
                                          for a in prov)


def noter_correction(e: dict, jour: str, champ: str, avant, raison: str) -> None:
    """D127 : historique des corrections d'une fiche qui recommande : l'ancienne valeur et la raison restent lisibles dans
    `historique` ({date, changement, avant, raison}). L'ancienne valeur, écrite avant les gardes d'`appliquer_commentaires`,
    est recopiée avec ses dossiers personnels ramenés à `~` et ses noms de machine à `session-…` : la base est publiée."""
    avant = reduire_noms_de_machine(reduire_chemins_personnels(avant), nom_instance())
    e["historique"] = e.get("historique", []) + [
        {"date": jour, "changement": f"{champ} corrigée", "avant": avant, "raison": raison}]


EXEMPLES_MAX = 50  # D91 : exemples à produire par lancement, en plus de `perimees` et des lots ordinaires
EXEMPLES_CATEGORIES = ("commandes", "fonctionnalites", "skills", "mcp", "parametres")  # ordre de traitement du lot `exemples`
EXEMPLES_VERDICTS_PARAMETRES = ("utiliser", "tester")  # D113 : un paramètre n'a d'exemple que s'il vaut l'essai
ORIGINES_EXEMPLE = ("source", "compose")
CHAMPS_EXEMPLE = {"exemple", "exemple_origine"}
CHAMP_IMPOSSIBLE = "exemple_impossible"  # D116 : raison courte pour laquelle aucun exemple honnête n'est possible
RAISON_IMPOSSIBLE_MAX = 160


# D113 : un paramètre a un exemple seulement quand son nom est une clé du fichier de réglage (`settings.json` de Claude Code en
# JSON, `config.toml` de Codex en TOML) : ni option de ligne de commande (`--add-dir`), ni variable d'environnement
# (`CLAUDE_CODE_…`), ni nom en plusieurs mots (`Hook SubagentStop`, `Réglages : Appearance`).
_RE_CLE_REGLAGE = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*(?:\.(?:[A-Za-z0-9_-]+|<[A-Za-z0-9_-]+>))*")
FORMAT_REGLAGE = {"claude-code": "json", "claude": "json", "codex": "toml", "chatgpt": "toml"}
FICHIER_REGLAGE = {"json": "settings.json", "toml": "config.toml"}


def cle_de_reglage(e: dict) -> list[str] | None:
    """D113 : chemin de la clé de réglage que désigne le nom de l'entrée (`attribution.sessionUrl` donne
    [`attribution`, `sessionUrl`] ; un segment `<name>` est libre), ou None si le paramètre n'est pas une clé de fichier."""
    nom = str(e.get("nom") or "").strip()
    if e.get("categorie") != "parametres" or e.get("produit") not in FORMAT_REGLAGE or not _RE_CLE_REGLAGE.fullmatch(nom):
        return None
    if re.fullmatch(r"[A-Z][A-Z0-9_]+", nom):  # variable d'environnement
        return None
    return nom.split(".")


def sans_exemple(e: dict) -> bool:
    """D91 : entrée commentée, de syntaxe, de l'une des catégories du lot `exemples`, sans exemple ; une entrée dont
    `usage_nature` est `etapes` n'a jamais d'exemple et n'est donc jamais due. D113 : un paramètre n'est dû que si c'est
    une clé de fichier de réglage (`cle_de_reglage`) au verdict `utiliser` ou `tester`. D116 : une entrée qui porte
    `exemple_impossible` n'est plus due."""
    if str(e.get(CHAMP_IMPOSSIBLE) or "").strip():
        return False
    if not (bool(e.get("commentee")) and not e.get("retiree") and e.get("categorie") in EXEMPLES_CATEGORIES
            and e.get("usage_nature") == "syntaxe" and not str(e.get("exemple") or "").strip()):
        return False
    if e["categorie"] == "parametres":
        return cle_de_reglage(e) is not None and (e.get("recommandation") or {}).get("verdict") in EXEMPLES_VERDICTS_PARAMETRES
    return True


def exemples_detail(entrees: dict[str, dict], maximum: int | None | Literal["auto"] = "auto") -> list[str]:
    """D91 : lot `exemples`. Catégories dans l'ordre de EXEMPLES_CATEGORIES, puis dans chacune les verdicts `utiliser`,
    `tester`, `ignorer` (une entrée sans verdict en dernier), puis l'identifiant. Plafond EXEMPLES_MAX par défaut,
    `maximum=None` pour compter toutes les entrées dues."""
    if maximum == "auto":
        maximum = EXEMPLES_MAX
    rang = {"utiliser": 0, "tester": 1, "ignorer": 2}
    dues = [k for k, e in entrees.items() if sans_exemple(e)]
    dues.sort(key=lambda k: (EXEMPLES_CATEGORIES.index(entrees[k]["categorie"]),
                             rang.get((entrees[k].get("recommandation") or {}).get("verdict"), 3), k))
    return dues if maximum is None else dues[:maximum]


def options_hors_source(exemple: str, e: dict) -> list[str]:
    """D91 : options longues (`--option`) d'un exemple composé qui ne figurent ni dans `usage` ni dans `description_source`."""
    source = f"{e.get('usage') or ''}\n{e.get('description_source') or ''}"
    return sorted({o for o in re.findall(r"(?<![\w-])--[A-Za-z][\w-]*", exemple) if o not in source})


RE_ARGUMENT_OBLIGATOIRE = re.compile(r"<[^<>\s]+>(?:\.\.\.)?")
RE_MOT_LITTERAL = re.compile(r"[^-\[<{(|\s][^\s]*")
RE_PROJET_CHEMIN = re.compile(r"(?:~|/home/[^/\s]+)/projets/([A-Za-z0-9][\w.-]*)")


def arguments_obligatoires(usage) -> tuple[list[str], list[str]]:
    """D113 : (mots littéraux, arguments obligatoires `<…>`) en tête de la première ligne de `usage` :
    `codex apply <TASK_ID>` donne ([codex, apply], [<TASK_ID>]). Seuls les arguments qui suivent directement la commande
    comptent ; `[…]`, les options et leurs valeurs (`-p <prompt>`) sont facultatifs ou conditionnels et ne sont pas contrôlés."""
    lignes = str(usage or "").strip().splitlines()
    mots, obligatoires = [], []
    for t in (lignes[0].split() if lignes else []):
        if not obligatoires and RE_MOT_LITTERAL.fullmatch(t):
            mots.append(t)
        elif RE_ARGUMENT_OBLIGATOIRE.fullmatch(t):
            obligatoires.append(t.removesuffix("..."))
        else:
            break
    return mots, obligatoires


def _jetons_commande(exemple: str) -> list[str]:
    try:
        return shlex.split(exemple)
    except ValueError:
        return exemple.split()


def argument_non_rempli(exemple: str, usage) -> str | None:
    """D113 : message si `usage` exige un argument `<…>` que l'exemple ne remplit pas (`codex apply <TASK_ID>` et l'exemple
    `codex apply`), ou s'il laisse le gabarit tel quel ; sinon None. Un exemple où le mot de commande n'apparaît pas n'est pas jugé."""
    mots, obligatoires = arguments_obligatoires(usage)
    if not obligatoires:
        return None
    laisses = [o for o in obligatoires if o in exemple]
    if laisses:
        return f"exemple : l'argument {', '.join(laisses)} de `usage` est laissé en gabarit, donne une valeur réelle ou `exemple: null`"
    jetons = _jetons_commande(exemple)
    for i in range(len(jetons) - len(mots) + 1):
        if jetons[i:i + len(mots)] == mots:
            suite = []
            for t in jetons[i + len(mots):]:
                if t in ("&&", "||", ";", "|"):
                    break
                suite.append(t)
            if len([t for t in suite if not t.startswith("-")]) < len(obligatoires):
                return (f"exemple : `usage` exige {' '.join(obligatoires)} et l'exemple ne le remplit pas "
                        "(une valeur réelle, ou `exemple: null` faute d'une valeur honnête)")
            return None
    return None


def projet_hors_recommandation(exemple: str, e: dict) -> str | None:
    """D113 : message si un exemple composé cite un chemin `~/projets/<x>` alors que la recommandation (ou la description)
    cite d'autres chemins `~/projets/<y>` et jamais `<x>` ; sinon None. Le projet nommé doit être celui de l'outil cité."""
    cites = {p.rstrip(".-") for p in RE_PROJET_CHEMIN.findall(exemple) if not p.startswith(".")}
    texte = f"{(e.get('recommandation') or {}).get('pourquoi') or ''}\n{e.get('description') or ''}"
    nommes = {p.rstrip(".-") for p in RE_PROJET_CHEMIN.findall(texte) if not p.startswith(".")}
    if cites and nommes and not cites & nommes:
        return (f"exemple composé : le chemin {', '.join(sorted(cites))} n'est pas celui du projet nommé par la recommandation "
                f"({', '.join(sorted(nommes))})")
    return None


def _feuilles(v):
    if isinstance(v, dict):
        for x in v.values():
            yield from _feuilles(x)
    elif isinstance(v, list):
        for x in v:
            yield from _feuilles(x)
    else:
        yield v


def verifier_reglage(e: dict, exemple: str) -> str | None:
    """D113 : forme de l'exemple d'un paramètre. Un extrait minimal du fichier de réglage, analysable (JSON pour Claude Code,
    TOML pour Codex), dont le chemin de clés est celui du nom de l'entrée et ne porte rien d'autre ; une valeur est un booléen,
    un nombre ou une chaîne citée par `usage` ou `description_source`, jamais inventée."""
    cle = cle_de_reglage(e)
    if cle is None:
        return "pas d'exemple pour ce paramètre : ce n'est pas une clé de `settings.json` ni de `config.toml` (exemple: null)"
    fmt = FORMAT_REGLAGE[e["produit"]]
    try:
        doc = json.loads(exemple) if fmt == "json" else tomllib.loads(exemple)
    except (ValueError, tomllib.TOMLDecodeError) as err:
        return f"exemple : {FICHIER_REGLAGE[fmt]} illisible en {fmt.upper()} : {err}"
    noeud = doc
    for i, seg in enumerate(cle):
        if not isinstance(noeud, dict):
            return f"exemple : la clé `{'.'.join(cle)}` est absente de l'extrait de {FICHIER_REGLAGE[fmt]}"
        if i < len(cle) - 1 and len(noeud) != 1:
            return f"exemple : extrait non minimal, `{seg}` doit être la seule clé de son niveau"
        if re.fullmatch(r"<[^<>]+>", seg):
            if len(noeud) != 1:
                return f"exemple : un seul nom pour le segment `{seg}`"
            noeud = next(iter(noeud.values()))
        elif seg in noeud:
            noeud = noeud[seg]
        else:
            return f"exemple : la clé `{'.'.join(cle)}` est absente de l'extrait de {FICHIER_REGLAGE[fmt]}"
    source = f"{e.get('usage') or ''}\n{e.get('description_source') or ''}"
    for v in _feuilles(noeud):
        if isinstance(v, bool) or (isinstance(v, (int, float)) and not isinstance(v, bool)):
            continue
        if isinstance(v, str) and v and v in source:
            continue
        return f"exemple : valeur {v!r} ni booléenne, ni numérique, ni citée par `usage` ou `description_source` (valeur inventée)"
    return None


def verifier_exemple(e: dict, exemple, origine, exclure_systemes: list[str] | None = None) -> str | None:
    """D91 : message d'erreur si (exemple, exemple_origine) viole la règle de provenance pour l'entrée `e`, sinon None.
    D113 : refuse aussi un exemple quand la `disponibilite` de la fiche exclut tous les systèmes du profil
    (`exclure_systemes`), quand `usage` exige un argument `<…>` que l'exemple ne remplit pas, quand un paramètre n'a pas la
    forme d'un extrait du fichier de réglage, et quand un exemple composé cite le chemin d'un autre projet que celui nommé."""
    if exemple is None or (isinstance(exemple, str) and not exemple.strip()):
        return "`exemple_origine` sans `exemple`" if origine is not None else None
    if not isinstance(exemple, str):
        return "`exemple` doit être un texte ou null"
    if e.get("usage_nature") != "syntaxe":
        return "pas d'exemple pour une entrée dont `usage_nature` est `etapes` (exemple: null)"
    if origine not in ORIGINES_EXEMPLE:
        return f"`exemple_origine` attendu avec un exemple : {' ou '.join(ORIGINES_EXEMPLE)}"
    if exclure_systemes and systemes.disponibilite_exclue(e.get("disponibilite"), exclure_systemes):
        return (f"la disponibilité de la fiche ({e.get('disponibilite')}) exclut tous les systèmes du profil : "
                "pas d'exemple (exemple: null)")
    if e.get("categorie") == "parametres":
        if (message := verifier_reglage(e, exemple)):
            return message
    elif (message := argument_non_rempli(exemple, e.get("usage"))):
        return message
    if origine == "compose":
        hors = options_hors_source(exemple, e)
        if hors:
            return f"exemple composé : option(s) absente(s) de `usage` et de la source : {', '.join(hors)}"
        if (message := projet_hors_recommandation(exemple, e)):
            return message
    return None


def vue_apres_commentaire(e: dict, c: dict) -> dict:
    """D113 : l'entrée telle qu'elle sera après le commentaire `c` (description, recommandation, disponibilité), pour les
    contrôles de l'exemple qui lisent ces champs."""
    v = dict(e)
    for k in ("description", "disponibilite"):
        if k in c:
            v[k] = c[k]
    if isinstance(c.get("recommandation"), dict):
        v["recommandation"] = c["recommandation"]
    return v


def lots(entrees: dict[str, dict], perimetre: str) -> list[dict]:
    """Lots D46, D50, D51 : par valeur décroissante ; paramètres en quarts ; catégorie complète coupée en deux
    au-delà du seuil de son gabarit ; skills, plugins et MCP regroupés pour openai."""
    res = []
    groupes = GROUPES.get(perimetre, {})
    deja: set[str] = set()
    for cat in ORDRE_LOTS:
        if cat in deja:
            continue
        groupe = next((g for g in groupes if cat in g), None)
        cats = groupe or (cat,)
        deja.update(cats)
        ids = sorted(k for k, e in entrees.items() if e["categorie"] in cats and not e.get("retiree"))
        if not ids:
            continue
        gab = gabarit_de(cat)
        nom = groupes.get(groupe, cat) if groupe else cat
        if cat in QUARTS:
            n = 4
        elif len(ids) > SEUIL_DEMI[gab]:
            n = 2
        else:
            n = 1
        taille = -(-len(ids) // n)
        parts = [(f"{nom}:{k + 1}" if n > 1 else nom, ids[k * taille:(k + 1) * taille]) for k in range(n)]
        for nom_lot, liste in parts:
            if liste:
                res.append({"lot": nom_lot, "perimetre": perimetre, "gabarit": gab, "entrees": len(liste),
                            "a_commenter": sum(1 for k in liste if not entrees[k].get("commentee")), "ids": liste})
    return res


def _raison_correction(c: dict) -> str | None:
    """D127 : message d'erreur si `raison_correction` est présente et invalide."""
    if "raison_correction" in c:
        r = c["raison_correction"]
        if not isinstance(r, str) or not r.strip() or len(r.strip()) > LONGUEUR_RAISON:
            return f"`raison_correction` : texte non vide de {LONGUEUR_RAISON} caractères au plus"
    return None


def _poser_provenance(e: dict, c: dict, jour: str, essais: set[str] | None) -> str | None:
    """D127 : {provenance, raison_correction?} seuls. Retourne un message d'erreur, ou None (fiche modifiée ou sans changement)."""
    if not recommande(e) or e.get("retiree"):
        return "`provenance` réservée aux fiches commentées, non retirées, au verdict utiliser ou tester"
    if (msg := _raison_correction(c)) or (msg := verifier_provenance(c[CHAMP_PROVENANCE], set(e.get("contexte_sections") or {}), jour, essais)):
        return msg
    avant, nouvelle = e.get(CHAMP_PROVENANCE), c[CHAMP_PROVENANCE]
    if avant == nouvelle:
        return None
    if avant:
        if not str(c.get("raison_correction") or "").strip():
            return "`provenance` déjà présente : `raison_correction` obligatoire (l'ancienne valeur est gardée dans l'historique)"
        noter_correction(e, jour, "provenance", avant, c["raison_correction"].strip())
    else:
        e["historique"] = e.get("historique", []) + [{"date": jour, "changement": "provenance ajoutée"}]
    e[CHAMP_PROVENANCE] = nouvelle
    e["maj_le"] = jour
    return None


def champ_avec_chemin_personnel(valeur, chemin: str = "", porte=None) -> str | None:
    """Premier champ texte (chemin pointé, `recommandation.pourquoi`, `provenance[0].affirmation`) qui porte un chemin de
    dossier personnel au sens de `RE_DOSSIER_PERSONNEL` (ou, avec `porte`, ce que ce prédicat reconnaît), ou None."""
    porte = porte or chemin_personnel
    if isinstance(valeur, str):
        return (chemin or "commentaire") if porte(valeur) else None
    enfants = (valeur.items() if isinstance(valeur, dict)
               else ((f"[{i}]", v) for i, v in enumerate(valeur)) if isinstance(valeur, list) else ())
    for cle, v in enfants:
        sous = f"{chemin}{cle}" if str(cle).startswith("[") else f"{chemin}.{cle}" if chemin else str(cle)
        if (trouve := champ_avec_chemin_personnel(v, sous, porte)):
            return trouve
    return None


def appliquer_commentaires(entrees: dict[str, dict], commentaires: dict, jour: str | None = None,
                           contexte: str | None = None, resoudre=None, journal: list | None = None,
                           motif_de=None, exclure_systemes: list[str] | None = None,
                           essais: set[str] | None = None, exiger_provenance: bool = False,
                           instance: str | None = None) -> list[str]:
    """Applique {id: {description, statut_usage, recommandation, exemple?, exemple_origine?, disponibilite?}} ; jamais `usage`.
    D113 : `exclure_systemes` (`profil.yaml`, `base.exclure_systemes`) permet de refuser l'exemple d'une fiche dont la
    `disponibilite` exclut tous les systèmes du profil.
    D116 : {exemple_impossible: <raison courte>} seul, sur une entrée commentée sans exemple, retire l'entrée du lot `exemples`
    (historique « exemple impossible ») ; un exemple ajouté ensuite efface la raison.
    D91 : `exemple` non nul exige `exemple_origine` (`source` ou `compose`) ; {exemple, exemple_origine} seuls, sur une entrée
    déjà commentée, ajoutent l'exemple sans refaire le commentaire (historique « exemple ajouté »).
    D127 (`exiger_provenance`, vrai pour `catalogue.py appliquer`) : `provenance` ([{affirmation, source, releve_le, caduc_si, revoir_le?}]) est obligatoire pour un commentaire au verdict
    `utiliser` ou `tester` (celui du commentaire, ou celle que la fiche porte déjà), refusée pour `ignorer` ; {provenance,
    raison_correction?} seuls, sur une fiche commentée qui recommande, la posent sans refaire le jugement (historique « provenance
    ajoutée », ou « provenance corrigée » avec l'ancienne valeur et la raison, `raison_correction` obligatoire dans ce cas).
    `contexte` : empreinte de CONTEXTE.md au moment du commentaire, inscrite sur chaque entrée (D60).
    `resoudre` (D64-bis) : fonction {ctx-id: pourquoi} -> {ctx-id: {sha1, pourquoi}} ; quand elle est fournie, chaque
    commentaire doit citer `contexte_sections` ({} si le jugement ne dépend d'aucune section).
    `journal` (B3) : reçoit une ligne {date, id, verdict_avant, verdict_apres, motif} par réévaluation ; `motif_de(entrée)`
    donne le motif (section:<ctx-id>, adoption, rejugement demandé (<motif>)).
    `instance` : nom du HOME dont un nom de machine (`<nom>-…`) est refusé ; par défaut celui de l'instance qui écrit."""
    jour = jour or date.today().isoformat()
    instance = nom_instance() if instance is None else instance
    erreurs = []
    for k, c in commentaires.items():
        e = entrees.get(k)
        if e is None:
            erreurs.append(f"{k}: identifiant inconnu")
            continue
        interdits = set(c) - {"description", "statut_usage", "recommandation", "impact_equipe", "exemple", "exemple_origine", "disponibilite",
                              "contexte_sections", CHAMP_IMPOSSIBLE, *CHAMPS_PROVENANCE_SEULE}
        if interdits:
            erreurs.append(f"{k}: champs non modifiables par le commentaire : {sorted(interdits)}")
            continue
        champ = champ_avec_chemin_personnel(c)
        if champ:  # la base est publiée : un chemin de dossier personnel n'y entre pas, quel que soit le champ
            erreurs.append(f"{k}: chemin personnel refusé dans `{champ}` (écrire ~/… ou un chemin relatif au dépôt)")
            continue
        champ = champ_avec_chemin_personnel(c, porte=lambda t: nom_de_machine(t, instance))
        if champ:  # un nom de poste ou de session n'est pas un rôle de l'équipe : il ne se publie pas
            erreurs.append(f"{k}: nom de machine refusé dans `{champ}` (nommer le rôle ou la session de façon générique)")
            continue
        if CHAMP_IMPOSSIBLE in c and set(c) != {CHAMP_IMPOSSIBLE}:
            erreurs.append(f"{k}: `exemple_impossible` se pose seul ({{id: {{exemple_impossible: raison}}}})")
            continue
        if set(c) == {CHAMP_IMPOSSIBLE}:  # D116 : aucun exemple honnête, sans refaire le jugement
            raison = c[CHAMP_IMPOSSIBLE]
            if not e.get("commentee") or e.get("retiree"):
                erreurs.append(f"{k}: `exemple_impossible` réservé aux entrées commentées")
            elif str(e.get("exemple") or "").strip():
                erreurs.append(f"{k}: `exemple_impossible` refusé, l'entrée a déjà un exemple")
            elif not isinstance(raison, str) or not raison.strip():
                erreurs.append(f"{k}: `exemple_impossible` : une raison courte (texte non vide)")
            elif len(raison.strip()) > RAISON_IMPOSSIBLE_MAX:
                erreurs.append(f"{k}: `exemple_impossible` : {len(raison.strip())} caractères, {RAISON_IMPOSSIBLE_MAX} au plus")
            else:
                e.update({CHAMP_IMPOSSIBLE: raison.strip(), "maj_le": jour})
                e["historique"] = e.get("historique", []) + [{"date": jour, "changement": "exemple impossible"}]
            continue
        if c and CHAMP_PROVENANCE in c and set(c) <= CHAMPS_PROVENANCE_SEULE:  # D127 : provenance seule, sans refaire le jugement
            msg = _poser_provenance(e, c, jour, essais)
            if msg:
                erreurs.append(f"{k}: {msg}")
            continue
        if c and set(c) <= CHAMPS_EXEMPLE:  # D91 : ajout d'exemple seul, sans refaire le jugement
            if not e.get("commentee") or e.get("retiree"):
                erreurs.append(f"{k}: ajout d'exemple réservé aux entrées commentées")
            elif not str(c.get("exemple") or "").strip():
                erreurs.append(f"{k}: `exemple` absent")
            elif (message := verifier_exemple(e, c.get("exemple"), c.get("exemple_origine"), exclure_systemes)):
                erreurs.append(f"{k}: {message}")
            else:
                e.update({"exemple": c["exemple"], "exemple_origine": c["exemple_origine"], "maj_le": jour})
                e.pop(CHAMP_IMPOSSIBLE, None)
                e["historique"] = e.get("historique", []) + [{"date": jour, "changement": "exemple ajouté"}]
            continue
        if not isinstance(c.get("description"), str) or not c["description"].strip():
            erreurs.append(f"{k}: description absente")
            continue
        if c.get("statut_usage") not in STATUTS_USAGE:
            erreurs.append(f"{k}: statut_usage invalide {c.get('statut_usage')!r}")
            continue
        r = c.get("recommandation")
        if not isinstance(r, dict) or r.get("verdict") not in VERDICTS or not str(r.get("pourquoi", "")).strip():
            erreurs.append(f"{k}: recommandation {{verdict, pourquoi}} invalide")
            continue
        if "impact_equipe" in c:
            message = erreur_impact(c["impact_equipe"], {s["url"] for s in e.get("sources", [])})
            if message:
                erreurs.append(f"{k}: {message}")
                continue
        if "exemple" in c or "exemple_origine" in c:
            message = verifier_exemple(vue_apres_commentaire(e, c), c.get("exemple"), c.get("exemple_origine"), exclure_systemes)
            if message:
                erreurs.append(f"{k}: {message}")
                continue
        sections_citees = None
        if resoudre is not None or "contexte_sections" in c:
            cs = c.get("contexte_sections")
            if not isinstance(cs, dict) or not all(isinstance(x, str) for x in cs):
                erreurs.append(f"{k}: `contexte_sections` doit être {{ctx-id: pourquoi}} ({{}} si sans lien) (D64-bis)")
                continue
            if resoudre is not None:
                try:
                    sections_citees = resoudre(cs)
                except ValueError as err:
                    erreurs.append(f"{k}: {err}")
                    continue
        if (msg := _raison_correction(c)):
            erreurs.append(f"{k}: {msg}")
            continue
        if r["verdict"] == "ignorer":
            if c.get(CHAMP_PROVENANCE) is not None:
                erreurs.append(f"{k}: `provenance` refusée pour un verdict ignorer (D127)")
                continue
        elif c.get(CHAMP_PROVENANCE) is not None or exiger_provenance:
            prov = c.get(CHAMP_PROVENANCE) if c.get(CHAMP_PROVENANCE) is not None else e.get(CHAMP_PROVENANCE)
            sections = set(c["contexte_sections"]) if isinstance(c.get("contexte_sections"), dict) else set(e.get("contexte_sections") or {})
            if not prov:
                erreurs.append(f"{k}: `provenance` obligatoire pour un verdict {r['verdict']} (D127) : [{{affirmation, source, releve_le, caduc_si}}]")
                continue
            if (msg := verifier_provenance(prov, sections, jour, essais)):
                erreurs.append(f"{k}: {msg}")
                continue
        deja = e.get("commentee")
        rec_avant = dict(e["recommandation"]) if recommande(e) else None
        prov_avant = e.get(CHAMP_PROVENANCE)
        verdict_avant = (e.get("recommandation") or {}).get("verdict") if deja else None
        motif = motif_de(e) if (deja and motif_de) else None
        e.update({kk: c[kk] for kk in c if kk not in ("contexte_sections", "raison_correction")})
        e["impact_equipe"] = c.get("impact_equipe")
        raison = str(c.get("raison_correction") or "").strip() or motif or "commentaire révisé"
        if r["verdict"] == "ignorer":
            if prov_avant:
                noter_correction(e, jour, "provenance", prov_avant, "verdict passé à ignorer")
                e.pop(CHAMP_PROVENANCE, None)
        elif c.get(CHAMP_PROVENANCE) is not None and prov_avant and prov_avant != c[CHAMP_PROVENANCE]:
            noter_correction(e, jour, "provenance", prov_avant, raison)
        if rec_avant and rec_avant != r:
            noter_correction(e, jour, "recommandation", rec_avant, raison)
        if "exemple" in c and not str(c["exemple"] or "").strip():
            e["exemple"] = None
            e.pop("exemple_origine", None)
        elif str(c.get("exemple") or "").strip():
            e.pop(CHAMP_IMPOSSIBLE, None)
        if motif and journal is not None:
            journal.append({"date": jour, "id": k, "verdict_avant": verdict_avant, "verdict_apres": r["verdict"],
                            "motif": motif})
        if sections_citees is not None:
            e["contexte_sections"] = sections_citees
        e["commentee"] = True
        e["contexte_empreinte"] = contexte
        e["maj_le"] = jour
        e["historique"] = e.get("historique", []) + [{"date": jour, "changement": "commentaire révisé" if deja else "commentée"}]
    return erreurs
