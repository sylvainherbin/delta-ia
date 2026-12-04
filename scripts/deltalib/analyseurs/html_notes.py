"""Pages de notes de version datées, en Markdown (`### <date>`) ou en HTML, et listes d'articles avec <time>.

Formats (option `format`) :
- `markdown_date` : titres `### September 22, 2026` ; une entrée par date, identifiée `<source>-<date>`,
  titrée par ses intertitres en gras `**Titre**` s'il y en a.
- `html_date`     : même logique sur une page HTML (<h3> datés, <p><b>Titre</b></p>).
- `html_time_liens` : entrée datée dans un lien ou une carte <article> : le lien est l'URL et l'identifiant, le titre est l'intertitre.
- `html_resources_liste` : liste d'articles de claude.com/resources/articles (ex-blog, 07/10/2026) : un élément par carte de la première page.
- `html_changelog` : claude.com/changelog (notes des apps Claude, 04/12/2026) : cartes `article[data-post]`, une entrée par date.
- `annonces_datees` : pages de dépréciations des modèles (étape 2c) : une annonce par titre `### AAAA-MM-JJ: titre` sous les
  sections parentes déclarées, plus, si déclarées, des sections suivies en entier (tableau d'état des modèles, préavis).
  Option `echeances: true` (étape 2d) : les retraits des tableaux de chaque annonce sont aussi extraits (`deltalib.echeances`).
Le format est détecté d'après la réponse si l'option est absente.
"""

from __future__ import annotations

import re
import logging
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from ..dates import analyser_date
from ..kb.markdown import nettoyer
from ..modeles import Element, FormatInattendu, ResultatSource

_RE_H3 = re.compile(r"^###\s+(.+?)\s*$", re.M)
_RE_GRAS_SEUL = re.compile(r"^\*\*(.+?)\*\*\s*$")
# CSS Modules : préfixes de compilation variables, suffixes communs aux gabarits
# de septembre et du 03/11/2026 (FeaturedGrid…__featured -> W1FydW_featured).
_RE_CARTE_NEWSROOM = re.compile(r"_(?:summary|carousel-info-body|featured|tile)$")
_RE_RESUME_NEWSROOM = re.compile(r"(?:_|-)(?:summary|description)$")
_journal = logging.getLogger(__name__)


def _nom(source) -> str:
    return source.options.get("nom") or source.id


def _element_date(source, date_txt: str, corps: str, ancre: str | None, titres: list[str]) -> Element:
    """Une entrée par date (D1) : id `<source>-<date>`, titre = intertitres en gras s'il y en a."""
    date_iso = analyser_date(date_txt)
    if date_iso is None:
        raise FormatInattendu(f"titre de section sans date reconnaissable : {date_txt!r}")
    base = source.options.get("url_publique", source.url)
    titre = " ; ".join(titres) if titres else f"{_nom(source)} — {date_iso}"
    return Element(id=f"{source.id}-{date_iso}", produit=source.produit, titre=titre, version=None,
                   date_publication=date_iso, url=f"{base}#{ancre}" if ancre else base, contenu=corps,
                   source_id=source.id, officielle=source.officielle)


def parser_markdown_date(texte: str, source) -> list[Element]:
    titres = list(_RE_H3.finditer(texte))
    if not titres:
        raise FormatInattendu("aucun titre `### <date>` trouvé")
    elements: list[Element] = []
    vus: dict[str, Element] = {}
    for i, m in enumerate(titres):
        fin = titres[i + 1].start() if i + 1 < len(titres) else len(texte)
        corps = texte[m.end():fin]
        # couper avant un éventuel `## Mois AAAA` suivant
        corps = re.split(r"^##\s+[^#]", corps, maxsplit=1, flags=re.M)[0].strip()
        if not corps:
            continue
        gras = [g.group(1).strip() for l in corps.splitlines() if (g := _RE_GRAS_SEUL.match(l.strip()))]
        e = _element_date(source, m.group(1), corps, None, gras)
        if e.id in vus:  # même date répétée dans la page : on fusionne
            vus[e.id].contenu += "\n\n" + corps
        else:
            vus[e.id] = e
            elements.append(e)
    if not elements:
        raise FormatInattendu("titres datés trouvés mais aucune section avec du contenu")
    return elements


