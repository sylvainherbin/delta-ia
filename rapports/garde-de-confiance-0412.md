# garde-de-confiance — la garde de publication s'exécute depuis une référence de confiance

- Date : 2026-12-04, 21 h 20 (lue par `date`).
- Agent : Claude Code (Opus 5.5), développeur de la mission, piloté par chef-ia.
- Base : `8d4d9a3`. Branche : `dev/garde-de-confiance-0412`.
- Commits :
  - `1d5f9bf` : workflow, `--racine` de `urls.py` et `site_langues.py`, marqueur d'interface ;
  - `4bd1b5e` : tests, notice et procédure ;
  - puis le commit de ce rapport, dont le hash figure dans la ligne FIN.

Compte et quotas : rien à signaler. `rapports/usage.json` est absent de ce worktree, et la mission ne touche ni quota ni offre.

Ce rapport ne recopie aucun identifiant. Les témoins prennent un utilisateur local injecté au nom aléatoire
(`tests/test_garde_de_confiance.py:238-240`, via `utilisateur_injecte`). Aucun test n'a été lancé sur le poste de
développement : les preuves passent par le banc et la CI, jouées par le pilote.

Les sections « Attendu 1 » à « Contrôles locaux » décrivent le tour 1. Leurs numéros de ligne visent `ce10e31`, sauf ceux
qui ont été corrigés. La section « c1 » cite la tête de c1 et remplace ce que le tour 1 disait de la référence. La
section « c2 » cite la tête de c2. `pages.yml` a gagné des lignes en c2 : les numéros de `pages.yml` de la section c1
visent `8dd83fc`.

## c2 : lectures d'abord, ordre non garanti, limites complètes (dernier tour)

- Date : 2026-12-04, 22 h 00 (lue par `date` au commit de la section).
- Commits : `7784f03` (code, tests et notice), puis le commit de cette section, dont le hash figure dans la ligne FIN.
- Base : `8dd83fc` (FIN c1).

### c2.1 Lecture d'abord, puis test du vide

**Défaut** (découverte du Dot) : `test -z "$(git status --porcelain …)"` (ancien `pages.yml:55` et `:198`). Sous
`set -euo pipefail`, l'échec d'une substitution placée en argument ne fait pas échouer le script : seul le code de `test`
compte. Un `git status` en erreur, sans sortie, donnait une chaîne vide, et la garde concluait « arbre propre ».

**Correctif** (`.github/workflows/pages.yml`) :
- étape « Arbre égal aux objets du SHA », `:58-65` ;
- étape « docs/ inchangé par les contrôles », `:210-215`.

Les deux contrôles suivent la même forme :
- `etat="$(git status …)" || { echo "::error::git status illisible : …"; exit 1; }` : la lecture échoue fermé, avec
  une erreur nommée ;
- puis `if [ -n "$etat" ]` refuse, lui aussi avec une erreur nommée (`arbre de travail différent des objets du SHA`,
  `docs/ modifié par les contrôles`).

Aucun contrôle n'est relâché. Les deux étapes ajoutent des erreurs nommées là où elles sortaient en code 1 muet.

**Inventaire de toutes les substitutions `$(…)` des blocs `run:` de `pages.yml`** (tête de c2) :

| Ligne | Forme | Classement | Suite |
|---|---|---|---|
| `:57`, `:208` | `test "$(git rev-parse HEAD)" = "$GITHUB_SHA"` (argument) | fermé : une sortie vide ou fausse diffère du SHA | constaté, inchangé |
| ancien `:55`, `:198` | `test -z "$(git status …)"` (argument) | **ouvert** | corrigé : `:60-65`, `:210-215` |
| `:60`, `:210` | `etat="$(git status …)" \|\| { … }` (affectation) | fermé, nommé | nouveau |
| `:68` | `liens="$(git ls-files -s -- docs \| awk …)"` (affectation) | fermé : `set -e` et `pipefail` (awk lit tout) | inchangé |
| `:99` | `superficiel="$(git … rev-parse --is-shallow-repository)"` | fermé : `set -e`, puis `= false` exigé | inchangé |
| `:108`, `:110`, `:116`, `:118` | `liste=`, `candidats=`, `statuts=`, `etat=` `"$(…)" \|\| refus` | fermé, nommé | inchangé |
| `:140` | `histoire="$(git log --full-history …)"` | fermé par `set -e` | nommé en c2 : `\|\| refus "histoire de la référence illisible…"` |
| `:154` | `liens="$(find "$CONFIANCE" -type l)"` | fermé par `set -e` | nommé en c2 : `\|\| refus "référence extraite illisible…"` |
| `:156` | `gardes="$(git diff --name-only …)"` | fermé par `set -e` | nommé en c2 : `\|\| refus "diff de la référence au SHA illisible"` |
| `:236` (job `source`) | `type="$(gh api …/pages --jq .build_type)"` | fermé : `set -e`, puis `case` exige `legacy` ou `workflow` | inchangé |

Hors inventaire, `:124` `done < <(printf '%s\n' "$candidats")` est une substitution de processus en redirection, pas en
argument. Une entrée vide laisse `reference` vide, ce qui donne un refus (`:125-126`) : fermé.

**Garde-fou statique** (T-WORKFLOW, `tests/test_garde_de_confiance.py:769-779`) : dans tous les jobs, une ligne `run`
qui contient `$(` doit être une affectation `nom="$(…`, ou exactement la comparaison de HEAD au SHA. Toute autre
substitution en argument rougit le test.

