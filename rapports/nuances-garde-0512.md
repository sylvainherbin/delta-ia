# nuances-garde-0512 — lectures nommées de la garde de Pages, T-WORKFLOW sans exception, rapport renommé

- Date : 2026-12-05, 09 h 40 (lue par `date`).
- Agent : Claude Code (Opus 5.5), développeur de la mission, piloté par chef-ia.
- Base : `6d4fbbd`. Branche : `dev/nuances-garde-0512`.
- Commits : `65d0a43` (workflow, tests, notice, REGLES, renommage), puis le commit de ce rapport, dont le hash figure
  dans la ligne FIN.

Compte et quotas : rien à signaler. `rapports/usage.json` est absent de ce worktree, et la mission ne touche ni quota
ni offre.

Aucun test n'a été lancé sur le poste de développement : les preuves passent par le banc et la CI, jouées par le
pilote. Les numéros de ligne visent la tête livrée.

## Attendu 1. Rapport suivi sous un numéro de mission : renommé, sans réécriture

- `git mv` du rapport de la mission de sécurité de la veille du 17/11 vers `rapports/securite-veille-1711.md`.
- Exception mise à jour : `.gitignore:18` (`!rapports/securite-veille-1711.md`).
- Titre sans numéro : `rapports/securite-veille-1711.md:1` (« Sécurité de la veille (mission du 17/11/2026) »).
- Mention corrigée : `rapports/2026-11-17-securite-delta-ia-veille.md:20` dit « La mission de sécurité de la veille du
  17/11 ». La même ligne citait aussi le chemin personnel du brief, qui portait le numéro : remplacé par « conservée dans
  le dossier privé des briefs de cette mission ».
- **L'historique reste tel quel** : aucun commit n'est réécrit. L'ancien nom et l'ancien titre restent lisibles dans
  les commits antérieurs ; seul l'arbre de la tête n'en porte plus.
- `git grep -n` du numéro sur la tête : 0 résultat. Aucun autre fichier porteur d'un numéro de mission n'est touché
  (hors de portée du ticket).

## Attendu 2. Lectures nommées, « affectation, puis test »

`.github/workflows/pages.yml` :

| Lecture | Avant (base) | Tête |
|---|---|---|
| HEAD avant les contrôles | `:57` `test "$(git rev-parse HEAD)" = …` (argument) | `:62-67` : `tete="$(…)" \|\| { echo "::error::git rev-parse illisible : HEAD du checkout non établi"; exit 1; }`, puis `[ "$tete" != "$GITHUB_SHA" ]` refuse, nommé |
| liens symboliques sous `docs/` | `:68` muette | `:76-77` : `\|\| { echo "::error::git ls-files illisible : …"; exit 1; }` |
| profondeur de l'historique | `:99` muette | `:108-109` : `\|\| refus "git rev-parse illisible : profondeur de l'historique non établie"` |
| HEAD après les contrôles | `:208` (argument) | `:220-225` : même forme, « HEAD après les contrôles » |
| mode de Pages (job `source`) | `:236` muette | `:254-255` : `\|\| { echo "::error::API de Pages illisible : mode de Pages (build_type) non établi"; exit 1; }` |

En plus, dans le même esprit et sans relâcher le contrôle : `git diff --quiet HEAD -- docs` (`:226-227`) refuse avec
un message nommé, et l'étape « Dépendances de la référence » (`:180-182`) devient un bloc qui commence par
`set -euo pipefail` (exigé par T-WORKFLOW, attendu 3). L'exception de T-WORKFLOW pour la comparaison de HEAD disparaît.
Le mécanisme de référence, le job `deployer` et les permissions sont inchangés.

## Attendu 3. T-WORKFLOW renforcé, sans prétendre être un analyseur Bash

`tests/test_garde_de_confiance.py` :
- règle et sa limite écrites en tête : `:773-778` ; c'est une règle **textuelle** (lignes logiques, suites `\` jointes,
  commentaires de ligne écartés), pas une analyse de la sémantique du shell ;
- forme admise (`_LECTURE`, `:779-780` ; `_lecture`, `:801-809`) : `nom="$(commande)"` seul sur sa ligne logique,
  éventuellement suivi de `|| refus "…"` ou de `|| { echo "…"; exit 1; }` ; une seule substitution, aucun backtick ;
  hors guillemets, la commande n'enchaîne que par `|` (`pipefail` vaut dans la substitution, `set -e` non) ;
- tout bloc `run:` sans `set -euo pipefail` en première ligne utile est refusé (`_defauts_shell`, `:817-827`) ;
- T-WORKFLOW (`:914-917`) : aucun défaut dans pages.yml, et chaque lecture de pages.yml porte un refus nommé.