def parser_html_date(html: str, source) -> list[Element]:
    soup = BeautifulSoup(html, "html.parser")
    zone = soup.find("article") or soup.find("main") or soup.body or soup
    h3s = [h for h in zone.find_all("h3") if analyser_date(h.get_text(" ", strip=True))]
    if not h3s:
        raise FormatInattendu("aucun <h3> daté trouvé")
    elements: list[Element] = []
    vus: dict[str, Element] = {}
    for h in h3s:
        blocs: list[str] = []
        gras: list[str] = []
        for el in h.find_all_next():
            if el.name in ("h2", "h3"):
                break
            if el.name not in ("p", "li"):
                continue
            t = el.get_text(" ", strip=True)
            if not t:
                continue
            b = el.find(["b", "strong"])
            if el.name == "p" and b and b.get_text(" ", strip=True) == t and not b.find("a"):
                gras.append(t)
            blocs.append(t)
        if not blocs:
            continue
        e = _element_date(source, h.get_text(" ", strip=True), "\n\n".join(blocs), h.get("id"), gras)
        if e.id in vus:
            vus[e.id].contenu += "\n\n" + e.contenu
        else:
            vus[e.id] = e
            elements.append(e)
    if not elements:
        raise FormatInattendu("<h3> datés trouvés mais sans contenu")
    return elements


def hote_article_admis(url: str, source) -> bool:
    try:
        adresse, origine = urlparse(url), urlparse(source.url)
        schemas = ("https", "http") if origine.scheme == "http" or source.options.get("autoriser_http") is True else ("https",)
        return adresse.scheme in schemas and adresse.netloc == origine.netloc and adresse.username is None
    except ValueError:
        return False


def parser_html_time_liens(html: str, source) -> list[Element]:
    soup = BeautifulSoup(html, "html.parser")
    times = soup.find_all("time")
    if not times:
        raise FormatInattendu("aucune balise <time> trouvée")
    elements: list[Element] = []
    vus: set[str] = set()
    ignores = 0
    ignores_hors_chrome = 0
    for t in times:
        # Ancien gabarit : date, titre et lien partageaient le même <a>.
        a = t.find_parent("a")
        titre_el = None
        carte = None
        if a is not None and a.get("href"):
            titre_el = a.find(["h1", "h2", "h3", "h4", "h5"])
            titre_el = titre_el or a.find(class_=lambda c: c and "title" in c.lower())
        else:
            # Gabarit actuel : date et lien de titre sont frères dans une carte,
            # soit la grille FeaturedGrid, la ligne TableView, soit le carrousel.
            carte = next((p for p in t.parents if any(
                isinstance(c, str) and _RE_CARTE_NEWSROOM.search(c)
                for c in (p.get("class") or []))), None)
            if carte is None:
                ignores += 1
                if not any(p.name in ("footer", "header") for p in t.parents):
                    ignores_hors_chrome += 1
                continue
            titre_el = carte.find(["h1", "h2", "h3", "h4", "h5"])
            if titre_el is None:
                titre_el = carte.find(class_=lambda c: c and "title" in c.lower())
            a = titre_el.find_parent("a") if titre_el is not None else None
            if a is None or not a.get("href"):
                raise FormatInattendu("carte avec <time> sans lien de titre : gabarit changé ?")
        url = urljoin(source.url, a["href"])
        if not hote_article_admis(url, source):
            continue
        if url in vus:
            continue
        titre = titre_el.get_text(" ", strip=True) if titre_el else None
        if not titre:
            raise FormatInattendu(f"carte {url} sans titre : gabarit changé ?")
        date_iso = analyser_date(t.get("datetime") or t.get_text(" ", strip=True))
        resume = a.find("p")
        if resume is None and carte is not None:
            # Table et carrousel : le résumé est frère du lien de titre.
            resume = carte.find(class_=_RE_RESUME_NEWSROOM)
        vus.add(url)
        elements.append(Element(id=url, produit=source.produit, titre=titre, version=None, date_publication=date_iso,
                                url=url, contenu=resume.get_text(" ", strip=True) if resume else "",
                                source_id=source.id, officielle=source.officielle))
    if not elements and ignores_hors_chrome:
        raise FormatInattendu("balises <time> hors footer/header sans entrée reconnue : gabarit changé ?")
    if not elements:
        raise FormatInattendu("balises <time> présentes mais aucune entrée reconnue : gabarit changé ?")
    if ignores:
        _journal.warning("%s : %d balise(s) <time> hors conteneur reconnu ignorée(s)", source.id, ignores)
    return elements


