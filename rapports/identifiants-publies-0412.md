# identifiants-publies — aucun identifiant de la machine dans ce qui est publié

- Date : 2026-12-04, 17 h 43 (lue par `date`).
- Agent : Claude Code (Opus 5.5), développeur de la mission, piloté par le chef dev.
- Base : `2d0382c` (tête c1). Branche : `dev/identifiants-publies-0412`.
- Commits : `03d5afa`, `dd924e9`, `1e088f6`, puis le commit de ce rapport (hash dans la ligne FIN).
- Décision appliquée : nettoyer sans réécrire l'historique, aucun push forcé (voie a).

Compte et quotas : rien à signaler. `rapports/usage.json` est absent de ce worktree, et la mission ne touche ni quota ni offre.

Ce rapport ne recopie aucun identifiant. Il nomme des fichiers, des comptes et des motifs. L'utilisateur local est noté `<utilisateur>`.

## Attendus

### 1. Règle unique, nommée et partagée

La règle s'appelle `identifiants-locaux`, dans `scripts/deltalib/identifiants.py:27`. Le code ne contient aucun nom de machine ni de session.

- **Chemins personnels** : `scripts/deltalib/identifiants.py:29-30` et `:81`.
  - Motifs refusés : `/home/<x>/`, `/Users/<x>/`, `C:\Users\<x>\`, ainsi que la forme encodée dans une URL.
  - Restent permis : les noms d'exemple de la documentation (`:32`) et les comptes génériques de CI (`:34`).
- **Jetons formés sur l'utilisateur local**, lu à l'exécution :
  - lecture : `utilisateurs_locaux()` (`:58`), qui prend le nom du dossier HOME et le compte courant ;
  - motif : `re_jeton()` (`:72-78`), pour `<utilisateur>` seul ou `<utilisateur>-<suffixe>`, en mot entier, sans tenir compte de la casse ;
  - qualification : `jeton_local()` (`:91`), qui renvoie « nom de machine » si un tiret suit et « nom d'utilisateur » sinon ;
  - liste des motifs d'un texte : `motifs()` (`:100`).
- **Compte GitHub public** : il est exempté par la borne de mot. La borne est `BORNE` (`:37`), appliquée en lookbehind et en lookahead (`:78`). Le témoin prend le compte réel, lu dans `docs/assets/config.js`, et vérifie toutes ses découpes en préfixe et en suffixe : `tests/test_identifiants_publies.py`, `test_compte_public_du_depot_jamais_pris_pour_un_utilisateur_local`.
- **Masquage** : `masquer_texte()` (`:113`) et `masquer_valeur()` (`:122`), qui traite aussi les clés.
  - Un chemin personnel devient `~`.
  - `<utilisateur>-mint` devient `session-mint`, et `<utilisateur>` seul devient `utilisateur`.
  - Le remplacement garde la casse du jeton.
  - Le remplacement n'introduit ni guillemet ni barre oblique inverse : un JSON reste valide.
- **`scripts/reglages_pont.py`** (ancienne ligne 92, aujourd'hui `:97`) : le littéral du nom d'utilisateur est retiré. `refuser_si_prive()` passe par la règle (`:293-294`).
- **`scripts/deltalib/couches/sentinelles.py:17-19`, `:40`, `:50-51`, `:63`** : les sentinelles existantes (`nom_de_machine`, `reduire_noms_de_machine`, `reduire_chemins_personnels`) délèguent à la même règle. Leurs regex dupliquées sont supprimées.

### 2. Garde au validateur

Emplacement : `scripts/valider.py:555-584`.

- `utilisateurs_publies()` (`:562`) réunit le nom d'instance et les utilisateurs locaux.
- `verifier_chemins_personnels()` (`:567`) parcourt chaque fichier publié de `docs/` et de `rapports/` (suivis, ou non ignorés).
- Chaque motif trouvé donne l'erreur `<fichier>:<ligne>: <motif> interdit dans un fichier publié (règle identifiants-locaux ; <consigne>)`.
- L'identifiant lui-même n'est jamais recopié dans l'erreur.

### 3. Masquage à l'écriture

La nuit publie sans être bloquée. La garde reste la dernière ligne.

- **Base de référence** : `scripts/deltalib/kb/catalogue.py:92-96`, dans `ecrire()`, avant toute écriture des fiches.
- **`etat.json`** : `scripts/etat.py:284`.
- **`versions.json`** : `scripts/versions.py:175`.
  - Les lignes `:61` et `:80` citées par le constat ont été corrigées par la c1.
  - Ce masquage couvre en plus les raisons d'échec.
- **Sélection publiée** (`rapports/selection/`) :
  - JSON : `scripts/deltalib/selection.py:512` ;
  - Markdown : `:534`.
- **Quotidiens rédigés par l'agent** : aucun rédacteur Python ne les écrit, puisque l'agent les écrit avec Edit. Le passage lance donc `scripts/masquer_identifiants.py --racine docs/data/<périmètre>` juste avant `valider.py` :
  - `.claude/skills/delta/SKILL.md:98` ;
  - `.agents/skills/delta/SKILL.md:93` et `prompts/codex-delta.md:88`, dont le texte reste identique (`tests/test_valider.py:305`) ;
  - permission : `.claude/settings.json:17`.
- **Index dérivés** : `recherche.json` (étape 8) et `semaine/` sont produits après ce masquage, à partir des quotidiens déjà masqués.
- **`docs/commun/v1`** n'est jamais masqué à la main : ce sont des copies à empreintes, régénérées par `publication.py`.

### 4. Nettoyage des fichiers suivis

Comptes en lignes porteuses, mesurés par la règle elle-même. Référence : la dernière publication relevée par le constat (`origin/main` 78b8c57). Tête : cette branche.

La plus grande partie est déjà nettoyée à la base par la c1 (`04983d2` et ses voisins). Cette mission nettoie les fichiers marqués « ici ».

| Fichier | Jeton avant | Jeton après | Chemin avant | Chemin après | Par |
|---|---|---|---|---|---|
| `.claude/skills/verify/SKILL.md` | 2 | 0 | 2 | 0 | c1 |
| `CONTEXTE.md` | 9 | 0 | 0 | 0 | c1 |
| `PROGRESSION.md` | 5 | 0 | 0 | 0 | ici |
| `SPEC.md` | 4 | 0 | 0 | 0 | c1 (3), ici (1, `:393`) |
| `deploy/systemd/delta-passage.service.exemple` | 2 | 0 | 1 | 0 | c1, ici (`:1`) |
| `deploy/systemd/delta-passage.timer.exemple` | 1 | 0 | 0 | 0 | ici (`:4`, `"$USER"`) |
| `deploy/systemd/selection.md` | 1 | 0 | 1 | 0 | c1 |
| `docs/data/claude/2026-09-23.json` | 4 | 0 | 0 | 0 | c1 |
| `docs/data/claude/2026-09-26.json` | 2 | 0 | 0 | 0 | c1 |
| `docs/data/claude/2026-09-29.json` | 7 | 0 | 0 | 0 | c1 |
| `docs/data/claude/2026-09-30.json` | 8 | 0 | 0 | 0 | c1 |
| `docs/data/claude/2026-10-01.json` | 1 | 0 | 0 | 0 | c1 |
| `docs/data/claude/2026-10-02.json` | 3 | 0 | 0 | 0 | c1 |
| `docs/data/kb/a-tester.json` | 3 | 0 | 1 | 0 | c1 |
| `docs/data/kb/claude/commandes.json` | 20 | 0 | 0 | 0 | c1 |
| `docs/data/kb/claude/fonctionnalites.json` | 7 | 0 | 0 | 0 | c1 |
| `docs/data/kb/claude/mcp.json` | 2 | 0 | 0 | 0 | c1 |
| `docs/data/kb/claude/parametres.json` | 30 | 0 | 0 | 0 | c1 |
| `docs/data/kb/claude/raccourcis.json` | 3 | 0 | 0 | 0 | c1 |
| `docs/data/kb/claude/skills.json` | 1 | 0 | 0 | 0 | c1 |
| `docs/data/kb/openai/commandes.json` | 0 | 0 | 1 | 0 | c1 |
| `docs/data/kb/openai/fonctionnalites.json` | 2 | 0 | 0 | 0 | c1 |
| `docs/data/kb/openai/parametres.json` | 1 | 0 | 1 | 0 | c1 |
| `docs/data/openai/2026-10-08.json` | 1 | 0 | 1 | 0 | c1 |
| `docs/data/openai/2026-10-13.json` | 2 | 0 | 2 | 0 | c1 |
| `docs/data/recherche.json` | 1 | 0 | 1 | 0 | c1 |
| `docs/data/semaine/2026-W42.json` | 1 | 0 | 1 | 0 | c1 |
| `docs/data/versions.json` | 2 | 0 | 2 | 0 | c1 |
| `mcp/mesures/README.md` | 4 | 0 | 4 | 0 | c1 |
| `prompts/supervision.md` | 2 | 0 | 0 | 0 | c1 |
| `rapports/selection/2026-W43.json` | 3 | 0 | 3 | 0 | c1 |
| `rapports/selection/2026-W43.md` | 1 | 0 | 1 | 0 | c1 |
| `rapports/selection/2026-W45.json` | 2 | 0 | 2 | 0 | c1 |
| `rapports/selection/2026-W45.md` | 1 | 0 | 1 | 0 | c1 |
| `scripts/reglages_pont.py` | 1 | 0 | 0 | 0 | ici (Attendu 1) |
| `tests/test_reglages_pont.py` | 3 | 0 | 2 | 2 | ici : utilisateur injecté ; les 2 chemins restants sont fictifs |

- **Total sous `docs/`** : 111 lignes à la référence, 0 à la base, 0 à la tête. Le nettoyage de `docs/` était donc déjà fait par la c1 : cette branche ne modifie aucun fichier de `docs/`. Aucun JSON, index ni empreinte n'est touché à la main.
- **`tests/test_kb_methodes.py:106`** : un prénom réel dans un chemin d'exemple est remplacé par le prénom fictif du profil de fixture. Ce n'était pas le nom de l'utilisateur local.
- **Chemins restants dans `tests/`** : tous fictifs (`exemple`, `factice`, `personne`, `camille`, `runner`, `me`, `my-project`).
- **`git grep -iw` du nom de l'utilisateur local à la tête** : 0 ligne, sur tous les fichiers suivis. Les fixtures construisent les identifiants à partir de l'utilisateur injecté (`dupont`).

### 5. `raw/kb/` : `scripts/masquer_identifiants.py --racine <dossier>`

- **Ce que fait le script** : il applique la même règle, est idempotent et écrit de façon atomique. Il ne réécrit un fichier que si son texte change.
- **Fichiers sautés** : binaires, liens, `.git`, `.venv`, `node_modules`, `*.tmp`.
- **Garde-fous** :
  - un `.json` qui deviendrait invalide n'est pas écrit (code 1) ;
  - `docs/commun` est refusé comme racine et sauté dedans (code 2).
- **Options** :
  - `--dry-run` compte sans écrire ;
  - `--json` donne un bilan qui ne recopie aucun identifiant.
- **Emplacement** : `scripts/masquer_identifiants.py:37-120`.
- **Geste du chef**, sur le checkout de production, hors 03:30-08:00 :
  1. lancer `.venv/bin/python scripts/masquer_identifiants.py --racine raw/kb --dry-run` ;
  2. puis lancer la même commande sans `--dry-run`.
- **Production** : je n'ai pas touché ce checkout.

### 6. Rien de perdu, rien de relâché

- **Seuls les identifiants changent** : les tests T-MASQUE comparent les éléments avant et après le masquage.
- **Aucune garde n'est relâchée** :
  - le pont garde son littéral de l'autre poste (`scripts/reglages_pont.py:97`, détaillé dans les points fragiles) ;
  - le `Detecteur` des sentinelles est inchangé.
- **Une assertion est durcie** : dans `tests/test_valider_chemins_personnels.py:91-92`, le nom d'utilisateur seul en mot entier était accepté ; il est désormais refusé.
- **Aucune assertion n'est retirée.**

## Tests et mutants

Les tests sont hermétiques (HOME et utilisateur de fixture injectés, sans réseau), dans `tests/test_identifiants_publies.py`. Je n'ai rien exécuté au K8 : les preuves passent par le banc.

- **T-GARDE** : `test_garde_refuse_chemin_et_nom_de_session_avec_le_motif_nomme`, 6 contenus × 4 fichiers publiés. Rouge sur la base : le message n'y nomme pas la règle, et le nom seul n'y est pas refusé.
- **T-COMPTE-PUBLIC** : `test_compte_public_non_refuse`, plus le témoin sur le compte réel.
- **T-MASQUE** :
  - veille : un quotidien masqué par le script du passage est ensuite accepté ;
  - base : `catalogue.ecrire` ;
  - sélection : `selection.ecrire`.
- **T-ARBRE** : `test_arbre_publie_passe_la_garde`.
  - **Vert sur la base, et non rouge comme le prévoyait le brief** : la c1 avait déjà nettoyé `docs/` à la base. Il serait rouge sur la référence 78b8c57.
  - Le test du stock suivi entier (`test_aucun_fichier_suivi_ne_porte_un_jeton_de_l_utilisateur_local`) est rouge sur la base, avec 12 lignes hors `docs/`, quand l'utilisateur du banc est celui de la machine.
- **T-IDEMPOTENT** : `test_masquage_de_raw_kb_idempotent` ; la route commune est testée à part.
- **Consignes du passage** : `test_passage_masque_avant_la_validation` vérifie l'étape de masquage avant `valider.py` dans les trois consignes, et la permission.
- **Mutants** n1 (garde retirée), n2 (borne retirée) et n3 (masquage de la base retiré) : leurs patchs et leurs prédictions écrites sont dans le dossier `mutants/` du brief. `git apply --check` est vert pour les trois.
- **Contrôles faits** : `python3 -I -m py_compile` de chaque `.py` touché, `git diff --check`, `git apply --check` des trois mutants.

## Points fragiles ou à décider

- **En CI, le compte est générique (`runner`)** : seule la partie « chemins » de la garde s'y applique. La partie « jetons » dépend de la machine qui lance les tests, d'où la garde au passage de nuit et au banc.
- **`hp-essai`** : ce littéral reste dans `scripts/reglages_pont.py:97`. C'est le nom d'un autre poste, qui n'est pas formé sur l'utilisateur local. Le retirer relâcherait la garde du pont (Attendu 6), mais le garder laisse un nom de poste écrit dans le code (Attendu 1). **À trancher par le chef.**
- **`PROGRESSION.md`** est une archive en lecture seule. Je l'ai pourtant nettoyée parce que le brief demande tous les fichiers suivis : 5 lignes, dans lesquelles seuls les noms de session sont remplacés par leur rôle.
- **Historique git public** : les noms y restent (voie a, décision de Sylvain).
- **Écart de consigne, sans effet** : un heredoc vide et une here-string de message de commit ont été lancés tôt dans la mission, avant d'être remplacés par `git commit -m`.

## Pourquoi ce n'est pas une rustine

Les identifiants étaient publiés parce que rien ne les distinguait des données. Une règle unique les masque à l'écriture, une garde les refuse à la validation, et le stock suivi est nettoyé par la même règle. Rien n'est réécrit dans l'historique, et aucune garde n'est relâchée.
