# Purge du texte X : échec fermé (purge-x-echec-ferme-0712)

- Base : `4c324ec` (main du départ), puis fusions de `origin/main` à `ad58e32` (entrée de spec-d70-push : D137, D138) et à
  `e6762ae` (entrée de main-rouge-mcp), sans rebase. Branche `dev/purge-x-echec-ferme-0712`.
- Agent : Claude Code (opus, effort high), session de développement hors passage.
- Aucun test exécuté sur le poste de développement : témoins et mutants joués au banc par le pilote, puis CI.

## Cause

Échecs silencieux de la purge de fin de chaîne (lignes de la base) :

- `scripts/deltalib/capteur_x.py:336-339` : un brut illisible était sauté par un `continue` muet ; son texte X restait.
- `scripts/deltalib/capteur_x.py:334` : les deux `glob()` rendaient une liste vide pour un dossier qu'ils ne pouvaient pas lister
  (`raw/`, `raw/historique/` ou un de ses jours en mode 000) ; les bruts qu'il contient n'étaient ni purgés ni nommés
  (défaut relevé à la relecture indépendante, même classe que le premier).
- `scripts/orchestrateur.py:1334-1340` : une exception de `purger` était journalisée, mais le code de la chaîne (`:1363-1374`) ne
  regardait que les étapes et la sélection : la chaîne finissait en « toutes les étapes terminées sans échec ».
- `scripts/deltalib/capteur_x.py:224-239` : `raw/x-liste.json.tmp`, laissé si le renommage échoue, n'était pas regardé.

Relevés à la seconde lecture (lignes de `cdcb8fe7`) :

- `raw/<périmètre>-nouveautes.json.tmp`, laissé par `scripts/deltalib/etat.py:26-32` (`ecrire_json`, appelé par
  `scripts/fetch.py:158-163`) si le renommage du brut du jour échoue, porte la même charge que le brut ; la purge ne le
  regardait pas (`scripts/deltalib/capteur_x.py:358-368`).
- `scripts/deltalib/capteur_x.py:386` : `donnees.get("nouveautes", [])` lisait un objet sans clé `nouveautes` comme un brut
  vide, donc purgé ; un brut non reconnu passait en vert.
- D138 (2) promettait un inventaire même quand la purge lève, ce que le code ne tient pas ; `prompts/supervision.md:21`
  donnait la règle de la ligne `chaine` sans la purge, alors que la supervision tourne avant elle.

## Attendus (lignes de la tête livrée)

1. **Compte exact** — `scripts/deltalib/capteur_x.py:330-408`. `purger` rend `Purge(touches, restes)`. Quand elle s'exécute
   jusqu'au bout, elle ne s'arrête pas au premier échec ; chaque reste est un « chemin relatif au dépôt : motif », avec le
   seul nom de l'exception, jamais son message (qui peut citer un chemin absolu) ni le texte d'un post :
   - `raw/x-liste.json`, `raw/x-liste.json.tmp` et les temporaires des bruts du jour `raw/<périmètre>-nouveautes.json.tmp` :
     supprimés ; suppression impossible nommée (`:361-373`). Les temporaires de collecte sont reconnus par le motif du
     producteur (`MOTIF_TMP_JOUR`, `:44-45`, d'après `etat.ecrire_json` et `fetch.py`), pas par une liste de périmètres ;
     `raw/` n'est listé qu'une fois (`:362`), pour les bruts du jour et leurs temporaires (`:364`, `:374`) : un `raw/`
     illisible est nommé une seule fois ;
   - dossier qu'elle ne peut pas lister (`raw/`, `raw/historique/`, un jour d'historique : `_entrees`, `:337-348`, appels
     `:362`, `:375`, `:384`) ou entrée d'historique qu'elle ne peut pas examiner (`stat` explicite, `:376-383` ; `Path.is_dir`
     tairait toute `OSError` à partir de Python 3.14) : « dossier illisible (<Exception>) » ;
   - brut illisible, `OSError` ou `ValueError` (`:387-391`), ou non reconnu : objet sans clé `nouveautes`, ou `nouveautes`
     qui n'est pas une liste, « illisible (format inattendu) » (`:392-395`) ; un brut à liste `nouveautes` vide est valide ;
   - écriture impossible (`:401-406`, réécriture `:403`, motif `:405`).
   Les candidats sont triés (`:348`) : le compte est déterministe. Le CLI `scripts/capteur_x.py --purger` nomme les restes sur
   la sortie d'erreur et sort en code 1 (`scripts/capteur_x.py:33-39`).
