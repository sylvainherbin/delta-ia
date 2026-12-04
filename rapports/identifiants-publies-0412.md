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
- **Le nom du compte d'essai** : tranché en c1 (C5). Le littéral est retiré et les noms distants se lisent dans la configuration des commandes (voir la section c1).
- **`PROGRESSION.md`** est une archive en lecture seule. Je l'ai pourtant nettoyée parce que le brief demande tous les fichiers suivis : 5 lignes, dans lesquelles seuls les noms de session sont remplacés par leur rôle.
- **Historique git public** : les noms y restent (voie a, décision de Sylvain).
- **Écart de consigne, sans effet** : un heredoc vide et une here-string de message de commit ont été lancés tôt dans la mission, avant d'être remplacés par `git commit -m`.

## Pourquoi ce n'est pas une rustine

Les identifiants étaient publiés parce que rien ne les distinguait des données. Une règle unique les masque à l'écriture, une garde les refuse à la validation, et le stock suivi est nettoyé par la même règle. Rien n'est réécrit dans l'historique, et aucune garde n'est relâchée.

## c1 — corrections C1 à C8 (consigne du 04/12/2026)

Les corrections sont faites sur la tête b513202, sans rebase. Je n'ai rien exécuté au K8 : les preuves passent par le banc.

### C1 : la garde lit tout `git ls-files`

- **Correction** : `scripts/valider.py:543-556`. `fichiers_publies` liste `git ls-files --cached --others --exclude-standard` sans pathspec. Les liens symboliques sont exclus. Hors dépôt Git, on se rabat sur `DOSSIERS_PUBLIES_HORS_GIT` (`valider.py:540`).
- **Boucle de la garde** : `valider.py:590-594`.
- **Exemptions** : par fichier et par motif, chacune avec son motif écrit (`scripts/deltalib/identifiants.py:78-86`, `exempte` à `:89`). Deux fichiers sont exemptés, du seul motif « adresse IP privée » :
  - `tests/test_identifiants_publies.py`, pour les témoins de refus ;
  - `tests/test_securite_http.py`, pour les témoins de la garde SSRF.
- **Fixtures** : elles se construisent depuis l'utilisateur injecté (`test_kb_exemples`, `test_organisation`, `test_valider_chemins_personnels`, `test_kb_methodes`, `test_kb_modeles`).
- **Témoins** :
  - `tests/test_identifiants_publies.py:270` : un fichier suivi hors `docs/` est refusé, avec son motif nommé (`deploy/lancer.sh:1`, `NOTES.md:2`) ;
  - `:286` : les exemptions ne valent que par fichier et par motif ; tout autre motif ou tout autre fichier reste refusé.

### C2 : décoder jusqu'à stabilité, avec une borne nommée

- **Correction** : `identifiants.py:122-131`. `formes` décode jusqu'à stabilité, dans la borne `DECODAGES_MAX = 3` (`:52`).
- **Même normalisation pour la garde et le masquage** :
  - `motifs` (`:183`) passe par `chemin_personnel`, `jeton_local`, `adresse_privee` et `numero_de_mission`, qui itèrent tous sur `formes` ;
  - `masquer_texte` (`:214`) passe par `_porte` et `formes`.
- **Témoins** :
  - `tests/test_identifiants_publies.py:313-332` : `%2F`, `%252F` et un jeton derrière `%3D` sont refusés puis masqués, et le JSON reste valide ;
  - `:334` : le compte public encodé reste accepté ;
  - `:341` : la borne est nommée et testée.
- **Limite** : au-delà de trois encodages, la forme n'est plus lue en clair.

### C3 : aucun numéro de mission dans un fichier servi

- **Correction** : `docs/assets/app.js:104`, `:294`, `:868`, `:1123` et `:1317`. Les cinq numéros de mission y deviennent « (décision interne) », ou « Décision interne » en tête de commentaire (`:294`). Liste corrigée en c2 (K4) : `:294` manquait.
- **Garde** : `identifiants.py:67` et `:179`. Le motif « numéro de mission » ne s'applique qu'aux fichiers servis sous `docs/` (`motifs(..., servi=...)`, `valider.py:590`).
- **Témoin** : `tests/test_identifiants_publies.py:354`. Le numéro de forme `m-` suivi de 12 chiffres hexadécimaux est refusé sous `docs/assets/app.js` ; il est accepté hors `docs/`, de même que les variantes qui ne sont pas des numéros.

