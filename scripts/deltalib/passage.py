"""Un passage de récupération pour un périmètre : sources, analyseurs, détection, fichier brut."""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from .analyseurs import ANALYSEURS
from .dates import analyser_date, aujourd_hui, maintenant_iso
from .etat import charger_etat, detecter, premier_passage, sources_connues
from .http import Client, mention_url_finale
from .modeles import Element, ErreurSource, FormatInattendu, empreinte_contenu
from .puces import ajouter_puces
from .revisions import comparer_phrases, textes_precedents
from .sources import Source
from .textes import normaliser_contenu

FENETRE_PREMIER_PASSAGE_JOURS = 30
FENETRE_AMORCAGE_SOURCE_JOURS = 7  # D30 : une source sans trace dans l'état est amorcée sur J-7, sauf option de source `amorcage_jours`
journal = logging.getLogger("delta")


@dataclass
class Echec:
    id: str
    url: str
    erreur: str
    partiel: bool = False

    def en_dict(self) -> dict:
        return {"id": self.id, "url": self.url, "erreur": self.erreur, "partiel": self.partiel}


@dataclass
class Bilan:
    perimetre: str
    fenetre_depuis: date | None
    borne: str | None
    nouveautes: list[Element]
    ignores: list[str]
    echecs: list[Echec]
    sources_traitees: list[str] = field(default_factory=list)
    elements_total: int = 0
    empreintes: dict = field(default_factory=dict)
    ignores_sources: dict = field(default_factory=dict)
    sources_amorcees: list[str] = field(default_factory=list)
    ignores_raisons: dict[str, str] = field(default_factory=dict)
    contenus_suivis: dict[str, str] = field(default_factory=dict)
    echeances: dict | None = None  # D71 : résumé à 14 jours (`echeances.resume_echeances`), écrit par fetch.py dans raw/echeances.json
    # attendu 6 (04/12/2026) : compteur projeté (copié dans l'état par --valider seulement) et alertes du deuxième échec
    echecs_consecutifs: dict = field(default_factory=dict)
    alertes_echecs: list[dict] = field(default_factory=list)

    def en_dict(self) -> dict:
        return {
            "perimetre": self.perimetre,
            "genere_le": maintenant_iso(),
            "fenetre_depuis": self.fenetre_depuis.isoformat() if self.fenetre_depuis else None,
            "borne": self.borne,
            "sources_traitees": self.sources_traitees,
            "elements_total": self.elements_total,
            "nouveautes": [e.en_dict() for e in self.nouveautes],
            "ignores": self.ignores,
            "ignores_sources": self.ignores_sources,
            "ignores_raisons": self.ignores_raisons,
            "sources_amorcees": self.sources_amorcees,
            "empreintes": self.empreintes,
            "contenus_suivis": self.contenus_suivis,
            "sources_en_echec": [e.en_dict() for e in self.echecs],
            "echecs_consecutifs": self.echecs_consecutifs,
            "alertes_echecs": self.alertes_echecs,
        }


def fenetre_amorcage(source: Source, jour: date, depuis: date | None) -> date:
    """D30 : début de la fenêtre d'amorçage d'une source sans trace : `--depuis`, sinon J moins l'option de source
    `amorcage_jours` (étape 2c : 120 pour les dépréciations, dont les annonces restent ouvertes des mois), sinon J-7."""
    return depuis or (jour - timedelta(days=int(source.options.get("amorcage_jours", FENETRE_AMORCAGE_SOURCE_JOURS))))


def identifiants_renouveles(source: Source, elements: list[Element], vus: dict) -> bool:
    """Une source connue dont la page a changé de gabarit rend des identifiants d'annonce tous nouveaux (dépréciations
    OpenAI, 13/11/2026 : `<source>-<date d'annonce>-<titre>` devient `<source>-<date de retrait>-<modèle>`) : sans cette
    règle, `sources_connues` la tient pour connue, aucune fenêtre ne s'applique (`fenetre` vaut None hors premier passage)
    et chaque annonce, déjà vue sous l'ancien gabarit, reviendrait une par une. Seules les sources à `etat_initial` sont
    concernées (pages lues en entier, pas des flux) ; les sections suivies (`options.sections`, identifiant stable) ne
    comptent pas. Vrai si la source rend au moins une annonce et qu'aucune n'est dans `vus` : elle est alors relue comme
    une première fois (fenêtre d'amorçage D30, regroupement `etat_initial`). La cause est dite par `annonces_deja_vues`."""
    if not source.options.get("etat_initial"):
        return False
    sections = _ids_sections(source)
    annonces = [e.id for e in elements if e.source_id == source.id and e.id not in sections]
    return bool(annonces) and not any(i in vus for i in annonces)


