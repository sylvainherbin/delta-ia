#!/usr/bin/env python3
"""Delta — récupération déterministe des sources et détection des nouveautés.

Usage :
  fetch.py --perimetre {claude,openai,actu} [--depuis AAAA-MM-JJ] [--dry-run] [--sources sources.yaml]
  fetch.py --perimetre <p> --valider [--date AAAA-MM-JJ] [--dry-run]
  fetch.py --kb PRODUIT [PRODUIT…] [--dry-run]   (documentation de référence, D44)

Sans `--valider`, l'état `state/<p>.json` n'est jamais modifié : les nouveautés vont dans
`raw/<p>-nouveautes.json`. `--valider` lit le fichier quotidien docs/data/<p>/<date>.json et n'inscrit
dans l'état que ce qu'il comptabilise (ids_bruts, ecartes, web-*, kb-*) plus les ignorés du brut ; les
nouveautés absentes restent en attente (code de sortie 4).
`--kb` : code 3 = échec partiel (des pages ou des documentations en échec, les autres traitées normalement) ;
code 5 = échec total (aucune page lue, ou toutes les documentations d'un périmètre en échec) ; D68.
D96 : le brut porte aussi `reevaluer` (10 au plus : éléments des 7 derniers jours dont une section citée de CONTEXTE.md a changé).
Chaque écriture de `raw/<p>-nouveautes.json` et de `raw/kb/<p>-modifications.json` laisse une copie datée dans
`raw/historique/AAAA-MM-JJ/` (D72), jamais écrasée ni supprimée ; son échec est un avertissement, pas une erreur.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from deltalib.contexte import ContexteInvalide, a_reevaluer  # noqa: E402
from deltalib.echeances import FICHIER_RESUME, ecrire_resume  # noqa: E402
from deltalib.echecs_consecutifs import ecrire_alertes  # noqa: E402
from deltalib.etat import DOSSIERS, charger_etat, ecrire_json, ids_base, valider  # noqa: E402
from deltalib.http import Client  # noqa: E402
from deltalib.modeles import PERIMETRES  # noqa: E402
from deltalib.passage import PlafondDepasse, executer  # noqa: E402
from deltalib.sources import ErreurConfiguration, charger_sources, sources_du_perimetre  # noqa: E402

RACINE = Path(__file__).resolve().parent.parent


def historiser(chemin: Path, racine: Path, maintenant: datetime | None = None) -> Path | None:
    """D72 : copie identique du brut dans raw/historique/AAAA-MM-JJ/<nom>-HHMMSS.json (heure locale).

    Jamais d'écrasement (suffixe -2, -3…), jamais de suppression. Un échec n'arrête pas fetch.py : avertissement seul.
    """
    try:
        maintenant = maintenant or datetime.now()
        dossier = racine / "raw" / "historique" / maintenant.strftime("%Y-%m-%d")
        dossier.mkdir(parents=True, exist_ok=True)
        octets = chemin.read_bytes()
        base = f"{chemin.stem}-{maintenant.strftime('%H%M%S')}"
        n = 1
        while True:
            cible = dossier / (f"{base}.json" if n == 1 else f"{base}-{n}.json")
            try:
                with open(cible, "xb") as f:  # « x » : échoue si le nom existe, jamais d'écrasement
                    f.write(octets)
                return cible
            except FileExistsError:
                n += 1
    except Exception as e:  # noqa: BLE001 — l'historique est accessoire, il ne doit jamais faire échouer la récupération
        print(f"! AVERTISSEMENT : historique du brut non écrit ({type(e).__name__}: {e})")
        return None


def _date(s: str) -> date:
    try:
        return date.fromisoformat(s)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"date attendue au format AAAA-MM-JJ : {s!r}") from e


def construire_parseur() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fetch.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--perimetre", choices=PERIMETRES, help="périmètre à traiter (obligatoire sauf avec --kb)")
    p.add_argument("--kb", nargs="+", metavar="PRODUIT", choices=["claude", "claude-code", "chatgpt", "codex"],
                   help="récupère les pages de documentation de ces produits (raw/kb/) et met à jour le catalogue")
    p.add_argument("--kb-sans-reseau", action="store_true", help=argparse.SUPPRESS)  # tests : extraction depuis raw/kb seul
    p.add_argument("--valider", action="store_true", help="faire avancer l'état à partir des nouveautés en attente")
    p.add_argument("--depuis", type=_date, metavar="AAAA-MM-JJ", help="ne retenir que les éléments datés à partir de ce jour")
    p.add_argument("--date", type=_date, metavar="AAAA-MM-JJ", help="avec --valider : date du fichier quotidien (défaut : aujourd'hui)")
    p.add_argument("--dry-run", action="store_true", help="n'écrire aucun fichier")
    p.add_argument("--sources", default=str(RACINE / "sources.yaml"), help="fichier des sources (défaut : sources.yaml)")
    p.add_argument("--racine", default=str(RACINE), help=argparse.SUPPRESS)  # pour les tests
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def commande_valider(perimetre: str, racine: Path, dry_run: bool, jour: date | None) -> int:
    """D5, D13 : l'état n'avance que pour ce que le fichier quotidien de l'agent comptabilise."""
    chemin_brut = racine / "raw" / f"{perimetre}-nouveautes.json"
    chemin_etat = racine / "state" / f"{perimetre}.json"
    jour = jour or date.today()
    chemin_quotidien = racine / "docs" / "data" / DOSSIERS[perimetre] / f"{jour.isoformat()}.json"
    if not chemin_brut.exists():
        print(f"aucun fichier de nouveautés en attente : {chemin_brut}", file=sys.stderr)
        return 2
    if not chemin_quotidien.exists():
        print(f"fichier quotidien absent : {chemin_quotidien} (écrire la synthèse avant --valider, ou passer --date)", file=sys.stderr)
        return 2
    with open(chemin_brut, encoding="utf-8") as f:
        brut = json.load(f)
    with open(chemin_quotidien, encoding="utf-8") as f:
        quotidien = json.load(f)
    if brut.get("perimetre") != perimetre:
        print(f"le fichier {chemin_brut} concerne le périmètre {brut.get('perimetre')!r}, pas {perimetre!r}", file=sys.stderr)
        return 2
    if quotidien.get("perimetre") != perimetre or quotidien.get("date") != jour.isoformat():
        print(f"le fichier {chemin_quotidien} n'est pas celui du périmètre {perimetre!r} au {jour}", file=sys.stderr)
        return 2
    etat = charger_etat(chemin_etat)
    etat, bilan = valider(etat, brut, quotidien, racine=None if dry_run else racine,
                           ids_kb=ids_base(racine, perimetre))
    prefixe = "[dry-run] " if dry_run else ""
    print(f"{prefixe}état {chemin_etat} : {bilan['inscrits']} inscrit(s), {bilan['revises']} révisé(s), "
          f"{len(etat['vus'])} au total ; {len(bilan['en_attente'])} nouveauté(s) en attente"
          + (f" ; {bilan['reevalues']} réévaluation(s) reprise(s) (D96)" if brut.get("reevaluer") else ""))
    titres = {e["id"]: e.get("titre", "") for e in brut.get("nouveautes", [])}
    for i in bilan["en_attente"]:
        print(f"  ? en attente  {i}  {titres.get(i, '')[:70]}")
    for i in bilan["reevaluer_non_traites"]:  # D96 : avertissement, sans effet sur le code de sortie
        print(f"  ! à réévaluer, non repris (ni révision `revision: true` ni `ecartes`)  {i}")
    for i in bilan["inconnus"]:
        print(f"  ! inconnu     {i}  (présent dans le fichier quotidien, absent du brut et de l'état)")
    if not bilan["borne_avancee"]:
        print(f"  borne (maj_le) inchangée : {etat.get('maj_le')} — couverture incomplète")
    if not dry_run:
        ecrire_json(chemin_etat, etat)
    return 4 if bilan["en_attente"] or bilan["inconnus"] else 0