**Témoins négatifs** (cas de la relecture et du Dot 10, injectés dans un workflow de fixture, copie de pages.yml écrite
puis relue : `_fixture`, `:947`) :
- `test_workflow_refuse_les_lectures_ouvertes` (`:960`, `LIGNES_OUVERTES` `:921`) : `x="$(a)" && test -z "$(b)"`,
  `|| true` (sur la ligne ou en suite `\`), backticks (en affectation, en argument, dans le refus), comparaison de HEAD
  en argument, `test -z "$(…)"`, `export x="$(…)"`, `;` ou `&&` dans la substitution, imbrication, commentaire en fin
  de ligne : chacun est refusé ; le même workflow sans injection passe (témoin) ;
- `test_workflow_exige_set_euo_pipefail_en_tete` (`:976`) : tête absente, `set -eu`, commande avant `set` : refusés ;
- contre-épreuve `test_workflow_admet_les_lectures_fermees` (`:970`) : affectation nue, tube suivi de `refus`, suite
  `\` suivie du bloc `{ echo …; exit 1; }` : admis.

Limite écrite : la substitution de processus `<(…)` (`pages.yml`, boucle des candidats) n'est pas visée par la règle ;
son entrée vide laisse la référence vide, ce qui donne un refus (inventaire de la c2, inchangé).

## Attendu 4. Formulations

- `pages.yml:26-28` : « un run relancé peut redéployer son ancien SHA (GitHub réutilise le SHA de l'événement ; la
  garde rejouée le refuse si la référence publiée entre-temps n'en est plus un ancêtre) ».
- `deploy/pages/garde-de-confiance.md:203-205` : même nuance, « la relance ne garantit pas le redéploiement ».

## Attendu 5. Témoins et mutants

- **T-LECTURE-NOMMEE** :
  - `test_lecture_nommee[tete-avant|liens|superficiel|tete-apres]` (`:718`, cas `:695`) : un `git` factice en tête de
    PATH (`_faux_git`, `:645`, généralisé par son déclencheur ; défaut `status` inchangé pour T-GIT-ILLISIBLE) sort en
    128 sans rien écrire sur la lecture visée. Témoins : l'étape passe sur un dépôt sain ; la panne est muette. Verdict :
    l'étape refuse, avec son message nommé, sans retenir de référence ;
  - `test_lecture_nommee_mode_de_pages` (`:756`) : `gh` factice qui sort en 1 sans rien écrire ; l'étape `lire` du job
    `source`, jouée telle qu'écrite, refuse avec son message nommé et n'écrit aucun `build_type`. Témoin : un `gh` qui
    répond `workflow` passe.
- **Mutants** (dossier privé du brief, `mutants/`, prédictions dans `mutants/LISEZMOI.md`, écrites avant la CI ;
  `git apply --check` vert pour les deux sur `65d0a43`) :
  - **m1** `m1-liens-muet.patch` (sha256 `9cec3f9c…25a56`) : la lecture `liens` redevient muette. Échecs prédits :
    `test_lecture_nommee[liens]` (« refus sans message nommé ») et T-WORKFLOW (« lecture sans refus nommé »).
  - **m2** `m2-tolerance-head.patch` (sha256 `73611520…725b7`) : la tolérance de
    `test "$(git rev-parse HEAD)" = "$GITHUB_SHA"` rétablie dans `_lecture`. Échec prédit :
    `test_workflow_refuse_les_lectures_ouvertes[head-en-argument]` (« forme ouverte admise »).
- Tests existants adaptés sans affaiblissement : `tests/test_publication_gardee.py:126-128` exige désormais
  `tete="$(git rev-parse HEAD)"` et `if [ "$tete" != "$GITHUB_SHA" ]; then` dans l'étape de l'arbre.

## Attendu 6. Précision de REGLES.md

Phrase ajoutée mot pour mot à la fin du paragraphe `REGLES.md:49` (§5), seule modification de REGLES.md :

> Un numéro de mission n'est pas un secret : l'écarter vise le texte libre ajouté et les noms de fichiers ; la garde
> `identifiants-locaux` le refuse déjà dans tout fichier servi, et un champ exigé par une décision de SPEC (D119, `par`
> de `kb-essais.yaml`) reste admis.

Décision qui la fonde : arbitrage du superviseur du 05/12/2026 (D119 ne bouge pas) ; D83 permet à une mission de
développement de modifier REGLES.md.

## Contrôles locaux (sans exécuter de test)

- `python3 -I -m py_compile` des deux `.py` touchés : vert.
- `yaml.safe_load` de `pages.yml` et `tests.yml` : vert.
- `git diff --check` : vert. 0 identifiant ajouté. Aucun test retiré ni affaibli : 5 tests ajoutés (24 cas),
  T-WORKFLOW gagne la règle d'en-tête et l'exigence du refus nommé.
- La CI complète (`tests.yml`, `pages.yml`) doit être verte sur la tête composée avec main : *réservé au chef*.
- Écart de méthode signalé : un heredoc a été lancé une fois, vide, vers un fichier du dossier temporaire de la session,
  hors dépôt. Une tentative de commit par chaîne `<<<` a échoué avant tout effet, puis le commit s'est fait par `-m`. Ni
  l'un ni l'autre ne touche le dépôt.

## Pourquoi ce n'est pas une rustine

Chaque point corrige une cause nommée : un nom de fichier suivi qui portait un identifiant (`.gitignore:18`), renommé à
la source ; des lectures dont l'échec était muet ou comparé en argument (base `pages.yml:57`, `:68`, `:99`, `:208`,
`:236`), désormais lues d'abord puis refusées avec un message nommé ; une règle de test qui tolérait une exception et
laissait des trous (base `test_garde_de_confiance.py:769-779`), fermée et éprouvée par des témoins négatifs ; une phrase
inexacte, corrigée. Aucune garde n'est relâchée.