### c2.2 Contre-épreuve « Git illisible » et mutant n5

- **T-GIT-ILLISIBLE**, `test_git_illisible_echoue_ferme[Arbre égal aux objets du SHA|docs/ inchangé par les contrôles]`
  (`tests/test_garde_de_confiance.py:658`) :
  - un `git` factice en tête de PATH (`_faux_git`, `:645`) sort en 128 **sans rien écrire** sur `status`, et passe
    toute autre commande au vrai git ;
  - quatre témoins avant le verdict :
    - l'étape passe sur l'arbre propre ;
    - la panne est muette (code non nul, stdout et stderr vides) ;
    - `set -euo pipefail; test -z "$(git status --porcelain)"` **passe** sur cette panne, ce qui montre que l'ancienne
      forme échoue ouvert ;
    - l'étape réelle refuse, avec `git status illisible`.
- **Contre-épreuve « arbre modifié »**, `test_arbre_modifie_refuse_nomme` (`:680`) : un fichier non suivi (`notes/`,
  puis `docs/`) donne un refus avec l'erreur nommée de l'étape.
- **Mutant n5** (`mutants/n5-test-z-en-argument.patch`, sha256 `bf4fcad7…4cf5`) remet `test -z "$(git status …)"` aux
  deux endroits. Échecs prédits :
  - `test_git_illisible_echoue_ferme` (les deux) : « T-GIT-ILLISIBLE : lecture ratée prise pour un arbre propre » ;
  - `test_arbre_modifie_refuse_nomme` (les deux) : erreur nommée absente ;
  - T-WORKFLOW : « substitution en argument dans garde ».
- **Mutants n1 à n5 régénérés sur `7784f03`** : `git apply --check` vert pour les cinq, le 04/12/2026. Hashes et
  échecs prédits dans `mutants/LISEZMOI.md`.

### c2.3 Ordre de déploiement non garanti

- **Commentaire corrigé** (`pages.yml:24-28`). L'ancienne affirmation « un SHA plus ancien ne se déploie jamais après un
  plus récent » était fausse.
- **Documentation GitHub, relevée le 04/12/2026** (aucune date « last updated ») :
  - https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency :
    - « Since the actual start time of a job or run may vary, ordering is not guaranteed. »
    - « By default, any existing `pending` job or workflow in the same concurrency group will be canceled and the new
      queued job or workflow will take its place. »
  - https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs : un run relancé utilise
    « the same `GITHUB_SHA` (commit SHA) and `GITHUB_REF` (git ref) of the original event ».
- **Limite écrite dans la notice** : `deploy/pages/garde-de-confiance.md:192-206`, « le SHA servi n'est pas garanti
  monotone ».
- **Effet sur la référence.** Un déploiement plus ancien, s'il aboutit en dernier, devient le « dernier succès », donc la
  référence. Mais :
  - c'est un état que la garde a admis ;
  - il doit être un ancêtre du SHA contrôlé, sinon il est refusé (`:130-132`).

  Ce n'est donc pas une faille de confiance : le push suivant est seulement jugé par une garde plus ancienne. Le
  mécanisme n'est pas changé.

### c2.4 Limites complètes

Les limites sont écrites dans `deploy/pages/garde-de-confiance.md:208-218`, une ligne chacune :
- la définition de `pages.yml` est celle du SHA poussé : un push qui la modifie change la garde de son propre run ;
- un statut et un environnement ne prouvent pas QUEL workflow a établi la référence : tout workflow qui a
  `deployments: write` peut en fabriquer une ;
- la fenêtre de l'API est bornée à une page (les 100 déploiements `github-pages` les plus récents) : un succès hors de
  cette page n'est pas vu, et la garde refuse ;
- les statuts sont lus sur une page de 100 : au-delà, l'état retenu est le plus récent de cette page. L'API la rend du
  plus récent au plus ancien, ordre relevé mais non garanti par la documentation ;
- les actions tierces (`@v6`, `@v5`, étiquettes mobiles) et les paquets sont résolus au moment du run : `requirements.txt`
  fixe des minima (`>=`), pas un verrou.

**La garde est une garde APPLICATIVE, pas une frontière de confiance indépendante du workflow.** Une frontière complète
demanderait une preuve que seuls le workflow et l'environnement autorisés établissent une référence. C'est un réglage de
dépôt, réservé au responsable du dépôt. Rien n'est activé, et il n'y a pas de gestes numérotés : c'est la réduction du
superviseur du 04/12/2026, puisqu'aucun incident ne le justifie.

### c2. Contrôles locaux (sans exécuter de test)

- `py_compile`, `yaml.safe_load` et `git diff --check` sont verts.
- 0 identifiant ajouté.
- Aucun test n'est retiré ni affaibli : trois tests sont ajoutés (six cas), et T-WORKFLOW gagne un contrôle.
- La CI complète doit être verte sur c2 : *réservé au chef*.

### c2. Pourquoi ce n'est pas une rustine

La cause est la forme `test -z "$(…)"` (`pages.yml:55`, `:198`), qui perd le code de sortie de la lecture. On sépare la lecture, qui échoue fermé sous `set -e`, du test de son résultat. On ne relâche ni n'élargit aucun contrôle. Les limites sont corrigées pour dire ce que le code garantit réellement.

## c1 : la référence est le dernier SHA publié

- Date : 2026-12-04, 21 h 42 (lue par `date`).
- Commits : `3d45a39` et `d0853e5` (travail en cours), puis le commit de cette section, dont le hash figure dans la ligne FIN.