def commande_recuperer(args, racine: Path) -> int:
    try:
        sources = sources_du_perimetre(charger_sources(args.sources), args.perimetre)
    except (ErreurConfiguration, OSError) as e:
        print(f"sources.yaml : {e}", file=sys.stderr)
        return 2
    if not sources:
        print(f"aucune source active pour le périmètre {args.perimetre!r}", file=sys.stderr)
        return 2
    chemin_etat = racine / "state" / f"{args.perimetre}.json"
    try:
        bilan = executer(args.perimetre, sources, chemin_etat, Client(), depuis=args.depuis)
    except PlafondDepasse as exc:
        print(f"fetch : {exc}", file=sys.stderr)
        if not args.dry_run:
            rapport = racine / "rapports" / f"{datetime.now().strftime('%Y-%m-%d_%H%M')}-fetch-plafond.md"
            rapport.parent.mkdir(parents=True, exist_ok=True)
            rapport.write_text(f"# Passage {args.perimetre} arrêté\n\n{exc}\n\nÉtat et brut non écrits.\n", encoding="utf-8")
        return 6
    brut = bilan.en_dict()
    try:  # D96 : éléments des 7 derniers jours dont une section citée de CONTEXTE.md a changé
        brut.update(a_reevaluer(racine, DOSSIERS[args.perimetre], date.today()))
    except (ContexteInvalide, ValueError) as e:  # jamais de liste vide muette : l'erreur est dans le brut et à l'écran
        brut.update({"reevaluer": [], "reevaluer_total": 0, "reevaluer_erreur": str(e)})
    chemin_brut = racine / "raw" / f"{args.perimetre}-nouveautes.json"
    if args.dry_run:
        print(f"[dry-run] rien n'est écrit ({chemin_brut})")
    else:
        ecrire_json(chemin_brut, brut)
        historiser(chemin_brut, racine)
        if bilan.echeances is not None:  # D71 : résumé léger des échéances, lisible par la supervision
            ecrire_resume(racine / "raw" / FICHIER_RESUME, bilan.echeances)
        # attendu 6 : alertes d'échecs consécutifs dans le même canal (remplace celles de ce périmètre, même vides)
        ecrire_alertes(racine / "raw" / FICHIER_RESUME, args.perimetre, bilan.alertes_echecs)
    print(f"périmètre {args.perimetre} : {len(bilan.sources_traitees)}/{len(sources)} source(s) traitée(s), "
          f"{bilan.elements_total} élément(s) lus, {len(bilan.nouveautes)} nouveauté(s), "
          f"{len(bilan.ignores)} ignoré(s)" + (f" (fenêtre depuis {bilan.fenetre_depuis})" if bilan.fenetre_depuis else "")
          + (f", borne {bilan.borne}" if bilan.borne else ""))
    for s in bilan.sources_amorcees:
        print(f"  ~ amorçage   {s} : aucune trace dans l'état, fenêtre limitée (D30)")
    for e in bilan.nouveautes[:20]:
        print(f"  {'~' if e.revision else '+'} {e.date_publication or '????-??-??'}  {e.produit:<11} {e.titre[:80]}")
    if len(bilan.nouveautes) > 20:
        print(f"  … et {len(bilan.nouveautes) - 20} autre(s)")
    for ec in bilan.echecs:
        print(f"  ! {'partiel ' if ec.partiel else 'ÉCHEC   '}{ec.id} : {ec.erreur}")
    for a in bilan.alertes_echecs:
        print(f"  ! ALERTE    {a['texte']}")
    if brut.get("reevaluer_erreur"):
        print(f"  ! RÉÉVALUATION impossible (D96) : {brut['reevaluer_erreur']}")
    for x in brut["reevaluer"]:
        print(f"  ↻ à réévaluer {x['date']}  {x['impact'] or '?':<6} {x['id']}  ({', '.join(x['sections_modifiees'])})")
    if brut["reevaluer_total"] > len(brut["reevaluer"]):
        print(f"  … {brut['reevaluer_total'] - len(brut['reevaluer'])} autre(s) à réévaluer au-delà du plafond")
    if not args.dry_run:
        print(f"nouveautés écrites dans {chemin_brut} ; l'état {chemin_etat} n'a pas été modifié")
    if len(bilan.sources_traitees) == 0:
        return 3
    return 0


