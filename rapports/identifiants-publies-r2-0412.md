# identifiants-publies r2 — la garde, le compte et le masquage lisent la même chose

- Date : 2026-12-04, 19 h 45 (lue par `date`).
- Agent : Claude Code (Opus 5.5), développeur de la mission, piloté par chef-ia.
- Base : `013a3a02` (tête de la mission précédente composée avec main). Branche : `dev/identifiants-publies-r2-0412`.
- Commits : `d41ab9f` (R1 à R4, témoins, fuzz), `e669f66` (R2 : copie d'un tuple), puis le commit de ce rapport (hash dans
  la ligne FIN).

Compte et quotas : rien à signaler. `rapports/usage.json` est absent de ce worktree, et la mission ne touche ni quota ni
offre.

Ce rapport ne recopie aucun identifiant. L'utilisateur local est noté `<utilisateur>` ; les exemples sont fictifs
(`dupont`, `camille`, `m-0123456789ab`). Aucun test n'a été lancé sur le poste de développement : les preuves sont au banc, jouées par le pilote.

## R1. Un seul découpage des lignes (BLOQUANT)

- `scripts/deltalib/identifiants.py:408` : `lignes(texte, json_)`, seul découpage de la règle. Un JSON se coupe sur
  `"\n"` seulement : U+2028, U+2029 et U+0085, admis bruts dans une chaîne JSON, ne coupent plus la ligne, et la chaîne
  reste visible pour `RE_CHAINE_JSON`. Un autre texte garde `splitlines`.
- Appelants : la garde `scripts/valider.py:598`, le compte `scripts/masquer_identifiants.py:91` et `json_lisible`
  (`identifiants.py:416`, cas `.jsonl`). `masquer_json` travaille sur le texte entier et ne découpait pas ; il est
  inchangé.
- Numéros de ligne : un JSON n'a de saut de ligne brut qu'entre ses lignes, donc ils restent justes.
- Témoins (`tests/test_identifiants_publies.py`) :
  - `:592` `test_r1_separateurs_unicode_refuses_par_la_garde` : le JSON porte les trois séparateurs bruts et
    `<nom>-mint` après un `\n` échappé, dans la même chaîne ; la garde le refuse (`nom de machine`, ligne 1) ;
  - `:607` `test_r1_separateurs_unicode_comptes_et_masques` : `compter` le compte (1), `masquer_fichier` le masque
    (`masque`, 1 → 0), les séparateurs restent bruts, puis la garde accepte ;
  - `:622` `test_r1_jsonl_lu_ligne_a_ligne_sur_le_seul_saut_de_ligne` : un `.jsonl` avec U+2028 dans une chaîne reste
    lisible.
- Reporté au ticket successeur : `splitlines()` des lecteurs JSONL `scripts/valider.py:1199` (`verifier_journal`) et
  `scripts/deltalib/kb/catalogue.py:249` (`reevaluations`) donne un faux « JSON invalide » sur un U+2028 brut, sans fuite.

## R2. Tous les conteneurs de `json.dumps`

- `scripts/deltalib/identifiants.py:353` `masquer_valeur` :
  - une chaîne est masquée ;
  - une liste est copiée en liste et un tuple en tuple (`:361-364`), y compris un namedtuple, que `json.dumps` écrit en
    liste ;
  - un dict est copié, clés comprises (`_masquer_cle`, `:372` : clé chaîne masquée, clé scalaire gardée) ;
  - `SCALAIRES_JSON` (`:350` : booléen, nombre, None) est rendu tel quel.
- Tout autre type, valeur ou clé, lève `TypeNonMasquable` (`:346`, levée `:369` et `:377`), avant toute écriture.
  Aucun appelant ne passe `default=` à `json.dumps` : rien de légitime n'est refusé.
- Témoins :
  - `:632` `test_r2_tuple_ecrit_masque` : un tuple qui porte `<nom>-mint` et `/home/<nom>/p` est écrit masqué par
    `ecrire_json_masque`, et la valeur de l'appelant reste intacte ;
  - `:647` `test_r2_type_inconnu_erreur_nommee_rien_d_ecrit` (4 cas : ensemble, octets, objet, clé tuple) : erreur
    nommée, aucun fichier écrit.

