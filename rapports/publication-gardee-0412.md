# publication-gardee — Pages ne publie qu'un SHA dont la garde a réussi

- Date : 2026-12-04, 20 h 18 (lue par `date`).
- Agent : Claude Code (Opus 5.5), développeur de la mission, piloté par chef-ia.
- Base : `2e98f363` (tête de identifiants-publies r2). Branche : `dev/publication-gardee-0412`.
- Commits : `26832b1` (workflow, `--publication` gardé, tests), puis le commit de la notice et de ce rapport. Son hash
  figure dans la ligne FIN.

Compte et quotas : rien à signaler. `rapports/usage.json` est absent de ce worktree, et la mission ne touche ni quota
ni offre.

Ce rapport ne recopie aucun identifiant. Le témoin prend l'utilisateur local injecté que prévoit la règle (c1 P1). Aucun
test n'a été lancé sur le poste de développement : les preuves sont au banc et à la CI, jouées par le pilote.

## Attendu 1. Pages ne sert qu'un SHA validé

`.github/workflows/pages.yml` (nouveau) a trois jobs.

- **`garde`** (`:29-76`)
  - Checkout de `${{ github.sha }}` (`:33-37`).
  - Preuve que l'arbre égale les objets du SHA (`:43-54`, voir l'attendu 3).
  - Garde et contrôles de publication (`:55-65`).
  - Contrôle que `docs/` n'a pas bougé (`:66-71`).
  - Sur main seulement, paquet `actions/upload-pages-artifact@v5` de `path: docs` (`:72-76`), pris dans CE checkout.
- **`source`** (`:78-100`) : lecture seule du mode de Pages (`gh api repos/<dépôt>/pages --jq .build_type`, `:92`,
  permission `pages: read`).
  - Une valeur autre que `legacy` ou `workflow` fait échouer le job (échec nommé).
- **`deployer`** (`:102-115`) :
  - dépend de la garde : `needs: [garde, source]` (`:103`) ;
  - ne tourne que sous la condition `github.ref == 'refs/heads/main' && needs.garde.result == 'success' &&
    needs.source.outputs.build_type == 'workflow'` (`:104`) ;
  - une seule étape, `actions/deploy-pages@v5` (`:115`), qui déploie le paquet du même run ;
  - permissions `pages: write` et `id-token: write`, environnement `github-pages`.
- **Ordre** : `concurrency` `pages-${{ github.ref }}`, sans annulation (`:21-23`). Les runs d'une branche passent dans
  l'ordre des pushes, et un SHA plus ancien ne se déploie jamais après un plus récent.
- **Déclencheur** : `push` sur main et `claude/**` (`:12-14`).
  - Sur une branche `claude/**`, la garde tourne : la CI de la branche éprouve le job.
  - Ni paquet ni déploiement hors de main.

### Versions des actions, vérifiées le 04/12/2026

- `actions/upload-pages-artifact@v5` :
  - v5.0.0, publiée le 10/04/2026, marquée « Latest » ;
  - tags `v5` et `v5.0.0` présents (`git ls-remote`) ;
  - entrées lues dans l'`action.yml` du tag : `name`, `path`, `retention-days`, `include-hidden-files` (défaut
    `false`) ;
  - sources : https://github.com/actions/upload-pages-artifact/releases/tag/v5.0.0 et
    https://github.com/actions/upload-pages-artifact.
- `actions/deploy-pages@v5` :
  - v5.0.1, publiée le 01/09/2026, marquée « Latest » ;
  - tags `v5`, `v5.0.0` et `v5.0.1` présents ;
  - permissions `pages: write` et `id-token: write`, environnement `github-pages`, sortie `page_url` ;
  - sources : https://github.com/actions/deploy-pages/releases/tag/v5.0.1 et https://github.com/actions/deploy-pages.
- `actions/checkout@v6` et `actions/setup-python@v6` : les mêmes que dans `tests.yml`. Des v7 existent ; les monter
  est un autre sujet.