**Défaut corrigé.** Au tour 1, la référence de main était `github.event.before` (ancien `pages.yml:71-75`) et celle de
`claude/**` était `origin/main` (ancien `:76-78`). Or une tête refusée reste la tête de main : elle n'est pas publiée,
mais elle devient le `before` du push suivant et l'`origin/main` des branches. Sa garde, éventuellement affaiblie,
jugeait alors le push suivant.

### c1.1 Référence = dernier SHA publié

Les références de ligne visent `.github/workflows/pages.yml`.

- **Lecture** (étape « Référence de confiance », `:63-153`) :
  - `gh api "repos/${GITHUB_REPOSITORY}/deployments?environment=github-pages&per_page=100"` (`:97-99`), puis, pour chaque
    candidat du plus récent au plus ancien, `gh api ".../deployments/<id>/statuses?per_page=100"` (`:103-114`) ;
  - la référence est le SHA du premier déploiement dont le statut le plus récent est `success` (`:110-112`) ;
  - même règle pour main et pour `claude/**`. Le `case` (`:91-94`) ne sert plus qu'à refuser une branche hors du
    déclencheur.
- **Ancêtre du SHA contrôlé** : `merge-base --is-ancestor`, sinon refus (`:120-122`).
- **Filtre et tri faits par la garde, pas par l'API** :
  - `LECTURE` (`:70-83`, `json` et `sys` seulement, aucun fichier lu) garde l'environnement EXACT `github-pages` (`:77`) ;
  - elle trie par `(created_at, id)` décroissant (`:75`, `:78`) et prend l'état du statut le plus récent (`:81`) ;
  - elle ne se fie donc ni à l'ordre rendu ni au filtre `environment` de l'API.
- **Droits** :
  - le job `garde` reçoit `deployments: read` (`:37-39`), et lui seul ;
  - jeton `GH_TOKEN: ${{ github.token }}` (`:66`) ;
  - aucune nouvelle permission d'écriture. Les seules écritures restent `pages: write` et `id-token: write` du job
    `deployer`, comme avant.
- **Rien ne dépend du contenu du SHA contrôlé** : la lecture n'utilise que l'API, `GITHUB_REPOSITORY` et les objets git
  de la référence. `GITHUB_SHA` n'intervient qu'au contrôle d'ancêtre (`:121`), au diff de la notice (`:145`) et dans les
  messages.
- **Sources**, relevées le 04/12/2026 et citées dans `deploy/pages/garde-de-confiance.md`, section « Principe » (`:30-41`) :
  - https://docs.github.com/en/rest/deployments/deployments : paramètres `sha`, `environment`, `per_page` (max 100) ;
  - https://docs.github.com/en/rest/deployments/statuses : les états, `auto_inactive` et la conservation des statuts
    pendant 90 jours ;
  - https://docs.github.com/en/actions/writing-workflows/workflow-syntax-for-github-actions : `permissions` par job,
    où une permission non nommée vaut `none`.
