"""Import privé et projection commune conservatrice (lots L1 et L2 de la conception « Delta-IA en deux couches », §2.2, §3.1, §6).

Lit, sans les modifier, `docs/data/**` et les journaux privés du dépôt producteur (`kb-essais.yaml`, `kb-rejugements.yaml`,
empreinte de `profil.yaml`), puis écrit hors du dépôt :
- une génération commune `<cache>/delta-ia/commun/<generation>/` (fiches de la base, méthodes, modèles, veille, versions
  publiées, noms) limitée aux champs C certains, avec son manifeste, validée avant de devenir active ;
- le magasin privé `<etat>/delta-ia/personnel/` : avis, essais, réévaluations et rejugements par identité (`overlay.json`),
  textes S, champs inconnus et champs C retenus pour donnée personnelle (`en_attente.json`), relevé d'import (`import.json`).
Les vues dérivées (index, semaine, recherche, récents, à tester) ne sont pas recopiées au commun ; leurs champs P et S vont
au magasin privé. Même entrée, mêmes octets : une relance ne réécrit rien.

Lot L2 : la base commune couvre tous les systèmes (`extraction`, sans le filtre du profil), la veille porte ses jours
couverts, et la génération passe par une frontière : l'étape privée écrit l'entrée du générateur commun
(`<etat>/delta-ia/production/entree-commune/`), le générateur isolé (`generateur`) n'ouvre qu'elle et le cache de
traductions, puis l'étape privée contrôle sa sortie (sentinelles des sources scindées, données de l'instance) avant de
l'activer. Les sources modèles et méthodes sont scindées (`scission`) : part privée au magasin personnel.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import classement as cl
from . import schemas
from .catalogue_modeles import CHEMIN_MODELES, FICHIER_PROPRE, ecrire_modeles_propres
from .fichiers import refuser_liens
from .extraction import Extraction, extraire_tous_systemes, systemes_de
from .generateur import ecrire_entree, generer
from .racines import Racines
from .scission import scinder_sources, textes_prives
from .sentinelles import Detecteur, termes_instance
from .stockage import dossier_prive, ecrire, serialiser, sha256_fichier, verrou
from ..kb.fiches_modeles import CATALOGUE_LOCAL, PorteeModeles, portee_modeles, selectionner_modeles

# Journaux privés du dépôt producteur lus par l'import (D119, rejugements), et profil dont seule l'empreinte est gardée.
ESSAIS, REJUGEMENTS, PROFIL = "kb-essais.yaml", "kb-rejugements.yaml", "profil.yaml"
SOURCES = "sources.yaml"
SOURCES_SCINDEES = ("kb-modeles", "kb-methodes")
ORDRE = ("kb_catalogue", "methodes", "modeles", "quotidien", "versions", "a_tester", "recent", "index_veille", "etat",
         "recherche", "semaine", "index_semaine", "noms")  # reevaluations : rattachées ligne par ligne
AVIS = ("kb_catalogue", "methodes", "modeles")  # familles dont `statut_usage` et `recommandation` sont l'avis courant


class ImportImpossible(RuntimeError):
    """Entrée illisible, collision d'identités, écriture refusée ou entrées modifiées pendant l'import."""


@dataclass
class Unite:
    """Une fiche (ou la racine d'un fichier) dans un fichier source : ses arbres C, P et S reconstruits feuille à feuille."""
    commun: dict = field(default_factory=dict)
    personnel: dict = field(default_factory=dict)
    attente: dict = field(default_factory=dict)


@dataclass
class Entree:
    rel: str  # relatif au dépôt
    octets: bytes
    sha256: str


@dataclass
class Resultat:
    generation: str
    dossier: Path
    comptes: dict
    refus: list
    changements: list[str]
    traduction: dict | None = None
    textes: dict | None = None
    # Génération validée et relevés de l'import, en mémoire, pour `alimenter_equipe` ; jamais écrits tels quels.
    miroir: tuple | None = field(default=None, repr=False, compare=False)
    portee_modeles: PorteeModeles = field(default_factory=PorteeModeles)


def slug_outil(outil) -> str | None:
    """`Codex CLI (terminal)` → `codex-cli-terminal` : identité stable d'une ligne de versions, qui n'a pas d'id."""
    slug = re.sub(r"[^a-z0-9]+", "-", outil.lower()).strip("-") if isinstance(outil, str) else ""
    return slug or None


def _placer(arbre: dict, chemin: list, valeur) -> None:
    noeud = arbre
    for cle in chemin[:-1]:
        noeud = noeud.setdefault(f"#{cle}" if isinstance(cle, int) else cle, {})
    noeud[f"#{chemin[-1]}" if isinstance(chemin[-1], int) else chemin[-1]] = valeur


def _figer(valeur):
    """Dictionnaires dont toutes les clés sont des indices (`#3`) → listes, dans l'ordre d'origine."""
    if not isinstance(valeur, dict):
        return valeur
    if valeur and all(isinstance(k, str) and k.startswith("#") and k[1:].isdigit() for k in valeur):
        return [_figer(valeur[k]) for k in sorted(valeur, key=lambda k: int(k[1:]))]
    return {k: _figer(v) for k, v in valeur.items()}


def _documents(entree: Entree) -> list:
    try:
        texte = entree.octets.decode("utf-8")
        if entree.rel.endswith(".jsonl"):
            return [json.loads(ligne) for ligne in texte.splitlines() if ligne.strip()]
        return [json.loads(texte)]
    except (UnicodeDecodeError, ValueError) as e:
        raise ImportImpossible(f"{entree.rel}: JSON illisible ({e})") from e


class Projection:
    """Répartition des feuilles classées de chaque fichier entre unités (fiche ou racine de fichier) et couches."""

    def __init__(self, detecteur: Detecteur):
        self.detecteur = detecteur
        self.unites: dict[str, dict[str, Unite]] = {}  # fichier → identité → unité, dans l'ordre d'apparition
        self.racines: dict[str, dict] = {}  # fichier → champs C de sa racine
        self.refus: list[dict] = []
        self.ids_kb: dict[str, str] = {}  # id de fiche → identité `kb:<perimetre>:<id>`
        self.ajoutees: dict[str, list[str]] = {}  # périmètre → ids ajoutés par l'extraction sans filtre de système
        self.modeles_propres: dict | None = None
        self.portee_modeles = PorteeModeles()

    def _identite(self, famille: str, rel: str, doc, reel: list) -> tuple[str, list] | None:
        parties = rel.split("/")
        if famille == "quotidien" and len(reel) >= 2 and reel[0] == "elements":
            return f"veille:{parties[0]}:{doc['elements'][reel[1]].get('id')}", reel[2:]
        if famille in ("kb_catalogue", "methodes", "modeles", "a_tester", "recent") and len(reel) >= 2 and reel[0] == "entrees":
            ident = doc["entrees"][reel[1]].get("id")
            espace = {"kb_catalogue": f"kb:{parties[-2]}:", "methodes": "kb:delta:methodes:",
                      "modeles": "kb:delta:modeles:"}.get(famille)
            return (espace + ident if espace else self.ids_kb.get(ident, f"kb:introuvable:{ident}")), reel[2:]
        if famille == "modeles" and len(reel) >= 2 and reel[0] in ("modeles", "forfaits"):
            return f"kb:delta:{reel[0]}:{reel[1]}", reel[2:]
        if famille == "versions" and reel and isinstance(reel[0], int):
            return f"version:{slug_outil(doc[reel[0]].get('outil'))}", reel[1:]
        return None

    def _controler_ids(self, famille: str, rel: str, doc) -> None:
        if famille == "versions":
            slugs = [slug_outil(x.get("outil")) if isinstance(x, dict) else None for x in doc] if isinstance(doc, list) else []
            if None in slugs or len(set(slugs)) != len(slugs):
                raise ImportImpossible(f"docs/data/{rel}: outil absent ou en double")
            return
        cle = {"quotidien": "elements"}.get(famille, "entrees")
        if famille not in ("quotidien", "kb_catalogue", "methodes", "modeles", "a_tester", "recent"):
            return
        membres = doc.get(cle) if isinstance(doc, dict) else None
        if not isinstance(membres, list):
            return
        vus: set = set()
        for m in membres:
            ident = m.get("id") if isinstance(m, dict) else None
            if not isinstance(ident, str) or not ident:
                raise ImportImpossible(f"docs/data/{rel}: membre de `{cle}` sans id")
            if ident in vus:
                raise ImportImpossible(f"docs/data/{rel}: id en double {ident}")
            vus.add(ident)

    def ajouter(self, rel: str, famille: str, doc) -> None:
        self._controler_ids(famille, rel, doc)
        unites = self.unites.setdefault(rel, {})
        racine: dict = {}
        for norm, reel, valeur in cl.feuilles(famille, doc):
            classe = cl.classer(famille, norm)
            porteur = self._identite(famille, rel, doc, reel)
            ident, sous = porteur if porteur else (f"fichier:{rel}", reel)
            u = unites.setdefault(ident, Unite())
            sous = sous or ["valeur"]
            if classe == cl.COMMUN:
                nature = self.detecteur.motif(valeur)
                if nature:
                    self.refus.append({"objet": ident, "fichier": f"docs/data/{rel}", "chemin": norm,
                                       "motif": f"donnee_personnelle:{nature}"})
                    _placer(u.attente, sous, valeur)
                else:
                    _placer(u.commun if porteur else racine, sous, valeur)
            elif classe == cl.PERSONNEL:
                _placer(u.personnel, sous, valeur)
            else:
                if classe == cl.INCONNU:
                    self.refus.append({"objet": ident, "fichier": f"docs/data/{rel}", "chemin": norm, "motif": "champ_inconnu"})
                _placer(u.attente, sous, valeur)
        self.racines[rel] = _figer(racine)

    def fiches(self, rel: str) -> list[tuple[str, dict]]:
        """(identité, champs C) des fiches d'un fichier ; une fiche dont l'identifiant a été retenu n'est pas exportée."""
        sortie = []
        for ident, u in self.unites.get(rel, {}).items():
            if ident.startswith("fichier:"):
                continue
            contenu = _figer(u.commun)
            cle = "outil" if ident.startswith("version:") else "id"
            if contenu.get(cle) is None and not ident.startswith(("kb:delta:modeles:", "kb:delta:forfaits:")):
                continue
            sortie.append((ident, contenu))
        return sortie


def _fiche(ident: str, contenu: dict) -> dict:
    return {"identite": ident, "empreinte": schemas.empreinte_fiche(ident, contenu), **contenu}


def _doc(famille: str, **champs) -> dict:
    return {"schema": schemas.COMMUN, "schema_version": schemas.VERSION, "famille": famille, **champs}


def _garder(racine: dict, cles: tuple) -> dict:
    return {k: racine[k] for k in cles if k in racine}


def _catalogue_projete(p: Projection) -> dict:
    couples, modeles = [], {}
    for ident, contenu in p.fiches(CHEMIN_MODELES):
        if ident.startswith("kb:delta:forfaits:"):
            continue
        if "id" in contenu:
            couples.append(_fiche(ident, contenu))
        else:
            modeles[schemas.id_brut(ident)] = _fiche(ident, contenu)
    collisions = {f["identite"] for f in couples} & {f["identite"] for f in modeles.values()}
    if collisions:
        raise ImportImpossible(f"collision d'identité entre couples et modèles : {sorted(collisions)[:3]}")
    r = p.racines[CHEMIN_MODELES]
    return _doc("modeles", **_garder(r, ("categorie", "date_releve", "maj_le", "origine")),
                **({"version_source": r["schema_version"]} if "schema_version" in r else {}),
                total=len(couples), total_modeles=len(modeles), entrees=couples, modeles=modeles)


def _projection_modeles_propres(doc: dict, portee: PorteeModeles) -> Projection:
    prive = Projection(Detecteur())
    prive.ajouter(CHEMIN_MODELES, "modeles", selectionner_modeles(doc, portee, propres=True))
    return prive


def amorcer_modeles_propres(depot: Path, racines: Racines) -> bool:
    """Amorçage idempotent depuis le catalogue complet, dans le seul magasin explicitement désigné."""
    depot = depot.resolve()
    _hors_du_depot(depot, racines)
    chemin = depot / CATALOGUE_LOCAL
    refuser_liens(depot, chemin)
    doc = json.loads(chemin.read_text(encoding="utf-8"))
    catalogue = _catalogue_projete(_projection_modeles_propres(doc, portee_modeles(doc)))
    with verrou(racines.verrous, "couches-import"):
        return ecrire_modeles_propres(racines, catalogue)


def _base_commune(p: Projection, familles: dict[str, list[str]], extraction: Extraction | None) -> tuple[dict, dict]:
    """Fiches C de la base par fichier, complétées par l'extraction sans filtre de système : fiches absentes de la base de
    l'instance ajoutées, fiche « retirée » que la documentation lue en entier décrit encore remise en service, et
    `systemes` calculé pour chacune. Rend (fichier → [(identité, champs)], ids ajoutés par périmètre)."""
    par_rel = {rel: p.fiches(rel) for rel in sorted(familles.get("kb_catalogue", []))}
    ajoutees: dict[str, list[str]] = {}
    if extraction is None:
        extraites = {}
    else:
        extraites = {e["id"]: (per, e) for per, lst in extraction.entrees.items() for e in lst}
    connus = {c.get("id") for lst in par_rel.values() for _, c in lst}
    for rel, lst in par_rel.items():
        for _, contenu in lst:
            ext = extraites.get(contenu.get("id"))
            if (ext and contenu.get("retiree") is True and ext[1].get("retiree") is False
                    and contenu.get("origine") in extraction.extraites.get(ext[0], set())):
                contenu["retiree"] = False
            contenu["systemes"] = systemes_de(contenu.get("nom") or "", contenu.get("description_source"),
                                              contenu.get("usage"))
    for ident_brut, (per, e) in sorted(extraites.items()):
        if ident_brut in connus or e.get("retiree"):
            continue
        ident = f"kb:{per}:{ident_brut}"
        nature = p.detecteur.motif(e)
        if nature:
            p.refus.append({"objet": ident, "fichier": f"raw/kb ({per})", "chemin": "entrees[]",
                            "motif": f"donnee_personnelle:{nature}"})
            continue
        rel = f"kb/{per}/{e['categorie']}.json"
        par_rel.setdefault(rel, []).append((ident, dict(e)))
        p.racines.setdefault(rel, {"perimetre": per, "categorie": e["categorie"]})
        ajoutees.setdefault(per, []).append(ident_brut)
    return par_rel, ajoutees


def construire_commun(p: Projection, familles: dict[str, list[str]], extraction: Extraction | None = None) -> dict[str, dict]:
    """Documents communs de la génération, par chemin relatif ; `familles` : famille → fichiers lus."""
    from ..kb.catalogue import construire_noms
    communs: dict[str, dict] = {}
    toutes_kb = []
    par_rel, p.ajoutees = _base_commune(p, familles, extraction)
    for rel, lst in sorted(par_rel.items()):
        fiches = [_fiche(i, c) for i, c in lst]
        toutes_kb += [{k: v for k, v in f.items() if k not in ("identite", "empreinte", "systemes")} for f in fiches]
        communs[rel] = _doc("kb", **_garder(p.racines[rel], ("perimetre", "categorie", "maj_le")),
                            total=len(fiches), entrees=fiches)
    if "kb/methodes.json" in familles.get("methodes", []):
        fiches = [_fiche(i, c) for i, c in p.fiches("kb/methodes.json")]
        communs["kb/methodes.json"] = _doc("methodes", **_garder(p.racines["kb/methodes.json"], ("categorie", "maj_le", "origine")),
                                           total=len(fiches), entrees=fiches)
    if CHEMIN_MODELES in familles.get("modeles", []):
        communs[CHEMIN_MODELES] = _catalogue_projete(p)
    quotidiens = familles.get("quotidien", [])
    for perimetre in sorted({rel.split("/")[0] for rel in quotidiens}):
        publications: dict[str, list] = {}
        for rel in sorted(r for r in quotidiens if r.startswith(f"{perimetre}/")):
            racine = p.racines[rel]
            for ident, contenu in p.fiches(rel):
                publications.setdefault(ident, []).append(
                    {"jour": racine.get("date"), "agent": racine.get("agent"), "genere_le": racine.get("genere_le"),
                     **{k: v for k, v in contenu.items() if k != "id"}, "_id": contenu["id"]})
        fiches = []
        for ident, pubs in publications.items():
            id_brut = pubs[0]["_id"]
            fiches.append(_fiche(ident, {"id": id_brut, "publications": [
                {k: v for k, v in pub.items() if k != "_id"} for pub in pubs]}))
        fiches.sort(key=lambda f: (f["publications"][0]["jour"] or "", f["identite"]))
        index = p.racines.get(f"{perimetre}/index.json", {})
        communs[f"veille/{perimetre}.json"] = _doc("veille", perimetre=perimetre, **_garder(index, ("maj_le", "jours")),
                                                   total=len(fiches), entrees=fiches)
    if "versions.json" in familles.get("versions", []):
        fiches = [_fiche(i, c) for i, c in p.fiches("versions.json")]
        communs["versions.json"] = _doc("versions", total=len(fiches), entrees=fiches)
    if toutes_kb:
        communs["kb/noms.json"] = _doc("noms", noms=construire_noms(toutes_kb))
    return communs


def _index_commun(communs: dict) -> dict[str, dict]:
    index = {}
    for doc in communs.values():
        for f in doc.get("entrees", []) if isinstance(doc.get("entrees"), list) else []:
            index[f["identite"]] = f
        for f in (doc.get("modeles") or {}).values():
            index[f["identite"]] = f
    return index


def nouvel_objet(ident: str, fiche: dict | None) -> dict:
    """Objet personnel v1 (conception §2.2) d'une identité ; absence d'avis = `inconnu`/null, jamais `ignorer`."""
    if fiche is not None:
        statut = "reference_retiree" if fiche.get("retiree") else "importe"
    elif ident.startswith(("fichier:", "kb:delta:forfaits:")):
        statut = "importe"  # racine de fichier ou forfait (S entier en L1) : pas de fiche commune attendue
    else:
        statut = "reference_introuvable"
    return {"objet": ident, "commun_empreinte": fiche["empreinte"] if fiche else None, "statut": statut, "langue": "fr",
            "observe_le": None, "evalue_le": None, "statut_usage": "inconnu", "recommandation": None, "pour_toi": None,
            "action": None, "exemple_local": None, "essais": [], "reevaluations": [], "rejugements": [],
            "historique_importe": []}


def construire_personnel(p: Projection, communs: dict, reevaluations: list[tuple[str, list]],
                         journaux: dict[str, bytes]) -> tuple[dict, dict]:
    index = _index_commun(communs)
    if p.modeles_propres is not None:
        index.update(_index_commun({CHEMIN_MODELES: p.modeles_propres}))
    overlay: dict[str, dict] = {}
    attente: dict[str, list] = {}

    def objet(ident: str) -> dict:
        if ident not in overlay:
            overlay[ident] = nouvel_objet(ident, index.get(ident))
        return overlay[ident]

    for rel, unites in p.unites.items():
        famille = cl.famille_de(rel)
        for ident, u in unites.items():
            perso, s = _figer(u.personnel), _figer(u.attente)
            if perso:
                o = objet(ident)
                o["historique_importe"].append({"fichier": f"docs/data/{rel}", "champs": perso})
                if famille in AVIS:
                    o["statut_usage"] = perso.get("statut_usage", o["statut_usage"])
                    o["recommandation"] = perso.get("recommandation", o["recommandation"])
                    if "impact_equipe" in perso:
                        o["impact_equipe"] = perso["impact_equipe"]
            if s:
                attente.setdefault(ident, []).append({"fichier": f"docs/data/{rel}", "champs": s})
    for rel, lignes in reevaluations:
        perimetre = rel.split("/")[1]
        for ligne in lignes:
            if not isinstance(ligne, dict) or not ligne.get("id"):
                raise ImportImpossible(f"docs/data/{rel}: ligne de réévaluation sans id")
            ident = f"kb:{perimetre}:{ligne['id']}"
            inconnues = sorted(k for k in ligne if cl.classer("reevaluations", k) == cl.INCONNU)
            p.refus += [{"objet": ident, "fichier": f"docs/data/{rel}", "chemin": k, "motif": "champ_inconnu"} for k in inconnues]
            if inconnues:
                attente.setdefault(ident, []).append({"fichier": f"docs/data/{rel}", "champs": {k: ligne[k] for k in inconnues}})
            objet(ident)["reevaluations"].append({k: v for k, v in ligne.items() if k not in inconnues})
    for rel, cle_liste, champ in ((ESSAIS, None, "essais"), (REJUGEMENTS, "ids", "rejugements")):
        if rel not in journaux:
            continue
        try:
            lignes = yaml.safe_load(journaux[rel].decode("utf-8")) or []
        except (yaml.YAMLError, UnicodeDecodeError) as e:
            raise ImportImpossible(f"{rel}: illisible ({e})") from e
        if not isinstance(lignes, list) or not all(isinstance(x, dict) for x in lignes):
            raise ImportImpossible(f"{rel}: liste d'objets attendue")
        for ligne in lignes:
            ids = [ligne.get("id")] if cle_liste is None else (ligne.get(cle_liste) or [])
            reste = {k: v for k, v in ligne.items() if k not in ("id", cle_liste)}
            for i in ids:
                objet(p.ids_kb.get(i, f"kb:introuvable:{i}"))[champ].append({**reste, "source": rel})
    return dict(sorted(overlay.items())), dict(sorted(attente.items()))


def _empreintes(depot: Path, rels) -> dict[str, str | None]:
    return {r: (sha256_fichier(depot / r) if (depot / r).is_file() else None) for r in rels}


def lire_entrees(depot: Path) -> list[Entree]:
    try:
        for rel in ("docs/data", ESSAIS, REJUGEMENTS, PROFIL, SOURCES, CATALOGUE_LOCAL, *SOURCES_SCINDEES):
            refuser_liens(depot, depot / rel)
    except ValueError as exc:
        raise ImportImpossible(str(exc)) from exc
    rels = sorted(p.relative_to(depot).as_posix() for p in (depot / "docs" / "data").rglob("*") if p.is_file())
    rels += [r for r in (ESSAIS, REJUGEMENTS, PROFIL, SOURCES) if (depot / r).is_file()]
    if (depot / CATALOGUE_LOCAL).is_file():
        rels.append(CATALOGUE_LOCAL)
    rels += sorted(p.relative_to(depot).as_posix() for d in SOURCES_SCINDEES if (depot / d).is_dir()
                   for p in (depot / d).iterdir() if p.is_file() and p.suffix in (".yaml", ".md") and p.name != "README.md")
    sortie = []
    for rel in rels:
        refuser_liens(depot, depot / rel)
        octets = (depot / rel).read_bytes()
        sortie.append(Entree(rel, octets, hashlib.sha256(octets).hexdigest()))
    return sortie


def projeter(entrees: list[Entree], detecteur: Detecteur,
             extraction: Extraction | None = None) -> tuple[dict, dict, dict, Projection, list[str]]:
    """Sans écriture : (documents communs, overlay, en attente, projection, fichiers de docs/data de famille inconnue)."""
    p = Projection(detecteur)
    par_famille: dict[str, list[tuple[str, list]]] = {}
    inconnus = []
    # Le catalogue complet ne se publie plus sous docs/. Même identité logique pour
    # conserver les historiques et les lecteurs locaux ; ancien dépôt : repli public.
    local_modeles = next((e for e in entrees if e.rel == CATALOGUE_LOCAL), None)
    prive = None
    for e in entrees:
        if not e.rel.startswith("docs/data/"):
            continue
        rel = e.rel[len("docs/data/"):]
        famille = cl.famille_de(rel)
        if famille is None:
            if not rel.endswith(".gitkeep"):
                inconnus.append(rel)
            continue
        source = local_modeles if rel == CHEMIN_MODELES and local_modeles else e
        docs = _documents(source)
        if rel == CHEMIN_MODELES:
            complet = docs[0]
            p.portee_modeles = portee_modeles(complet)
            if p.portee_modeles.modeles:
                p._controler_ids(famille, rel, complet)
                prive = _projection_modeles_propres(complet, p.portee_modeles)
                p.modeles_propres = _catalogue_projete(prive)
                docs = [selectionner_modeles(complet, p.portee_modeles)]
        par_famille.setdefault(famille, []).append((rel, docs))
    for rel, docs in par_famille.get("kb_catalogue", []):
        for x in docs[0].get("entrees", []) if isinstance(docs[0], dict) else []:
            if not isinstance(x, dict) or not x.get("id"):
                raise ImportImpossible(f"docs/data/{rel}: entrée sans id")
            if x["id"] in p.ids_kb:
                raise ImportImpossible(f"collision d'identité : {x['id']} présent deux fois dans la base")
            p.ids_kb[x["id"]] = f"kb:{rel.split('/')[1]}:{x['id']}"
    for famille in ORDRE:
        for rel, docs in par_famille.get(famille, []):
            p.ajouter(rel, famille, docs[0])
    familles = {f: [rel for rel, _ in lst] for f, lst in par_famille.items()}
    communs = construire_commun(p, familles, extraction)
    if prive is not None:
        p.unites[CHEMIN_MODELES].update(prive.unites[CHEMIN_MODELES])
        p.refus.extend(prive.refus)
    journaux = {e.rel: e.octets for e in entrees if e.rel in (ESSAIS, REJUGEMENTS)}
    overlay, attente = construire_personnel(p, communs, par_famille.get("reevaluations", []), journaux)
    return communs, overlay, attente, p, inconnus


def _hors_du_depot(depot: Path, destination: Racines) -> None:
    for nom in ("configuration", "etat", "cache", "runtime"):
        p = getattr(destination, nom).resolve()
        if p == depot or depot in p.parents:
            raise ImportImpossible(f"racine {nom} dans le dépôt producteur : aucune écriture n'y est permise")


def importer(depot: Path, racines: Racines, detecteur: Detecteur | None = None, brut: Path | None = None,
             traductions: Path | None = None, redacteur=None, budget: int = 0) -> Resultat:
    """Import complet, sous le verrou du magasin. `ImportImpossible` si une règle de sûreté n'est pas tenue.
    `brut` : dépôt dont `raw/kb/` porte les pages de documentation (défaut : `depot`) ; `traductions` : cache de
    traductions (défaut : `<etat>/delta-ia/production/traductions-fr.json`) ; `budget` : unités au plus envoyées au
    rédacteur, 0 pour le seul cache. Le miroir de l'équipe n'en fait pas partie : `alimenter_equipe`, après."""
    try:
        for rel in ("docs/data", ESSAIS, REJUGEMENTS, PROFIL, SOURCES, CATALOGUE_LOCAL, *SOURCES_SCINDEES):
            refuser_liens(depot, depot / rel)
    except ValueError as exc:
        raise ImportImpossible(str(exc)) from exc
    depot = depot.resolve()
    _hors_du_depot(depot, racines)
    if not (depot / "docs" / "data").is_dir():
        raise ImportImpossible(f"{depot}: docs/data introuvable")
    detecteur = detecteur or Detecteur(termes_instance(depot))
    extraction = None
    if (depot / SOURCES).is_file():
        extraction = extraire_tous_systemes((brut or depot).resolve(), depot / SOURCES)
    traductions = traductions or racines.production / "traductions-fr.json"
    with verrou(racines.verrous, "couches-import"):
        return _importer(depot, racines, detecteur, extraction, traductions, redacteur, budget)


def alimenter_equipe(depot: Path, racines: Racines, res: Resultat, equipe: Racines, debut_equipe: str) -> Path:
    """Miroir de la génération `res` et relevés de l'équipe (`_suivi_equipe`), sous le verrou du magasin de l'équipe.
    Étape distincte de l'import, appelée après la publication commune : son échec ne touche ni l'import ni la route.
    `ImportImpossible` si une règle de sûreté n'est pas tenue. Rend le dossier de la génération miroir."""
    if res.miroir is None:
        raise ImportImpossible("raccord équipe : résultat d'import sans données de génération")
    depot = depot.resolve()
    _hors_du_depot(depot, equipe)
    if not debut_equipe or any(getattr(equipe, k).resolve() == getattr(racines, k).resolve()
                               for k in ("etat", "cache", "runtime")):
        raise ImportImpossible("raccord équipe : date et magasins distincts requis")
    communs, manifest, detecteur, overlay, modeles_propres = res.miroir
    with verrou(equipe.verrous, "couches-import"):
        miroir = _ecrire_generation(equipe, communs, manifest, detecteur, [], res.portee_modeles)
        suivi = _suivi_equipe(overlay, res.generation, debut_equipe)
        if schemas.valider_personnel(suivi, "overlay", "suivi équipe"):
            raise ImportImpossible("relevés de l’équipe invalides")
        dossier_suivi = dossier_prive(dossier_prive(equipe.personnel) / "equipe")
        ecrire(dossier_suivi / f"{res.generation}.json", suivi)
        _ranger_modeles_propres(equipe, modeles_propres)
        _activer(equipe, res.generation, miroir, [])
        for ancien in dossier_suivi.glob("g-*.json"):
            if schemas.RE_GENERATION.fullmatch(ancien.stem) and not (equipe.commun / ancien.stem).is_dir():
                ancien.unlink()
    return miroir


def _couverture_sources(extraction: Extraction | None, p: Projection) -> dict:
    if extraction is None:
        return {"base": {"statut": "sans_extraction", "motif": f"{SOURCES} absent"}}
    return {f"base:{per}": {**c, "ajoutees": sorted(p.ajoutees.get(per, []))} if per != "_" else c
            for per, c in sorted(extraction.couverture.items())}


def fuites_privees(communs: dict, textes: list[str]) -> int:
    """Nombre de textes privés (sources scindées) retrouvés dans les textes de la génération commune."""
    if not textes:
        return 0
    morceaux: list[str] = []

    def parcourir(v):
        if isinstance(v, str):
            morceaux.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                parcourir(x)
        elif isinstance(v, list):
            for x in v:
                parcourir(x)
    parcourir(communs)
    tout = "\n".join(morceaux)
    return sum(1 for x in textes if x in tout)


def _journaliser(racines: Racines, bilan, le: str) -> None:
    """Coût et envois d'un lot de traduction : journal local de production, jamais publié."""
    if not bilan.appels:
        return
    dossier = dossier_prive(racines.production)
    for nom, lignes in (("couts.jsonl", [{"le": le, "vue": "traduction", **bilan.resume()}]),
                        ("traductions-envois.jsonl", bilan.journal)):
        with open(dossier / nom, "a", encoding="utf-8") as f:
            for ligne in lignes:
                f.write(json.dumps(ligne, ensure_ascii=False, sort_keys=True) + "\n")
        (dossier / nom).chmod(0o600)


def _importer(depot: Path, racines: Racines, detecteur: Detecteur, extraction: Extraction | None, traductions: Path,
              redacteur, budget: int) -> Resultat:
    from datetime import datetime, timezone
    entrees = lire_entrees(depot)
    avant = {e.rel: e.sha256 for e in entrees}
    communs, overlay, attente, p, inconnus = projeter(entrees, detecteur, extraction)
    try:
        publique, privee = scinder_sources(depot)
    except (OSError, ValueError, yaml.YAMLError) as e:
        raise ImportImpossible(f"sources modèles et méthodes illisibles : {type(e).__name__}") from e
    # Frontière (conception §3.1) : le générateur commun ne reçoit que l'entrée écrite ici.
    entree = dossier_prive(racines.production) / "entree-commune"
    ecrire_entree(entree, communs, _couverture_sources(extraction, p))
    gen = generer(entree, traductions, redacteur, budget, datetime.now(timezone.utc).date().isoformat())
    _journaliser(racines, gen.bilan, datetime.now(timezone.utc).isoformat(timespec="seconds"))
    if fuites_privees(gen.communs, textes_prives(privee)):
        raise ImportImpossible("génération commune refusée : texte privé d'une source scindée retrouvé")
    communs, manifest = gen.communs, gen.manifest
    generation = manifest["generation"]
    refus = p.refus + [{"objet": f"fichier:{r}", "fichier": f"docs/data/{r}", "chemin": None, "motif": "fichier_inconnu"}
                       for r in inconnus]
    profil = next((e for e in entrees if e.rel == PROFIL), None)
    comptes = {"entrees": len(avant), "objets_communs": len(_index_commun(communs)), "objets_personnels": len(overlay),
               "objets_en_attente": len(attente), "refus": len(refus)}
    prives = {
        "overlay.json": {"schema": schemas.PERSONNEL, "schema_version": schemas.VERSION, "vue": "overlay",
                         "commun_generation": generation, "profil_empreinte": profil.sha256 if profil else None,
                         "objets": overlay},
        "en_attente.json": {"schema": schemas.PERSONNEL, "schema_version": schemas.VERSION, "vue": "en_attente",
                            "commun_generation": generation, "objets": attente, "refus": refus},
        "import.json": {"schema": schemas.PERSONNEL, "schema_version": schemas.VERSION, "vue": "import",
                        "commun_generation": generation, "comptes": comptes,
                        "entrees": [{"chemin": r, "sha256": s} for r, s in sorted(avant.items())]},
        "sources.json": {"schema": schemas.PERSONNEL, "schema_version": schemas.VERSION, "vue": "sources",
                         "commun_generation": generation, "fichiers": privee},
    }
    for nom, doc in prives.items():
        erreurs = schemas.valider_personnel(doc, doc["vue"], nom)
        if erreurs:
            raise ImportImpossible(f"{nom} invalide : {erreurs[:3]}")
    if _empreintes(depot, avant) != avant:
        raise ImportImpossible("entrées modifiées pendant la lecture : import abandonné, rien n'est écrit")
    changements: list[str] = []
    dossier = _ecrire_generation(racines, communs, manifest, detecteur, changements, p.portee_modeles)
    dossier_prive(racines.personnel)
    for nom, doc in prives.items():
        if ecrire(racines.personnel / nom, doc):
            changements.append(f"personnel/{nom}")
    if _ranger_modeles_propres(racines, p.modeles_propres):
        changements.append(f"personnel/{FICHIER_PROPRE}")
    if ecrire(racines.production / "sources-publiques.json", {"schema": schemas.COMMUN, "schema_version": schemas.VERSION,
                                                               "vue": "sources", "fichiers": publique}):
        changements.append("production/sources-publiques.json")
    _activer(racines, generation, dossier, changements)
    if _empreintes(depot, avant) != avant:
        raise ImportImpossible("entrées modifiées pendant l'import : relancer l'import")
    return Resultat(generation, dossier, comptes, refus, changements, gen.bilan.resume() if gen.bilan.appels else None,
                    {"textes": gen.textes, "traduits_fr": gen.traduits, "cache_modifie": gen.cache_modifie,
                     "lectures_generateur": len(gen.lus)}, (communs, manifest, detecteur, overlay, p.modeles_propres),
                    p.portee_modeles)


def _ranger_modeles_propres(racines: Racines, catalogue: dict | None) -> bool:
    if catalogue is not None:
        return ecrire_modeles_propres(racines, catalogue)
    chemin = racines.personnel / FICHIER_PROPRE
    if chemin.exists():
        chemin.unlink()
        return True
    return False


def champs_suivi_equipe(ident: str) -> tuple:
    if ident == "fichier:etat.json":
        return ("conseils_roles",)
    if ident == "fichier:kb/a-tester.json":
        return ("debut_equipe",)
    if ident.startswith("version:"):
        return ("version", "ecart", "detectee_le", "methode", "statut")
    if ident.startswith("veille:"):
        return ("impact_equipe", "impact", "action", "pour_toi", "projets_concernes")
    if ident.startswith("kb:"):
        return ("impact_equipe", "recommandation", "statut_usage", "pour_toi", "action", "exemple_local")
    return ()


def _suivi_equipe(overlay: dict, generation: str, debut: str) -> dict:
    """Seuls les constats du relevé équipe et ses avis courants traversent vers cette instance.
    Listes fermées par source. Les journaux du producteur et les réglages de l'instance ne sont jamais copiés."""
    objets = {}
    for ident, source in overlay.items():
        objet = nouvel_objet(ident, None)
        objet.update(commun_empreinte=source["commun_empreinte"], statut=source["statut"])
        for ligne in source["historique_importe"]:
            fichier, champs = ligne["fichier"], ligne["champs"]
            cles = champs_suivi_equipe(ident)
            if ident.startswith("veille:"):
                jour = Path(fichier).stem
                if not champs.get("impact_equipe") or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", jour) or jour < debut:
                    continue
            elif ident.startswith("kb:"):
                if not champs.get("impact_equipe") or not source.get("impact_equipe"):
                    continue
                cles = ("impact_equipe",)
                objet.update(impact_equipe=source["impact_equipe"], recommandation=source["recommandation"],
                             statut_usage=source["statut_usage"])
            mesures = {k: champs[k] for k in cles if k in champs}
            if mesures:
                objet["historique_importe"].append({"fichier": fichier, "champs": mesures})
        if objet["historique_importe"]:
            objets[ident] = objet
    return {"schema": schemas.PERSONNEL, "schema_version": schemas.VERSION, "vue": "overlay",
            "commun_generation": generation, "profil_empreinte": None, "objets": objets}


def _ecrire_generation(racines: Racines, communs: dict, manifest: dict, detecteur: Detecteur,
                       changements: list[str], portee: PorteeModeles) -> Path:
    """Construction dans `.tmp-<generation>/<generation>`, validation complète, puis renommage atomique du dossier."""
    generation = manifest["generation"]
    base = dossier_prive(racines.commun)
    cible = base / generation
    if cible.is_dir() and not schemas.valider_generation(cible, detecteur, portee):
        return cible  # déjà construite et valide : relance sans écriture
    chantier = base / f".tmp-{generation}"
    if chantier.exists():
        shutil.rmtree(chantier)
    neuf = chantier / generation
    for rel, doc in communs.items():
        ecrire(neuf / rel, doc)
    ecrire(neuf / "manifest.json", manifest)
    erreurs = schemas.valider_generation(neuf, detecteur, portee)
    if erreurs:
        shutil.rmtree(chantier)
        raise ImportImpossible(f"génération commune refusée : {erreurs[:5]}")
    if cible.exists():
        shutil.rmtree(cible)  # même nom mais invalide (interrompue, altérée) : remplacée
    neuf.rename(cible)
    chantier.rmdir()
    changements.append(f"commun/{generation}")
    return cible


def _activer(racines: Racines, generation: str, dossier: Path, changements: list[str], origine: str = "import",
             publie_le: str | None = None) -> None:
    """Pointeur vers la génération validée ; la précédente est gardée pour retour, les plus anciennes sont retirées.
    `origine` : `import` (instance productrice) ou `synchro` (miroir d'une publication, avec son heure de publication)."""
    try:
        actuel = json.loads(racines.commun_actif.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        actuel = {}
    actuel = actuel if isinstance(actuel, dict) else {}
    precedente = actuel.get("precedente")
    if actuel.get("generation") not in (None, generation):
        precedente = actuel["generation"]
    doc = {"schema": schemas.COMMUN, "schema_version": schemas.VERSION, "vue": "actif", "generation": generation,
           "manifest_sha256": sha256_fichier(dossier / "manifest.json"), "precedente": precedente, "origine": origine,
           "publie_le": publie_le}
    if ecrire(racines.commun_actif, doc):
        changements.append("commun-actif.json")
    for d in racines.commun.iterdir():
        if d.is_dir() and schemas.RE_GENERATION.fullmatch(d.name) and d.name not in (generation, precedente):
            shutil.rmtree(d)
