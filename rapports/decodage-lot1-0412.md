# decodage-lot1 — décodage `%XX` à plages non vides, lot préparé en mémoire, arrêt nommé, lecteurs JSONL

- Date : 2026-12-04, 21:40
- Agent : Claude Code (développement)
- Base : 8d4d9a3f90fff9d4d0866990aaf42fafc7a9a470, branche `dev/decodage-lot1-0412`
- Commits : df79bc4 (code), f5d7bc1 (témoins), puis le commit de ce rapport (hash donné dans la ligne FIN)
- Tests : aucun lancé localement (consigne) ; preuves par le banc ou la CI, jouées par le pilote

## Compte et quotas

Relevé du 2026-12-04 à 20:35 UTC : Claude session 5 h non relevée ; Claude semaine 55 % (remise à zéro le 2026-12-06
à 16:00 UTC) ; ChatGPT semaine 33 % (remise à zéro le 2026-12-10 à 07:27 UTC). Aucun quota hebdomadaire au seuil D71
(80 %). Aucun élément D71 dans cette mission.

## Ce qui est fait

### Attendu 1 — chaque U+FFFD a une plage d'octets non vide ; carte validée ; incohérence nommée

- `scripts/deltalib/identifiants.py:244` `_octets_decodes` : décode une suite d'octets en strict et, à chaque
  `UnicodeDecodeError`, rend un U+FFFD pour `octets[start:end]` (plage non vide) puis reprend après ; résultat égal à
  `bytes.decode("utf-8", "replace")`, avec les bornes de chaque caractère.
- `scripts/deltalib/identifiants.py:268` `_decoder_avec_carte` : une suite `%XX` est lue en entier, puis chaque caractère
  décodé reçoit `(debut + 3a, debut + 3b)`. Cause corrigée : l'ancien décodeur incrémental rendait l'U+FFFD d'un octet
  de tête resté en attente au vidage final, sans octet neuf, avec `(i, i)` (intervalle vide), d'où l'`IndexError` ou le
  rendu partiel en aval.
- `scripts/deltalib/identifiants.py:296` `DecodageIncoherent`, sous-classe de `MasquageIncomplet`
  (`scripts/deltalib/identifiants.py:291`).
- `scripts/deltalib/identifiants.py:302-312` `_vues_et_origines` : à chaque niveau, le décodage doit égaler `unquote`, la
  carte doit avoir la longueur du texte décodé et chaque intervalle vérifier `0 <= a < b <= len` ; sinon
  `DecodageIncoherent` (auparavant `ValueError` sur la seule différence avec `unquote`).

### Attendu 2 — tout le lot masqué en mémoire avant la première écriture

- `scripts/masquer_identifiants.py:61` `_masquage` : calcul seul (issue, compte avant, compte après, nouveau texte), sans
  écriture.
- `scripts/masquer_identifiants.py:83` `_ecrire_fichier` : l'écriture de main, inchangée (temporaire `.masque.tmp`,
  droits recopiés, `replace`).
- `scripts/masquer_identifiants.py:107-135` `masquer_chemins` : la boucle remplit `a_ecrire` (ligne 130) ; l'écriture
  n'a lieu qu'après la boucle (lignes 133-134). Une exception sur le second fichier laisse donc le premier intact.
- `scripts/masquer_identifiants.py:91` `masquer_fichier` : signature et retours inchangés (`_masquage` puis
  `_ecrire_fichier`).

### Attendu 3 — arrêt nommé de `masquer_passage`, avant toute écriture du lot

- `scripts/orchestrateur.py:1081` : `except (OSError, masquer_identifiants.identifiants.MasquageIncomplet)` ; le message
  (ligne 1082) nomme la classe (`DecodageIncoherent`) sans recopier le texte.
- `scripts/orchestrateur.py:1287-1289` (inchangé) : l'appelant transforme ce retour en `CODE_ETAT`, arrêt de la chaîne.
  Codes d'arrêt, D70 et D129 inchangés ; aucun add, commit ni push dans `masquer_passage` quand il s'arrête.

