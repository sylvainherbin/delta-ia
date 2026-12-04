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
(`tests/test_garde_de_confiance.py:173-175`, via `utilisateur_injecte`). Aucun test n'a été lancé sur le poste de
développement : les preuves passent par le banc et la CI, jouées par le pilote.

## Attendu 1. Code de confiance, SHA en donnée

Les références de ligne qui suivent visent `.github/workflows/pages.yml`, sauf indication contraire.

- **Deux dossiers** (`:36-38`) :
  - `CONTROLE` (`controle/`) reçoit le seul checkout, celui du SHA (`:40-45`, `ref: github.sha`, `fetch-depth: 0`,
    `persist-credentials: false`) ;
  - `CONFIANCE` (`confiance/`) reçoit la référence.
- **Référence** (étape « Référence de confiance », `:59-117`) :
  - main : `github.event.before` (`:71-75`) ;
  - `claude/**` : `refs/remotes/origin/main` (`:76-78`) ;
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
- La notice `code de garde modifié par ce push, jugé par la référence et appliqué au push suivant` liste les fichiers
  concernés (`:109-112`).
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
| `before` nul ou vide | `:72-74` | `before-nul`, `before-vide` |
| `origin/main` absent | `:77-78` | `origin-main-absent` |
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

Entre les deux pushes, le site reste sur le dernier SHA publié. Le cas d'un push qui mêle garde et données est traité
dans la même section (refus, puis un nouveau push suffit).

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
- n2 : repli sur le SHA quand `before` est nul. Rougissent `before-nul`, `before-vide` et T-WORKFLOW.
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

La cause était que la garde tirait son code du SHA qu'elle jugeait (ancien `pages.yml:52-61`). Le code de garde vient
désormais d'une référence que le SHA ne peut pas modifier (`pages.yml:59-117`, `:143-154`). Le SHA n'est lu que par
`--racine`. Un commit ne peut plus, par construction, juger sa propre fuite.