- **API réelle du dépôt, lue le 04/12/2026 vers 21 h 40** :
  - les déploiements `github-pages` sont créés par le job `deployer`, avec `sha` = SHA déployé ;
  - le plus récent porte `8d4d9a3` (la base) et son statut le plus récent est `success` ;
  - les précédents sont passés à `inactive` après leur `success` (effet d'`auto_inactive`). Le statut le plus récent
    d'un ancien déploiement n'est donc plus `success`, et seul le dernier déploiement publié est retenu.
- **Précisions du superviseur** :
  1. Environnement exact : `test_reference_ignore_les_autres_environnements[api|inverse]`
     (`tests/test_garde_de_confiance.py:568`). Un déploiement `Production` plus récent, en `success`, est ignoré.
  2. Dernier déploiement dont l'état le plus récent est `success` :
     `test_reference_ignore_les_deploiements_en_echec_ou_en_cours[api|inverse]` (`:585`). Des déploiements plus récents
     en `failure`, en `in_progress`, ou en `success` puis `inactive` sont ignorés. Les deux ordres de l'API sont joués.
  3. La limite `deployments: write` est traitée en c1.6.

### c1.2 Échec fermé, sans repli

Chaque cas passe par `refus` (`:86`) : erreur nommée et `exit 1`. Aucune sortie `reference=`, donc aucune garde, aucun
paquet, et `deployer` est sauté. Aucun repli sur `before`, sur `origin/main` ni sur le SHA contrôlé.

| Cas | Ligne | Cas de `test_echec_ferme_nomme_sans_repli` (`tests/test_garde_de_confiance.py:481-492`) |
|---|---|---|
| API illisible | `:98-99` | `api-illisible` (le faux `gh` sort en erreur) |
| réponse inattendue | `:100-101` | `api-pas-une-liste` |
| statuts illisibles | `:106-109` | `statuts-illisibles` |
| aucun déploiement réussi | `:115-116` | `aucun-deploiement`, `aucun-deploiement-reussi`, `claude-sans-publication` |
| SHA publié absent du clone | `:118-119` | `publie-absent-du-clone` |
| SHA publié non ancêtre | `:120-122` | `non-ancetre` |
| référence non hexadécimale | `:117` | `reference-symbolique` |
| branche hors du déclencheur | `:91-94` | `hors-declencheur` |
| interface retirée, même par une fusion | `:126-134` | `interface-retiree`, `interface-retiree-par-fusion` |
| interface incomplète | `:140-142` | `interface-incomplete` |
| historique superficiel | `:89-90` | `historique-superficiel` |

Le cas `aucun-deploiement-reussi` contient un `success` passé à `inactive`, un `failure`, un `error`, un `success` d'un
autre environnement et un `in_progress`.

**Témoin de fusion corrigé (CI `tests.yml` rouge sur `ce10e31`).**
- *Cause.* `ce10e31:tests/test_garde_de_confiance.py:354-355` construisait le cas par `git merge --no-ff --no-commit
  interface`, puis `git rm -q scripts/interface_garde.json`. Après la fusion sans commit, le marqueur est indexé comme un
  ajout venu de la branche, et il est absent de HEAD. `git rm` sans `-f` refuse un chemin dont l'entrée d'index diffère
  de HEAD (« changes staged in the index »). L'erreur était levée par `_git` (`ce10e31:…:64-67`), avant la garde.
  C'était donc un défaut de construction du témoin, pas de la garde.
- *Correctif* (`tests/test_garde_de_confiance.py:442-465`) : `git merge -q --no-ff -s ours`. La fusion garde l'arbre du
  premier parent, sans marqueur, et ne laisse rien d'indexé à retirer.
  - Aucun `rm -f`, aucun cas retiré.
  - Le cas est renforcé par quatre témoins avant la garde : fusion à deux parents, marqueur absent de l'arbre de la
    fusion, histoire simplifiée vide, `--full-history` non vide.
  - La propriété testée reste la même : un ajout du marqueur masqué par une fusion n'ouvre pas l'amorçage.

### c1.3 Amorçage

- Inchangé dans son principe (`:123-134`) : le mode se lit dans la référence, désormais le dernier SHA publié.
- **Premier push après l'entrée.** Sa référence est le dernier SHA de main publié, soit `8d4d9a3` le 04/12/2026 vers
  21 h 40, ou la tête publiée ensuite par la chaîne de nuit si elle a publié entre-temps. Ce SHA ne contient pas
  `scripts/interface_garde.json` et ne l'a jamais contenu : **le premier push passe en mode `amorcage`**, comme au
  tour 1. Aucun commit de cette branche ne touche la liste des copies d'amorçage.
- Après l'amorçage, la référence ne redevient `amorcage` que si le marqueur disparaît de toute l'histoire d'un SHA publié.
  Un SHA publié est toujours un ancêtre du SHA contrôlé, et il a lui-même été admis par la garde. Le refus d'une
  interface retirée (`:130-132`) s'applique donc comme au tour 1.
- Doc : `deploy/pages/garde-de-confiance.md`, section « Amorçage » (`:79`, en particulier `:91`).

### c1.4 Témoin T-TETE-REFUSEE, sans réseau

`test_tete_refusee_ne_juge_pas_le_push_suivant[main|claude/x]` (`tests/test_garde_de_confiance.py:604`).
- P est le SHA publié. X (refusé, non publié) rend `valider.py` inopérant et ajoute une fuite. X devient la tête de main :
  c'est le `before` passé au push suivant et `refs/remotes/origin/main`.
- Y, enfant de X, est le push suivant. Un témoin montre que la garde de X laisserait passer la fuite.
- Résultat attendu : la garde refuse Y à l'étape de garde, avec la référence P. Le `valider.py` de X n'est pas exécuté
  (sentinelle absente) et l'identifiant injecté n'apparaît pas dans le journal.
- **Sans réseau.** L'API est servie par un faux `gh` placé en tête de PATH (`:104-121`, `_jouer` `:145`), qui lit une
  fixture JSON. La valeur `null` vaut « API illisible ».
  - Le faux `gh` rend la liste entière sans filtrer l'environnement : le filtre testé est donc celui de la garde.
  - Les expressions `${{ … }}` de l'étape sont toutes mappées, et une expression inconnue fait échouer le harnais.
- **T-WORKFLOW** (`:640`, contrôles ajoutés `:659-697`) :
  - permissions : `contents: read` en tête ; `contents: read` et `deployments: read` pour la garde ; `deployments` dans
    aucun autre job ; écriture seulement dans `deployer` ;
  - aucun `event.before` ni `AVANT` dans le fichier, aucun `origin/main` dans l'étape de référence ;
  - env de l'étape exactement `GH_TOKEN` et `LECTURE`. `LECTURE` compile, importe exactement `json, sys` et ne lit ni
    fichier, ni `os`, ni `CONTROLE`, `CONFIANCE`, `GITHUB_*` ;
  - les deux appels `gh api` exacts, et les deux lectures `deploiements` et `etat`.

### c1.5 Mutant n4

Dossier `mutants/` du brief, `LISEZMOI.md`.
- `n4-reference-before.patch` (sha256 `e0c3f571…a80a2`) remet `AVANT: ${{ github.event.before }}` dans l'env et
  `[ "$GITHUB_REF" != refs/heads/main ] || reference="$AVANT"` après la lecture de l'API.
- **Échec prédit** : `test_tete_refusee_ne_juge_pas_le_push_suivant[main]`, avec « T-TETE-REFUSEE : la tête refusée a
  jugé le push suivant (étape None) ».
  - T-WORKFLOW rougit aussi (« before sert encore de référence »), ainsi que les tests d'environnement et d'état, et
    `non-ancetre`, `publie-absent-du-clone` et `reference-symbolique`.
- **Les quatre mutants ont été régénérés sur `d0853e5`** et passent `git apply --check` (04/12/2026) :
  - n1 (`valider.py` du SHA) ;
  - n2, devenu `n2-repli-sans-publication` (repli sur le SHA sans déploiement réussi). L'ancien n2, « repli sur `before`
    nul », n'a plus d'objet ;
  - n3 (inchangé) ;
  - n4.
  - n1 rougit aussi T-TETE-REFUSEE.

### c1.6 Effet d'exploitation et limites

Doc : `deploy/pages/garde-de-confiance.md`, sections « Tête refusée : effet d'exploitation » (`:131`) et « Limite : la
définition du workflow » (`:146`, limites `:179-190`).
- **Une tête refusée bloque toute publication suivante tant que sa fuite reste dans l'arbre.** Chaque push suivant hérite
  de la fuite et il est jugé par le dernier SHA publié, qui la refuse. C'est voulu : l'échec est fermé. Le site reste sur
  le dernier SHA publié.
- **Chaîne de nuit.** Elle commite et pousse comme avant. Seuls ses runs `pages` sont rouges tant que la fuite est là.
  Le seul changement pour elle : la garde lit l'API GitHub, donc une API indisponible donne un refus nommé (c1.2).
- **Sortie** : un commit correctif sur main, qui retire la fuite. Il est jugé par le dernier SHA publié, puis publié, et
  devient la nouvelle référence.
- **Branches `claude/**`.** Elles doivent descendre du dernier main publié. Une branche partie d'une tête refusée reste
  jugée par le SHA publié.
- **Limite `deployments: write`** (précision 3 du superviseur). Un commit qui ajoute un workflow avec
  `deployments: write` peut créer un faux déploiement `github-pages` en `success` sur un SHA de son choix. Ce SHA
  deviendrait la référence du push suivant, à condition d'en être un ancêtre.
  - C'est la même classe de risque qu'un `pages.yml` modifié (attendu 6), avec la même barrière humaine : la relecture
    d'intégration de tout changement sous `.github/workflows/`. La garde n'ajoute aucune permission d'écriture.
- **90 jours.** Les statuts sont conservés 90 jours. Sans publication réussie pendant 90 jours, la garde peut ne plus
  trouver de `success` : refus nommé, jamais un repli.
- **100 déploiements.** Seuls les 100 déploiements `github-pages` les plus récents sont lus. S'il n'y en a aucun en
  `success` parmi eux, refus.
- **Mode `legacy` de Pages (non vérifié).** Si son build crée des déploiements `github-pages`, un SHA publié ne serait
  plus un SHA gardé. La source de Pages est `workflow` (relevé du 04/12/2026). Revenir à `legacy` ôterait cette
  propriété.
- **Rejouer un ancien `deployer`.** Cela ne peut que désigner un ancêtre plus ancien, déjà gardé, comme référence.

### c1.7 Corrections du rapport et de la notice

- `deploy/pages/garde-de-confiance.md` :
  - la « Principe » est réécrite (`:6-56`), avec la référence = dernier SHA publié, les sources et le relevé de l'API ;
  - les tables d'« Échec fermé » sont complétées (`:58`) ;
  - le paragraphe « Conséquence » (`:53`) dit maintenant « s'applique aux pushes qui suivent sa publication » ;
  - la nouvelle section « Tête refusée » est ajoutée (`:131`), ainsi que les limites (`:179-190`).
- **Affirmation fausse retirée** (ancien `garde-de-confiance.md:84-85`) : « Le push suivant est jugé par la garde de ce
  push refusé, qui accepte alors les données ; il suffit d'un nouveau push. »
  - Un push refusé n'est jamais publié, donc jamais référence. Un nouveau push est jugé par le dernier SHA publié et
    refuse les mêmes données.
  - Remplacée par `:125-128` : « Un nouveau push ne suffit pas ». Il faut séparer la garde des données, puis attendre
    que le push de la garde soit publié.
  - L'étape 2 de la procédure attend désormais la **publication** du premier push (`:118-120`).
- `deploy/pages/bascule.md:9-10` : la référence est « le dernier SHA publié ».
- Dans ce rapport :
  - l'attendu 1 (« Référence ») est corrigé ;
  - les lignes `before-nul`, `before-vide` et `origin-main-absent` sont retirées de la table de l'attendu 3 et renvoient
    à c1.2 ;
  - la note sur l'application d'un changement de garde est corrigée ;
  - la description de n2 est corrigée ;
  - la conclusion « Pourquoi ce n'est pas une rustine » est réécrite.

### c1. Contrôles locaux (sans exécuter de test)

- `py_compile`, `yaml.safe_load` (workflows) et `git diff --check` sont verts sur la tête de c1.
- `git grep` d'identifiants : 0 ajout. Les deux mentions du prénom du responsable dans `deploy/pages/bascule.md:3` et
  `:66` existaient déjà dans la base.
- La CI complète doit être verte sur c1 : *réservé au chef*.

## Attendu 1. Code de confiance, SHA en donnée

Les références de ligne qui suivent visent `.github/workflows/pages.yml`, sauf indication contraire.

- **Deux dossiers** (`:36-38`) :
  - `CONTROLE` (`controle/`) reçoit le seul checkout, celui du SHA (`:40-45`, `ref: github.sha`, `fetch-depth: 0`,
    `persist-credentials: false`) ;
  - `CONFIANCE` (`confiance/`) reçoit la référence.
- **Référence** (étape « Référence de confiance », tête de c1 `:63-153`) :
  - corrigé en c1 : pour main comme pour `claude/**`, la référence est le dernier SHA publié (c1.1). Le tour 1 prenait
    `github.event.before` et `origin/main`, qui peuvent être une tête refusée ;
  - l'arbre entier de la référence est extrait par `git archive <référence> | tar -x` depuis les objets du clone (`:99-103`).
    Aucun fichier du SHA n'y entre. Ses modules lisent aussi leurs données par `__file__`.
- **Le SHA n'est qu'une donnée** :
  - chaque commande Python de la garde est `python -I "$CONFIANCE/scripts/…"` (`:122`, `:143-154`) ;
  - le SHA entre seulement par `--racine "$CONTROLE"` (`:147`, `:150-151`, `:154`).
- **`--racine` ajouté** :
  - à `scripts/urls.py:55-67` (copies attendues lues sous la racine, `scripts/urls.py:40-49`) ;
  - à `scripts/site_langues.py:177-184` (`fichiers(racine=…)`, `scripts/site_langues.py:154`) ;
  - le bootstrap est lu sous la racine par `scripts/deltalib/couches/config.py:20` et `:38-42` ;
  - avec `--racine`, ces scripts refusent d'écrire (`--racine` sans `--verifier` donne l'erreur 2), et une racine
    illisible donne 1 avec une erreur nommée, sans repli sur leur propre dépôt ;
  - `valider.py --racine` existait déjà (`scripts/valider.py:1756`).