def lignes_ajouts_base(perimetre: str, res: dict) -> list[str]:
    """Étape 2c : entrées ajoutées à la base, à citer dans la veille sans jugement. Jusqu'à SEUIL_AJOUTS_PAR_LIGNE ajouts, une
    seule ligne qui les nomme tous ; au-delà, un décompte par catégorie (la liste complète reste dans `ajouts_a_citer` du fichier
    raw/kb/<périmètre>-modifications.json)."""
    from deltalib.kb.catalogue import SEUIL_AJOUTS_PAR_LIGNE
    ajouts = res.get("ajouts_a_citer") or []
    if not ajouts:
        return []
    if len(ajouts) <= SEUIL_AJOUTS_PAR_LIGNE:
        return [f"  + AJOUTS BASE {perimetre} : {', '.join(ajouts)}"]
    cats = ", ".join(f"{c} {n}" for c, n in (res.get("ajouts_par_categorie") or {}).items())
    return [f"  + AJOUTS BASE {perimetre} : {len(ajouts)} ({cats})"]


def commande_kb(args, racine: Path) -> int:
    """D44 : pages de référence -> raw/kb/ (empreintes) -> catalogue docs/data/kb/<p>/ -> raw/kb/<p>-modifications.json."""
    from deltalib.kb import catalogue
    from deltalib.kb.documentation import ErreurDocumentation, charger_documentation, recuperer
    try:
        docs = [d for d in charger_documentation(args.sources) if d.produit in args.kb and d.active]
    except (ErreurDocumentation, OSError) as e:
        print(f"sources.yaml (documentation) : {e}", file=sys.stderr)
        return 2
    if not docs:
        print(f"aucune documentation active pour {args.kb}", file=sys.stderr)
        return 2
    bilan_pages = {"pages": 0, "modifiees": [], "nouvelles": [], "echecs": [], "redirections": []}
    if not args.kb_sans_reseau:
        bilan_pages = recuperer(racine, docs, Client, ecrire=not args.dry_run)  # D47 : dry-run n'écrit rien
    print(f"documentation {' '.join(args.kb)} : {bilan_pages['pages']} page(s) lue(s), "
          f"{len(bilan_pages['nouvelles'])} nouvelle(s), {len(bilan_pages['modifiees'])} modifiée(s), "
          f"{len(bilan_pages['echecs'])} en échec, {len(bilan_pages.get('redirections', []))} redirection(s)")
    for e in bilan_pages["echecs"]:
        print(f"  ! ÉCHEC   {e['doc']}/{e['fichier']} : {e['erreur']}")
    code = 3 if bilan_pages["echecs"] else 0  # page illisible : sa copie précédente reste en place, les autres avancent
    if not args.kb_sans_reseau and bilan_pages["pages"] == 0:
        print("  ! ÉCHEC TOTAL : aucune page de documentation lue")
        code = 5
    for r in bilan_pages.get("redirections", []):  # jamais suivie en silence, même si la page reste lisible
        page = r["fichier"].removeprefix("page:")
        print(f"  → REDIRECTION {r['doc']}/{page} : {r['ancienne']} → {r['nouvelle']} "
              f"({', '.join(map(str, r['statuts']))})")
    for perimetre in sorted({d.perimetre for d in docs}):
        res = catalogue.mettre_a_jour(racine, perimetre, docs, ecrire_fichiers=not args.dry_run,
                                      surcharge=bilan_pages.get("textes"))
        res["pages"] = {k: v for k, v in bilan_pages.items() if k not in ("pages", "textes")}
        chemin = racine / "raw" / "kb" / f"{perimetre}-modifications.json"
        if not args.dry_run:
            ecrire_json(chemin, res)
            historiser(chemin, racine)
        print(f"catalogue {perimetre} : {res['total']} entrée(s), {len(res['ajoutees'])} ajoutée(s), "
              f"{len(res['usage_modifie'])} usage(s) modifié(s), {len(res['description_source_modifiee'])} description(s) "
              f"d'origine modifiée(s), {len(res['retirees'])} retirée(s), "
              f"{len(res['a_commenter'])} à commenter" + ("" if args.dry_run else f" -> {chemin}"))
        ec = res["systemes_ecartes"]
        if ec["par_systeme"]:  # D108 : entrées propres à un système exclu, écartées de l'extraction
            print(f"  ~ SYSTÈMES {perimetre} : {ec['avant']} -> {ec['apres']} entrée(s) ; écartées "
                  + ", ".join(f"{s} {n}" for s, n in sorted(ec["par_systeme"].items()))
                  + " ; premières : " + ", ".join(f"{x['id']} ({x['systeme']})" for x in ec["premieres"]))
        if res["sujet_d71"]:  # D71, étape 2a : à citer en une ligne dans la veille du jour
            print(f"  ~ SUJET D71 {perimetre} : {', '.join(res['sujet_d71'])}")
        for ligne in lignes_ajouts_base(perimetre, res):
            print(ligne)
        for e in res["echecs"]:
            print(f"  ! ÉCHEC   {e['doc']}" + (f" / {e['page']}" if e.get("page") else "") + f" : {e['erreur']}")
            code = max(code, 3)
        docs_per = {d.id for d in docs if d.perimetre == perimetre}
        # une documentation est en échec total quand elle ne produit rien (échec sans « page ») ; si toutes le sont : code 5
        totales = {e["doc"] for e in res["echecs"] if not e.get("page")}
        if docs_per and docs_per <= totales:
            print(f"  ! ÉCHEC TOTAL : toutes les documentations du périmètre {perimetre} sont en échec")
            code = 5
        for e in res.get("avertissements", []):
            print(f"  ~ REPLI   {e['doc']} / {e['page']} : {e['avertissement']}")
    return code


def main(argv: list[str] | None = None) -> int:
    args = construire_parseur().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    racine = Path(args.racine)
    if args.kb:
        return commande_kb(args, racine)
    if not args.perimetre:
        construire_parseur().error("--perimetre est obligatoire (sauf avec --kb)")
    if args.valider:
        return commande_valider(args.perimetre, racine, args.dry_run, args.date)
    return commande_recuperer(args, racine)


if __name__ == "__main__":
    sys.exit(main())
