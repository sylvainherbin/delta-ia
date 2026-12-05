# Garde de confiance de Pages

Le job `garde` de `.github/workflows/pages.yml` décide si le site est publié. Le code qui juge un SHA ne vient jamais de ce SHA :
il vient d'une **référence de confiance**, extraite à part. Le SHA poussé n'est lu que comme une donnée.

## Principe

| Élément | Main et `claude/**` |
|---|---|
| Référence | le **dernier SHA publié** : le plus récent déploiement de l'environnement `github-pages` dont le statut le plus récent est `success` |
| Dossier du SHA contrôlé | `controle/` (seul checkout, `ref: github.sha`) |
| Dossier de la référence | `confiance/` (`git archive` de la référence depuis les objets du clone) |

La référence est le seul état que la garde a effectivement admis : un SHA de main n'est déployé que si sa garde a réussi dans
le même run. Ni `github.event.before` ni `origin/main` ne le sont : un commit refusé reste la tête de main, donc le `before`
du push suivant et l'`origin/main` des branches `claude/**`.

Lecture, par `gh api` avec le `GITHUB_TOKEN` du job `garde` (permissions `contents: read` et `deployments: read`, aucune
écriture) :

1. `GET /repos/{owner}/{repo}/deployments?environment=github-pages&per_page=100` ;
2. la garde retient elle-même les seuls déploiements dont `environment` vaut exactement `github-pages` (la liste du dépôt mêle
   d'autres environnements, par exemple `Preview` et `Production`), et les trie du plus récent au plus ancien
   (`created_at`, puis `id`) ;
3. pour chacun, `GET …/deployments/{id}/statuses?per_page=100` : le premier dont le statut le plus récent est `success` donne
   la référence, son champ `sha` ;
4. ce SHA doit être un commit du clone et un ancêtre du SHA contrôlé.

Le tri et le filtre sont faits par la garde (`LECTURE`, Python limité à `json` et `sys`, sur l'entrée standard), pas déduits
de l'ordre rendu ni du filtre de l'API. Rien n'est lu dans le SHA contrôlé pour choisir la référence.

Sources (relevé du 04/12/2026) :
- https://docs.github.com/en/rest/deployments/deployments : paramètres `sha` (« The SHA recorded at creation time. »),
  `environment`, `per_page` (« max 100 ») ;
- https://docs.github.com/en/rest/deployments/statuses : états `error`, `failure`, `inactive`, `pending`, `success`,
  `queued`, `in_progress` ; `auto_inactive` (« Adds a new inactive status to all prior non-transient, non-production
  environment deployments ») ; « GitHub retains records of previous deployment statuses for 90 days. » ;
- https://docs.github.com/en/actions/writing-workflows/workflow-syntax-for-github-actions : `permissions` par job ; les
  permissions non nommées valent `none`.
- API du dépôt, lue le 04/12/2026 : déploiements `github-pages` créés par le job `deployer` (`sha` = SHA déployé), statuts
  du plus récent au plus ancien, succès précédents passés à `inactive` à chaque nouveau succès.

- Chaque commande Python de la garde est `python -I "$CONFIANCE/scripts/…"` :
  - `-I` : ni répertoire courant, ni dossier du script ajouté par Python, ni variable `PYTHON*`, ni site utilisateur ;
  - les scripts n'ajoutent à `sys.path` que leur propre dossier, donc `confiance/scripts`.
- Le SHA entre seulement par `--racine "$CONTROLE"` :
  - `valider.py --racine` : garde des identifiants sur tous les fichiers suivis, données des trois périmètres, route commune ;
  - `urls.py --racine … --verifier` et `site_langues.py --racine … --verifier` : bootstrap, dictionnaires et copies du site
    du SHA, comparés à ce que produit le code de la référence. Avec `--racine`, ces scripts n'écrivent jamais.
- Les dépendances viennent du `requirements.txt` de la référence. `setup-python` n'a pas de cache.
- Le paquet de Pages est `controle/docs`, prouvé égal aux objets du SHA avant et après les contrôles.

Conséquence : **un changement de la garde (`scripts/`, `requirements.txt`) s'applique aux pushes qui suivent sa
publication**. Le push qui le porte est jugé par la garde publiée, qui lit ses fichiers comme des données (identifiants
compris) ; refusé, il n'est pas publié et sa garde ne juge jamais rien. Le run le signale par une notice « code de garde
modifié par ce push ».

## Échec fermé

Chaque cas arrête la garde avec une erreur `::error title=garde de confiance::…`. Aucun repli sur `before`, sur
`origin/main` ni sur le SHA contrôlé, aucun code extrait.

| Cas | Erreur |
|---|---|
| API des déploiements en erreur (réseau, droits, limite de requêtes) | `API des déploiements illisible : référence absente` |
| réponse qui n'est pas une liste d'objets | `API des déploiements illisible : réponse inattendue` |
| statuts d'un déploiement illisibles | `API des déploiements illisible : statuts du déploiement <id>` |
| aucun déploiement `github-pages` dont le statut le plus récent est `success` (échec, en cours, autre environnement) | `aucun déploiement github-pages réussi` |
| SHA publié qui n'est pas un SHA hexadécimal | `référence invalide` |
| SHA publié absent du clone | `SHA publié … absent du clone : extraction de la référence impossible` |
| SHA publié qui n'est pas un ancêtre du SHA (force-push, branche `claude/**` partie d'avant la dernière publication) | `référence … non ancêtre du SHA contrôlé` |
| interface retirée de la référence après l'amorçage | `interface absente dans la référence` |
| script de l'interface absent de la référence | `interface absente dans la référence : <fichier>` |
| clone superficiel | `historique incomplet` |
| branche hors du déclencheur | `branche hors du déclencheur` |

Garde rouge : aucun paquet, `deployer` est sauté, le site reste sur le dernier SHA publié.

## Amorçage

L'interface (`--racine` des trois scripts) est marquée par `scripts/interface_garde.json`. La garde lit ce marqueur **dans la
référence**, jamais dans le SHA :

- marqueur présent dans la référence : mode `confiance` (ci-dessus) ;
- marqueur jamais présent dans l'histoire de la référence (`git log --full-history`, qui ne laisse aucune fusion masquer son ajout) :
  mode `amorcage`. C'est le cas du premier push qui apporte cette garde, et des branches `claude/**` tant que le dernier SHA
  publié ne la porte pas ;
- marqueur présent dans l'histoire puis retiré : refus.

Premier push après l'entrée de cette garde sur main : sa référence est le dernier SHA de main publié avant lui (le 04/12/2026,
`8d4d9a3`, déploiement `github-pages` en `success` ; plus tard, la tête publiée par la chaîne de nuit). Aucun commit publié
jusque-là ne porte le marqueur : mode `amorcage`. Une fois ce push publié, il devient la référence et porte le marqueur :
mode `confiance` ensuite. S'il est refusé, rien n'est publié et le push suivant est encore jugé en amorçage par la même
référence.