## R3. Remplacement à chaque niveau de décodage, K5 conservé

- `scripts/deltalib/identifiants.py:297` `_masquer_encode` parcourt chaque forme de `formes` (celles que lit la garde),
  du niveau le plus profond au texte d'origine (`:309`).
- `_vues_et_origines` (`:276`) donne, pour chaque caractère de chaque forme, l'intervalle encodé de la suite dont il
  provient. Chaque motif vu à un niveau est remplacé sur cet intervalle, par son remplaçant encodé à ce niveau
  (`_encoder`, `:291`). Le reste de la suite est gardé octet pour octet : c'est K5.
- Un motif déjà pris à un niveau plus profond n'est remplacé qu'une fois. Les passes se répètent jusqu'à ce qu'aucune
  forme ne porte de motif, en `len(suite) + 1` passes au plus ; au-delà, `MasquageIncomplet` (`:271`, levée `:317`),
  jamais un rendu en clair.
- Exemple fictif : `u=%25camille` se lit `u=%camille` au niveau 1, puis `u=�mille` au niveau 2. Le motif est
  remplacé au niveau 1, ce qui donne `u=%25utilisateur`.
- Témoins :
  - `:675` `test_r3_nom_vu_au_premier_decodage_seulement_masque` : sortie exacte ; la garde refuse le fichier brut,
    puis accepte la sortie de `ecrire_json_masque` ;
  - `:700` `test_r3_fuzz_deterministe_zero_residu` : graine `20261204`, 2 000 cas d'au plus 12 morceaux, qui croisent
    `%XX` sur trois niveaux, nom, session, chemin, mission et adresse. Exigé : zéro motif après masquage et un second
    masquage identique.
- Les témoins K5 existants (`test_masquage_garde_le_niveau_d_encodage`,
  `test_masquage_encode_d_une_mission_servie_reste_encode`) sont inchangés.

## R4. Une seule définition de « servi »

- `scripts/deltalib/identifiants.py:389` `servi_par(chemin, racine=None)` : le chemin, RELATIF à la racine du dépôt,
  commence par `docs/`.
  - Avec `racine`, le chemin est rapporté à la racine résolue ; hors d'elle, il n'est pas servi.
  - Sans `racine`, un chemin absolu lève `CheminSansRacine` (`:385`, levée `:403`).
  - Un `docs` au-dessus de la racine, ou plus bas dans le chemin, ne compte pas.
- Appelants :
  - la garde, sur le chemin de `git ls-files` : `scripts/valider.py:597` ;
  - les contrôles de copies : `scripts/valider.py:1096`, `:1140`, `:1148` ;
  - les écrivains, qui passent la racine du dépôt : `ecrire_masque`, `ecrire_json_masque` par défaut,
    `scripts/etat.py:286`, `scripts/versions.py:187`, `scripts/deltalib/recherche.py:120`,
    `scripts/deltalib/kb/methodes.py:110`, `scripts/deltalib/kb/catalogue.py:106`, `scripts/deltalib/semaine.py:246`,
    `scripts/deltalib/kb/fiches_modeles.py:657`, `scripts/deltalib/selection.py:545` ;
  - `selection.racine_de` (`:510`) déduit la racine de `rapports/selection` et refuse un autre dossier ;
  - `scripts/masquer_identifiants.py` : `:110` (étape du passage, chemin relatif) et `:144`.
- Adaptation de `masquer_identifiants.py` : il juge « servi » relativement à la racine du dépôt. Celle-ci vient de
  `--depot`, ou à défaut du plus proche dossier qui contient `.git` (`depot_de`, `:56`). Si elle est inconnue ou ne
  contient pas `--racine`, le script rend le code 2 avec un message (`:134-138`). Les tests existants qui le lancent
  dans un dossier temporaire sans `.git` passent `--depot` : aucune assertion n'est changée.
