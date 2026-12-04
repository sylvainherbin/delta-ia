"""Échecs consécutifs par source et alerte au deuxième (attendus 6 et 6 bis, 04/12/2026) : une seule voie pour toutes les chaînes.

Une source en échec n'était écrite que dans le brut du jour (`sources_en_echec`) ou dans le bilan du pont des réglages
(« SOURCE EN ÉCHEC : essai », chaque lundi depuis le 09/11) : rien ne faisait remonter un échec qui dure. `avancer` tient le
compteur d'une chaîne, `ecrire_alertes` dépose ses alertes dans le canal lu par la supervision de nuit : les `signalements`
de `raw/echeances.json` (prompts/supervision.md, point 7). Deux appelants, la même fonction :
- la veille (`passage.executer`, `fetch.py`) : chaîne = périmètre, période = jour du passage ; le compteur vit dans
  `state/<périmètre>.json` (`echecs_consecutifs`) et n'y est écrit que par `--valider` ;
- le pont des réglages (`scripts/reglages_pont.py`) : chaîne `reglages-pont`, période = semaine ISO ; le compteur vit dans
  l'état du pont (`~/.local/state/delta/reglages-bilans/echecs-consecutifs.json`), jamais dans le dépôt.

Compte : une source lue et en échec (échec complet ou partiel) avance d'un cran par période, une seule fois par période ; une
source lue sans échec est remise à zéro ; une source non lue (statut `bloque` ou `desactive`, source du pont désactivée) sort
du compteur : ni comptée, ni alertée. Alerte dès `SEUIL_ALERTE` périodes consécutives en échec, et tant que l'échec dure.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping

SEUIL_ALERTE = 2
TAILLE_MAX_MOTIF = 300


def motif_publiable(erreur: object) -> str:
    """c1 S4 (04/12/2026) : `dernier_motif` est écrit dans `state/<périmètre>.json`, public, et dans les alertes. Le texte
    d'une erreur peut porter un chemin local (fichier lu, dossier d'exécution) : chaque dossier personnel est ramené à `~`
    (`reduire_chemins_personnels`) avant écriture, puis le motif est borné à `TAILLE_MAX_MOTIF` caractères."""
    from .couches.sentinelles import reduire_chemins_personnels
    return reduire_chemins_personnels(" ".join(str(erreur).split()))[:TAILLE_MAX_MOTIF]


def avancer(chaine: str, precedent: object, lues: Iterable[str], echecs: Mapping[str, str],
            periode: str) -> tuple[dict, list[dict]]:
    """Compteur de la chaîne après une période. `precedent` : compteur précédent ({source: {n, depuis, derniere_periode,
    dernier_motif}}), illisible ou absent = vide. `lues` : sources dont le résultat compte à cette période ; `echecs` : leur
    motif d'échec. Retourne (nouveau compteur, alertes) ; une alerte : {perimetre, chaine, source_id, echecs_consecutifs,
    depuis, dernier_motif, texte} (`perimetre` vaut la chaîne : clé commune des signalements lus par la supervision)."""
    precedent = precedent if isinstance(precedent, dict) else {}
    compteur: dict[str, dict] = {}
    for sid in lues:
        if sid not in echecs:
            continue  # succès : remise à zéro
        avant = precedent.get(sid) if isinstance(precedent.get(sid), dict) else {}
        n_avant = avant.get("n") if isinstance(avant.get("n"), int) and avant.get("n") > 0 else 0
        n = n_avant if n_avant and avant.get("derniere_periode") == periode else n_avant + 1
        motif = motif_publiable(echecs[sid])
        compteur[sid] = {"n": n, "depuis": (avant.get("depuis") or periode) if n_avant else periode,
                         "derniere_periode": periode, "dernier_motif": motif}
    alertes = [{"perimetre": chaine, "chaine": chaine, "source_id": sid, "echecs_consecutifs": e["n"], "depuis": e["depuis"],
                "dernier_motif": e["dernier_motif"],
                "texte": f"{chaine} : source {sid} en échec à {e['n']} passages consécutifs (depuis {e['depuis']}) ; "
                         f"dernier motif : {e['dernier_motif']}"}
               for sid, e in compteur.items() if e["n"] >= SEUIL_ALERTE]
    return compteur, alertes


def motifs(echecs: Iterable) -> dict[str, str]:
    """{source: motif} d'une liste d'`Echec` (veille) ; plusieurs échecs d'une même source sont joints."""
    res: dict[str, list[str]] = {}
    for e in echecs:
        res.setdefault(e.id, []).append(("partiel : " if e.partiel else "") + e.erreur)
    return {k: " ; ".join(v) for k, v in res.items()}


def ecrire_alertes(chemin, chaine: str, alertes: list[dict]) -> dict:
    """Remplace les alertes de `chaine` dans les `signalements` de `raw/echeances.json` ; le reste du fichier (échéances et
    signalements des périmètres, alertes des autres chaînes) est gardé. `echeances.ecrire_resume` remplace les signalements
    de son périmètre, alertes de la veille comprises : fetch.py appelle donc `ecrire_alertes` après lui. Fichier absent ou
    illisible : repris avec ces seules alertes. Rien n'est écrit quand les signalements ne changent pas : une chaîne sans
    alerte ne crée pas le fichier (passage `actu`, que la supervision doit voir « absent » s'il n'y a pas d'échéances).
    Retourne le contenu."""
    from .etat import ecrire_json
    try:
        with open(chemin, encoding="utf-8") as f:
            actuel = json.load(f)
        if not all(isinstance(actuel.get(k), t) for k, t in (("sources", dict), ("perimetre", dict), ("signalements", list))):
            raise ValueError("structure inattendue")
    except (OSError, ValueError):
        actuel = {"sources": {}, "perimetre": {}, "signalements": []}
    nouveaux = [x for x in actuel["signalements"] if not (isinstance(x, dict) and x.get("chaine") == chaine)] + list(alertes)
    if nouveaux != actuel["signalements"]:
        actuel["signalements"] = nouveaux
        ecrire_json(chemin, actuel)
    return actuel
