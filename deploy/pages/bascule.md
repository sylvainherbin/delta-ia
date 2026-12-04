# Bascule de Pages vers la publication gardée

Le geste revient à Sylvain : ce sont des réglages du dépôt sur GitHub. Le code est déjà en place dans `.github/workflows/pages.yml`.

## Ce que fait le workflow

- **Job `garde`** :
  - il prend le checkout du SHA poussé et vérifie que l'arbre est égal aux objets de ce SHA ;
  - il joue la garde des identifiants et les contrôles de publication avec le code d'une référence de confiance (le dernier
    SHA publié : dernier déploiement `github-pages` réussi), jamais avec celui du SHA poussé : voir `deploy/pages/garde-de-confiance.md` ;
  - sur main, il emballe `docs/` de ce même checkout.
- **Job `source`** : il lit le mode de Pages (`build_type`), en lecture seule.
- **Job `deployer`** : il publie ce paquet seulement si trois conditions sont réunies :
  - la garde a réussi dans le même run ;
  - le push vient de main ;
  - Pages est en mode `workflow`.

**Avant la bascule** (source « Deploy from a branch », `build_type: legacy`) :
- `garde` et `source` tournent, et `deployer` est sauté ;
- le run reste vert et le site continue d'être servi depuis la branche, comme aujourd'hui ;
- rien n'est cassé, mais rien n'est encore gardé.

**Après la bascule** : si la garde échoue, aucun paquet n'est produit et `deployer` est sauté. Le site reste sur le dernier SHA publié.

## Bascule (Settings > Pages)

1. Ouvrir le dépôt sur GitHub.
2. Ouvrir l'onglet :
   Settings
3. Dans le menu de gauche, ouvrir :
   Pages
4. Sous « Build and deployment », champ « Source », choisir :
   GitHub Actions
5. Vérifier que le champ « Custom domain » affiche toujours le domaine de `docs/CNAME`. S'il est vide, saisir ce domaine, puis cliquer sur :
   Save
6. Ouvrir l'onglet :
   Actions
7. Ouvrir le workflow :
   pages
8. Sur le dernier run de main, cliquer sur :
   Re-run all jobs
9. Attendre que le job `source` affiche :
   build_type=workflow
10. Vérifier que le job `deployer` est vert. Son lien de déploiement doit ouvrir le site.

Avec une publication par workflow, GitHub ignore le fichier `CNAME` : le domaine se règle uniquement à l'étape 5. Le fichier reste dans `docs/` et ne gêne pas.

## Retour arrière

1. Settings > Pages, champ « Source », choisir :
   Deploy from a branch
2. Branche :
   main
3. Dossier :
   /docs
4. Cliquer sur :
   Save
5. Vérifier que le champ « Custom domain » affiche toujours le domaine de `docs/CNAME`.

Après le retour arrière, le job `source` relit `legacy` et `deployer` est de nouveau sauté. Aucun fichier n'est à modifier.

## Facultatif : exiger la garde sur main

**Réserve : à ne pas activer tant que des automates poussent directement sur main.** La chaîne de nuit et `commun_auto.py` le font. Une exigence de statut sur main refuse un push direct dont le commit n'a pas déjà passé le contrôle, donc elle bloquerait ces poussées. Le déploiement conditionné suffit pour que le site ne serve qu'un SHA gardé. L'exigence ajouterait seulement que main lui-même n'avance pas sans garde.

Si Sylvain décide de l'activer malgré tout :

1. Settings > Rules > Rulesets, cliquer sur :
   New ruleset
2. Dans le menu, choisir :
   New branch ruleset
3. Nom :
   garde-main
4. Enforcement status :
   Active
5. Target branches, ajouter :
   Include default branch
6. Cocher :
   Require status checks to pass
7. Ajouter le contrôle :
   garde
8. Cliquer sur :
   Create

Retour arrière :

1. Settings > Rules > Rulesets, ouvrir :
   garde-main
2. Enforcement status, choisir :
   Disabled
3. Cliquer sur :
   Save changes