def _ids_sections(source: Source) -> set[str]:
    return {f"{source.id}-{c['id']}" for c in source.options.get("sections") or []}


def annonces_deja_vues(source: Source, vus: dict) -> bool:
    """c1 S6 (04/12/2026) : `vus` porte-t-il au moins une annonce de la source (hors sections suivies, élément d'état initial
    et échéances) ? Oui : des annonces déjà lues ne reviennent sous aucun de leurs identifiants, le gabarit a changé. Non :
    la source n'est connue que par sa trace D30 (`sources` de l'état, `sources_connues`) ou par ses sections ; elle rend ses
    premières annonces, ce n'est pas un changement de gabarit."""
    sections = _ids_sections(source)
    return any(isinstance(v, dict) and v.get("source_id") == source.id and i not in sections
               and not i.startswith(("etat-initial-", "echeance-")) for i, v in vus.items())


class Lecteur:
    """c1 S1 (04/12/2026) : client d'une source qui retient la réponse de sa dernière requête réussie. L'analyseur ne rend
    pas sa réponse avec son exception : sans cette trace, un échec levé sur une page redirigée ne citait l'URL finale que
    si l'analyseur l'avait écrite lui-même (un seul cas, `html_notes`). `derniere` est remise à None au début de chaque
    requête : un refus HTTP (`ErreurReseau`, qui cite déjà son URL finale) ne reprend pas la réponse d'une requête
    précédente. Toute autre méthode ou attribut est celui du client enveloppé."""

    def __init__(self, client):
        self._client = client
        self.derniere = None

    def get(self, *args, **kwargs):
        self.derniere = None
        self.derniere = self._client.get(*args, **kwargs)
        return self.derniere

    def __getattr__(self, nom):
        return getattr(self._client, nom)


def message_echec(texte: str, reponse) -> str:
    """c1 S1 : texte d'un `Echec`, suivi de l'URL finale quand la réponse lue a été redirigée. Seul endroit où le passage
    compose ce message : exception d'un analyseur, échec partiel, trou D4, signalement d'échéances, article illisible."""
    if reponse is None:
        return texte
    return texte + mention_url_finale(reponse.url, getattr(reponse, "redirections", ()))


def recuperer(sources: list[Source], client: Client, borne: str | None = None, retraits: dict | None = None,
              reponses: dict | None = None) -> tuple[list[Element], list[Echec], list[str], list[str]]:
    """Interroge chaque source ; un échec n'arrête pas les autres. Retourne (éléments, échecs, traitées, ignorés).
    `retraits` (facultatif, étape 2d) reçoit, par identifiant de source, (source, retraits extraits, signalements) ;
    `reponses` (facultatif, c1 S1), la dernière réponse lue de chaque source, pour les échecs signalés après `recuperer`."""
    elements: list[Element] = []
    echecs: list[Echec] = []
    traitees: list[str] = []
    ignores: list[str] = []
    for s in sources:
        analyser = ANALYSEURS[s.type]
        lecteur = Lecteur(client.pour_source(s) if isinstance(client, Client) else client)
        try:
            resultat = analyser(s, lecteur, borne)
        except ErreurSource as e:
            journal.warning("source %s en échec : %s", s.id, e)
            echecs.append(Echec(s.id, s.url, message_echec(f"{type(e).__name__}: {e}", lecteur.derniere)))
            continue
        except Exception as e:  # défaut d'un analyseur : signalé, jamais propagé aux autres sources
            journal.exception("source %s : erreur interne", s.id)
            echecs.append(Echec(s.id, s.url, message_echec(f"erreur interne {type(e).__name__}: {e}", lecteur.derniere)))
            continue
        if reponses is not None:
            reponses[s.id] = lecteur.derniere
        if resultat.partiel:
            journal.warning("source %s partielle : %s", s.id, resultat.partiel)
            echecs.append(Echec(s.id, s.url, message_echec(resultat.partiel, lecteur.derniere), partiel=True))
        if retraits is not None and resultat.retraits is not None:
            retraits[s.id] = (s, resultat.retraits, resultat.retraits_signales)
        if s.options.get("suivre_revisions"):
            for e in resultat.elements:
                e.empreinte = empreinte_contenu(e.contenu)
        trou = detecter_trou(resultat, borne)
        if trou:
            journal.warning("source %s : %s", s.id, trou)
            echecs.append(Echec(s.id, s.url, message_echec(trou, lecteur.derniere), partiel=True))
        journal.info("source %s : %d éléments", s.id, len(resultat.elements))
        elements.extend(resultat.elements)
        ignores.extend(resultat.ignores)
        traitees.append(s.id)
    return elements, echecs, traitees, ignores


