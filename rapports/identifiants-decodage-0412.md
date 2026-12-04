# identifiants-decodage — origine exacte des octets décodés, arrêt nommé et propre de la chaîne

- Date : 2026-12-04, 20 h 27 ; section c1 à 20 h 49 (lues par `date`).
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
- `scripts/orchestrateur.py:1166` : `masquer_passage` attrape `MasquageIncomplet` (donc `DecodageIncoherent`) comme
  `OSError`, et rend un motif qui nomme l'exception.
- `scripts/orchestrateur.py:1372-1374` : sur ce motif, l'étape prend le code `CODE_ETAT` (126) avec arrêt. La ligne du
  journal porte la cause, et la ligne `chaine` vaut 1.
- **Tout ou rien pour une erreur de la règle ; au mieux pour une erreur d'E/S** (garantie exacte : section c1, D2).
  - `scripts/masquer_identifiants.py:169` : `masquer_chemins` lit et masque tous les fichiers en mémoire (`_masquage`,
    `:62`) avant toute écriture. Une exception de la règle sur n'importe quel fichier sort avant la première écriture.
  - `scripts/masquer_identifiants.py:127` : `_ecrire_tout` écrit d'abord tous les temporaires, puis les remplace. Une
    `OSError` retire les temporaires et tente de rétablir les fichiers déjà remplacés. Si le rétablissement échoue
    lui-même, l'arbre reste mélangé : c'est `RetablissementIncomplet`, traité en c1 (D2).
  - Résultat : aucun commit, puisque `masquer_passage` s'arrête avant `git add`.
- **Passage suivant.**
  - L'arbre est propre et rien n'est en avance : la garde le laisse partir.
  - Le masquage, qui parcourt tous les fichiers de l'étape sous `docs/data/`, s'arrête de nouveau par son nom tant que la
    cause reste (passage 2 de T-ARRET-PROPRE, rétabli en c2 E1).
  - Un commit local non poussé est refusé par le contrôle existant (`scripts/orchestrateur.py:1340-1342`, code 15, d'après
    `etat_depot`, `:383`). Il n'est pas modifié.
- **D70 et D129 ne sont pas touchées** : le motif suit le chemin d'arrêt existant (`CODE_ETAT`). Aucune question n'a donc
  été posée.
- **Preuve.** T-ARRET-PROPRE (`tests/test_orchestrateur.py`,
  `test_arret_propre_masquage_impossible_arret_nomme_rien_de_reecrit_rien_de_pousse`) :
  - deux quotidiens porteurs ; une incohérence de décodage est injectée dans le second ;
  - passage 1 : arrêt 126 nommé `DecodageIncoherent`, le premier quotidien n'est pas réécrit, aucun temporaire, arbre
    propre, 0 commit en avance, aucun commit de masquage au distant ;
  - passage 2 (arbre propre, cause persistante, agent sans identifiant) : même arrêt nommé `DecodageIncoherent`, et tous
    les objets nouveaux du distant sont lus un à un sans l'identifiant ;
  - passage 3 (c1 D1, complète le 2) : l'agent commite sans le pousser un quotidien porteur d'un identifiant construit
    depuis l'utilisateur injecté ; refus 15 avant le masquage et son push, aucun objet nouveau au distant ;
  - passage 4 : la garde refuse en 15 avant tout lancement, aucun objet nouveau ;
  - le superviseur écarte le commit local ; passage 5 : la cause levée, tout est masqué et poussé sans identifiant.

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

**Consigne c1.** `git apply --check` est vert pour les quatre sur la tête c1. Prédictions ajoutées à `PREDICTIONS.md`
avant toute CI.
- n1 et n3 s'appliquent inchangés. Pour n1, le FAIL de T-ARRET-PROPRE porte désormais sur le quatrième passage.
- **n2** est régénéré : même mutation, contexte déplacé par la clause `except RetablissementIncomplet` placée devant
  (`scripts/orchestrateur.py:1156`). Prédiction inchangée.