### C4 : adresses privées, partagées et de lien local

- **IP du test** : celle de `tests/test_reglages_pont.py` vaut désormais 192.0.2.10, une plage de documentation (`:248`). L'ancienne n'est recopiée nulle part.
- **Plages refusées et masquées** : 10/8, 172.16/12, 192.168/16, 100.64/10 et 169.254/16 (`identifiants.py:60-64`, test `_est_privee` à `:147`).
- **Restent admises** : 127/8, les plages de documentation et les adresses de réseau x.x.x.0 (`:152`).
- **Témoins** :
  - `tests/test_identifiants_publies.py:373-387` : la première et la dernière adresse d'hôte de chaque plage sont refusées puis masquées ;
  - `:389-399` : les adresses admises restent acceptées.

### C5 : pas de littéral de compte distant

- **Correction** : le littéral est retiré de `scripts/reglages_pont.py`. `noms_distants` (`:125`) lit à l'exécution les comptes et hôtes distants des commandes déclarées (`<compte>@<hôte>`, `sudo -u <compte>`). La garde du pont les ajoute aux utilisateurs locaux (`:310`).
- **Témoins** : `tests/test_reglages_pont.py:256` et `:268`. Le second vérifie qu'une source sans commande n'apporte aucun nom.

### C6 : le passage est masqué par le code avant `valider.py`

- **Étape de la chaîne** : `Chaine.masquer_passage` (`scripts/orchestrateur.py:1066`), appelée à `:1283-1286`, avant le contrôle `valider.py` et hors supervision.
  - Elle masque les fichiers du passage sous `docs/data/` (`masquer_identifiants.masquer_chemins`, `scripts/masquer_identifiants.py:89`) ;
  - elle commite ces fichiers et les pousse quand un distant existe ;
  - un échec arrête la chaîne avec `CODE_ETAT`.
- **Témoin traversant** : `tests/test_orchestrateur.py:2535`.
  - Un faux agent commite et pousse un quotidien porteur d'un chemin et d'un nom de session.
  - La chaîne le masque, commite et pousse.
  - La vraie garde de `valider.py`, lancée avec l'utilisateur de fixture, compte alors 0 erreur.
  - Le dernier commit est celui du masquage, et l'arbre reste propre.
- **Limite 1** : le commit de l'agent est déjà poussé quand l'étape passe. La valeur non masquée reste donc dans l'historique de ce commit.
- **Limite 2** : les passages manuels hors chaîne dépendent encore de la consigne des skills.

### C7 : les écrivains passent par l'écriture masquée

- **Écrivains** : `methodes.py:110`, `fiches_modeles.py:657`, `recherche.py:120`, `semaine.py:246`, `selection.py:515` et `:536`, `etat.py:289`, `versions.py:187`, `catalogue.py:110`. Tous passent par `identifiants.ecrire_json_masque` ou `ecrire_masque`.
- **Validation alignée** : `valider.py` compare désormais à l'attendu masqué (`:1087`, `:1131`, `:1139`). Sans cela, la sortie masquée d'un écrivain aurait été refusée comme divergente.
- **Témoins** : `tests/test_identifiants_publies.py:401` (methodes) et `:419` (fiches_modeles).

### C8 : aucune mutation des données de l'appelant

- **Correction** : `scripts/deltalib/kb/catalogue.py:92-110`.
  - Seule la copie sérialisée est masquée, au moment de l'écriture.
  - La date de catégorie se compare sur une copie masquée (`publiee`, `:106`).
  - Les entrées de l'appelant ne sont plus réaffectées.
- **`tests/test_kb.py:851`** : inchangé depuis la base, il doit repasser au vert.
- **Témoin** : `tests/test_identifiants_publies.py:440`. Après `catalogue.ecrire`, l'appelant garde le même objet avec ses valeurs non masquées ; seuls les champs absents reçoivent leur défaut null, comme avant. `selection.ecrire` ne modifie pas le dict passé.

### Comptes sur la tête (sans valeurs)

Comptes faits par la règle elle-même, ligne par ligne, sur tout l'arbre suivi, formes décodées comprises.

