# identifiants-decodage — origine exacte des octets décodés, arrêt nommé et propre de la chaîne

- Date : 2026-12-04, 20 h 27 (lue par `date`).
- Agent : Claude Code (Opus 5.5), développeur de la mission, piloté par chef-ia.
- Base : `2e98f363` (tête r2 c1). Branche : `dev/identifiants-decodage-0412`.
- Commits :
  - `1215436` : code des attendus 1 à 3 ;
  - `59d628b` : témoins ;
  - puis le commit de ce rapport, dont le hash figure dans la ligne FIN.

Compte et quotas : rien à signaler. `rapports/usage.json` est absent de ce worktree, et la mission ne touche ni quota ni
offre.

Ce rapport ne recopie aucun identifiant. L'utilisateur local est noté `<utilisateur>` ; les exemples sont fictifs
(`dupont`, `cafe`). Aucun test n'a été lancé sur le poste de développement : les preuves sont au banc, jouées par le pilote.

## Attendu 1. L'erreur est nommée et corrigée à sa cause

**Cause.** Elle est dans `_decoder_avec_carte`, sur la base, avec le décodeur incrémental `codecs` « replace ». Le U+FFFD d'un
octet de tête en attente ne sort qu'à l'arrivée de l'octet suivant, et il est attribué à un intervalle qui contient ce
nouvel octet. Au vidage final, le U+FFFD reçoit l'intervalle vide `(i, i)`. `_vues_et_origines` lit alors
`origine[a][0]` avec `a == len` : c'est l'`IndexError` d'une suite qui finit par un octet de tête. Quand du texte suit,
l'intervalle produit est faux.

**Correction.**
- `scripts/deltalib/identifiants.py:244` : `_octets_decodes` décode la suite d'octets d'un bloc, en strict, par
  tronçons. Chaque caractère valide reçoit ses propres octets, et chaque U+FFFD reçoit exactement les octets fautifs
  `[exc.start, exc.end)` de l'erreur. C'est le découpage de `unquote` en « replace ».
- `scripts/deltalib/identifiants.py:268` : `_decoder_avec_carte` regroupe une suite de `%XX` et la passe à
  `_octets_decodes`. L'octet k de la suite correspond à `texte[debut + 3k : debut + 3k + 3]`.
- Exemple : `p%C3%de` donne la carte `[(0,1),(1,4),(4,7)]` au lieu de `[(0,1),(1,7),(7,7)]`.

**Dernière ligne nommée.**
- `scripts/deltalib/identifiants.py:296` : `DecodageIncoherent(MasquageIncomplet)`.
- `scripts/deltalib/identifiants.py:313` : `_vues_et_origines` la lève dans trois cas :
  - le décodé diffère de `unquote` ;
  - la carte n'a pas la longueur du décodé ;
  - un intervalle n'est pas dans `0 <= a < b <= len`.
- Ce n'est pas un `try` large. Une incohérence devient une erreur de la règle, jamais une `IndexError` ni un passage en
  clair.

## Attendu 2. Ce que laisse un arrêt de la chaîne

**Constat établi au code, sur la base `2e98f363`.** Cas : `masquer_passage` reçoit une exception de la règle, par exemple
l'`IndexError` ci-dessus ou `MasquageIncomplet`.

- **Fichiers.** `masquer_chemins` écrivait fichier par fichier. Les fichiers traités avant le fautif étaient réécrits,
  masqués et non indexés. Le fautif ne l'était pas : l'arbre restait réécrit en partie.
- **Index et commits locaux.**
  - Rien n'était indexé, et aucun commit de masquage n'était créé : il suit le masquage.
  - Le commit de l'agent était déjà poussé, identifiant compris. C'est une limite préexistante ; voir les points à noter.
- **Exception, journal et verrou.**
  - `masquer_passage` n'attrapait que `OSError`. L'exception sortait de `Chaine.executer` et de `main` : aucune ligne de
    l'étape ni de `chaine` dans `rapports/passages.log`, et aucune supervision.
  - Le verrou du passage était rendu à la sortie du processus.
- **Passage suivant.**
  - La garde trouvait l'arbre sale et s'arrêtait en 13. Sinon, l'étape suivante finissait par `arret_propre` et 126.
  - Rien de non masqué n'était poussé de nouveau par la chaîne, mais l'arrêt n'était ni nommé ni journalisé.