2. **Chaîne en échec fermé** — `scripts/orchestrateur.py:1334-1350`. Un compte non vide donne une ligne `capteur-x-purge` en
   code 1 qui nomme les chemins (`purge du texte X incomplète, <n> chemin(s) non purgé(s) : <chemin> : <motif> ; …`). Une
   exception qui interrompt la purge elle-même ne donne pas d'inventaire : c'est un échec global, `capteur-x-purge` en code 1
   avec le seul nom de l'exception (`purge du texte X impossible (<Exception>)`). Dans les deux cas, `:1373` et `:1381-1389` :
   la ligne `chaine` passe en code 1 avec une cause qui nomme la purge, seule (`étapes terminées, purge du texte X en
   échec`) ou ajoutée à celle des étapes ou de la sélection (`… ; purge du texte X en échec`). Le code de retour de
   `executer` suit ; la docstring (`scripts/orchestrateur.py:79`) et le commentaire des codes de sortie
   (`scripts/passage-auto.sh:7`) le disent. Moment inchangé : après la supervision (`3f08baa`). La ligne `chaine` en code 1
   est dans `rapports/passages.log`, que lit le relevé de 08:00 le matin même. `prompts/supervision.md:21` dit maintenant que
   la supervision tourne avant la purge et avant la ligne `chaine`, que sa synthèse porte sur les étapes, et que le verdict
   final de la nuit est sa ligne `chaine` (étapes, sélection et purge), à ne pas présumer pour la nuit en cours.
3. **Aucune autre conséquence** — la purge reste lancée après l'échec d'une étape (appel inchangé, après les boucles). La
   référence d'empreinte git (`ecrire_reference_git`) reste liée aux seules étapes et sélection (`:1376-1380`) : la purge ne
   touche que `raw/`, ignoré par git, et retenir la référence ferait refuser (126) les unités commun et selection à leur
   ExecStartPre, conséquence hors du brief. Rien n'est annulé ni repoussé.
4. **Témoins** — `tests/test_capteur_x.py`, utilisateur injecté, racine temporaire `tmp_path`, journal réel
   `<tmp>/rapports/passages.log`, relevé X neutralisé (aucun réseau, aucun trousseau) :
   - T-PURGE-ILLISIBLE : `test_purge_illisible_nommee_et_chaine_rouge` (`:382`) — un brut d'historique tronqué
     (`JSONDecodeError`) et un brut au format inattendu sont nommés ; le brut lisible suivant est purgé ; chaîne en code 1,
     cause `capteur-x-purge` sans texte du post ni chemin absolu ;
   - T-PURGE-LEVE : `test_purge_qui_leve_rend_la_chaine_rouge` (`:419`) — `purger` qui lève : `capteur-x-purge` = (1,
     `purge du texte X impossible (OSError)`), `chaine` = (1, `étapes terminées, purge du texte X en échec`) ;
   - T-PURGE-TMP : `test_purge_du_temporaire_du_brut` (`:442`) — `raw/x-liste.json.tmp` purgé ; s'il ne peut pas l'être
     (dossier non vide), il est nommé et la chaîne est en code 1 ;
   - T-PURGE-TMP-COLLECTE : `test_purge_du_temporaire_de_collecte` (`:458`) — `raw/claude-nouveautes.json.tmp` et
     `raw/perimetre-futur-nouveautes.json.tmp` (périmètre hors de toute liste), chacun à texte X, sont supprimés ; non
     supprimable (dossier non vide), le premier est nommé « suppression impossible », `chaine` = (1, `étapes terminées, purge
     du texte X en échec`), cause sans texte du post ;
   - T-PURGE-SANS-CLE : `test_purge_brut_sans_cle_nouveautes_nomme` (`:479`) — `raw/claude-nouveautes.json` objet sans clé
     `nouveautes` (et avec un élément X sous une autre clé) : nommé seul « illisible (format inattendu) », `capteur-x-purge`
     = (1, `… 1 chemin(s) non purgé(s) : raw/claude-nouveautes.json : illisible (format inattendu)`), `chaine` en code 1 ; à
     côté, `{"nouveautes": []}` n'est pas nommé ; deux bruts `{"nouveautes": []}` seuls : purge `([], [])`, `chaine` = (0,
     `toutes les étapes terminées sans échec`), aucune ligne `capteur-x-purge` ;
   - T-PURGE-DOSSIER : `test_purge_dossier_illisible_nomme_et_chaine_rouge` (`:501-524`), trois cas : jour d'historique en
     000, `raw/historique` en 000, `raw/historique` en 400 (lisible, pas traversable : le jour est nommé). Chacun contient un
     brut à texte X ; le dossier est nommé « dossier illisible (PermissionError) », le brut de `raw/` est purgé, `chaine` =
     (1, `étapes terminées, purge du texte X en échec`) ; mode restauré en `finally` ; sauté si l'utilisateur contourne les
     droits POSIX (root), comme `tests/test_chasse6_ia.py` ;
   - T-PURGE-OK : `test_purge_complete_laisse_la_chaine_a_zero` (`:526`) — purge complète, aucune ligne `capteur-x-purge`,
     `chaine` = (0, `toutes les étapes terminées sans échec`), aucun texte restant sous `raw/` ;
   - complémentaires : `test_purge_ecriture_impossible_nommee` (`:404`), `test_purge_en_echec_apres_une_etape_en_echec_reste_lancee_et_nommee`
     (`:430`).
   Test existant adapté au nouveau retour, renforcé (`restes == []`, `== ([], [])`) : `:305-321`. Aucun test retiré ni affaibli.
   Les bruts des autres tests portent la clé `nouveautes` (ceux de `tests/test_orchestrateur.py` à valeur entière étaient
   déjà nommés « format inattendu ») ; aucun autre test n'écrit de `raw/*-nouveautes.json.tmp`.