- **n4** `temoin-non-lu` : `controle_masquage` ne lit plus le témoin (`temoin = False`). FAIL attendu du double échec,
  passage 2 : aucun temporaire ne reste, donc aucune ligne `chaine-git` en 126, et `codex-delta` est lancée. Sans effet
  attendu sur le crash simulé (le temporaire reste lu).

## Pourquoi ce n'est pas une rustine

- La cause du plantage, l'attribution du U+FFFD par le décodeur incrémental, est remplacée par un décodage dont chaque
  caractère porte ses propres octets (`identifiants.py:244`). Aucune borne n'est élargie, et aucun test n'est retiré ni
  affaibli.
- `DecodageIncoherent` n'est qu'une dernière ligne de contrôle (`identifiants.py:313`), pas un `try` large : le fuzz exige
  0 occurrence.
- L'arrêt est sûr par construction. Le masquage est tout ou rien pour une erreur de la règle
  (`masquer_identifiants.py:127,169`) et l'exception est nommée au journal (`orchestrateur.py:1166`). La preuve lit tous
  les objets poussés. Pour une erreur d'E/S, voir la section c1, D2.
- Les lecteurs JSONL rejoignent la fonction de découpage unique (`identifiants.py:436`).
- **c1, D2.** La cause est la perte, entre deux passages, de l'état « rétablissement incomplet ». Sur la tête d'avant c1,
  un échec du rétablissement dans `_ecrire_tout` (`scripts/masquer_identifiants.py:127`) n'était noté nulle part : le
  passage suivant ne voyait qu'un arbre modifié, et la garde de chaque étape (D83) ne regarde que ses propres chemins.
  L'agent d'un autre périmètre partait donc sur un arbre mélangé. L'état est désormais écrit dans un témoin durable
  (`scripts/orchestrateur.py:1156`), ou se lit dans le temporaire resté après un crash, et il est relu avant tout lancement
  (`:1123`). Aucune borne n'est élargie, aucune garde contournée, aucun code de garde changé, aucun test retiré.
- **c1, D1.** Aucun code n'est changé : chaque push refuse déjà un commit local porteur (inventaire ci-dessus). Les
  témoins en apportent la preuve par les objets du distant.

## Consigne c1

Travail sur `7f1e079` (composition avec `origin/main`), sans rebase. Commits :
- `43c14e5` : D2, garantie d'E/S exacte, `RetablissementIncomplet` et témoin « masquage incomplet » (option B) ;
- `cabbd40` : témoins D1 et D2 ;
- puis le commit de ce rapport, dont le hash figure dans la ligne FIN.

Codes de garde, D83, D129 et `scripts/garde.py` : inchangés. Aucun nouveau mécanisme transactionnel.

### D1. Un commit local porteur n'est jamais poussé

**Inventaire de tous les appels `push` de `scripts/`** (`git grep` sur la tête : cinq appels, aucun dans les `.sh`) :