| Critère | Base 2d0382c | Tête c1 |
|---|---|---|
| Jeton d'utilisateur local | 12 lignes (6 fichiers) | **0** |
| IPv4 privée, CGNAT ou lien local hors témoins (adresses de réseau exclues) | 1 | **0** |
| IPv4 de ces plages dans les fichiers exemptés | 3 | 3 (`tests/test_securite_http.py`) |
| Numéro de mission sous `docs/` | 5 (1 fichier) | **0** |
| `%252F` vers un dossier personnel | 0 | **0** (témoins compris : ceux de C2 se construisent à l'exécution) |

- **Occurrences brutes du nom de compte** : 11 lignes, qui sont toutes le compte public du dépôt. La règle l'admet (T-COMPTE-PUBLIC).
- **Garde du dépôt** (`valider.verifier_chemins_personnels`) sur l'arbre de travail : 0 erreur.

### Mutants n1 à n8

- **Emplacement** : les patchs et `PREDICTIONS.md` sont dans le dossier `mutants/` du brief.
- **Prédictions** : écrites avant tout jeu au banc.
- **Régénération** : n1 à n3 sont régénérés sur la tête c1, car la boucle de la garde et l'écriture de `catalogue.ecrire` ont changé.
- **Mutants ajoutés** :
  - n4 : la garde ne regarde plus que `docs/` ;
  - n5 : un seul `unquote` ;
  - n6 : la plage 100.64/10 est retirée ;
  - n7 : l'étape de masquage est retirée de la chaîne ;
  - n8 : la réaffectation est rétablie dans `catalogue.ecrire`.
- **Vérification** : `git apply --check` est vert pour les huit.

### Tests touchés et échecs constants de main

- **Fichiers de tests touchés** : `test_identifiants_publies`, `test_orchestrateur`, `test_reglages_pont`, `test_valider_chemins_personnels`, `test_kb_exemples`, `test_kb_methodes`, `test_kb_modeles` et `test_organisation`.
- **Échecs de main** : je n'ai pas reçu la liste des 21. Je ne peux donc pas dire si l'un de ces tests en fait partie ; la comparaison nominale le dira.

### Contrôles faits

- `python3 -I -m py_compile` de chaque `.py` touché ;
- `git diff --check` ;
- `git apply --check` de n1 à n8 ;
- garde du dépôt sur l'arbre : 0 erreur.

### Écart de consigne

Un heredoc vide a été lancé pendant la c1, sans effet sur les fichiers. C'est le même écart que celui déjà signalé. Toutes les éditions suivantes sont passées par l'outil d'édition ou par des scripts.

### Pourquoi ce n'est pas une rustine (c1)

Chaque correction ferme une cause nommée : une garde bornée à `docs/` (`valider.py:539-552`), un seul décodage (`identifiants.py:84`), des numéros de mission écrits dans un fichier servi (`app.js`), une IP réelle et un nom de compte écrits en dur (`test_reglages_pont.py:230`, `reglages_pont.py:97`), et un masquage qui dépendait d'une consigne d'agent, que des écrivains contournaient ou qui réaffectait les données de l'appelant (`catalogue.py:95-96`). Aucune garde n'est relâchée, aucun test retiré, et l'historique n'est pas réécrit.

## c2 — corrections K1 à K5 (consigne et addendum du 04/12/2026)

Les corrections sont faites sur la tête 90f16d2, sans rebase. Je n'ai rien exécuté au K8 : les preuves passent par le banc.

### K1 : la règle s'applique aux chaînes JSON décodées (défaut D1)

- **Cause** : la garde (`valider.py:590` en c1) et l'écriture JSON masquée (`identifiants.py:258-262` en c1 : `ecrire_json_masque` masquait le texte sérialisé) lisaient le texte brut. Dans ce texte, `\n`, `\t` ou `\r` collent une lettre au jeton ou au numéro de mission, qui perd sa borne de mot.
- **Lecture décodée** (`scripts/deltalib/identifiants.py`) :
  - `chaines_json` (`:357`) décode chaque littéral de chaîne d'une ligne, clés comprises (`RE_CHAINE_JSON`, `:78`) ;
  - `motifs_json` (`:369`) réunit les motifs de la ligne brute et ceux de chaque chaîne décodée ;
  - `masquer_json` (`:378`) masque chaque chaîne décodée, puis la réécrit ; une chaîne sans motif et la mise en forme restent telles quelles.
- **Écriture sur une copie** : `ecrire_json_masque` (`:415`) masque une copie des valeurs (`masquer_valeur`, `:319`), puis la sérialise. Un paramètre `serialiser` garde la mise en forme propre à chaque écrivain. `ecrire_masque` (`:406`) passe un fichier JSON par `masquer_json`. L'écriture atomique est factorisée dans `_ecrire` (`:395`).
- **Garde** : `scripts/valider.py:590-596`.
  - Un fichier `.json` ou `.jsonl` (`est_json`, `:333`) se lit avec `motifs_json`.
  - Un JSON illisible (`json_lisible`, `:343`) est refusé, motif nommé « JSON illisible ».
  - Les autres fichiers restent lus en texte, et les numéros de ligne sont conservés.
- **Validation alignée** : `valider.py:1094`, `:1138` et `:1146` comparent à l'attendu masqué avec le même `servi` que l'écrivain (`servi_par`, `identifiants.py:338`).
- **Témoins** (`tests/test_identifiants_publies.py`) :
  - `:466` : avec `\n` puis `\t`, `catalogue.ecrire` publie `session-mint` et `mission interne` en gardant le séparateur ; la valeur de l'appelant reste intacte (C8) ;
  - `:486` : avec `\n` puis `\t`, un fichier écrit à la main porte le jeton dans une valeur et le numéro dans une clé. La garde refuse les deux (`notes.json:1`, motifs nommés, sans recopier les valeurs) ; le masquage du dossier les retire, puis la garde accepte ;
  - `:504` : un JSON illisible est refusé.

### K2 : l'étape de la chaîne masque les numéros de mission d'un fichier servi

- **Cause** : `masquer_fichier` appelait `compter` et `masquer_texte` sans `servi`.
- **Correction** :
  - `masquer_texte` remplace chaque numéro de mission par « mission interne » quand `servi` est vrai (`identifiants.py:75`, `_remplacements` à `:212`) ;
  - `masquer_fichier` reçoit `servi` (`scripts/masquer_identifiants.py:55`) et compte comme la garde (`compter`, `:82`) ;
  - `masquer_chemins`, appelée par `Chaine.masquer_passage` (`orchestrateur.py:1077`), passe `servi=True` (`:104`), car tout ce qu'elle traite est sous `docs/data` ;
  - en ligne de commande, `servi` se déduit du chemin du fichier (`:130`).
- **Témoins** :
  - `tests/test_identifiants_publies.py:516` : un quotidien de fixture porte un numéro ; l'étape le masque, puis la garde l'accepte ;
  - `tests/test_orchestrateur.py:2564` : le même cas traverse la chaîne (faux agent qui commite et pousse, étape de masquage, vraie garde à « 0 erreur(s) »).

### K3 : recent, a-tester et noms passent par l'écriture masquée

- **Correction** : `scripts/deltalib/kb/catalogue.py`.
  - `_ecrire_fichier_leger` (`:300-302`, pour recent et a-tester) et `ecrire_noms` (`:461`) passent par `ecrire_json_masque`.
  - La mise en forme est inchangée (`_serialiser_leger`, `:293` ; `_serialiser_noms`, `:465`, où les clés restent triées après masquage).
- **Validation** : `valider.py` contrôle le schéma de ces trois fichiers sans les recalculer (`verifier_recent`, `:889` ; `verifier_a_tester`, `:956` ; `verifier_noms`, `:1150`). Il n'y a donc pas d'attendu à masquer.
- **Mêmes motifs, autres écrivains** :
  - `scripts/etat.py:289` passe à `ecrire_json_masque` ; son essai à blanc imprime la copie masquée (`:286`) ;
  - `selection.py:534` compare avec le même `servi` que l'écriture.
- **Témoin** : `tests/test_identifiants_publies.py:533`. Une entrée porteuse d'un jeton (nom, usage après `\n`) et d'un numéro donne trois fichiers sans l'un ni l'autre, en JSON valide ; l'entrée n'est pas modifiée.

### K5 : le masquage garde le niveau d'encodage (addendum)

- **Cause** : C2 avait appliqué le décodage au remplacement et pas seulement à la détection. Une suite encodée était décodée, masquée puis réencodée avec `/` sûr. `%2Fhome%2F<x>%2Fprojets` devenait `~/projets`, d'où la régression de `tests/test_valider_chemins_personnels.py:112`.
- **Correction** :
  - `_masquer_encode` (`identifiants.py:270`) détecte sur la forme décodée (`formes`, comme la garde) ;
  - `_decoder_avec_carte` (`:244`) rattache chaque caractère décodé aux caractères encodés dont il provient ;
  - le remplacement se fait dans le texte d'origine, sur ces seuls caractères, avec un remplaçant encodé au niveau de la suite. `%2Fhome%2F<x>%2F…` devient `~%2F…`, `%252F…` devient `~%252F…`, et le reste est gardé octet pour octet ;
  - `_masquer_clair` et `_masquer_encode` partagent les mêmes remplacements (`_remplacements`, `:212`).
- **Témoins** :
  - `tests/test_valider_chemins_personnels.py:112` est inchangé ;
  - `tests/test_identifiants_publies.py:564` couvre `%2F`, `%252F`, une valeur non encodée et un jeton encodé ; chacun garde sa forme, et un second masquage ne change rien ;
  - `:572` : une mission servie encodée devient `mission%20interne`.

### K4 : rapport

- La liste de la section C3 est corrigée : `app.js:294` y manquait.
- Cette section est ajoutée.

### Comptes sur la tête c2 (sans valeurs)

Comptes faits par la règle elle-même sur tout l'arbre suivi, formes décodées comprises.

| Critère | Tête c1 | Tête c2 |
|---|---|---|
| Jeton d'utilisateur local (ligne brute) | 0 | **0** |
| IPv4 privée, CGNAT ou lien local hors témoins | 0 | **0** |
| Numéro de mission sous `docs/` | 0 | **0** |
| `%252F` vers un dossier personnel | 0 | **0** |
| Fichiers JSON suivis illisibles (354 suivis) | non contrôlé | **0** |
| Lignes JSON dont une chaîne décodée porte un motif (hors exemptions) | non contrôlé | **0** |

- **Garde du dépôt** (`valider.verifier_chemins_personnels`) sur l'arbre de travail : 0 erreur.
- **Occurrences brutes du nom de compte** : 11 lignes, toujours le seul compte public.
- **Numéros de mission hors `docs/`** : admis par la règle. Les témoins c2 utilisent un numéro de fixture.

### Mutants n9 à n11

- **Emplacement et ordre** : les patchs et `PREDICTIONS.md` sont dans le dossier `mutants/` du brief ; les prédictions sont écrites avant la CI de la tête c2.
- **Régénération** : les onze patchs sont régénérés sur la tête c2. Seule la ligne visée par n1 a changé : la garde appelle `lire`.
- **Mutants ajoutés** :
  - n9 : garde et masquage reviennent au texte JSON brut. Attendu : les témoins K1 `\n` et `\t` (écriture et garde) et le témoin K3 en FAIL ;
  - n10 : `masquer_fichier` ignore `servi`. Attendu : les témoins K2 (étape et chaîne) en FAIL ;
  - n11 : remplacement sur le texte décodé. Attendu : `test_cli_refuse_un_chemin_personnel_encode_dans_une_url` (2 cas) et les témoins K5 en FAIL.
- **Vérification** : `git apply --check` est vert pour n1 à n11.

### Contrôles faits (c2)

- `python3 -I -m py_compile` des `.py` touchés ;
- `git diff --check` ;
- `git apply --check` de n1 à n11 ;
- garde du dépôt : 0 erreur.

Les points tranchés par le chef ne sont pas rouverts : exemption de `test_securite_http`, ordre de C6 admis comme filet, nom du compte d'essai.

### Limites

- **Collision de clés** : une clé d'objet JSON est masquée comme une valeur. Deux clés qui ne diffèrent que par un identifiant se confondraient après masquage (`masquer_valeur`). Aucun fichier suivi n'est dans ce cas.
- **Décodage pas à pas** : il doit rendre exactement `unquote`, sinon le masquage lève une erreur au lieu d'écrire une forme différente.

### Pourquoi ce n'est pas une rustine (c2)

L'angle mort vient de ce que la règle s'appliquait au texte sérialisé, où l'échappement JSON colle une lettre au jeton. La règle s'applique désormais aux valeurs décodées, pour la garde comme pour le masquage. Elle n'élargit aucune borne : elle lit la donnée réelle. Les deux autres points ferment la divergence entre garde et masquage, et la dernière écriture hors de la voie unique. Pour K5, la cause est nommée (`identifiants.py`, remplacement fait sur la forme décodée) : la détection garde son décodage, et seul le lieu du remplacement change. Le test `:112` n'est pas modifié.

## Comparaison nominale à main

_Section réservée au chef, qui la remplit sur la CI de la tête c1._
