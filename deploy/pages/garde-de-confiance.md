# Garde de confiance de Pages

Le job `garde` de `.github/workflows/pages.yml` décide si le site est publié. Le code qui juge un SHA ne vient jamais de ce SHA :
il vient d'une **référence de confiance**, extraite à part. Le SHA poussé n'est lu que comme une donnée.

## Principe

| Élément | Main | `claude/**` |
|---|---|---|
| Référence | `github.event.before` (la tête de main avant ce push) | `origin/main` |
| Dossier du SHA contrôlé | `controle/` (seul checkout, `ref: github.sha`) | idem |
| Dossier de la référence | `confiance/` (`git archive` de la référence depuis les objets du clone) | idem |

- Chaque commande Python de la garde est `python -I "$CONFIANCE/scripts/…"` :
  - `-I` : ni répertoire courant, ni dossier du script ajouté par Python, ni variable `PYTHON*`, ni site utilisateur ;
  - les scripts n'ajoutent à `sys.path` que leur propre dossier, donc `confiance/scripts`.
- Le SHA entre seulement par `--racine "$CONTROLE"` :
  - `valider.py --racine` : garde des identifiants sur tous les fichiers suivis, données des trois périmètres, route commune ;
  - `urls.py --racine … --verifier` et `site_langues.py --racine … --verifier` : bootstrap, dictionnaires et copies du site
    du SHA, comparés à ce que produit le code de la référence. Avec `--racine`, ces scripts n'écrivent jamais.
- Les dépendances viennent du `requirements.txt` de la référence. `setup-python` n'a pas de cache.
- Le paquet de Pages est `controle/docs`, prouvé égal aux objets du SHA avant et après les contrôles.

Conséquence : **un changement de la garde (`scripts/`, `requirements.txt`) s'applique au push suivant**. Le push qui le porte est
jugé par la garde précédente, qui lit ses fichiers comme des données (identifiants compris). Le run le signale par une notice
« code de garde modifié par ce push ».

## Échec fermé

Chaque cas arrête la garde avec une erreur `::error title=garde de confiance::…`. Aucun repli sur le SHA contrôlé, aucun code extrait.

| Cas | Erreur |
|---|---|
| main : `before` vide ou nul (`0000…`, création de branche) | `référence absente : before nul` |
| `claude/**` : `origin/main` absent du clone | `référence absente : origin/main introuvable` |
| référence qui n'est pas un SHA hexadécimal | `référence invalide` |
| commit de la référence absent du clone | `extraction de la référence impossible` |
| référence qui n'est pas un ancêtre du SHA (force-push) | `référence … non ancêtre du SHA contrôlé` |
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
  mode `amorcage`. C'est le cas du premier push qui apporte cette garde, et des branches `claude/**` tant que main ne la porte pas ;
- marqueur présent dans l'histoire puis retiré : refus.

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
- au push suivant, sa référence a perdu le marqueur et l'histoire le montre : refus.

Seule une réécriture de l'historique de main (force-push) pourrait effacer l'ajout. Elle donne déjà `non ancêtre` sur le push forcé lui-même.

## Changement de format légitime : deux pushes

Exemple : un nouveau champ obligatoire dans `docs/data/`, ou un nouveau format de copie du site.

1. **Premier push : la garde seulement.** Elle accepte l'ancien et le nouveau format. Les données ne changent pas.
   - Ce push est jugé par l'ancienne garde, qui ne lit que ses fichiers ; il passe.
   - `docs/` est inchangé ; le site est republié à l'identique.
2. **Second push : les données au nouveau format.** Il est jugé par la garde du premier push, devenue la référence ; il passe.
3. **Optionnel, troisième push :** la garde retire l'ancien format, une fois aucune donnée ne l'utilise.

Entre les deux pushes, le site reste sur le dernier SHA publié.

Si garde et données arrivent dans le même push, l'ancienne garde refuse les nouvelles données. Le site reste sur le dernier SHA publié.
Le push suivant est jugé par la garde de ce push refusé, qui accepte alors les données ; il suffit d'un nouveau push.

La chaîne de nuit pousse des données, jamais la garde. Elle n'est donc pas concernée, tant que la garde accepte ses données.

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

Option recommandée : ne rien ajouter tant que `pages.yml` ne change que par la relecture d'intégration. Un `pages.yml`
modifié par le SHA peut aussi retirer la notice : seule la relecture couvre ce cas. La règle personnalisée est la suite si la
publication doit résister à un push direct malveillant. Ce choix revient au responsable du dépôt.