**Fermeture.**
- `scripts/orchestrateur.py:1080` : `masquer_passage` attrape `MasquageIncomplet` (donc `DecodageIncoherent`) comme
  `OSError`, et rend un motif qui nomme l'exception.
- `scripts/orchestrateur.py:1286-1288` : sur ce motif, l'étape prend le code `CODE_ETAT` (126) avec arrêt. La ligne du
  journal porte la cause, et la ligne `chaine` vaut 1.
- **Tout ou rien.**
  - `scripts/masquer_identifiants.py:132` : `masquer_chemins` lit et masque tous les fichiers en mémoire (`_masquage`,
    `:61`) avant toute écriture. Une exception de la règle sur n'importe quel fichier sort avant la première écriture.
  - `scripts/masquer_identifiants.py:106` : `_ecrire_tout` écrit d'abord tous les temporaires, puis les remplace. Une
    `OSError` retire les temporaires et rétablit les fichiers déjà remplacés.
  - Résultat : aucune réécriture partielle, et aucun commit, puisque `masquer_passage` s'arrête avant `git add`.
- **Passage suivant.**
  - L'arbre est propre et rien n'est en avance : la garde le laisse partir.
  - Le masquage, qui parcourt tous les fichiers de l'étape sous `docs/data/`, s'arrête de nouveau par son nom tant que la
    cause reste.
  - Un commit local non poussé est refusé par le contrôle existant (`scripts/orchestrateur.py:1254-1256`, code 15, d'après
    `etat_depot`, `:381`). Il n'est pas modifié.
- **D70 et D129 ne sont pas touchées** : le motif suit le chemin d'arrêt existant (`CODE_ETAT`). Aucune question n'a donc
  été posée.
- **Preuve.** T-ARRET-PROPRE (`tests/test_orchestrateur.py`,
  `test_arret_propre_masquage_impossible_arret_nomme_rien_de_reecrit_rien_de_pousse`) :
  - deux quotidiens porteurs ; une incohérence de décodage est injectée dans le second ;
  - passage 1 : arrêt 126 nommé `DecodageIncoherent`, le premier quotidien n'est pas réécrit, aucun temporaire, arbre
    propre, 0 commit en avance, aucun commit de masquage au distant ;
  - passage 2 : même arrêt, et tous les objets nouveaux du distant sont lus un à un sans l'identifiant ;
  - passage 3 : la cause levée, tout est masqué et poussé sans identifiant.

## Attendu 3. Les lecteurs JSONL sur `lignes()`

- `scripts/valider.py:1199` : `verifier_journal` découpe par `identifiants.lignes(texte, json_=True)`.
- `scripts/catalogue.py:250` : `reevaluations` découpe de même. L'import est ajouté en `scripts/catalogue.py:57`.
- Un U+2028 brut dans une chaîne JSON n'y donne plus de faux « JSON invalide ».

## Tests

Tous les nouveaux tests sont dans `tests/test_identifiants_decodage.py`, sauf T-ARRET-PROPRE.

- **T-SUITE-FAUTIVE** : `test_suite_fautive_masquee_jamais_index_error`.
  - Couverture : 8 suites (deux ou trois octets de tête, avec texte après ou non), aux niveaux d'encodage 0, 1 et 2, sous
    `masquer_texte` et `masquer_json`.
  - Contrôles : la garde refuse l'original ; le résultat n'a plus de motif ; la suite fautive est conservée ; le masquage
    est idempotent.
- Tests associés :
  - `test_carte_d_un_octet_de_tete_en_attente_non_vide` ;
  - `test_suite_fautive_sans_motif_inchangee` ;
  - `test_carte_incoherente_erreur_nommee_jamais_index_error`.
- **T-FUZZ-DECODAGE** : `test_fuzz_decodage_zero_exception_non_nommee_zero_residu`.
  - Paramètres : graine 4122026, 3 000 cas, octets de tête, de continuation et autres, motif une fois sur deux, niveaux 0
    à 2.
  - Attendus : 0 exception non nommée, 0 `DecodageIncoherent`, 0 résidu, idempotence.
- **Tout ou rien** :
  - `test_masquer_chemins_suite_non_masquable_rien_d_ecrit` ;
  - `test_masquer_chemins_echec_d_ecriture_retablit` (échec du deuxième remplacement, puis rétablissement du premier) ;
  - `test_masquer_chemins_masque_la_suite_fautive`.