def parser_resources_liste(html: str, source) -> tuple[list[Element], str | None]:
    """Blog de claude.com, 07/10/2026 : `claude.com/blog` redirige (308) vers `claude.com/resources/articles`, page Next.js
    rendue côté serveur sans balise <time> ni flux. Chaque article est une carte `a[class*=ResourceCard]` : lien
    relatif `/resources/articles/<slug>`, date en toutes lettres (`Oct 6, 2026`) dans l'élément `*meta*`, titre dans le
    premier <h2>/<h3>/<h4>, résumé dans `*excerpt*`, produits dans `*productTag*`. Le carrousel de tête répète des cartes
    de la grille : doublons ignorés. Les cartes vers un autre domaine (anthropic.com, claude.dev) sont ignorées, la
    newsroom les couvre. Option `prefixe_id` : l'identifiant (D1) reste `<prefixe_id><slug>`, celui des articles déjà
    vus à l'adresse `/blog/<slug>`, l'URL lue étant l'adresse finale. Seule la première page est lue : la plus
    ancienne date vue est rendue pour la détection de trou (D4). Aucune carte, carte sans titre, sans lien ou sans
    date reconnaissable : FormatInattendu, jamais une liste vide silencieuse."""
    soup = BeautifulSoup(html, "html.parser")
    cartes = soup.select('a[class*="ResourceCard"][href]')
    if not cartes:
        raise FormatInattendu("aucune carte `ResourceCard` : gabarit de claude.com/resources/articles changé ?")
    prefixe = source.options.get("prefixe_id")
    elements: list[Element] = []
    vus: set[str] = set()
    dates: list[str] = []
    for c in cartes:
        url = urljoin(source.url, c["href"])
        adresse = urlparse(url)
        if not hote_article_admis(url, source) or not adresse.path.startswith("/resources/articles/"):
            continue
        titre_el = c.find(["h2", "h3", "h4"])
        date_el = c.select_one('[class*="meta"]')
        if titre_el is None or not titre_el.get_text(strip=True) or date_el is None:
            raise FormatInattendu(f"carte {url} sans titre ou sans date : gabarit changé ?")
        date_iso = analyser_date(date_el.get_text(" ", strip=True))
        if date_iso is None:
            raise FormatInattendu(f"date illisible dans la carte {url} : {date_el.get_text(' ', strip=True)!r}")
        ident = prefixe + adresse.path.rsplit("/", 1)[-1] if prefixe else url
        if ident in vus:
            continue
        vus.add(ident)
        dates.append(date_iso)
        resume = c.select_one('[class*="excerpt"]')
        produits = [x.get_text(" ", strip=True) for x in c.select('[class*="productTag"]')]
        contenu = "\n".join(x for x in (resume.get_text(" ", strip=True) if resume else "",
                                        ("Produits : " + ", ".join(produits)) if produits else "") if x)
        elements.append(Element(id=ident, produit=source.produit, titre=titre_el.get_text(" ", strip=True), version=None,
                                date_publication=date_iso, url=url, contenu=contenu,
                                source_id=source.id, officielle=source.officielle))
    if not elements:
        raise FormatInattendu("cartes présentes mais aucune vers /resources/articles/ : gabarit changé ?")
    return elements, min(dates)