- Endpoint « Get a GitHub Pages site » :
  - `build_type` vaut `legacy` ou `workflow` ;
  - permission « Pages » en lecture ;
  - sources : https://docs.github.com/en/rest/pages/pages#get-a-apiname-pages-site et
    https://docs.github.com/en/rest/authentication/permissions-required-for-github-apps.
  - **Réserve** : l'accès avec `GITHUB_TOKEN` et `pages: read` n'est pas écrit en toutes lettres dans la doc. Le job
    `source` le prouvera au premier run de CI.

### Frontière de la validation qui conditionne le déploiement

- **Ce qu'elle contient** :
  - `valider.py` sur les trois périmètres : garde globale `identifiants-locaux` sur tout `git ls-files`, D77 et
    schémas des données servies ;
  - `valider.py --publication docs/commun/v1`, désormais gardé ;
  - `urls.py --verifier` et `site_langues.py --verifier` : les copies servies sous `docs/` égalent leur source.
- **Ce qu'elle exclut** :
  - Ni pytest ni `npm test`. Un test rouge sans rapport avec ce qui est servi ne gèle pas le site. La CI de
    `tests.yml` a été rouge du 28/10 jusqu'à l'entrée de ci-verte : c'est le cas que cette frontière écarte.
  - `tests.yml` n'est pas modifié et garde son rôle de suite complète.
- **Pourquoi cette frontière** : chaque contrôle retenu porte sur le contenu servi lui-même. Une erreur y veut dire que
  `docs/` ne doit pas partir.
- **Garde rouge** : pas d'étape de paquet, donc pas de paquet ; `deployer` est sauté (`needs` en échec). **Le site
  reste sur le dernier SHA publié.**

### CNAME et domaine

- `docs/CNAME` reste dans `docs/` et part dans le paquet.
- Avec une publication par workflow, GitHub ignore ce fichier. Citation : « any existing `CNAME` file is ignored and is
  not required »,
  https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site.
- Le domaine reste celui du réglage du dépôt. La notice fait vérifier ce réglage à la bascule (étape 5) et au retour
  arrière (étape 5).
- Fichiers cachés : `include-hidden-files` reste à `false`.
  - Sont exclus `docs/.nojekyll` et les `.gitkeep`.
  - Sans Jekyll, ce qui est le cas d'une publication par workflow, `.nojekyll` n'a pas d'effet. Aucun autre fichier
    caché n'est suivi sous `docs/` (`git ls-files docs`).

## Attendu 2. `--publication` applique la garde

- `scripts/valider.py:1758-1766` : `--publication` joue d'abord la garde, puis la structure de la route. Les erreurs
  s'additionnent, et aucun succès n'est possible avant la garde.
  - Garde globale, comme `valider()` : `verifier_organisation_privee` et `verifier_chemins_personnels` sur `--racine`.
  - Garde de la route : `verifier_route_publiee`.
  - Structure de la route : `valider_route`.
- `scripts/valider.py:589` `garder_fichier` : le corps de la garde par fichier, extrait sans changement de
  `verifier_chemins_personnels` (`:574`, appel `:586`). C'est la seule lecture de la règle unique.
- `scripts/valider.py:612` `verifier_route_publiee` :
  - chaque fichier de la route passe par `garder_fichier` avec `servi=True` (`:630`) : la route est servie par le site,
    numéro de mission compris, même hors de `--racine` ;
  - un lien symbolique est refusé (le paquet de Pages le déréférencerait, la garde ne le lit pas) ;
  - chemins nommés relativement à la racine : les erreurs identiques à celles de la garde globale sont dédoublonnées
    (`:1766`).
- `valider_route` (`scripts/deltalib/couches/publication.py:113`) est inchangée.
  - `commun_auto.py:95` continue de ne contrôler que la structure avant son push.
  - Le déploiement gardé arrête désormais une route porteuse d'un identifiant.
  - Hypothèse : appeler la garde dans `commun_auto.py` arrêterait le défaut plus tôt. Ce script tourne sur une
    minuterie de production, il est donc laissé hors du périmètre.
- Témoin : `tests/test_publication_gardee.py:152`, voir T-PUBLICATION-GARDEE.

## Attendu 3. La garde porte sur le SHA exact