| Appel | Garde qui le tient |
|---|---|
| `scripts/orchestrateur.py:1173`, push du masque dans `masquer_passage` | N'est atteint que si l'étape finit en 0 sans arrêt (`:1371`). Un commit en avance donne avant lui le code 15 avec arrêt (`:1340-1342`, d'après `etat_depot`, `:383`). Avant l'étape, `garde.py:296-300` refuse en 15. |
| `scripts/selection_auto.py:106`, push de reprise | `:96-103` : HEAD^ égal à `origin/main`, sujet égal au message de la sélection, fichiers publiés tous de la sélection, aucune modification ; sinon `RuntimeError` « commit local non publié ou divergence ». |
| `scripts/selection_auto.py:124`, push d'un commit neuf | Derrière la même garde `:96-103`, puis `merge --ff-only` (`:109`) : un commit local étranger n'y arrive jamais. |
| `scripts/deltalib/capteur_x.py:314`, publication X | Arbre propre exigé (`:293-295`), puis HEAD égal à `origin/main` (`:302-303`) ; sinon `ValueError` « publication X différée ». |
| `scripts/commun_auto.py:108`, référence commune | `:86-87` : `origin/main..HEAD` non vide donne `RuntimeError` « commit local non publié », avant tout commit. |

Les agents poussent eux-mêmes dans leur étape : limite préexistante, voir les points à noter. Tous les chemins refusent au
code ; aucune QUESTION n'a donc été nécessaire.

**Témoins.** L'identifiant porteur est construit depuis l'utilisateur injecté (`HOME`, `LOGNAME`, `USER`, nom fictif
`dupont`). Chaque témoin lit tous les objets du distant local nu, avant et après.
- **T-ARRET-PROPRE, passage 2** (`tests/test_orchestrateur.py:2628`) : sous le décodeur incohérent, le faux agent
  `local-identifiant` commite sans pousser un quotidien porteur de `dupont`. L'étape finit en 15 « non poussé », la cause
  ne contient pas le nom, le commit reste local et les objets du distant sont inchangés. Passage 3 : la garde refuse en
  15, rien n'est écrit. Le superviseur retire le commit local ; passage 4 : tout est masqué et poussé sans porteur.
- **T-REPRISE-COMMIT-LOCAL**, un témoin par chemin :
  - étape gardée : `test_reprise_commit_local_etape_gardee_rien_n_est_pousse` (`tests/test_orchestrateur.py:2698`) ;
  - push du masque : `test_reprise_commit_local_push_du_masque_jamais_atteint` (`:2711`), étape sans garde : 15,
    fichier porteur intact, aucun commit de masquage ;
  - `selection_auto`, `capteur_x`, `commun_auto` : `tests/test_reprise_commit_local.py`.

### D2. Garantie exacte du masquage, et arbre mélangé

**Garantie exacte** (docstrings de `_ecrire_tout`, `scripts/masquer_identifiants.py:127`, et de `masquer_chemins`, `:169`) :
- erreur de la règle (`MasquageIncomplet`, `DecodageIncoherent`) : **tout ou rien**. Tout est masqué en mémoire avant la
  première écriture ;
- erreur d'E/S : **au mieux, non durable**. Les temporaires `*.masque.tmp` sont écrits, puis remplacés un à un. Sur une
  `OSError`, les temporaires sont retirés et les fichiers déjà remplacés rétablis. Si ce rétablissement échoue lui-même,
  `RetablissementIncomplet` (`:107`, levée en `:159`) porte les chemins restés mélangés. Rien n'est synchronisé sur
  disque : un arrêt brutal entre deux remplacements laisse un arbre mélangé et un temporaire.

**Option B, accordée par le pilote.**
- `scripts/orchestrateur.py:1156` : `masquer_passage` attrape `RetablissementIncomplet` avant la clause existante (`:1166`,
  inchangée). Il écrit le témoin durable `rapports/auto/masquage-incomplet.json` (`noter_masquage_incomplet`, `:1074`),
  distinct d'`INCIDENT_GIT` et dans le même dossier : jour, heure, cause et chemins relatifs. L'arbre est laissé tel quel,
  et l'étape s'arrête en 126 avant tout `git add`.
- `controle_masquage` (`:1090`) est lu par `controle_git_avant` (`:1123`) avant tout lancement : publication, relevé,
  étape de tout périmètre, supervision. Le témoin, ou un `*.masque.tmp` restant sous `docs/data/`
  (`temporaires_masquage`, `:456`, cas de l'arrêt brutal sans exception ni témoin), donnent un refus nommé.
- **Alerte (point 6).** Le refus écrit, au moment même, une ligne orchestrateur dans `rapports/passages.log` : code 126,
  cause qui commence par « masquage incomplet : », chemins relatifs. Ligne `chaine-git` au départ de la chaîne, puis une
  ligne 126 par étape refusée (`:1441-1443`) : une étape non lancée ne prend plus de ligne « saut » à 0 tant que le
  masquage est incomplet.
- Aucune levée automatique : le témoin n'est jamais retiré par le code.

**Témoins.**
- `test_double_echec_du_masquage_temoin_puis_arret_d_une_autre_etape_avant_tout_git_add` (`tests/test_orchestrateur.py:2738`) :
  le deuxième remplacement échoue, puis le rétablissement échoue. Passage 1 : 126 nommé `RetablissementIncomplet`, chemin
  relatif, témoin écrit, rien d'indexé ni de commité. Passage 2 : les étapes `codex-delta` (autre agent, autre garde) et
  `delta` sont refusées en 126 avant tout `git add`. Le témoin lit les lignes exactes de `passages.log` : préfixe, chemins
  relatifs, aucun chemin absolu, aucune ligne à 0 après le refus. Index, HEAD, statut et objets du distant inchangés.
- `test_temporaire_de_masquage_restant_arret_nomme_avant_tout_lancement_puis_levee` (`:2793`) : crash simulé (un
  `*.masque.tmp` resté). Refus 126 nommé avant tout lancement, puis, le temporaire retiré, la chaîne repart en 0.

### Constat puis levée (point 7)

Le chef-ia établit l'état de l'arbre ; la levée appartient ensuite au superviseur seul. Le routage de l'alerte côté OPÉRER
est hors de cette mission.

**Constat**, par le chef-ia, à la racine du dépôt :
1. Lire le témoin : `cat rapports/auto/masquage-incomplet.json` (jour, cause, `chemins`), et le marqueur (c2) :
   `cat rapports/auto/masquage-en-cours.json` (`chemins` du lot interrompu, à constater un par un au point 3).
2. Lister les temporaires : `find docs/data -name '*.masque.tmp'`.
3. Pour chaque chemin listé, dire s'il est masqué ou non : `git diff -- <chemin>` (une différence = masqué, pas encore
   commité ; aucune = non masqué).
4. Vérifier que rien n'est parti : `git fetch origin main`, puis `git log --oneline origin/main..HEAD` (vide attendu),
   `git diff --cached --name-only` (vide attendu) et `git status --porcelain`.

**Levée**, par le superviseur seul, une fois le constat écrit :
1. Remettre chaque chemin dans un état cohérent : `git checkout -- <chemin>` (le prochain passage le masquera) ; ne rien
   commiter à la main.
2. Retirer les temporaires listés, chacun par son chemin : `rm -- docs/data/<…>.masque.tmp`.
3. Retirer le témoin et le marqueur, s'ils sont présents : `rm -- rapports/auto/masquage-incomplet.json` et
   `rm -- rapports/auto/masquage-en-cours.json`.
4. Contrôler : `git status --porcelain` vide sur `docs/data/`, aucun `*.masque.tmp`, ni témoin ni marqueur.

## Consigne c2

Travail sur `f955a19` (composition 2 avec `origin/main`), sans rebase. Commits :
- `4ceb35a` : E1 ;
- `5f1e343` : code E2 à E4 (journal d'intention, contrôle partagé, garde interne du push) ;
- `1ffcb05` : témoins E2 à E4 ;
- puis le commit de ce rapport, dont le hash figure dans la ligne FIN.

Codes de garde, D83, D129 et `scripts/garde.py` : inchangés. Les refus nouveaux passent par le chemin existant de
`masquer_passage` (motif rendu, ligne au code 126 `CODE_ETAT`, arrêt de la chaîne) ou par les sorties d'erreur déjà
prévues des lanceurs autonomes.

### E1. T-ARRET-PROPRE : passage 2 rétabli

`tests/test_orchestrateur.py:2628`. L'ancien passage 2 est rétabli tel qu'avant c1, AVANT le passage porteur, qu'il
complète :
1. passage 1 : deux quotidiens porteurs, le second non masquable (décodeur incohérent injecté) ; arrêt nommé
   `DecodageIncoherent` (126), rien de réécrit, aucun commit local (l'agent a poussé son propre commit : limite admise) ;
2. passage 2 (rétabli) : la cause persiste, étape `ok` sur `b.json`, arbre propre : même arrêt nommé ; aucun objet
   nouveau du distant ne porte l'identifiant ;
3. passage 3 (c1 D1) : l'agent commite sans le pousser un quotidien porteur (`p.json`) ; étape refusée en 15, aucun
   objet nouveau au distant ;
4. passage 4 : la garde refuse en 15 avant tout lancement ;
5. le commit local écarté et la cause levée, le passage 5 masque et pousse des objets sans identifiant.

Le rapport c1 disait le passage 2 « remplacé » : c'était faux, il est corrigé (section Attendu 2).

### E2. Journal d'intention du masquage

- `scripts/deltalib/masquage_etat.py:57` `poser_marqueur` : création exclusive (`O_EXCL`) de
  `rapports/auto/masquage-en-cours.json` (chemins du lot), `fsync` du fichier, puis du dossier et des parents créés.
  Un marqueur déjà présent ou toute erreur : `MarqueurNonEcrit`, après retrait d'un marqueur partiel ; rien n'est réécrit.
- `scripts/masquer_identifiants.py:226` `_ecrire_journalise`, appelé par `masquer_chemins` (`:209`) :
  1. le marqueur est posé AVANT la première réécriture (`:228`) ;
  2. `_ecrire_tout` (temporaires puis remplacements, rétablissement en cas d'échec) ;
  3. cohérence VÉRIFIÉE : chaque cible relue égale au texte calculé, aucun temporaire (`_coherent`) ;
  4. `fsync` de chaque cible et de chaque dossier ;
  5. retrait du marqueur (`:249`), seulement alors.
  Échec d'écriture rétabli et vérifié : marqueur retiré, exception d'origine relevée. Rétablissement non vérifié,
  relecture différente ou `fsync` en échec : `CoherenceNonVerifiee`, marqueur laissé. Double échec :
  `RetablissementIncomplet`, marqueur laissé.
- `scripts/orchestrateur.py:1129-1144` : chaque cas rend un motif nommé (`MarqueurNonEcrit` passe par la clause générique,
  qui nomme l'exception). Au lancement suivant, le marqueur vaut le refus « masquage incomplet : marqueur de masquage en
  cours … », sans levée automatique.
- Le marqueur n'utilise ni `Path.replace` ni le module `masquer_identifiants` : un crash ou un échec simulé du masquage ne
  peut pas l'atteindre.

**Témoin et temporaires, gardés.**
- Le témoin `masquage-incomplet.json` reste écrit sur `RetablissementIncomplet` : il nomme les fichiers NON rétablis, ce
  que le marqueur (intention, lot entier) ne sait pas. Il sert au constat.
- Le refus sur un `*.masque.tmp` restant reste lu : la commande `scripts/masquer_identifiants.py` écrit fichier par
  fichier, sans marqueur, et seul son temporaire signale qu'elle a été interrompue.

**Témoins.**
- `tests/test_orchestrateur.py:2869`, `test_crash_du_masquage_marqueur_reste_passage_suivant_refuse_avant_tout_git_add`,
  paramétré :
  - crash (`BaseException`, non attrapée) après le marqueur et avant tout remplacement (`_preparer` du premier
    temporaire) : aucun fichier réécrit, aucun temporaire, marqueur présent avec ses chemins ;
  - crash au deuxième remplacement : premier quotidien masqué, second non (arbre mélangé), aucun témoin ;
  - dans les deux cas, passage suivant (une étape `codex-delta`, puis la propriétaire) : lignes 126 « masquage incomplet :
    marqueur … » pour `chaine-git`, `codex-delta` et `delta` ; index (`ls-files -s`), `diff --cached`, tête, statut et
    objets du distant inchangés ; aucune ligne à 0 ; marqueur toujours là.
- `:2913` `test_marqueur_non_ecrit_aucune_cible_reecrite_arret_nomme` : `fsync` du seul marqueur en échec (EIO) ; 126 qui
  nomme `MarqueurNonEcrit`, quotidiens tels que l'agent les a poussés, aucun temporaire, aucun marqueur, aucun commit de
  masquage.
- `:2934` `test_masquage_reussi_marqueur_retire` ; `:2745` double échec : marqueur laissé et nommé, témoin nommé.
- `tests/test_masquage_etat.py:155` : marqueur préexistant jamais écrasé, aucune cible réécrite. Tests unitaires de
  `masquer_chemins` (`tests/test_identifiants_decodage.py`) : aucun marqueur après succès, erreur de règle ou
  rétablissement vérifié.

### E3. Contrôle unique, points d'entrée

`scripts/deltalib/masquage_etat.py:128` `controle` est la seule lecture des trois signaux (marqueur, témoin,
temporaires). Refus nommé « masquage incomplet : », chemins relatifs à la racine. Points d'entrée, exactement :
- `scripts/orchestrateur.py:1076` `Chaine.controle_masquage`, appelé par `controle_git_avant` (`:1086`, avant toute étape
  et avant la publication de la sélection et le relevé X) et après un arrêt (`:1428`) ;
- `scripts/selection_auto.py:141` `executer`, sous le verrou, avant `publier` ;
- `scripts/commun_auto.py:143` `executer`, sous le verrou, avant `publier` ;
- `scripts/deltalib/capteur_x.py:271` `publier_ids`, avant toute opération git ; son seul appelant
  (`scripts/orchestrateur.py:1402`) tient le verrou.

Avant le contrôle, `selection_auto` et `commun_auto` ne lancent qu'une commande git : `rev-parse --git-common-dir`, en
lecture seule, qui trouve le verrou. `orchestrateur.temporaires_masquage` est déplacée dans
`masquage_etat.temporaires` ; `MASQUAGE_INCOMPLET` reste l'alias du nom du témoin.

`DOSSIER` est fixe (`rapports/auto`) : les lanceurs autonomes n'ont pas la configuration de la chaîne.
`tests/test_orchestrateur.py:2946` vérifie qu'il égale `chaine.sortie_dossier`.

**Témoins** (`tests/test_masquage_etat.py:82`, `:96`, `:133`), chacun paramétré par le signal (marqueur, témoin,
temporaire) :
- le SEUL signal, invisible pour git (exclusion locale) : `status --porcelain --untracked-files=all` vide, aucun commit en
  avance ;
- refus nommé, sans chemin absolu ; index, tête et objets du distant nu inchangés ; `commun_auto.publier` jamais atteint ;
- contre-épreuve : le signal retiré, le même lanceur publie.

### E4. Garde interne de `masquer_passage`

`scripts/orchestrateur.py:1121-1126` : avant toute réécriture, avance lue par `etat_depot` (même critère que l'arrêt 15).
Non nulle : refus nommé, rien n'est réécrit, ajouté, commité ni poussé.

`:1155-1161` : avant le push, `rev-list origin/main..HEAD` doit valoir EXACTEMENT `[HEAD]`, le commit de masquage qui
vient d'être fait. Sinon : « push refusé, rien n'est poussé », la chaîne s'arrête. Avance illisible : même refus.

Témoins :
- `tests/test_orchestrateur.py:2954` : `masquer_passage` appelé directement, commit local porteur en avance : refus
  « 1 commit(s) local(aux) en avance », fichier non réécrit, tête inchangée, aucun objet poussé ;
- `:2971` : première garde neutralisée (avance lue à 0) ; le masquage commite, l'avance vaut 2 commits : push refusé,
  aucun objet poussé.

### Mutants c2

`git apply --check` est vert pour n1 à n5 sur la tête c2. Prédictions ajoutées à `PREDICTIONS.md` avant toute CI.
- n1 et n3 s'appliquent inchangés ; n2 est régénéré (contexte déplacé), prédiction inchangée.
- **n4** est régénéré dans `masquage_etat.controle` (témoin non lu). FAIL attendu : double échec (la cause ne nomme plus
  le témoin) et les trois témoins E3 `[temoin]`.
- **n5** `marqueur-apres-reecriture` : `poser_marqueur` après `_ecrire_tout`. FAIL attendu : les deux crashs (aucun
  marqueur), le marqueur non écrit (cibles réécrites, cause `CoherenceNonVerifiee`) et le marqueur préexistant.

### Pourquoi ce n'est pas une rustine

E1 rétablit une preuve retirée. E2 : le signal était posé après coup ; il devient un journal d'intention posé avant toute
réécriture (`scripts/masquer_identifiants.py:228`), retiré seulement après la cohérence vérifiée (`:249`). E3 : chaque
lanceur avait sa propre garde ; ils partagent désormais un contrôle unique (`scripts/deltalib/masquage_etat.py:128`).
E4 : le push dépendait de l'ordre des appels ; `masquer_passage` vérifie lui-même l'avance (`scripts/orchestrateur.py:1123`
et `:1158`). Aucune garde existante n'est affaiblie, aucune borne élargie, aucun test retiré.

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
- Aucun test existant n'est modifié, hormis l'ajout des modes `ok-identifiants` et `local-identifiant` au faux agent de
  `tests/test_orchestrateur.py` et, en c1, T-ARRET-PROPRE (passage 2 porteur refusé, retrait du commit local, passage 4).
- c1 : `python3 -I -m py_compile` vert sur les quatre `.py` touchés, `git diff --check` vert, `git apply --check` vert pour
  n1 à n4.
- c2 : `python3 -I -m py_compile` vert sur chaque `.py` touché depuis `f955a19`, `git diff --check` vert, `git apply
  --check` vert pour n1 à n5 sur la tête c2. Dans les lignes ajoutées depuis `f955a19` : 0 chemin personnel, 0 nom local,
  0 nom d'hôte (mot entier), 0 adresse IP, 0 courriel ; `tests/test_masquage_etat.py` n'emploie que le nom fictif de
  fixture, sans littéral déguisé. Aucun test retiré ni affaibli : les témoins existants ne gagnent que des assertions.
  Aucun test joué sur le poste : la preuve attend la CI.

## Points fragiles ou à noter

- **Limite préexistante, hors de ce ticket** (« masquage avant commit ») : l'agent commite et pousse dans son étape, avant
  le masquage de la chaîne. Un identifiant écrit par l'agent part donc avec son propre commit. T-ARRET-PROPRE l'admet au
  passage 1 et prouve seulement que rien de plus ne part ensuite.
- Le CLI `masquer_identifiants.main` écrit encore fichier par fichier. Seul `masquer_chemins`, appelé par la chaîne, est
  tout ou rien.
- Des lecteurs JSONL restent hors du périmètre du brief, sur `splitlines()` : `scripts/deltalib/couches/projection.py:108`,
  `scripts/deltalib/kb/provenance_lot.py:295` et `scripts/provenance_lot.py:269`.
- La garde de reprise de `selection_auto` (`scripts/selection_auto.py:96-103`) porte sur la forme du commit local (parent,
  sujet, chemins), pas sur son contenu. Un commit qui imiterait exactement la sélection serait poussé. Hypothèse, sans cas
  connu : la chaîne n'en produit pas d'autre.
- Si l'écriture du témoin échoue elle-même (cause « NON écrit » au journal), le marqueur c2, posé avant toute réécriture
  et laissé sur `RetablissementIncomplet`, signale encore l'état mélangé au passage suivant. Seuls les noms des fichiers
  non rétablis manquent alors ; le constat les retrouve par `git status`.
- c2 : le refus des lanceurs autonomes porte sur le seul signal de masquage. Un arrêt brutal pendant la commande
  `masquer_identifiants.py` (hors chaîne, sans marqueur) n'est vu que par son temporaire restant.
- La procédure de constat ne dit pas si un fichier non masqué porte un identifiant : elle s'en remet au masquage du
  passage suivant, après `git checkout`.
- Écart aux règles : trois heredocs vides ont été lancés (deux en début de mission, un pendant c1), sans effet. Le
  fichier vide du scratchpad a été supprimé par son chemin explicite. Pendant c2, une here-string vide (`<<<''`) a été
  passée à `python3 -I -`, sans effet.