- Témoins :
  - `:715` `test_r4_servi_se_juge_relativement_a_la_racine` ;
  - `:729` `test_r4_fichier_d_etat_sous_un_ancetre_docs_non_servi` : un dépôt rangé sous un dossier `docs`. Son
    `state/x.json` garde le numéro de mission, à l'écriture comme par `masquer_identifiants.py` ; son
    `docs/data/x.json` le masque ; sans `.git` ni `--depot`, le code est 2.

## Mutants

Ils sont dans `mutants/`, dans le dossier du brief, et leurs prédictions sont dans `PREDICTIONS.md`, écrites avant toute
CI de la tête r2.

- n1, n3 et n9 sont régénérés sur cette tête, à mutation inchangée : leur contexte avait bougé.
- Nouveaux :
  - n12 `garde-splitlines` : FAIL attendu de `test_r1_separateurs_unicode_refuses_par_la_garde` ;
  - n13 `tuple-tel-quel` : FAIL attendu de `test_r2_tuple_ecrit_masque` ;
  - n14 `dernier-niveau-seul` : FAIL attendu de `test_r3_nom_vu_au_premier_decodage_seulement_masque` et du fuzz.
- `git apply --check` est vert pour n1 à n14 sur la tête livrée.

## Pourquoi ce n'est pas une rustine

Chaque correction ferme une divergence à sa source, sans élargir aucune exemption ni affaiblir aucun test :

- la garde, le compte et le masquage découpent un JSON par la même fonction (`identifiants.py:408`) ;
- l'écriture parcourt tout conteneur que `json.dumps` sérialise et refuse le reste (`:353`) ;
- le remplacement suit chaque forme que lit la garde (`:297`) ;
- « servi » n'a qu'une définition, relative à la racine du dépôt (`:389`), appelée par tous.

## Comparaison nominale à main

(Réservée au chef : CI de la tête r2 comparée aux 21 échecs de main, jeu des mutants n1 à n14.)

## Contrôles faits

- `python3 -I -m py_compile` est vert sur chaque `.py` touché, et `git diff --check` est vert.
- `git grep` sur la tête trouve 0 fichier avec le nom local. Dans les lignes ajoutées depuis la base, le nom local, le
  nom d'hôte, les chemins personnels réels et les numéros de mission réels sont aussi à 0. Le test ajoute une adresse
  fictive de la plage privée 10/8, tirée du fuzz, dans `tests/test_identifiants_publies.py`, exempté pour ce seul
  motif.
- Correction c1 : la tête `3bbc2799` annonçait 0 refus, mais `valider.py` la refusait (code 1). Ce rapport y citait en
  clair cette adresse, alors qu'il est suivi et non exempté ; la garde l'a refusé à juste titre. Le rapport décrit
  désormais l'adresse sans l'écrire.
- Aucun test n'est retiré ni affaibli. Les seuls changements de tests existants ajoutent `--depot` aux appels de
  `masquer_identifiants.main` dans un dossier sans `.git`.

## Points fragiles ou à noter

- Écart aux règles : deux heredocs vides, sans effet sur le dépôt ni sur la machine, ont été lancés en début de mission
  (un fichier vide du scratchpad, aussitôt supprimé, et un `python3 -` sans contenu). Il n'y en a eu aucun autre.
- Le fuzz est borné à 2 000 cas pour tenir dans le temps de la suite. La relecture précédente en avait fuzzé 100 000 :
  le chef peut relever `CAS_FUZZ` au banc pour une mesure ponctuelle.
- Le témoin R3 « garde » compte sur une garde qui lit `u=%<nom>` au premier décodage. C'est déjà le cas sur la base.
- Reporté au ticket successeur : `_decoder_avec_carte` (`scripts/deltalib/identifiants.py:286`) lève une `IndexError` non
  nommée sur une suite qui finit par deux octets de tête UTF-8 encodés. Le défaut préexiste à la base et ne laisse rien
  en clair.