- **Preuve « aucun code du SHA importé ni exécuté »** :
  - *Chemin d'import.* `-I` n'ajoute ni le répertoire courant ni le dossier du script, et ignore `PYTHON*` et le site
    utilisateur. Le seul ajout à `sys.path` est fait par les scripts eux-mêmes, sur leur propre dossier :
    `scripts/valider.py:32`, `scripts/urls.py:24`, `scripts/site_langues.py:28`. Ce dossier est donc
    `confiance/scripts`.
  - *PYTHONPATH.* Aucune étape ne le pose ; T-WORKFLOW l'interdit.
  - *Aucun `cd`.* Les étapes qui lisent `controle/` sont en `working-directory: controle` et ne lancent pas Python.
  - *Dépendances.* Elles viennent du `requirements.txt` de la référence (`:121-122`), et `setup-python` n'a pas de cache
    (`:118-120`).
  - *Témoin.* `tests/test_garde_de_confiance.py:210` piège dans le SHA :
    - `valider.py`, `urls.py` et `site_langues.py` ;
    - `deltalib/__init__.py`, `identifiants.py` et `couches/config.py` ;
    - `sitecustomize` et `usercustomize`.
    La garde va au bout, verte, sans sentinelle, et sans aucun fichier nouveau dans `controle/` (aucun `__pycache__`).