**Voie choisie** : le workflow prouve que la garde tourne sur un checkout propre de ce SHA. La garde lit toujours la
copie de travail (`valider.py:593`, liste `:544-556`).

- Checkout : `ref: ${{ github.sha }}` (`pages.yml:35`), jamais une branche.
- Avant les contrôles (`pages.yml:46-47`) :
  - `HEAD` égale `$GITHUB_SHA` ;
  - `git status --porcelain --untracked-files=all --ignored` est vide : aucun fichier modifié, non suivi ou ignoré ;
  - la copie de travail égale donc les objets du SHA, et `fichiers_publies` (`git ls-files --cached --others`) lit
    exactement les fichiers suivis de ce SHA.
- Lien suivi sous `docs/` : refusé (`pages.yml:48-54`, forme qui échoue fermé, voir c1 P2). `--dereference` du paquet le suivrait, la garde l'écarte.
- Après les contrôles (`pages.yml:69-71`) :
  - `HEAD` est inchangé, `git diff --quiet HEAD -- docs` passe, et aucun fichier non suivi ou ignoré n'apparaît sous
    `docs/` ;
  - le paquet (`:72-76`) contient donc exactement le `docs/` du SHA gardé.
- Le déploiement ne fait aucun checkout : il sert ce paquet.

## Attendu 4. Notice de bascule

`deploy/pages/bascule.md` contient :

- la bascule « Deploy from a branch » → « GitHub Actions », en étapes numérotées, une valeur par ligne ;
- le contrôle du domaine ;
- le re-run et la vérification ;
- le retour arrière.

**Avant la bascule** :
- `source` lit `legacy` et `deployer` est sauté ;
- le run reste vert et le site continue d'être servi depuis `main:/docs` comme aujourd'hui : rien n'est cassé ;
- **en revanche, rien n'est encore gardé tant que Sylvain n'a pas basculé**.

**Protection de main (facultative)** : elle est décrite avec une réserve. **Une exigence de statut sur main refuserait
les pushes directs de la chaîne de nuit et de `commun_auto.py`.** Elle est déconseillée tant que ces automates poussent
directement. La décision revient à Sylvain.

## Attendu 5. Chaîne de nuit

`scripts/passage-auto.sh`, `scripts/orchestrateur.py` et `scripts/commun_auto.py` ne sont pas modifiés. Aucun point ne
l'exigeait, donc aucune QUESTION n'a été posée. `--publication` n'est appelé que par `tests.yml` et `pages.yml`.

## Tests (hermétiques, sans réseau) : `tests/test_publication_gardee.py`

- **T-DEPLOIEMENT-CONDITIONNE**, `:54` `test_deploiement_conditionne_a_la_garde_du_meme_run`. Le test vérifie :
  - `needs` contient `garde` ;
  - la condition, espaces réduits, égale exactement `CONDITION_DEPLOIEMENT` (`:24-25`) ;
  - `deployer` n'a qu'une étape, `deploy-pages` ;
  - le paquet n'est produit que dans `garde`, après `--publication`, sur `docs`, sur main.
- `:83` `test_garde_contient_les_controles_de_publication_et_pas_la_suite` : la frontière ci-dessus.
- `:96` `test_rien_ne_se_deploie_avant_la_bascule` : le déclencheur `push` seul, les permissions, la lecture de
  `build_type` et `concurrency`.
- **T-SHA-EXACT**, `:111` `test_garde_sur_le_checkout_exact_du_sha_deploye`. Le test vérifie :
  - `ref: ${{ github.sha }}` ;
  - `HEAD` comparé à `$GITHUB_SHA` et l'arbre propre ;
  - l'ordre checkout < arbre < garde < `docs` inchangé < paquet ;
  - le refus d'un lien sous `docs/`, sous la forme qui échoue fermé, sans `grep -q` ;
  - aucun checkout hors de `garde`.