def detecter_trou(resultat, borne: str | None) -> str | None:
    """D4 : si la date la plus ancienne vue par la source est postérieure à la borne, il peut manquer des entrées."""
    if not borne:
        return None
    plus_ancienne = resultat.plus_ancienne
    if plus_ancienne is None:
        dates = [e.date_publication for e in resultat.elements if e.date_publication]
        plus_ancienne = min(dates) if dates else None
    if plus_ancienne and plus_ancienne > borne:
        return f"trou possible entre {borne} et {plus_ancienne}"
    return None


def executer(perimetre: str, sources: list[Source], chemin_etat: Path, client: Client,
             depuis: date | None = None, aujourd_hui_=None) -> Bilan:
    etat = charger_etat(chemin_etat)
    jour = aujourd_hui_ or aujourd_hui()
    fenetre = depuis
    if fenetre is None and premier_passage(etat):
        fenetre = jour - timedelta(days=FENETRE_PREMIER_PASSAGE_JOURS)
        journal.info("premier passage sans état : fenêtre limitée à partir du %s", fenetre)
    # D4 : la borne est la date du dernier `--valider`, sinon le début de la fenêtre
    borne = analyser_date(etat.get("maj_le")) or (fenetre.isoformat() if fenetre else None)
    retraits_sources: dict = {}
    reponses: dict = {}
    elements, echecs, traitees, ignores_hist = recuperer(sources, client, borne, retraits_sources, reponses)
    # D30 : une source active sans aucune trace dans l'état reçoit la fenêtre d'amorçage (--depuis, sinon J-7),
    # même si l'état du périmètre existe déjà ; ses éléments plus anciens vont dans `ignores`.
    amorcees: list[str] = []
    renouvelees: set[str] = set()  # attendu 2 (04/12/2026) : sources connues relues après un changement de gabarit
    premieres_annonces: set[str] = set()  # c1 S6 : sources tracées relues parce qu'aucune de leurs annonces n'est inscrite
    fenetre_par_source: dict[str, date] = {}
    if not premier_passage(etat):
        connues = sources_connues(etat)
        for s in sources:
            if s.id not in traitees:
                continue
            if s.id not in connues:
                journal.info("source %s sans trace dans l'état : amorçage", s.id)
            elif identifiants_renouveles(s, elements, etat.get("vus", {})):
                if annonces_deja_vues(s, etat.get("vus", {})):
                    journal.info("source %s : aucun identifiant d'annonce connu (gabarit changé) : relue comme une première fois", s.id)
                    renouvelees.add(s.id)
                else:  # c1 S6 : source tracée (D30) dont aucune annonce n'a encore été inscrite
                    journal.info("source %s : premières annonces d'une source déjà tracée : relue comme une première fois", s.id)
                    premieres_annonces.add(s.id)
            else:
                continue
            amorcees.append(s.id)
            fenetre_par_source[s.id] = fenetre_amorcage(s, jour, depuis)
    elif depuis is None:  # premier passage du périmètre : fenêtre de 30 jours, sauf pour une source qui déclare la sienne
        for s in sources:
            if s.id in traitees and "amorcage_jours" in s.options:
                fenetre_par_source[s.id] = fenetre_amorcage(s, jour, None)
    nouveautes, ignores = detecter(elements, etat, fenetre, fenetre_par_source)
    # D76 : les textes restent en lecture seule jusqu'à --valider, même lors d'un amorçage.
    precedents = textes_precedents(chemin_etat.parent.parent, perimetre,
                                   {e.id: etat["vus"][e.id]["empreinte"] for e in nouveautes if e.revision})
    ignores_raisons = {}
    for e in nouveautes:
        if e.revision and e.id in precedents:
            e.changements = comparer_phrases(precedents[e.id], e.contenu)
            if not any(e.changements[k] for k in ("ajoutees", "retirees", "modifiees")):
                ignores.append(e.id)
                ignores_raisons[e.id] = "revision_de_forme"
    nouveautes = [e for e in nouveautes if e.id not in ignores_raisons]
    # Étape 2a : une source à option `amorcage_silencieux` (index d'articles d'aide, éléments non datés) n'annonce rien à
    # sa première lecture : l'existant va dans `ignores`, `--valider` l'inscrit comme référence pour les passages suivants.
    premieres = {s.id for s in sources if s.id in traitees and (premier_passage(etat) or s.id in amorcees)}
    silencieuses = {s.id for s in sources if s.options.get("amorcage_silencieux") and s.id in premieres}
    reference_silencieuse = {sid: sum(1 for e in nouveautes if e.source_id == sid) for sid in silencieuses}
    if silencieuses:
        ignores = sorted(set(ignores) | {e.id for e in nouveautes if e.source_id in silencieuses})
        nouveautes = [e for e in nouveautes if e.source_id not in silencieuses]
    nouveautes, ignores = regrouper_etat_initial(perimetre, sources, premieres, nouveautes, ignores, reference_silencieuse,
                                                 renouvelees, premieres_annonces)
    nouveautes = echeances_du_jour(retraits_sources, etat, jour, echecs, reponses) + nouveautes  # non datées : en tête, comme `detecter` (D3)
    lire_articles(nouveautes, sources, client, echecs)
    ajouter_puces(nouveautes, sources)  # D95 : après la lecture des articles, `contenu` est définitif
    vus = etat.get("vus", {})
    ignores = sorted(set(ignores) | {i for i in ignores_hist if i not in vus})
    par_id = {e.id: e for e in elements}
    ignores_sources = {i: (par_id[i].source_id if i in par_id else _source_de_l_historique(i, sources)) for i in ignores}
    empreintes = {e.id: e.empreinte for e in elements if e.empreinte}
    contenus_suivis = {e.id: normaliser_contenu(e.contenu).strip() for e in elements if e.empreinte}
    from .echeances import resume_echeances
    resume = resume_echeances(perimetre, sources, retraits_sources, echecs, jour, maintenant_iso())
    # attendu 6 : compteur d'échecs consécutifs projeté depuis l'état validé (un jour = une période) ; seules les sources
    # actives sont lues, une source `bloque` ou `desactive` n'est donc ni comptée ni alertée
    from .echecs_consecutifs import avancer, motifs
    compteur, alertes = avancer(perimetre, etat.get("echecs_consecutifs"), [s.id for s in sources if s.active],
                                motifs(echecs), jour.isoformat())
    return Bilan(perimetre, fenetre, borne, nouveautes, ignores, echecs, traitees, len(elements), empreintes,
                 ignores_sources, amorcees, ignores_raisons, contenus_suivis, resume, compteur, alertes)