## Attendu 2. Les fichiers de garde sont jugés par la garde de la référence

- `valider.py`, `identifiants.py`, `urls.py`, `site_langues.py` et `requirements.txt` sont tous pris dans
  `confiance/`, donc dans la référence. Leur changement ne joue qu'au push suivant.
- La notice `code de garde modifié par ce push, jugé par la référence, appliqué une fois ce push publié` liste les
  fichiers concernés (tête de c1 `:145-148`). Corrigé en c1 : le changement ne s'applique qu'une fois ce push publié,
  pas au push suivant.
- `pages.yml` lui-même : voir la limite GitHub (attendu 6).
- Témoin T-COMMIT-QUI-AFFAIBLIT (`tests/test_garde_de_confiance.py:180`) :
  - le SHA rend `valider.py` inopérant (retour 0) et ajoute une fuite construite depuis le HOME de l'utilisateur
    injecté ;
  - un témoin montre que la garde du SHA, exécutée, laisse passer la fuite ;
  - la garde de confiance refuse à l'étape de garde avec `chemin personnel interdit dans un fichier publié`
    sur `notes/fuite.md`, sans sentinelle et sans recopier le nom injecté.

## Attendu 3. Échec fermé

Chaque cas passe par `refus` (`:65`) : `::error title=garde de confiance::…`, puis `exit 1`. Aucune sortie
`reference=` ni `mode=`, donc aucune garde ni paquet, et `deployer` est sauté.

| Cas | Ligne | Test (`CAS_FERMES`, `tests/test_garde_de_confiance.py:378-400`) |
|---|---|---|
| référence absente (tour 1 : `before` nul ou vide, `origin/main` absent) | remplacé en c1 | voir c1.2 |
| branche hors du déclencheur | `:79` | `hors-declencheur` |
| référence non hexadécimale | `:81` | `reference-symbolique` |
| extraction impossible (objet absent, dossier existant, archive en échec) | `:82-83`, `:101-103` | `objet-absent` |
| non ancêtre du SHA | `:84-86` | `non-ancetre` |
| interface retirée, même par une fusion | `:94-96` | `interface-retiree`, `interface-retiree-par-fusion` |
| interface incomplète | `:104-106` | `interface-incomplete` |
| historique superficiel | `:68-69` | `historique-superficiel` |

Le cas `interface-retiree-par-fusion` contient un témoin : un `git log` sans `--full-history` ne voit pas l'ajout, et
c'est le motif de l'option.

Mode inconnu à l'étape de garde : erreur nommée (`:129-132`).

## Attendu 4. Amorçage

**Ce qui se passe sans voie dédiée.** Le premier push après l'entrée a pour référence un parent dont `urls.py` et
`site_langues.py` n'ont pas `--racine`. Les lancer avec `--racine` échoue sur un argument inconnu. Les lancer sans
`--racine` contrôle la référence, pas le SHA.