### Attendu 4 — lecteurs JSONL sur `lignes(…, json_=True)`

- `scripts/valider.py:1226` `verifier_journal` et `scripts/catalogue.py:250` (réévaluations ; import ligne 57) lisent par
  `identifiants.lignes(texte, json_=True)` (`scripts/deltalib/identifiants.py:435`) : découpe sur `"\n"` seul.
- Comportement inchangé : lignes vides sautées (`strip()`), dernière ligne sans saut lue, CRLF lu (le `\r` final est un
  blanc JSON ; une ligne `\r` seule est vide). Changement voulu : un U+2028 brut dans une chaîne JSON ne coupe plus la
  ligne (avec `splitlines`, la ligne coupée était déclarée « JSON invalide »).

### Attendu 5 — hors lot, non fait

Aucun marqueur, journal d'intention, témoin d'incident, fsync, rétablissement général, contrôle partagé des lanceurs ni
garde du push. L'écriture reste celle de main, fichier par fichier après préparation complète.

## Reprise depuis la référence (7f1e079b), fonction par fonction

Aucune fusion ni cherry-pick entier de 7f1e079b ou b0998500.

| Élément de la référence | Repris | Remarque |
|---|---|---|
| `identifiants._octets_decodes` | oui, à l'identique | |
| `identifiants._decoder_avec_carte` | oui, à l'identique | |
| `identifiants.DecodageIncoherent` | oui | même docstring |
| contrôle de carte de `_vues_et_origines` | oui | même condition |
| `masquer_identifiants._masquage` | adapté | 4 valeurs de retour (la référence rend aussi le texte d'origine, utile au seul rétablissement) |
| `masquer_identifiants._preparer` | non | préparation sur disque des temporaires : LOT 2 |
| `masquer_identifiants._ecrire_tout` | non | rétablit les fichiers après un échec d'écriture : rétablissement général, LOT 2 |
| lecteurs JSONL de `valider.py` et `catalogue.py` | oui | |
| témoins de `tests/test_identifiants_decodage.py` | en partie | T-SUITE-FAUTIVE et T-FUZZ-DECODAGE repris sur l'utilisateur injecté ; l'échec d'écriture avec rétablissement et le T-ARRET-PROPRE complet non repris (LOT 2) |

## Témoins

- `tests/test_identifiants_decodage.py` (nouveau), sur l'utilisateur injecté (`utilisateur_injecte`, aucun nom réel) :
  - T-SUITE-FAUTIVE : `test_carte_d_un_octet_de_tete_en_attente_non_vide`, `test_suite_fautive_masquee_jamais_index_error`
    (8 suites × 3 niveaux), `test_suite_fautive_sans_motif_inchangee`, `test_carte_incoherente_erreur_nommee_jamais_index_error` ;
  - T-FUZZ-DECODAGE : `test_fuzz_decodage_zero_exception_non_nommee_zero_residu` (graine fixe, 3000 cas) ;
  - T-SECOND-FICHIER : `test_second_fichier_incoherent_premier_intact`, `test_lot_coherent_les_deux_fichiers_masques` ;
  - T-JSONL : `test_jsonl_lignes_meme_lecture_que_splitlines_hors_separateur_unicode`, `test_jsonl_journal_lu_par_lignes`,
    `test_jsonl_reevaluations_lu_par_lignes` (lignes vides, dernière ligne sans saut, CRLF, U+2028 brut).
- `tests/test_orchestrateur.py` : mode `ok-identifiants` du faux agent ;
  T-ARRET-NOMME : `test_arret_nomme_masquage_impossible_avant_toute_ecriture_sans_add_commit_ni_push` (chaîne réelle,
  `CODE_ETAT`, cause nommée sans l'identifiant, quotidiens intacts octet pour octet, aucun appel git pendant
  `masquer_passage`, `origin/main` inchangé).
- Aucun test existant retiré ni affaibli.

## Mutants

Patchs n1, n2 et n3 et prédictions écrites avant la CI, dans le dossier du brief (`mutants/`, hors dépôt) ;
`git apply --check` vert pour les trois.

- n1 : intervalle vide rétabli (ancien décodeur incrémental) → FAIL attendus en T-SUITE-FAUTIVE, T-FUZZ-DECODAGE et sur le
  lot cohérent.
- n2 : écriture fichier par fichier rétablie → FAIL attendus en T-SECOND-FICHIER et T-ARRET-NOMME.
- n3 : `masquer_passage` n'attrape plus `MasquageIncomplet` → FAIL attendu en T-ARRET-NOMME.

## Fichiers touchés

| Fichier | Raison |
|---|---|
| `scripts/deltalib/identifiants.py` | attendu 1 : décodeur à plages non vides, `DecodageIncoherent`, validation de la carte ; `import codecs` devenu inutile retiré |
| `scripts/masquer_identifiants.py` | attendu 2 : `_masquage` et `_ecrire_fichier` séparés, `masquer_chemins` prépare tout le lot avant d'écrire |
| `scripts/orchestrateur.py` | attendu 3 : `masquer_passage` attrape `MasquageIncomplet` et s'arrête par son nom |
| `scripts/valider.py` | attendu 4 : `verifier_journal` lit par `lignes(…, json_=True)` |
| `scripts/catalogue.py` | attendu 4 : réévaluations lues par `lignes(…, json_=True)` |
| `tests/test_identifiants_decodage.py` | témoins T-SUITE-FAUTIVE, T-FUZZ-DECODAGE, T-SECOND-FICHIER, T-JSONL |
| `tests/test_orchestrateur.py` | témoin T-ARRET-NOMME et mode `ok-identifiants` du faux agent |
| `.gitignore` | exception pour ce rapport, sur le modèle des rapports suivis |
| `rapports/decodage-lot1-0412.md` | ce rapport |

## Contrôles

- `python3 -I -m py_compile` des 7 fichiers `.py` touchés : vert.
- `git diff --check` : vert.
- `git grep` sur la tête : aucun identifiant local, chemin personnel, adresse ni numéro de mission ajouté ; les noms des
  témoins sont des noms de fixture injectés.

## Pourquoi ce n'est pas une rustine

La cause, l'intervalle vide `(i, i)` donné par l'ancien décodeur incrémental à l'octet de tête resté en attente
(`scripts/deltalib/identifiants.py:268`, avant ce lot), est supprimée à la racine : chaque U+FFFD porte ses propres octets,
et toute incohérence restante est refusée par son nom au lieu de produire une `IndexError`. L'arrêt nommé tient parce que
le lot est préparé en mémoire avant toute écriture (`scripts/masquer_identifiants.py:133`), non parce qu'on attrape une
exception plus large. La durabilité de l'écriture (fsync, journal d'intention, rétablissement) est confiée au LOT 2.

## Points fragiles ou à décider

- Hypothèse : un CR isolé (`\r` sans `\n`) dans un JSONL n'est plus une fin de ligne pour `verifier_journal` et le
  catalogue ; la ligne qui le contient est lue comme un seul JSON. Aucun tel fichier n'est connu.
- Le CLI de `masquer_identifiants.py` (`main`) reste fichier par fichier : hors du périmètre de `masquer_chemins`.
- Hypothèse : d'autres scripts qui manipulent du JSONL emploient `splitlines` (`scripts/deltalib/semaine.py`, `scripts/relais_reference.py`, `scripts/provenance_lot.py`, entre autres) ; non vérifiés un à un, hors de ce lot.
- Limite connue, hors lot : l'agent commite et pousse ses quotidiens avant l'étape de masquage ; l'arrêt nommé empêche le
  commit de masquage, pas ce push antérieur (garde du push : LOT 2).