_RE_DATE_ECHEANCE = re.compile(r"(\d{4}-\d{2}-\d{2})-j\d+$")


def echeances_du_jour(retraits_sources: dict, etat: dict, jour: date, echecs: list[Echec],
                      reponses: dict | None = None) -> list[Element]:
    """Étape 2d : éléments d'échéance des sources qui déclarent `echeances`. Hors de la fenêtre d'amorçage et du regroupement
    de l'état initial (leur identifiant `echeance-…` est propre à l'échéance, pas à l'annonce) : seul le suivi des identifiants
    déjà vus (`detecter`, `state/<p>.json`) écarte une échéance déjà signalée. Triées par date de retrait croissante."""
    from .echeances import produire_echeances
    produits: list[Element] = []
    for s, retraits, signales in retraits_sources.values():
        elements, message = produire_echeances(s, retraits, signales, jour)
        if message:
            journal.warning("source %s : %s", s.id, message)
            echecs.append(Echec(s.id, s.url, message_echec(message, (reponses or {}).get(s.id)), partiel=True))
        produits.extend(elements)
    nouvelles, _ = detecter(produits, etat, None)
    return sorted(nouvelles, key=lambda e: (_RE_DATE_ECHEANCE.search(e.id).group(1), e.id))


def _ligne_page(e: Element) -> str:
    """Une ligne pour l'état initial : titre, adresse et première phrase de la page (160 caractères au plus)."""
    resume = next((l.strip() for l in e.contenu.splitlines() if l.strip() and not l.lstrip().startswith(("#", ">", "|", "-", "*", "<"))), "")
    resume = resume if len(resume) <= 160 else resume[:157].rsplit(" ", 1)[0] + "…"
    return f"- {e.titre} ({e.url})" + (f" : {resume}" if resume else "")