def parser_html_changelog(html: str, source) -> list[Element]:
    """Notes des apps Claude, 04/12/2026 : l'article d'aide des notes de version (variante `.md` comprise) redirige vers
    claude.com/changelog, page HTML sans Markdown ni flux (`/changelog.md` et `/changelog/rss.xml` : 404). Chaque entrée
    est une carte `article[data-post]` : date en toutes lettres (`Dec 2, 2026`) dans un <span>, titre et lien
    `/changelog/<slug>` dans le <h2>, résumé dans les <p>, étiquettes en liens `?product=…`. Une entrée par date (D1,
    comme `markdown_date`) : l'identifiant `<source>-<date>` reste celui des notes lues sur le centre d'aide, une date
    déjà vue n'est pas réannoncée ; une carte par puce (« **titre** : résumé (lien) »). Aucune carte, carte sans titre,
    sans lien ou sans date lisible : FormatInattendu, jamais une liste vide silencieuse."""
    soup = BeautifulSoup(html, "html.parser")
    cartes = soup.select("article[data-post]")
    if not cartes:
        raise FormatInattendu("aucune carte `article[data-post]` : gabarit de claude.com/changelog changé ?")
    par_date: dict[str, tuple[str, list[str], list[str]]] = {}
    for c in cartes:
        lien = c.select_one("h2 a[href]")
        if lien is None or not lien.get_text(strip=True):
            raise FormatInattendu("carte du changelog sans titre ni lien : gabarit changé ?")
        url = urljoin(source.url, lien["href"])
        titre = lien.get_text(" ", strip=True)
        date_txt = next((s.get_text(" ", strip=True) for s in c.find_all("span")
                         if analyser_date(s.get_text(" ", strip=True))), None)
        if date_txt is None:
            raise FormatInattendu(f"carte {url} sans date lisible : gabarit changé ?")
        resume = " ".join(p.get_text(" ", strip=True) for p in c.find_all("p"))
        date_iso = analyser_date(date_txt)
        _, titres, puces = par_date.setdefault(date_iso, (date_txt, [], []))
        titres.append(titre)
        puces.append(f"- **{titre}**" + (f" : {resume}" if resume else "") + f" ({url})")
    return [_element_date(source, date_txt, "\n".join(puces), None, titres)
            for date_txt, titres, puces in par_date.values()]


TAILLE_MAX_ARTICLE = 20000  # caractères gardés du texte principal d'un article (le début porte l'essentiel)
TAILLE_MIN_ARTICLE = 200


def texte_article(html: str) -> str:
    """A1 (26/09) : texte principal d'un article de la newsroom, pour `contenu`. Le plus long <article> de la page,
    sinon <main> ; titres, paragraphes et puces, un bloc par ligne. Gabarit changé ou texte trop court :
    FormatInattendu, jamais un contenu vide."""
    soup = BeautifulSoup(html, "html.parser")
    candidats = soup.find_all("article") or soup.find_all("main")
    if not candidats:
        raise FormatInattendu("article sans <article> ni <main> : gabarit changé ?")
    zone = max(candidats, key=lambda e: len(e.get_text(" ", strip=True)))
    for bruit in zone.find_all(["script", "style", "nav", "aside", "noscript", "svg", "button", "form"]):
        bruit.decompose()
    blocs, vus = [], set()
    for b in zone.find_all(["h1", "h2", "h3", "h4", "p", "li"]):
        if b.find_parent(["li", "p"]) and b.name in ("p", "li"):
            continue  # paragraphe dans une puce : le texte est déjà pris avec la puce
        t = re.sub(r"\s+", " ", b.get_text(" ", strip=True)).replace(" .", ".").replace(" ,", ",")
        if t and t not in vus:
            vus.add(t)
            blocs.append(t)
    texte = "\n".join(blocs)
    if len(texte) < TAILLE_MIN_ARTICLE:
        raise FormatInattendu(f"texte de l'article trop court ({len(texte)} caractères) : gabarit changé ?")
    if len(texte) > TAILLE_MAX_ARTICLE:
        texte = texte[:TAILLE_MAX_ARTICLE].rsplit("\n", 1)[0] + "\n[… texte tronqué]"
    return texte