5. **SPEC** — spec-d70-push n'était pas dans la base ; sur décision du chef, `origin/main` fusionné à son entrée (`ad58e32`),
   puis réécriture sur ce texte :
   - D138 (2), réécrit à la seconde lecture pour ne promettre que ce que le code tient : suppression des temporaires
     `raw/x-liste.json.tmp` et `raw/<périmètre>-nouveautes.json.tmp` (motif du producteur) ; quand la purge s'exécute
     jusqu'au bout, compte de chaque chemin non purgé (dossier qu'elle ne peut pas lister, brut illisible ou non reconnu,
     objet sans clé `nouveautes` compris, liste vide valide, écriture ou suppression impossible, temporaire restant ;
     `capteur_x.py:337-348`, `:361-407`), ligne `capteur-x-purge` en code 1 qui nomme ces chemins ; exception qui interrompt
     la purge : échec global sans inventaire, `capteur-x-purge` en code 1 avec le seul nom de l'exception ; dans les deux
     cas `chaine` en code 1 (`orchestrateur.py:1334-1350`, `:1373-1389`) ; purge après la supervision, dont la synthèse
     porte sur les étapes ; référence git non retenue (`:1376-1380`) ;
   - D72 : la phrase de la purge dit qu'un dossier de `raw/historique/` qu'elle ne peut pas lister, ou une copie illisible ou
     non réécrite, est nommé et rend la chaîne rouge (`capteur_x.py:337-348`, `:375-407`) ;
   - D70 : la limite datée sur le temporaire (« à ce jour (07/12/2026), celui de `raw/x-liste.json` reste si son renommage
     échoue ») est remplacée : il est supprimé par la purge ou nommé, chaîne en code 1 (`capteur_x.py:361-373`) ;
   - renvois de lignes remis à jour dans D70, D72 et D138 (`capteur_x.py:216-220`, `:223-234`, `:237-244`, `:267-325`,
     `:397-400`, `:337-408` ; `orchestrateur.py:1334-1350`). Aucune autre limite datée sur la purge ne reste dans SPEC.

## Mutants : prédictions (écrites avant le banc et la CI)

Correctifs `mutant-m1.patch` à `mutant-m5.patch` remis au pilote, appliqués chacun seul par `git apply` à la tête livrée
(m1 et m3 régénérés sur la tête, même retrait ; m2 inchangé ; tous vérifiés par `git apply --check`).