def regrouper_etat_initial(perimetre: str, sources: list[Source], premieres: set[str], nouveautes: list[Element],
                           ignores: list[str], reference_silencieuse: dict[str, int],
                           renouvelees: set[str] = frozenset(), premieres_annonces: set[str] = frozenset()
                           ) -> tuple[list[Element], list[str]]:
    """Étape 2a : les sources à option `etat_initial` (valeur = titre de l'élément) n'annoncent pas chacune leur état à la
    première lecture : un seul élément, une ligne par page, remplace leurs nouveautés. Les pages elles-mêmes vont dans
    `ignores` (avec leur empreinte) : `--valider` les inscrit, et une modification ultérieure revient en révision page
    par page. Les index d'articles lus en silence y figurent en une ligne (nombre d'articles enregistrés comme référence).
    Une source relue après un changement de gabarit (`renouvelees`, `identifiants_renouveles`) a déjà eu son état initial :
    l'élément porte alors un identifiant propre à ce nouveau jeu d'annonces et le dit, au lieu de reprendre un id déjà vu.
    c1 S6 : une source tracée dont aucune annonce n'était inscrite (`premieres_annonces`) n'a pas changé de gabarit ;
    l'élément le dit et prend son propre suffixe (`-premieres-`), distinct de `-gabarit-`."""
    groupes: dict[str, list[Source]] = {}
    for s in sources:
        titre = s.options.get("etat_initial")
        if titre and s.id in premieres:
            groupes.setdefault(titre, []).append(s)
    for titre, membres in groupes.items():
        ids = {m.id for m in membres}
        pages = [e for e in nouveautes if e.source_id in ids and not e.revision]
        lignes = [_ligne_page(e) for e in pages]
        lignes += [f"- Index {m.url} : {reference_silencieuse[m.id]} article(s) de ce sujet enregistré(s) comme référence ; "
                   "les prochains nouveaux articles seront signalés un par un"
                   for m in membres if reference_silencieuse.get(m.id)]
        if not lignes:
            continue
        premier = pages[0] if pages else None
        ident = f"etat-initial-{perimetre}-{hashlib.sha1(','.join(sorted(ids)).encode()).hexdigest()[:8]}"
        relues = sorted(ids & set(renouvelees))
        debuts = sorted(ids & set(premieres_annonces))
        empreinte_pages = hashlib.sha1(",".join(sorted(e.id for e in pages)).encode()).hexdigest()[:8]
        if relues:
            ident += "-gabarit-" + empreinte_pages
            lignes.insert(0, f"Gabarit de page changé ({', '.join(relues)}) : identifiants d'annonce tous nouveaux, état relu en un "
                             "seul élément au lieu d'une nouveauté par annonce ; les prochains changements reviendront un par un.")
        elif debuts:
            ident += "-premieres-" + empreinte_pages
        if debuts:
            lignes.insert(0, f"Premières annonces d'une source déjà suivie ({', '.join(debuts)}) : aucune de ses annonces n'était "
                             "encore inscrite, état lu en un seul élément au lieu d'une nouveauté par annonce ; les prochaines "
                             "reviendront une par une.")
        element = Element(id=ident, produit=(premier.produit if premier else membres[0].produit), titre=titre, version=None,
                          date_publication=None, url=(premier.url if premier else membres[0].url),
                          contenu=f"Première lecture des sources suivies : état actuel de {len(pages)} élément(s) (pages d'aide, annonces).\n" + "\n".join(lignes),
                          source_id=(premier.source_id if premier else membres[0].id), officielle=all(m.officielle for m in membres))
        retirees = {e.id for e in pages}
        nouveautes = [element] + [e for e in nouveautes if e.id not in retirees]
        ignores = sorted(set(ignores) | retirees)
    return nouveautes, ignores