def parser_sections_suivies(texte: str, source) -> list[Element]:
    """O2 (26/09) : page Markdown suivie par empreinte de section (option `suivre_revisions`). Chaque section de
    `options.sections` ({id, titre: regex, portee: complete|chapeau}) donne un élément non daté `<source>-<id>` :
    une modification de la section le fait revenir en révision. `chapeau` = texte avant le premier sous-titre.
    Section introuvable ou vide : FormatInattendu."""
    from ..kb.markdown import sections as decouper
    lignes, secs = decouper(texte)
    base = re.sub(r"\.md(?=\?|$)", "", source.url)
    res: list[Element] = []
    for conf in source.options.get("sections") or []:
        rx = re.compile(conf["titre"], re.I)
        sec = next((s for s in secs if rx.search(s.titre)), None)
        if sec is None:
            raise FormatInattendu(f"section « {conf['titre']} » introuvable : gabarit changé ?")
        fin = sec.fin
        if conf.get("portee") == "chapeau":
            fin = next((s.debut for s in secs if s.debut > sec.debut and s.niveau > sec.niveau), sec.fin)
        corps = "\n".join(lignes[sec.debut + 1:fin]).strip()
        if not corps:
            raise FormatInattendu(f"section « {sec.titre} » vide")
        ancre = re.sub(r"[^a-z0-9-]", "", re.sub(r"\s+", "-", sec.titre.lower()))
        res.append(Element(id=f"{source.id}-{conf['id']}", produit=source.produit,
                           titre=f"{_nom(source)} — {sec.titre}", version=None, date_publication=None,
                           url=f"{base}#{ancre}" if conf.get("portee") != "chapeau" else base, contenu=corps,
                           source_id=source.id, officielle=source.officielle))
    if not res:
        raise FormatInattendu("aucune section suivie déclarée (options.sections)")
    return res