- **T-PUBLICATION-GARDEE**, `:156` `test_publication_refuse_une_route_valide_qui_porte_un_identifiant`, 2 cas : route
  sous la racine, route hors racine.
  - La route est une copie de la génération servie de `docs/commun/v1`, sans précédente.
  - Le témoin porte un chemin sous le HOME de l'utilisateur injecté dans `couverture_sources` du manifeste, puis l'empreinte est
    réannoncée.
  - `valider_route` reste sans erreur ; `--publication` rend 0 sans l'identifiant et 1 avec.
  - Une seule erreur `chemin personnel interdit`, sur `…/manifest.json:<ligne>`, sans recopier le nom injecté.
- `:180` `test_route_publiee_lien_symbolique_refuse`.
- Tests existants :
  - `tests/test_couches_l2.py:280` appelle `--publication` sans `--racine`, donc avec la garde globale sur le dépôt
    réel. Il reste vert si le dépôt passe la garde, ce que `test_identifiants_publies.py:177` exige déjà.
  - Aucun autre appelant.

## Mutants (`…/briefs/delta-ia-publication-gardee-0412/mutants/`), prédictions avant la CI

`git apply --check` est vert pour les trois sur la tête c1 (n1 et n2 l'étaient déjà sur `26832b1`).

- **n1.patch** (sha256 `8cf285de…`) : `deployer` passe à `needs: [source]` et perd `needs.garde.result == 'success'`.
  - Prédiction : `test_deploiement_conditionne_a_la_garde_du_meme_run` en FAIL, message « T-DEPLOIEMENT-CONDITIONNE :
    `deployer` sans `needs: garde` ».
  - Les autres tests restent verts.
- **n2.patch** (sha256 `933433ef…`) : `--publication` rend 0 dès que `valider_route` est vide, avant la garde.
  - Prédiction : `test_publication_refuse_une_route_valide_qui_porte_un_identifiant[route-sous-la-racine]` et
    `[route-hors-racine]` en FAIL, message « T-PUBLICATION-GARDEE : code 0 pour une route avec identifiant ».
  - Les autres tests restent verts.
- **n3.patch** (sha256 `4ed1743c…`, c1 P3) : la condition de `deployer` reçoit en plus `|| true` (`pages.yml:104`).
  - Prédiction : `test_deploiement_conditionne_a_la_garde_du_meme_run` en FAIL, message « T-DEPLOIEMENT-CONDITIONNE :
    condition de déploiement différente de l'expression attendue : "github.ref == 'refs/heads/main' && … == 'workflow'
    || true" ».
  - Les autres tests restent verts. Avant c1, ce mutant passait : les trois termes étaient encore présents.

## Contrôles faits

- `python3 -I -m py_compile` de `scripts/valider.py` et `tests/test_publication_gardee.py`.
- `yaml.safe_load` de `pages.yml` et de `tests.yml`.
- `git diff --check`.
- `git grep` d'identifiants sur la tête : voir la ligne FIN.
- Écart à signaler : une commande shell de la session a contenu un heredoc vide, sans effet ni fichier écrit.

## Points fragiles

- **Accès de `GITHUB_TOKEN` à `GET /repos/<dépôt>/pages`** : non garanti mot pour mot par la doc. S'il est refusé, le
  job `source` est rouge (échec nommé) et `deployer` est sauté. Le site reste sur la branche avant la bascule, ou sur le
  dernier SHA publié après.
- **La bascule est un geste de Sylvain.** Tant qu'il n'est pas fait, Pages publie encore main sans garde.

## CI verte requise

Règle du superviseur du 04/12 : main est vert depuis l'entrée de ci-verte.
- La branche, composée avec main (`git merge origin/main`, sans rebase, à la demande du pilote), doit passer une CI
  entièrement verte avant l'entrée : pytest, `valider.py`, `npm test` sous l'outillage et sous `engines.node`.
- Composition prévue sans conflit : `git merge-tree --write-tree HEAD origin/main` (main en `2325007`) rend un arbre
  sans conflit.
- Main n'a touché ni `scripts/valider.py` ni les lignes `--publication` des tests. Son `tests.yml` ajoute seulement
  `setup-node` et la suite sous `engines.node`.
- `pages.yml` n'a besoin ni de node ni de npm.
- Composition faite à la demande du pilote : `7c59da9b`, fusion de `e6172b09` et de main `23250072`, sans conflit ni
  rebase. Résultat de la CI : (au pilote).

## c1 (consigne de correction du 04/12)

Corrections faites sur la tête composée `7c59da9b`, sans rebase. La garde exécutée depuis le SHA contrôlé n'est pas
touchée : c'est un ticket à part.

- **P1. Le témoin ne cache plus de valeur à la garde** (`tests/test_publication_gardee.py:156-177`).
  - Cause : l'adresse calculée (ancien `:157`) était un littéral déguisé, refusé par la règle dans un fichier non exempté.
  - Correctif : utilisateur injecté par `utilisateur_injecte` (`tests/test_reglages_pont.py:15`, importé au `:19`),
    selon la convention de `scripts/deltalib/identifiants.py:86-88`. La route témoin porte `Path.home() / "veille" /
    "cache.json"`, donc un chemin sous le HOME injecté (`:161-163`).
  - Le test exige le motif `chemin personnel` une seule fois, et vérifie que le nom injecté n'apparaît pas dans la sortie
    (`:175-177`).
  - Import `ipaddress` retiré, aucune exemption ajoutée. La phrase du rapport (`:12`) est corrigée.
- **P2. Le refus des liens échoue fermé** (`.github/workflows/pages.yml:48-54`).
  - Cause : `… | awk … | grep -q .` dans un `if`, sous `pipefail`. `grep -q` sortait à la première ligne ; un SIGPIPE
    reçu par `awk` donnait au tube le code 141, le `if` devenait faux et le lien passait.
  - Correctif : `liens="$(git ls-files -s -- docs | awk '$1 == "120000"')"`, puis refus si `[ -n "$liens" ]`.
  - Pourquoi la nouvelle forme ne peut pas échouer ouvert :
    - `awk` lit toute son entrée et rien ne ferme le tube avant lui : pas de SIGPIPE ;
    - une erreur de `git` ou d'`awk` rend l'affectation non nulle, et `set -e` arrête l'étape en rouge ;
    - seule une sortie entièrement vide laisse passer.
  - T-SHA-EXACT exige cette forme et refuse `grep -q` dans l'étape (`tests/test_publication_gardee.py:127-130`).
- **P3. La condition de déploiement est liée exactement** (`tests/test_publication_gardee.py:24-25`, `:64-66`).
  - La condition normalisée doit égaler `CONDITION_DEPLOIEMENT`.
  - Mutant n3 (`|| true`) ajouté aux prédictions ci-dessus.
- **P4. Format de la notice** (`deploy/pages/bascule.md:67-82`, `:84-91`).
  - `New ruleset` et `New branch ruleset` font désormais deux étapes.
  - Le retour arrière facultatif est numéroté en trois étapes : ouvrir `garde-main`, `Disabled`, `Save changes`.
- Contrôles c1 : `py_compile` du test, `yaml.safe_load` de `pages.yml`, `git diff --check`, `git apply --check` de
  n1 à n3 sur la tête, `git grep` d'identifiants sur la tête.
- Écart à signaler : pendant c1, une commande shell a encore contenu un heredoc vide. Il n'a rien exécuté ni écrit.
- **Pourquoi ce n'est pas une rustine** : chaque point corrige sa cause nommée.
  - P1 : le témoin prend l'identité injectée que la règle prévoit, au lieu de cacher une valeur à la garde.
  - P2 : le contrôle ne dépend plus d'une sortie anticipée dans un tube, il ne peut plus échouer ouvert.
  - P3 : le test lie l'expression exacte, et non des fragments.
  - P4 : la notice suit le format des gestes de compte.
  - Aucune garde n'est affaiblie, aucune exemption n'est ajoutée.

## Pourquoi ce n'est pas une rustine

La cause était l'absence de lien entre la garde et ce qui est publié :
- Pages servait la branche directement (constat 1) ;
- `--publication` s'arrêtait avant la garde (`valider.py`, ancien `:1697-1703`).

Le correctif ne renforce pas une consigne. Par construction :
- le déploiement dépend de la réussite de la garde sur le checkout prouvé du SHA déployé (`pages.yml:103-104`, `:43-76`) ;
- `--publication` ne peut plus réussir avant la garde (`valider.py:1758-1766`).