TAILLE_MAX_MARKDOWN = 6000


def texte_markdown(texte: str) -> str:
    """Étape 2a : début d'un article d'aide en Markdown, pour `contenu` ; page vide ou HTML reçue : FormatInattendu."""
    if not texte.strip() or "<html" in texte[:500].lower():
        raise FormatInattendu("article Markdown vide ou page HTML reçue")
    lignes = [l for l in texte.splitlines() if not l.startswith("> For the complete documentation index")]
    res = "\n".join(lignes).strip()
    return res if len(res) <= TAILLE_MAX_MARKDOWN else res[:TAILLE_MAX_MARKDOWN].rsplit("\n", 1)[0] + "\n[… texte tronqué]"


class PlafondDepasse(RuntimeError):
    pass


def lire_articles(nouveautes: list[Element], sources: list[Source], client: Client, echecs: list[Echec], limite: int | None = None) -> None:
    """A1 (26/09) : pour une source à option `lire_articles`, chaque nouvel article est lu (un GET) et son texte
    principal remplace le résumé de la liste dans `contenu`. Un article illisible garde le résumé et remonte en
    `sources_en_echec` (partiel), jamais en contenu vide."""
    from .analyseurs.html_notes import texte_article, hote_article_admis
    lues = {s.id: s.options["lire_articles"] for s in sources if s.options.get("lire_articles")}
    from .couches.config import charger
    limite = charger()["limites"]["lectures_articles"] if limite is None else limite
    nombre = sum(1 for e in nouveautes if e.source_id in lues and e.url)
    if nombre > limite:
        raise PlafondDepasse(f"PLAFOND_ARTICLES : {nombre} lectures demandées, limite {limite} ; aucune lecture d’article")
    par_id = {s.id: s for s in sources}
    for e in nouveautes:
        if e.source_id not in lues or not e.url:
            continue
        lecteur = None
        try:
            source = par_id[e.source_id]
            if not hote_article_admis(e.url, source):
                raise FormatInattendu("hôte d’article non déclaré")
            lecteur = Lecteur(client.pour_source(source) if isinstance(client, Client) else client)
            if lues[e.source_id] == "markdown":  # étape 2a : article d'aide servi en Markdown (`<url>.md`)
                e.contenu = texte_markdown(lecteur.get(e.url if e.url.endswith(".md") else e.url + ".md",
                                                      accept="text/markdown").texte)
            else:
                e.contenu = texte_article(lecteur.get(e.url, accept="text/html").texte)
        except ErreurSource as err:
            echecs.append(Echec(e.source_id, e.url, message_echec(f"article illisible : {type(err).__name__}: {err}",
                                                                  lecteur and lecteur.derniere), partiel=True))
            journal.warning("source %s : article %s illisible : %s", e.source_id, e.url, err)


def _source_de_l_historique(ident: str, sources: list[Source]) -> str | None:
    """Un identifiant d'historique (`<produit>-<version>`) vient de la source `github_changelog` de ce produit."""
    for s in sources:
        if s.type == "github_changelog" and ident.startswith(f"{s.produit}-"):
            return s.id
    return None