def _slug(texte: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", texte.lower()).strip("-")[:60].strip("-")


_RE_TITRE_ANNONCE = re.compile(r"^(\d{4}-\d{2}-\d{2})\s*:\s*(.*)$")


def _parents(secs, source):
    """(déclaration, section) de chaque parent de `options.parents`. Parent introuvable : FormatInattendu, sauf s'il est
    déclaré `facultatif: true` (section apparue avec un gabarit, absente des pages plus anciennes)."""
    for conf in source.options.get("parents") or []:
        rx = re.compile(conf["titre"], re.I)
        parent = next((s for s in secs if rx.search(s.titre)), None)
        if parent is None:
            if conf.get("facultatif"):
                continue
            raise FormatInattendu(f"section « {conf['titre']} » introuvable : gabarit changé ?")
        yield conf, parent


@dataclass
class RangeeParent:
    """Une ligne d'un tableau de retraits posé directement sous un parent (gabarit OpenAI du 13/11/2026)."""
    parent: object  # kb.markdown.Section
    entetes: list[str]
    cellules: list[str]  # complétée à la largeur des en-têtes
    colonnes: dict  # `echeances._colonnes` : date, modele, remplacement, update, annonce
    prose: str  # texte du parent hors tableaux


def rangees_parents(lignes: list[str], secs, source):
    """Lignes des tableaux de retraits posés directement sous un parent déclaré, avant son premier sous-titre : la page
    des dépréciations OpenAI n'a plus, depuis le 13/11/2026, de titre `### AAAA-MM-JJ: …` ; chaque parent porte UN tableau
    « Shutdown date | Affected model | … | Notice date ». Un tableau sans colonne de date n'est pas un tableau de retraits.
    Partagé par `parser_annonces_datees` (une annonce par ligne) et `echeances.extraire_retraits` (un retrait par ligne)."""
    from ..echeances import _colonnes, _prose, _tableaux
    for _, parent in _parents(secs, source):
        fin = next((s.debut for s in secs if parent.debut < s.debut < parent.fin), parent.fin)
        corps = lignes[parent.debut + 1:fin]
        prose = _prose(corps)
        for entetes, rangees in _tableaux(corps):
            col = _colonnes(entetes)
            if col is None:
                continue
            for r in rangees:
                yield RangeeParent(parent, entetes, r + [""] * (len(entetes) - len(r)), col, prose)


def _annonces(secs, source):
    """Annonces des sections parentes déclarées (`options.parents`) : (section, date ISO ou None, identifiant de base).
    Une annonce sans date n'est retenue que sous un parent `sans_date: true`. Parent introuvable ou date invalide :
    FormatInattendu. Partagé par `parser_annonces_datees` et l'extraction des retraits (`deltalib.echeances`). Les
    tableaux posés directement sous un parent sont lus par `rangees_parents`."""
    for conf, parent in _parents(secs, source):
        for sec in secs:
            if sec.niveau != parent.niveau + 1 or not (parent.debut < sec.debut < parent.fin):
                continue
            m = _RE_TITRE_ANNONCE.match(sec.titre)
            if m:
                date_iso = analyser_date(m.group(1))
                if date_iso is None:
                    raise FormatInattendu(f"titre d'annonce avec une date invalide : {sec.titre!r}")
                yield sec, date_iso, f"{source.id}-{date_iso}-{_slug(m.group(2)) or 'annonce'}"
            elif conf.get("sans_date"):
                yield sec, None, f"{source.id}-{_slug(sec.titre) or 'annonce'}"


def _annonces_des_rangees(lignes: list[str], secs, source, base: str, vus: set[str]) -> list[Element]:
    """Gabarit à tableau sous le parent : une annonce par ligne datée, `<source>-<date de retrait>-<modèle normalisé>`
    (identifiant stable, indépendant de l'ordre de la page), datée de sa colonne « Notice date » (`null` sans elle).
    Le corps est la ligne, colonne par colonne, précédée du parent : un changement de statut, de remplacement, ou le
    passage de « Upcoming » à « Past » la fait revenir en révision (`suivre_revisions`). Une date de retrait illisible
    ne donne pas d'annonce : `echeances.extraire_retraits` la signale (`date_illisible`), jamais devinée."""
    from ..echeances import ancre, lire_date_retrait, normaliser_modele
    res: list[Element] = []
    for rangee in rangees_parents(lignes, secs, source):
        col, r = rangee.colonnes, rangee.cellules
        modele = nettoyer(r[col["modele"]]) if col["modele"] is not None else rangee.parent.titre
        iso, _ = lire_date_retrait(r[col["date"]])
        if not normaliser_modele(modele) or iso is None:
            continue
        annonce = lire_date_retrait(r[col["annonce"]])[0] if col["annonce"] is not None else None
        ident = unique = f"{source.id}-{iso}-{normaliser_modele(modele)}"
        n = 2
        while unique in vus:  # même modèle et même date deux fois : suffixe stable selon l'ordre de la page
            unique, n = f"{ident}-{n}", n + 1
        vus.add(unique)
        corps = [f"Retrait de {modele} le {iso} (section « {rangee.parent.titre} »)."]
        corps += [f"{nettoyer(h)} : {nettoyer(v)}" for h, v in zip(rangee.entetes, r) if nettoyer(h)]
        res.append(Element(id=unique, produit=source.produit, titre=f"{_nom(source)} — {modele} : retrait le {iso}",
                           version=None, date_publication=annonce, url=f"{base}#{ancre(rangee.parent.titre, source)}",
                           contenu="\n".join(corps), source_id=source.id, officielle=source.officielle))
    return res


def parser_annonces_datees(texte: str, source) -> list[Element]:
    """Étape 2c (01/10) : page de dépréciations, en Markdown. `options.parents` liste les sections parentes
    ({titre: regex, sans_date: bool}) ; chaque titre de niveau suivant est une annonce, élément `<source>-<date>-<slug>`
    (date lue dans le titre `AAAA-MM-JJ: titre`, jamais devinée). Une annonce sans date n'est retenue que sous un parent
    `sans_date: true` (annonces en attente), son identifiant est alors `<source>-<slug>` et sa date `null`. Le corps
    comprend les sous-titres : une note « retired » ajoutée ou un tableau modifié fait revenir l'annonce en révision
    (`suivre_revisions`). `options.sections` (facultatif, même format que `sections_suivies`) ajoute des sections suivies
    en entier. Parent introuvable, titre de date invalide ou aucune annonce ni section : FormatInattendu."""
    from ..kb.markdown import sections as decouper
    lignes, secs = decouper(texte)
    base = re.sub(r"\.md(?=\?|$)", "", source.options.get("url_publique", source.url))
    res: list[Element] = parser_sections_suivies(texte, source) if source.options.get("sections") else []
    vus = {e.id for e in res}
    if not (source.options.get("parents") or []) and not res:
        raise FormatInattendu("aucune section parente ni section suivie déclarée (options.parents, options.sections)")
    for sec, date_iso, ident in _annonces(secs, source):
        corps = "\n".join(lignes[sec.debut + 1:sec.fin]).strip()
        if not corps:
            raise FormatInattendu(f"annonce « {sec.titre} » sans contenu")
        n, unique = 2, ident
        while unique in vus:  # deux annonces du même jour au titre identique : suffixe stable selon l'ordre de la page
            unique, n = f"{ident}-{n}", n + 1
        vus.add(unique)
        res.append(Element(id=unique, produit=source.produit, titre=f"{_nom(source)} — {sec.titre}", version=None,
                           date_publication=date_iso, url=base, contenu=corps, source_id=source.id,
                           officielle=source.officielle))
    res += _annonces_des_rangees(lignes, secs, source, base, vus)
    if not res:
        raise FormatInattendu("aucune annonce ni section suivie trouvée : gabarit changé ?")
    return res


_RE_LIEN_INDEX = re.compile(r"^\s*[-*]\s*\[(?P<titre>.+?)\]\((?P<url>https?://[^)\s]+)\)\s*(?::\s*(?P<desc>.*))?$")
_RE_ARTICLE_AIDE = re.compile(r"/articles/(\d+)")


def _id_article(url: str) -> str:
    """Identifiant natif stable d'une page d'un index llms.txt : numéro d'article d'aide (un changement de titre ou de
    slug ne crée pas un nouvel article), sinon le chemin de la page sans extension ni requête."""
    m = _RE_ARTICLE_AIDE.search(url)
    if m:
        return m.group(1)
    chemin = urlparse(url).path.strip("/")
    return re.sub(r"[^A-Za-z0-9]+", "-", chemin.removesuffix(".md")).strip("-") or url


def parser_index_articles(texte: str, source) -> list[Element]:
    """Étape 2a (30/09) : index llms.txt d'un centre d'aide (une ligne `- [Titre](url): description` par page).
    `options.section` limite la lecture à une section `## <nom>` (le centre d'aide Claude répète chaque article dans
    dix langues). Seules les pages dont le titre ou la description touche au compte et aux quotas (D71,
    `deltalib.sujet_d71`) deviennent des éléments non datés `<source>-<id>` : une page absente de l'état est un nouvel
    article d'aide. Section introuvable, ou aucune ligne reconnue : FormatInattendu, jamais un vide silencieux."""
    from ..sujet_d71 import mots_trouves_index
    lignes = texte.splitlines()
    section = source.options.get("section")
    if section:
        debut = next((i for i, l in enumerate(lignes) if re.fullmatch(rf"##\s+{re.escape(section)}\s*", l)), None)
        if debut is None:
            raise FormatInattendu(f"section « {section} » introuvable dans l'index : gabarit changé ?")
        fin = next((i for i in range(debut + 1, len(lignes)) if re.match(r"##(?!#)", lignes[i])), len(lignes))
        lignes = lignes[debut + 1:fin]
    articles = [m for m in (_RE_LIEN_INDEX.match(l) for l in lignes) if m]
    if not articles:
        raise FormatInattendu("index sans aucune ligne « - [titre](url) » : gabarit changé ?")
    nom = source.options.get("nom") or "Nouvel article d'aide"
    base_url = source.options.get("url_publique")
    res: list[Element] = []
    vus: set[str] = set()
    for m in articles:
        titre = re.sub(r"\\([()\[\]])", r"\1", m.group("titre")).strip()
        desc = (m.group("desc") or "").strip()
        mots = mots_trouves_index(titre, desc)
        ident = _id_article(m.group("url"))
        if not mots or ident in vus:
            continue
        vus.add(ident)
        url = m.group("url").removesuffix(".md")
        contenu = desc or f"{titre} (page de l'index {source.url})."
        res.append(Element(id=f"{source.id}-{ident}", produit=source.produit, titre=f"{nom} — {titre}", version=None,
                           date_publication=None, url=url, contenu=f"{contenu}\nMots-clés D71 : {', '.join(mots)}.",
                           source_id=source.id, officielle=source.officielle))
    return res


PARSEURS = {
    "markdown_date": parser_markdown_date,
    "html_date": parser_html_date,
    "html_time_liens": parser_html_time_liens,
    "sections_suivies": parser_sections_suivies,
    "index_articles": parser_index_articles,
    "annonces_datees": parser_annonces_datees,
    "html_resources_liste": lambda html, source: parser_resources_liste(html, source)[0],
    "html_changelog": parser_html_changelog,
}


def _apres_redirection(reponse) -> str:
    """Attendu 5 (04/12/2026) : un échec après redirection cite l'URL finale (la page des notes des apps Claude
    redirige vers claude.com/changelog, en HTML, constaté le 04/12/2026) ; chaîne vide sans redirection."""
    if not reponse.redirections:
        return ""
    return f" (URL finale {reponse.url}, après {len(reponse.redirections)} redirection(s))"


def analyser(source, client, borne: str | None = None) -> ResultatSource:
    reponse = client.get(source.url, accept="text/markdown, text/html")
    fmt = source.options.get("format")
    if not fmt:
        fmt = "markdown_date" if reponse.est_markdown else "html_date"
    if fmt not in PARSEURS:
        raise FormatInattendu(f"format d'analyse inconnu : {fmt!r}")
    if fmt in ("markdown_date", "annonces_datees") and "<html" in reponse.texte[:500].lower():
        raise FormatInattendu("page HTML reçue alors que du Markdown était attendu" + _apres_redirection(reponse))
    if fmt == "annonces_datees" and source.options.get("echeances"):
        elements = PARSEURS[fmt](reponse.texte, source)
        resultat = ResultatSource(elements)
        try:  # étape 2d : une extraction qui échoue ne prive pas la source de ses annonces, elle est signalée
            from ..echeances import extraire_retraits
            resultat.retraits, resultat.retraits_signales = extraire_retraits(reponse.texte, source)
        except Exception as e:  # noqa: BLE001
            resultat.partiel = f"échéances : extraction des retraits en échec ({type(e).__name__}: {e})"
        return resultat
    if fmt == "html_resources_liste":
        elements, plus_ancienne = parser_resources_liste(reponse.texte, source)
        return ResultatSource(elements, plus_ancienne=plus_ancienne)
    return ResultatSource(PARSEURS[fmt](reponse.texte, source))
