# delta-ia : page `plugins` suivie à son adresse déplacée (06/12/2026)

- Agent : dev Claude (opus, effort high). Base : main `4564ac20` (`sources.yaml`, ligne `plugins: plugins` inchangée à la base).
- Branche : `dev/redirection-plugins-0612`, un commit (hash donné au chef).

## Attendu 1 : déclaration corrigée à la source

- `sources.yaml:1016` (ligne 1014 à la base, décalée de deux lignes par la note) : `plugins: plugins` devient
  `plugins: {categorie: plugins, chemin: plugins/overview}`. La clé `plugins` reste : même nom de page
  (`page:plugins`), même fichier brut (`cc-fonctionnalites/plugins.md`), même identifiant d'entrée
  (`claude-code-plugins-page-plugins`, construit sur la clé, `scripts/deltalib/kb/extracteurs.py:275`).
- `sources.yaml:975-976` : ligne datée ajoutée à la `note` de `cc-fonctionnalites`, relevée le 2026-12-06 à 08:02 :
  - `https://code.claude.com/docs/en/plugins.md` : 307, vers `https://code.claude.com/docs/en/plugins/overview.md` ;
  - `https://code.claude.com/docs/en/plugins/overview.md` : 200, 14 453 octets.
- Le mécanisme existant est utilisé tel quel : `chemin_page` (`scripts/deltalib/kb/documentation.py:62-64`) pour l'URL
  récupérée, `conf.get("chemin", chemin)` (`scripts/deltalib/kb/extracteurs.py:274`) pour l'URL source de l'entrée.
  Aucun code modifié.

## Attendu 2 : témoin

- `tests/test_kb.py:46-52`, `test_cc_fonctionnalites_plugins_pointe_sur_l_adresse_finale` : lit le vrai `sources.yaml`
  par `charger_documentation`, vérifie que `DocSource.fichiers()["page:plugins"]` vaut
  `https://code.claude.com/docs/en/plugins/overview.md`, que la catégorie reste `plugins` et que la note porte la
  date et le code 307. Aucun accès réseau.
- Mutant écrit et constaté sans pytest (aucun test sur la machine de développement) : copie de `sources.yaml` avec la ligne remise à
  `plugins: plugins`, URL calculée par le même `DocSource.fichiers()` :
  - corrigé : `https://code.claude.com/docs/en/plugins/overview.md` (le témoin passe) ;
  - mutant : `https://code.claude.com/docs/en/plugins.md` (la première assertion du témoin échoue).
  Le passage du témoin lui-même est à constater au banc.

## Attendu 3 : contrôle de couverture (constat, aucune page ajoutée)

- **L'ancienne page n'a pas été retrouvée dans les sources consultées (brut, raw/historique, fixtures, Web Archive hors ligne), la comparaison section par section est impossible.**
  - `raw/kb/claude-code/cc-fonctionnalites/plugins.md` : la redirection est suivie à la lecture
    (`documentation.py:142-147` la signale, le texte final est gardé) ; le brut contient donc `plugins/overview.md`
    (14 453 octets) depuis la première redirection signalée, le 24/11 (et non le 26/11), et non l'ancienne page.
  - `raw/historique/` ne garde que les fichiers de nouveautés, pas les bruts de pages.
  - `tests/fixtures/kb/` n'a pas de copie de `plugins.md` (`cc_plugins.md` est l'ancienne `discover-plugins`).
  - Web Archive : service hors ligne au moment du contrôle (« Temporarily Offline »).
- Ce qui reste comparable, l'entrée de la base extraite de l'ancienne page (`docs/data/kb/claude/plugins.json`,
  `claude-code-plugins-page-plugins`, dernière modification d'usage ou de description le 2026-09-26) :
  - titre « Plugins overview » : identique à `plugins/overview.md:5` ;
  - `description_source` : identique à `plugins/overview.md:7` ;
  - usage `/plugin` : toujours présent dans `overview`.
  Le `fetch.py --kb claude-code --dry-run` de l'attendu 4 confirme : 0 usage modifié, 0 description d'origine modifiée.
- Liste des sujets sortis d'`overview` : **non établie** faute de l'ancien texte. Les sujets que l'`overview`
  renvoie désormais vers d'autres pages de la section (31 pages `plugin…` dans `llms.txt`, `mods/` compris) :
  - installation et gestion : `plugins/install` (ex-`discover-plugins`, suivie par `cc-plugins` via `marketplace.json`) ;
  - création : `plugins/create` ;
  - publication et répertoire d'Anthropic : `plugins/publish` ;
  - essais et mesure : `plugin-evals`, `plugins/measure` ;
  - marketplaces : `plugins/create-marketplace` (ex-`plugin-marketplaces`), `plugins/host-marketplace`,
    `plugins/marketplace-reference`, `plugins/anthropic-marketplaces` ;
  - organisation : `plugins/org` ; dépannage : `plugins/troubleshooting` ;
  - référence : `plugins/manifest-reference` (ex-`plugins-reference`), `plugins/cli-reference`, `plugins/components`,
    `plugins/dependencies`, `plugins/loading`, `plugins/security`, `plugins/code-intelligence`, `plugins/cli-hints`,
    `plugins/relevance` ;
  - sous-section `plugins/mods/…` (10 pages).
  Aucune n'est suivie par une entrée `pages` ; élargir le suivi reste une décision du chef.

## Attendu 4 : plus aucune redirection pour `cc-fonctionnalites`

- Lancé dans le worktree, en `--dry-run` (D47 : rien écrit ; ni `--valider`, ni `state/`, ni `docs/data/`, ni le vrai
  `raw/`) : `scripts/fetch.py --kb claude-code --dry-run`, code 0 :

  `documentation claude-code : 66 page(s) lue(s), 66 nouvelle(s), 0 modifiée(s), 0 en échec, 0 redirection(s)`

  (66 nouvelles : le worktree n'a pas de copie de `raw/kb/`.) Ces 66 pages « nouvelles » d'un worktree sans cache ne
  comparent pas l'ancienne et la nouvelle page : la ligne prouve seulement l'absence de redirection. La ligne du
  banc reste à coller par le chef.
- `git status` après le lancement : seuls `sources.yaml` et `tests/test_kb.py` modifiés.

## Contrôles

- `yaml.safe_load(sources.yaml)` : passe. `python3 -I -m py_compile tests/test_kb.py` : passe. `git diff --check` : vert.
- Aucun test retiré ni affaibli ; un test ajouté. Aucun identifiant, chemin personnel, IP, courriel ni numéro de mission ajouté.
- Le signalement `→ REDIRECTION` (`scripts/fetch.py:233-236`) et `documentation.py:142-147` restent actifs.

## Pourquoi ce n'est pas une rustine

La redirection venait de la déclaration `sources.yaml:1014` (base), qui gardait un chemin que l'éditeur a déplacé ;
la déclaration est corrigée à la source par l'option `chemin` prévue à cet effet, sans suivre la redirection en
silence ni faire taire le signalement de `documentation.py:142-147`, qui reste actif pour toute autre page.