En amorçage, la garde exécute aussi le code de la référence, qui précède `--racine` de `urls.py` et `site_langues.py` :

1. le SHA doit porter, à l'identique de la référence, les entrées et copies du site (bootstrap, `textes.js`, `config.js` du site
   et du MCP, pages et manifestes par langue, `sitemap.xml`, `robots.txt`) ; sinon : `amorçage : entrées ou copies du site
   modifiées par le SHA` ;
2. `urls.py --verifier` et `site_langues.py --verifier` de la référence contrôlent la référence elle-même ; comme ces fichiers
   sont identiques dans le SHA, le verdict vaut pour lui ;
3. `valider.py --racine "$CONTROLE"` (déjà présent avant cette garde) contrôle le SHA comme en mode `confiance`.

Aucun contenu du SHA ne rouvre l'amorçage :
- le SHA qui ajoute le marqueur est ancêtre de toute référence acceptée ensuite (contrôle d'ancêtre imposé) ;
- un SHA qui retire le marqueur est jugé en mode `confiance` (sa référence le porte) ;
- s'il est publié, il devient la référence du push suivant, qui a perdu le marqueur alors que l'histoire le montre : refus.

Seule une réécriture de l'historique de main (force-push) pourrait effacer l'ajout. Elle donne déjà `non ancêtre` sur le push forcé lui-même.

## Changement de format légitime : deux pushes

Exemple : un nouveau champ obligatoire dans `docs/data/`, ou un nouveau format de copie du site.

1. **Premier push : la garde seulement.** Elle accepte l'ancien et le nouveau format. Les données ne changent pas.
   - Ce push est jugé par l'ancienne garde, qui ne lit que ses fichiers ; il passe.
   - `docs/` est inchangé ; le site est republié à l'identique.
2. **Second push : les données au nouveau format.** Attendre que le premier soit **publié** (déploiement `github-pages` réussi) :
   sa garde devient alors la référence, et le second passe. Poussé avant, ou si le premier n'a pas été déployé, il est jugé par
   l'ancienne garde et refusé.
3. **Optionnel, troisième push :** la garde retire l'ancien format, une fois aucune donnée ne l'utilise.

Entre les deux pushes, le site reste sur le dernier SHA publié.

Si garde et données arrivent dans le même push, l'ancienne garde refuse les nouvelles données, et ce push n'est pas publié.
**Un nouveau push ne suffit pas** : il est jugé par le dernier SHA publié, qui refuse les mêmes données encore présentes dans
l'arbre. Il faut séparer : un commit qui ramène les données à l'ancien format en gardant la nouvelle garde (c'est le premier
push ci-dessus : publié, sa garde devient la référence), puis les données au nouveau format.

## Tête refusée : effet d'exploitation

Un SHA refusé reste la tête de main, mais il n'est pas publié : il ne devient jamais la référence. Un commit ne peut donc pas
juger sa propre fuite, ni au push qui l'apporte, ni à aucun push suivant.

- **Tant que la fuite (ou le contenu refusé) reste dans l'arbre, toute publication est bloquée** : chaque push suivant est
  jugé par le dernier SHA publié, qui refuse le même contenu. C'est voulu (échec fermé) : la tête refusée ne se publie pas
  par le push d'après.
- **Chaîne de nuit** : elle commite et pousse ses données comme avant (`pages.yml` ne la bloque pas) ; seule la mise en ligne
  attend. Ses runs `pages` sont rouges tant que le contenu refusé reste.
- **Sortie** : un commit correctif sur main qui retire le contenu refusé (ou rétablit la garde). Il est jugé par le dernier
  SHA publié ; vert, il est publié et devient la nouvelle référence.
- Branches `claude/**` : jugées par le dernier SHA publié de main, qui doit être leur ancêtre (sinon `non ancêtre`) ; elles
  ne publient jamais.

## Limite : la définition du workflow

GitHub exécute `pages.yml` tel qu'il est dans le SHA poussé. Un push qui modifie ce fichier peut changer la garde **dans le run
même** : la garde de confiance ne couvre que les scripts. Relevé du 04/12/2026 dans la documentation GitHub :

- « Each workflow run will use the version of the workflow that is present in the associated commit SHA or Git ref of the
  event. »
  (https://docs.github.com/en/actions/concepts/workflows-and-actions/workflows)
- Règles d'environnement (`github-pages`) : relecteurs requis, délai d'attente, branches et étiquettes autorisées (« Use
  deployment branches and tags to restrict which branches and tags can deploy to the environment. »), contournement par les
  administrateurs, règles personnalisées. Aucune ne porte sur le contenu du workflow.
  (https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)
- Règles personnalisées : une GitHub App reçoit le webhook `deployment_protection_rule` et approuve ou rejette le déploiement par
  `/repos/OWNER/REPO/actions/runs/RUN_ID/deployment_protection_rule`. Statut : « Custom deployment protection rules are currently
  in public preview and subject to change. » Disponibilité : « only available for public repositories » sur les offres
  Free, Pro et Team.
  (https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/create-custom-protection-rules,
  page des environnements ci-dessus)
- Rulesets :
  - les règles de statut et de déploiement conditionnent la **fusion** (« before collaborators can merge changes ») ;
  - les push rulesets (« Restrict file paths ») sont décrits pour « a private or internal repository » ;
  - aucune règle ne lie un push direct sur un dépôt public à une définition de workflow.
  (https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets)
- OIDC : `job_workflow_ref` et `job_workflow_sha` décrivent le workflow réutilisable appelé (« For jobs using a reusable
  workflow… ») ; l'appelant reste le `pages.yml` du SHA, et le déploiement de Pages ne se conditionne pas sur ces claims.
  (https://docs.github.com/en/actions/reference/security/oidc)

**Seul mécanisme compatible avec une chaîne de nuit qui pousse directement : une règle de protection personnalisée sur
l'environnement `github-pages`.** C'est une GitHub App en aperçu public. Elle rejette le déploiement si le `pages.yml` du run
diffère d'une définition de confiance, par exemple celui de la référence. Elle demande une App hébergée et un secret d'App.
Rien n'est activé. Un ruleset qui imposerait une pull request bloquerait la chaîne de nuit : il est exclu tant qu'elle pousse
sur main.

Même classe : **un commit qui ajoute un workflow avec `deployments: write` peut créer un faux déploiement `github-pages`
réussi** sur un SHA de son choix (la page de syntaxe ci-dessus donne la création de déploiement comme exemple de
`deployments: write`), qui deviendrait la référence du push suivant. Le risque est celui d'un `pages.yml` modifié, avec la même barrière :
la relecture humaine de tout changement de `.github/workflows/`. Une référence choisie hors d'un ancêtre du SHA reste refusée.

Autres limites de la référence publiée :
- les statuts de déploiement sont conservés 90 jours : sans publication réussie pendant 90 jours, la garde peut ne plus trouver
  de succès et refuse (`aucun déploiement github-pages réussi`) ; la sortie est un déploiement réussi, par la garde ;
- seuls les 100 déploiements `github-pages` les plus récents sont lus : si aucun n'est en `success`, refus ;
- en mode `legacy` de Pages (« Deploy from a branch »), Pages publie la branche sans la garde ; si son build crée des
  déploiements `github-pages` (non vérifié), un SHA publié ne serait plus un SHA gardé. La source de Pages est `workflow` (relevé du 04/12/2026) ; revenir en
  `legacy` ôte cette propriété.

## Ordre des déploiements : le SHA servi n'est pas monotone

Le groupe de concurrence (`pages-${{ github.ref }}`, sans annulation en cours) garde au plus un run en cours et remplace un
run en attente par le suivant. Il ne garantit pas l'ordre. Relevé du 04/12/2026 :
- « Since the actual start time of a job or run may vary, ordering is not guaranteed. »
  (https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency) ;
- « By default, any existing `pending` job or workflow in the same concurrency group will be canceled and the new queued
  job or workflow will take its place. » (même page) ;
- un run relancé utilise « the same `GITHUB_SHA` (commit SHA) and `GITHUB_REF` (git ref) of the original event »
  (https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs).

**Le SHA servi n'est pas garanti monotone** : un run plus ancien peut déployer son SHA après un plus récent, et un run
relancé peut redéployer son ancien SHA. GitHub réutilise le SHA de l'événement, mais la garde rejouée refuse ce SHA si
la référence, publiée entre-temps, n'en est plus un ancêtre : la relance ne garantit pas le redéploiement.
Effet sur la référence : ce déploiement plus ancien, s'il aboutit en dernier, devient le « dernier succès », donc la
référence. C'est un état que la garde a admis, et il doit être un ancêtre du SHA contrôlé (sinon refus) : ce n'est pas une
faille de confiance. Le push suivant est seulement jugé par une garde plus ancienne. Le mécanisme n'est pas changé.

## Limites complètes

- La définition de `pages.yml` est celle du SHA poussé : un push qui la modifie change la garde de son propre run.
- Un statut et un environnement ne prouvent pas QUEL workflow a établi la référence : tout workflow qui a `deployments: write` peut en fabriquer une.
- La fenêtre de l'API est bornée à une page (les 100 déploiements `github-pages` les plus récents) : un succès hors de cette page n'est pas vu, et la garde refuse.
- Les statuts d'un déploiement sont lus sur une page (100) : au-delà, l'état retenu est le plus récent de cette page, rendue du plus récent au plus ancien (ordre relevé le 04/12/2026, non garanti par la documentation).
- Les actions tierces (`@v6`, `@v5`, étiquettes mobiles) et les paquets sont résolus au moment du run : `requirements.txt` fixe des minima (`>=`), pas un verrou.

**La garde est une garde APPLICATIVE, pas une frontière de confiance indépendante du workflow.** Une frontière complète
demanderait une preuve que seuls le workflow et l'environnement autorisés établissent une référence : c'est un réglage de
dépôt, réservé au responsable du dépôt. Rien n'est activé.

Option recommandée : ne rien ajouter tant que `pages.yml` ne change que par la relecture d'intégration. Un `pages.yml`
modifié par le SHA peut aussi retirer la notice : seule la relecture couvre ce cas. La règle personnalisée est la suite si la
publication doit résister à un push direct malveillant. Ce choix revient au responsable du dépôt.