**Voie choisie : la bascule se lit dans la référence, jamais dans le SHA** (`:87-98`).
- Le marqueur `scripts/interface_garde.json` est cherché dans la référence (`git cat-file -e <référence>:<marqueur>`).
  - Présent : mode `confiance`.
  - Absent, et jamais présent dans l'histoire de la référence (`git log --full-history`) : mode `amorcage`.
  - Absent, mais présent dans l'histoire : refus.
- En amorçage (`:133-145`) :
  - le SHA doit porter, à l'identique de la référence, les entrées et les copies du site (`:136-142`). La liste égale
    exactement ce que produisent `urls.copies()` et `site_langues.fichiers()`, plus le bootstrap et `textes.js` ;
    `tests/test_garde_de_confiance.py:490` le vérifie ;
  - `urls.py --verifier` et `site_langues.py --verifier` de la référence contrôlent la référence. Les fichiers étant
    identiques dans le SHA, le verdict vaut pour lui ;
  - `valider.py --racine "$CONTROLE"` contrôle le SHA comme en mode `confiance`.
- Cette branche ne touche aucun fichier de la liste d'amorçage : son premier push sur main passe par l'amorçage.

**Pourquoi aucun contenu du SHA ne réactive l'amorçage.**
- Le SHA n'intervient jamais dans le choix du mode. Le choix ne lit que la référence et son histoire.
- La référence acceptée est toujours un ancêtre du SHA (`:84-86`). Après l'amorçage, le commit qui ajoute le marqueur
  est un ancêtre de toute référence ultérieure de main ; `--full-history` empêche qu'une fusion le masque.
- Un SHA qui retire le marqueur est jugé en mode `confiance`, puisque sa référence porte le marqueur. Au push suivant,
  la référence n'a plus le marqueur, son histoire montre qu'il a existé, et la garde refuse.
  - Tests : `tests/test_garde_de_confiance.py:425` ; cas `interface-retiree` et `interface-retiree-par-fusion`.
- Résiduel : seule une réécriture de l'historique de main effacerait l'ajout. Le push forcé lui-même échoue déjà sur
  `non ancêtre`.
- Tests d'amorçage :
  - `tests/test_garde_de_confiance.py:235` : bascule en lisant la référence ;
  - `tests/test_garde_de_confiance.py:252` : copies du site modifiées par le SHA, refusées.

**Pourquoi cette voie plutôt qu'un refus pur.** Un refus pur bloquerait aussi le premier push qui apporte la garde.
L'entrée exigerait alors un geste hors de la chaîne (republier à la main). La voie choisie n'exécute que du code de la
référence et ne bascule qu'en lisant la référence.

## Attendu 5. Changement de format légitime

La procédure en deux pushes est décrite dans `deploy/pages/garde-de-confiance.md`, section « Changement de format
légitime : deux pushes ».
1. Une garde qui accepte les deux formats, données inchangées.
2. Les données au nouveau format.

Entre les deux pushes, le site reste sur le dernier SHA publié. Le second push attend que le premier soit **publié**
(corrigé en c1). Le cas d'un push qui mêle garde et données est traité dans la même section. Il est refusé, et un nouveau
push ne suffit pas : il faut séparer (corrigé en c1, voir c1.7).

`deploy/pages/bascule.md:9-10` renvoie à cette notice.

## Attendu 6. Limite GitHub, relevée à la source le 04/12/2026

Aucune page ne porte de date « last updated ». Les citations sont reprises dans `deploy/pages/garde-de-confiance.md`,
section « Limite : la définition du workflow ».

- https://docs.github.com/en/actions/concepts/workflows-and-actions/workflows : « Each workflow run will use the version
  of the workflow that is present in the associated commit SHA or Git ref of the event. »
  - Un push qui modifie `pages.yml` change donc la garde de son propre run.
- https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments : les règles
  d'environnement sont les relecteurs requis, le délai d'attente, les branches et étiquettes autorisées (« Use deployment
  branches and tags to restrict which branches and tags can deploy to the environment. ») et les règles personnalisées.
  - Aucune ne porte sur le contenu du workflow.
  - « Custom deployment protection rules are only available for public repositories » sur les offres Free, Pro et Team.
- https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/create-custom-protection-rules :
  - une GitHub App reçoit `deployment_protection_rule` et approuve ou rejette par
    `POST /repos/OWNER/REPO/actions/runs/RUN_ID/deployment_protection_rule` ;
  - « Custom deployment protection rules are currently in public preview and subject to change. »
- https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets :
  - « Require status checks » conditionne la fusion (« before collaborators can merge changes ») ;
  - la restriction de chemins à la poussée est décrite pour « a private or internal repository » ;
  - aucune page ne décrit un « workflow requis » applicable à un push direct sur un dépôt public.
- https://docs.github.com/en/actions/reference/security/oidc : `job_workflow_ref` et `job_workflow_sha` ne concernent
  que « jobs using a reusable workflow ».
  - Le déploiement de Pages ne se conditionne pas sur ces claims.

**Constat.** Le seul mécanisme qui lie le déploiement à une définition de confiance tout en laissant la chaîne de nuit
pousser directement est une règle de protection personnalisée sur l'environnement `github-pages`. C'est une GitHub App
en aperçu public, qui demande une App hébergée et son secret. Un ruleset qui exige une PR ou un statut bloquerait la
chaîne de nuit. Il est exclu (décision du superviseur du 04/12/2026).