- **T-ARRET-PROPRE** : `tests/test_orchestrateur.py`, avec le faux agent `ok-identifiants`.
- **T-JSONL** :
  - `test_jsonl_journal_u2028_brut_lu_sans_faux_json_invalide` ;
  - `test_jsonl_reevaluations_u2028_brut_lu`.

## Mutants

Ils sont dans `mutants/`, dans le dossier du brief, avec leurs prédictions dans `PREDICTIONS.md`, écrites avant toute CI.
`git apply --check` est vert pour les trois sur `59d628b`.

- **n1** `intervalle-vide` : le décodeur incrémental d'avant le ticket est rétabli. FAIL attendu de T-SUITE-FAUTIVE, nommé
  `DecodageIncoherent`, ainsi que de la carte, du fuzz, de `masquer_chemins_masque_la_suite_fautive` et du troisième
  passage de T-ARRET-PROPRE.
- **n2** `exception-non-attrapee` : `except OSError` seul dans `masquer_passage`. FAIL attendu de T-ARRET-PROPRE.
- **n3** `splitlines-valider` : `splitlines()` rétabli à `scripts/valider.py:1199`. FAIL attendu du témoin T-JSONL du
  journal.

## Pourquoi ce n'est pas une rustine

- La cause du plantage, l'attribution du U+FFFD par le décodeur incrémental, est remplacée par un décodage dont chaque
  caractère porte ses propres octets (`identifiants.py:244`). Aucune borne n'est élargie, et aucun test n'est retiré ni
  affaibli.
- `DecodageIncoherent` n'est qu'une dernière ligne de contrôle (`identifiants.py:313`), pas un `try` large : le fuzz exige
  0 occurrence.
- L'arrêt est sûr par construction. Le masquage est tout ou rien (`masquer_identifiants.py:106,132`) et l'exception est
  nommée au journal (`orchestrateur.py:1080`). La preuve lit tous les objets poussés.
- Les lecteurs JSONL rejoignent la fonction de découpage unique (`identifiants.py:436`).

## CI verte requise

Règle du superviseur du 04/12 : la branche est composée avec `origin/main` (`git merge`, sans rebase, à la demande du
pilote). Elle doit ensuite passer une CI entièrement verte avant l'entrée : pytest, `valider.py`, et `npm test` sous
l'outillage et sous `engines.node`. La fusion n'est pas encore faite : elle attend la demande du pilote.

## Contrôles faits

- `python3 -I -m py_compile` est vert sur chaque `.py` touché, et `git diff --check` est vert.
- Identifiants : `git grep -w` sur la tête trouve 0 fichier avec le nom local comme mot entier. Les autres occurrences
  sont internes au domaine public du site, déjà sur la base, et non touchées. Le nom d'hôte, de deux lettres, n'a que de
  faux positifs, au même nombre que sur la base. Dans les lignes ajoutées depuis la base, le nom local, le nom d'hôte et
  les chemins personnels en clair sont à 0. Les tests ne construisent les chemins personnels que par f-string, sur des
  noms fictifs.
- Le U+2028 brut de `tests/test_identifiants_decodage.py` a un précédent : `tests/test_identifiants_publies.py` en contient
  déjà un, admis par la garde.
- Aucun test existant n'est modifié, hormis l'ajout du mode `ok-identifiants` au faux agent de `tests/test_orchestrateur.py`.

## Points fragiles ou à noter

- **Limite préexistante, hors de ce ticket** (« masquage avant commit ») : l'agent commite et pousse dans son étape, avant
  le masquage de la chaîne. Un identifiant écrit par l'agent part donc avec son propre commit. T-ARRET-PROPRE l'admet au
  passage 1 et prouve seulement que rien de plus ne part ensuite.
- Le CLI `masquer_identifiants.main` écrit encore fichier par fichier. Seul `masquer_chemins`, appelé par la chaîne, est
  tout ou rien.
- Des lecteurs JSONL restent hors du périmètre du brief, sur `splitlines()` : `scripts/deltalib/couches/projection.py:108`,
  `scripts/deltalib/kb/provenance_lot.py:295` et `scripts/provenance_lot.py:269`.
- Écart aux règles : deux heredocs vides ont été lancés en début de mission, sans effet. Le fichier vide du scratchpad a
  été supprimé par son chemin explicite. Il n'y en a eu aucun autre.