| Mutant | Changement | Témoins prévus rouges | Prévus verts |
|---|---|---|---|
| m1 | `continue` muet rétabli : retrait de `capteur_x.py:390` | T-PURGE-ILLISIBLE (le compte n'a plus que la ligne « format inattendu ») | tous les autres |
| m2 | purge retirée du code de la chaîne : retrait de `orchestrateur.py:1387` | T-PURGE-ILLISIBLE, T-PURGE-LEVE, T-PURGE-TMP, T-PURGE-DOSSIER (3 cas), T-PURGE-TMP-COLLECTE, T-PURGE-SANS-CLE (chaîne à 0) | T-PURGE-OK, écriture impossible, étape + purge (code 1 venu de l'étape) |
| m3 | parcours muet : retrait des deux « dossier illisible », `capteur_x.py:346` et `:382` | T-PURGE-DOSSIER (3 cas : `restes` vide, chaîne à 0) | tous les autres |
| m4 | temporaire de collecte ignoré : retrait de `capteur_x.py:364` | T-PURGE-TMP-COLLECTE (les `.tmp` restent, compte vide) | tous les autres |
| m5 | clé absente = liste vide : `donnees.get("nouveautes", [])` rétabli à `capteur_x.py:392` | T-PURGE-SANS-CLE (brut sans clé non nommé, chaîne à 0) | tous les autres (T-PURGE-ILLISIBLE : `nouveautes` objet, toujours nommé) |

## Mutants : résultats

Tête `df497dbe` (avant la correction du parcours ; CI, SHA exacts, joués par le pilote) — prédictions tenues exactement :

| Pièce | Commit | Run | Résultat |
|---|---|---|---|
| tête | `df497dbe` | tests 49236481893, pages 49236481892 | tests success, pages success, `valider.py` 6 × 0 |
| m1 | `600af886` | tests 49236482455 | failure ; FAILED seul `test_purge_illisible_nommee_et_chaine_rouge` |
| m2 | `c9745016` | tests 49236482002 | failure ; FAILED `test_purge_du_temporaire_du_brut`, `test_purge_illisible_nommee_et_chaine_rouge`, `test_purge_qui_leve_rend_la_chaine_rouge` |

Tête `37895965` (`cc1d08bb`, parcours corrigé, T-PURGE-DOSSIER, m3, plus le rapport seul ; CI, SHA exacts, joués par le
pilote) — prédictions tenues exactement :

| Pièce | Commit | Run | Résultat |
|---|---|---|---|
| tête | `37895965` | tests 49252319446, pages 49252319518 | tests success, pages success, `valider.py` 6 × 0 |
| m1 | `09d54f5d` | tests 49252318624 | failure ; FAILED seul `test_purge_illisible_nommee_et_chaine_rouge` |
| m2 | `e1cb9db4` | tests 49252317374 | failure ; FAILED `test_purge_dossier_illisible_nomme_et_chaine_rouge` × 3, `test_purge_du_temporaire_du_brut`, `test_purge_illisible_nommee_et_chaine_rouge`, `test_purge_qui_leve_rend_la_chaine_rouge` |
| m3 | `24414d57` | tests 49252318382 | failure ; FAILED seuls `test_purge_dossier_illisible_nomme_et_chaine_rouge` × 3 |

Tête `5f9acc65` (seconde lecture : temporaires de collecte, brut sans clé, D138 et supervision ; m4, m5 ; CI, SHA exacts,
joués par le pilote) — prédictions tenues exactement :

| Pièce | Commit | Run | Résultat |
|---|---|---|---|
| tête | `5f9acc65` | tests 49255598209, pages 49255598187 | tests success, pages success, `valider.py` 6 × 0 |
| m1 | `bc7b955b` | tests 49255598695 | failure ; FAILED seul `test_purge_illisible_nommee_et_chaine_rouge` |
| m2 | `b7255907` | tests 49255597628 | failure ; FAILED les 8 témoins prévus : `test_purge_brut_sans_cle_nouveautes_nomme`, `test_purge_dossier_illisible_nomme_et_chaine_rouge` × 3, `test_purge_du_temporaire_de_collecte`, `test_purge_du_temporaire_du_brut`, `test_purge_illisible_nommee_et_chaine_rouge`, `test_purge_qui_leve_rend_la_chaine_rouge` |
| m3 | `546bd814` | tests 49255598301 | failure ; FAILED seuls `test_purge_dossier_illisible_nomme_et_chaine_rouge` × 3 |
| m4 | `56221398` | tests 49255598137 | failure ; FAILED seul `test_purge_du_temporaire_de_collecte` |
| m5 | `3406b23e` | tests 49255598628 | failure ; FAILED seul `test_purge_brut_sans_cle_nouveautes_nomme` |

## Contrôles

- `python3 -I -m py_compile` des `.py` touchés : vert.
- `git diff --check` : vert.
- Lignes ajoutées : aucun identifiant, chemin personnel, adresse, courriel, numéro de mission ni texte de post.

## Points fragiles

- La réécriture d'un brut n'est pas atomique (`write_text`, inchangé) : une écriture interrompue tronque le fichier ; la
  purge le nomme alors « écriture impossible », puis « illisible » les nuits suivantes, jusqu'à intervention.
- T-PURGE-DOSSIER est sauté sous root (droits POSIX contournés) ; le banc et la CI tournent sous un utilisateur ordinaire.

## Pourquoi ce n'est pas une rustine

La cause est l'échec silencieux de la purge (`continue` muet, dossier illisible sauté par `glob`, exception journalisée hors
du code de la chaîne, temporaires non regardés, brut sans clé lu comme vide) ; chacun est fermé à sa ligne : chaque chemin
non purgé, fichier ou dossier, est nommé et la chaîne passe au rouge. À la seconde lecture, on étend le même échec fermé aux
deux entrées que le parcours laissait passer, à leur ligne (`capteur_x.py:364`, `:392`), et SPEC comme le prompt de
supervision ne promettent plus que ce que le code tient. Aucune borne élargie, aucune garde relâchée, aucun échec masqué.