**Option recommandée : ne rien activer maintenant.**
- Tant que `pages.yml` ne change que par la relecture d'intégration, la garde de confiance couvre les scripts et la
  relecture couvre `pages.yml`.
- La règle personnalisée est la suite si la publication doit résister à un push direct malveillant sur `pages.yml`.
- **Décision du responsable du dépôt : aucun geste aujourd'hui.** S'il retient la règle personnalisée plus tard, les gestes seront :
  1. créer une GitHub App avec les permissions Actions en lecture et Deployments en lecture et écriture, et l'abonner à
     `deployment_protection_rule` ;
  2. l'installer sur le dépôt ;
  3. dans Settings > Environments > github-pages, activer la règle de cette App ;
  4. héberger le service de l'App qui compare `pages.yml` au SHA du run à celui de la référence.

  L'écriture de ce service serait une mission de développement distincte.

## Tests et mutants

Fichier : `tests/test_garde_de_confiance.py` (hermétique : dépôts temporaires, `file://`, aucun réseau).

- **Harnais** (`:99`) : il joue les vraies étapes `run` du job `garde` lues dans `pages.yml`, avec `bash -e`.
- **T-COMMIT-QUI-AFFAIBLIT** : `:180`.
- **T-CODE-DE-LA-REFERENCE** : `:210` ; `:403` sur main et `claude/x`, avec la référence extraite à part.
- **T-ECHEC-FERME** : `:386`, 11 cas.
- **T-WORKFLOW** : `:444`, qui contrôle :
  - les dossiers distincts et le checkout unique ;
  - l'ordre des étapes ;
  - la forme exacte de chaque commande Python (`python -I` et `$CONFIANCE`) ;
  - `--racine "$CONTROLE"` seul ;
  - l'absence de PYTHONPATH et de `cd` ;
  - la présence de `GITHUB_SHA` seulement dans le contrôle d'ancêtre, le diff et les messages.
- **Amorçage** : `:235`, `:252`, `:425`, `:490`.
- **`--racine`** : `:521` (lit le dépôt contrôlé) et `:539` (racine vide : échec nommé, rien d'écrit).
- **Adaptation de `tests/test_publication_gardee.py:27`** et suivantes, aux commandes de la garde de confiance.

Mutants n1 à n3 : dossier `mutants/` du brief, avec les patchs, leurs sha256, `git apply --check` vert sur la tête et
les messages d'échec prédits (`LISEZMOI.md`).
- n1 : la garde exécute le `valider.py` du SHA. Rougissent T-WORKFLOW, T-COMMIT et T-CODE.
- n2 (remplacé en c1) : repli sur le SHA quand aucun déploiement n'a réussi. Rougissent `aucun-deploiement`,
  `aucun-deploiement-reussi`, `claude-sans-publication` et T-WORKFLOW.
- n4 (c1) : `reference="$AVANT"`. Rougit T-TETE-REFUSEE[main] (c1.5).
- n3 : `urls.py` lit son propre dépôt. Rougissent `test_racine_lit_le_depot_controle[urls]` et
  `test_racine_sans_entrees_echoue_ferme[urls]`.

## Contrôles locaux (sans exécuter de test)

- `python3 -I -m py_compile` vert sur chaque `.py` touché.
- `yaml.safe_load` vert sur les workflows.
- `git diff --check` vert.
- `git grep` d'identifiants (chemin personnel, nom local, adresse de courriel réelle, IP) sur la tête : 0.

## CI verte requise

*Réservé au chef.*

## Écarts

- Avant l'écriture du code, deux commandes de lecture lancées en début de mission prenaient la forme d'un heredoc vide
  (aucun contenu, aucun fichier du dépôt touché). Cela enfreint la règle « aucun heredoc ». Depuis, tout fichier
  s'écrit par l'outil d'écriture.
- c1 : une commande de lecture a encore pris la forme d'un heredoc vide. Elle n'a rien écrit et n'a touché aucun fichier
  du dépôt. C'est le même écart, qui se répète malgré la règle.

## Points fragiles

- Les tests qui jouent la garde complète (`:180`, `:210`, `:235`) copient l'arbre réel. `valider.py` contrôle le fichier
  du jour d'après `date.today()` : un arbre de données en retard sur la date du banc ferait rougir ces tests pour une
  raison étrangère à la garde.
- Ces tests rejouent les vraies étapes (sauf checkout, `setup-python`, `pip install` et le paquet : le harnais prend le
  Python du banc), sur une copie de l'arbre : ils sont plus longs que la moyenne.
- Une branche `claude/**` en retard sur main a une garde rouge (`non ancêtre`) jusqu'à ce qu'elle intègre main. C'est
  voulu : la référence doit être un ancêtre.
- La définition de `pages.yml` reste celle du SHA poussé (attendu 6).

## Pourquoi ce n'est pas une rustine

La cause est le choix de la référence (`pages.yml:71-75`) : `before` n'est pas une preuve de confiance. On remplace cette référence par le seul état que la garde a effectivement admis, le dernier SHA publié. On n'ajoute pas un contrôle de plus sur `before`.

Le tour 1 traitait une cause plus ancienne : la garde tirait son code du SHA qu'elle jugeait (ancien `pages.yml:52-61`).
Ce correctif reste en place. Le SHA n'est lu que par `--racine`, et la référence est extraite à part
(`pages.yml:135-144`). Avec c1, ni un commit ni une tête refusée ne jugent une fuite : seul un SHA publié, donc déjà
admis par la garde, sert de référence (`pages.yml:95-122`).
