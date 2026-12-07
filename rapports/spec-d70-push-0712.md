# spec-d70-push-0712 — D70 : les clauses « ne pousse jamais » et « ne touche jamais à `raw/` » remplacées par l'inventaire, D137 ajoutée

- Date : 2026-12-07, 08 h 52, mis à jour à 08 h 55 pour l'avenant 1 (heures lues par `date`).
- Agent : Claude Code (Opus 5.5), développeur de la mission, piloté par chef-ia.
- Base : `cfb70ad`. Branche : `dev/spec-d70-push-0712`.
- Commits : `3453d18` (clause push, première version du rapport), puis le commit de l'avenant 1 (D137, clause `raw/`,
  rapport), dont le hash figure dans la ligne FIN. Aucun amend.

Compte et quotas : rien à signaler. `rapports/usage.json` est absent de ce worktree, et la mission ne touche ni quota
ni offre.

Texte seulement : aucun fichier sous `scripts/`, `docs/`, `tests/` ou `.github/` ne change, aucun test lancé sur le poste
de développement. Les numéros de ligne visent la base `cfb70ad` (le code n'a pas changé depuis).

## 1. Inventaire des `git push` joignables depuis `scripts/passage-auto.sh` et `scripts/orchestrateur.py`

Méthode : `git grep -n -E "push"` sur `scripts/` ; puis, pour les étapes, `git grep -n -E "git push|\"push\"|'push'"` hors
de `tests/`, `docs/` et `rapports/` (skills, prompts, réglages). `scripts/passage-auto.sh` ne lance que
`scripts/orchestrateur.py` (`exec`, dernière ligne) et ne contient aucun push. Modules importés par l'orchestrateur :
`masquer_identifiants`, `passages`, `deltalib.capteur_x`, `deltalib.sentinelle`, et `selection_auto` (import local) ;
processus lancés : `garde.py`, `valider.py`, `capteur_x.py`, puis les agents. Aucun push dans `garde.py`, `valider.py`,
`passages.py`, `masquer_identifiants.py`, `scripts/capteur_x.py`, `deltalib/selection.py` ni `deltalib/semaine.py`.

### Push de la chaîne elle-même (code de l'orchestrateur ou de ses modules)

| # | Chemin:ligne du push | Appel depuis la chaîne | Ce qui est poussé | Verrou | Condition | Fondement |
|---|---|---|---|---|---|---|
| 1 | `scripts/selection_auto.py:124` (publication neuve) et `:106` (reprise d'un commit `delta(selection):` local dont le push avait échoué) | `scripts/orchestrateur.py:1349` → `publier_selection_en_attente` (`:778`) → `selection_auto.publier` (`:801`) | `HEAD` vers `refs/heads/main` : commit `delta(selection): AAAA-Www — sélection hebdomadaire` des seuls `rapports/selection/AAAA-Www.json` et `.md`, après `valider.py` (`:42`, trois périmètres) | `.git/delta-passage.lock`, tenu par `passage-auto.sh` (le `flock` de `selection_auto.executer` n'est pas rejoué : l'orchestrateur appelle `publier` directement) | avant le relevé X et les étapes ; seulement si l'arbre et l'index ne portent que des sorties de sélection (`orchestrateur.py:798`), sur `main`, avec un distant (`git remote` non vide, `selection_auto.py:91`) | D70 (« l'orchestrateur publie sous le même verrou les seules sorties hebdomadaires déjà présentes dans `rapports/selection/` ») et D125, amendement du 15/10/2026 (« commités et poussés par `scripts/selection_auto.py`, sous le verrou `.git/delta-passage.lock`, après `valider.py` ») ; appel par l'orchestrateur entré par `f4960ae` |
| 2 | `scripts/deltalib/capteur_x.py:314` | `scripts/orchestrateur.py:1330` (`releve_x`, appelé à `:1352`), après un relevé réussi de `scripts/capteur_x.py` (`:1321`) | commit dédié `delta(x): AAAA-MM-JJ — <n> identifiants`, créé par `commit-tree` sur un index temporaire, du seul `docs/data/actu/x-ids.json` (au plus 30 identifiants numériques, re-sérialisés), poussé vers `refs/heads/main` avant le fast-forward local ; pas de `valider.py` | `.git/delta-passage.lock` (chaîne) | clé `chaine.capteur_x` présente (`scripts/orchestrateur.toml:21`) ; arbre propre, sur `main`, `HEAD` égal à `origin/main` ; push seulement avec un distant (`capteur_x.py:297`) ; échec non bloquant | **aucune décision de SPEC** (D70 nomme seulement « le capteur X » ; la docstring de `orchestrateur.py:1310` cite des « décisions du 22/10/2026 » qui ne figurent pas dans SPEC) ; push entré par `2b9f762` (23/10/2026), capteur par `3f08baa` |
| 3 | `scripts/orchestrateur.py:1088` | `masquer_passage` (`:1066`), appelé à `:1287` après chaque étape agent réussie (code 0, hors supervision) | commit `delta(<étape>): masquage identifiants-locaux — <n> fichier(s)` des seuls fichiers de l'étape sous `docs/data/` que `masquer_identifiants.masquer_chemins` a changés ; `HEAD` vers `refs/heads/main` | `.git/delta-passage.lock` (chaîne) | étape en code 0 et sans commit en avance (`:1255`) ; un fichier masqué ; distant activé (`self.distant`) et `git remote` non vide ; **le push précède la relance de `valider.py` (`:1296`)**, dont un échec donne ensuite 131 « déjà poussé » | **aucune décision de SPEC** (ni « masquage » ni `identifiants-locaux` dans SPEC) ; entré par `72ed0b4` (04/12/2026) |

### Push des étapes agent (pas de l'orchestrateur)

- `/delta`, `$delta`, `/delta-kb`, `$delta-kb` : chaque agent commite et pousse lui-même ses lots validés, sur ses seuls
  chemins (`.claude/skills/delta/SKILL.md:34`, `.claude/skills/delta-kb/SKILL.md:33`, `.agents/skills/delta-kb/SKILL.md:31`,
  `prompts/codex-delta-kb.md:26` ; `Bash(git push)` permis par `.claude/settings.json:31`, `--force` et `-f` refusés
  `:48-49`). Fondement : D9 et D129(4). L'orchestrateur ne pousse pas ces commits : un commit d'étape en avance sur
  `origin/main` arrête la chaîne (code 15, `orchestrateur.py:1255-1257`).
- Supervision : aucun push (`Bash(git push *)` refusé par `.claude/supervision.settings.json:17`, `prompts/supervision.md:12`).

### Hors de la chaîne

- `scripts/commun_auto.py:108` : lancé par son propre minuteur (`deploy/systemd/delta-ia-commun.service:26`, timer
  `delta-ia-commun.timer`), jamais par `passage-auto.sh` ni par l'orchestrateur (aucun import ni appel :
  `git grep -n commun_auto -- scripts/orchestrateur.py scripts/passage-auto.sh` vide). Il prend le même verrou après la
  chaîne (`commun_auto.py:139-140`). Fondement : SPEC §3 (`SPEC.md:30`, service `delta-ia-commun`).
- `scripts/selection_auto.py` a aussi son propre minuteur (`delta-ia-selection.service`, D125) : mêmes push que la ligne 1,
  hors de la chaîne quand il tourne seul.

### Relevé du chef : confirmé et complété

- Sélection (`orchestrateur.py:778`, `selection_auto.py:106` et `:124`) : confirmé ; fondée par D70 et D125 (amendement
  du 15/10/2026), pas seulement par D70.
- Capteur X (`capteur_x.py:263-314`, appelé par la chaîne) : confirmé ; l'appel effectif est `orchestrateur.py:1330`
  (`:39-40` et `:110` sont la docstring et l'import).
- Masquage (`orchestrateur.py:1066-1094`, push `:1088`) : confirmé, entré par `72ed0b4` (04/12/2026).
- `commun_auto.py:108` : hors de la chaîne (minuteur propre), voir ci-dessus.
- Complément : les push des agents (D9, D129(4)) et le refus de push de la supervision.

### Push sans décision de SPEC au départ : analyse, puis décisions du superviseur (avenant 1)

- (a) Masquage, `orchestrateur.py:1088`, aucune décision de SPEC au départ, entré par `72ed0b4`. Le commit est poussé
  par l'appel de `:1287`, avant la relance de `valider.py` à `:1296` ; si elle échoue, l'étape passe en 131 et le
  commit reste sur `main` (« déjà poussé », `:1297`). Contraire, à la lettre, à REGLES §6 (« Ne pas pousser si
  `scripts/valider.py` échoue ») et au critère d'arrêt de D70 (« un seul push non validé »).
  **Décision du superviseur : admis.** Fondement écrit par la nouvelle décision D137 (texte en §2).
- (b) Identifiants X, `capteur_x.py:314`, aucune décision de SPEC, entré par `2b9f762`. Publication dédiée d'un seul
  fichier dont le format est contrôlé par `publier_ids` (identifiants numériques triés, 30 au plus, deux champs
  re-sérialisés), sans `valider.py`. **Décision du superviseur : aucune légitimation.** D70 le décrit par son fait seul
  avec « sans décision de SPEC à ce jour » ; le chef traite la source en ticket à part.

## 2. Les deux clauses de D70 (`SPEC.md:427`) et D137 (`SPEC.md:494`)

### Ancien texte (fin de phrase de D70, base `cfb70ad`)

> sinon la chaîne s'arrête ; l'orchestrateur ne pousse jamais et ne touche jamais à `raw/` (D72).

### Nouveau texte

> sinon la chaîne s'arrête ; l'orchestrateur ne pousse lui-même vers `main`, avec un distant, que trois commits dédiés :
> les sorties hebdomadaires de `rapports/selection/` ci-dessus, par `scripts/selection_auto.py` après `valider.py`
> (D125) ; les seuls identifiants de la liste X (`delta(x):`, le seul fichier `docs/data/actu/x-ids.json`, sans
> relance de `valider.py`), sans décision de SPEC à ce jour ; le masquage des identifiants dans les fichiers
> `docs/data/` d'une étape réussie (`delta(<étape>): masquage`), poussé avant la relance de `valider.py` (D137) ; il ne
> pousse jamais le commit d'une étape agent, que l'agent pousse lui-même (D129(4)), ni le commit non validé d'une autre
> étape (code 15). Sous `raw/`, pour le capteur X et sans décision de SPEC à ce jour, l'orchestrateur supprime
> `raw/x-ids.json` avant le relevé (`scripts/orchestrateur.py:1320`), lance `scripts/capteur_x.py` (`:1321`), qui écrit
> `raw/x-liste.json` et `raw/x-ids.json` et ajoute une ligne à `raw/x-cout.jsonl`, puis, en fin de chaîne
> (`:1334-1339`, `scripts/deltalib/capteur_x.py:325-348`), supprime `raw/x-liste.json` et vide le texte des posts X dans
> `raw/*-nouveautes.json` et dans l'historique du brut `raw/historique/` (D72) ; il n'y écrit ni n'y supprime rien
> d'autre (les autres écritures de `raw/` pendant la chaîne sont celles des agents des étapes).

Clause push : les trois push de l'inventaire, chacun avec son seul fondement (D125, « sans décision de SPEC à ce jour »,
D137). Clause `raw/` : l'affirmation « ne touche jamais » est retirée ; restent les accès prouvés du capteur X et la
règle pour le reste de `raw/`, que l'inventaire prouve :
- écritures sous `raw/` dans le code de la chaîne : seulement `orchestrateur.py:1320` (suppression de `raw/x-ids.json`),
  `scripts/capteur_x.py` lancé à `:1321` (`deltalib/capteur_x.py:232-245` : `raw/x-liste.json`, ajout à
  `raw/x-cout.jsonl`, puis `raw/x-ids.json` par `ecrire_ids`) et la purge `:1338` → `deltalib/capteur_x.py:325-348` ;
- `garde.py`, `valider.py` (lit seulement le brut passé par `--brut`), `passages.py`, `selection_auto.py`,
  `deltalib/selection.py`, `deltalib/semaine.py`, `deltalib/sentinelle.py` : aucun accès en écriture à `raw/` ;
  `masquer_identifiants` n'est appelé par la chaîne que sur les chemins `docs/data/` de l'étape (`orchestrateur.py:1076`) ;
- l'arrêt propre fait `git checkout --` et `git clean -f --` (`:594`, sans `-x`, donc sans fichier ignoré comme `raw/`)
  sur les seuls chemins `checkout` et `clean` de `scripts/orchestrateur.toml` (lignes 79-81, 90-91, 104-105, 115-116),
  aucun sous `raw/` ;
- la seule autre lecture de `raw/` par l'orchestrateur est `raw/<p>-nouveautes.json` (`orchestrateur.py:903`) ; la
  clause ne parle donc que d'écriture et de suppression.

D72 n'est pas amendée (ticket du chef).

### D137 (ligne ajoutée après D136)

> | D137 | Masquage d'après étape poussé avant `valider.py` (07/12/2026, décision du superviseur du 07/12/2026). (1) Après
> chaque étape agent réussie, hors supervision, la chaîne masque les identifiants des fichiers `docs/data/` de l'étape,
> commite les seuls fichiers changés (`delta(<étape>): masquage identifiants-locaux — <n> fichier(s)`) et pousse ce
> commit vers `main` avec un distant, avant la relance de `valider.py` (`scripts/orchestrateur.py:1066-1094`, push à
> `:1088`, appel à `:1286-1289`, entré par `72ed0b4`). (2) Il pousse avant cette relance parce que le commit de l'agent
> est déjà public quand le masquage passe (`:1066-1075`, `:1297`) : le masquage corrige un fichier déjà publié, et
> masquer, valider puis pousser laisserait un identifiant en ligne chaque fois que `valider.py` échoue ; la
> confidentialité passe avant. (3) Si `valider.py` échoue ensuite, l'étape prend le code 131 : le cas est signalé et
> rien n'est rétabli. | D70, `scripts/orchestrateur.py` |

Deux références de l'avenant sont corrigées d'après le code de la base : la mention « déjà poussé » est à
`orchestrateur.py:1297` (et non `:1295`, qui est une ligne `else:`), et `purger` couvre `capteur_x.py:325-348` (et non
`:325-340`, où s'arrête la boucle avant la réécriture des fichiers). La docstring de `masquer_passage` est `:1066-1075`.

### Phrase de REGLES §6 visée (REGLES.md reste en lecture seule ; le superviseur décidera)

`REGLES.md:57` : « Ne pas pousser si `scripts/valider.py` échoue. » Le push de masquage de D137 précède la relance de
`valider.py` : cette phrase devra renvoyer à D137.

### `git diff --word-diff -U0 cfb70ad -- SPEC.md`

Deux blocs seulement (extraits abrégés) :

```
@@ -427 +427 @@
[-jamais et-]
{+lui-même vers `main`, avec un distant, que trois commits dédiés : les sorties hebdomadaires de `rapports/sel…
[-touche-]
{+pousse+}
{+le commit d'une étape agent, que l'agent pousse lui-même (D129(4)), ni le commit non validé d'une autre étap…
{+`raw/x-cout.jsonl`, puis, en fin de chaîne (`:1334-1339`, `scripts/deltalib/capteur_x.py:325-348`), supprime…
[-(D72).-]
{+pendant la chaîne sont celles des agents des étapes).+}
@@ -493,0 +494 @@
{+| D137 | Masquage d'après étape poussé avant `valider.py` (07/12/2026, décision du superviseur du 07/12/2026…
```

Dans la ligne 427, tout changement tombe dans la fin de phrase « l'orchestrateur ne pousse jamais et ne touche jamais à
`raw/` (D72). » ; la ligne 494 est D137. Aucune autre phrase de D70 ni aucune autre décision ne change. `REGLES.md` et
`CONTEXTE.md` ne changent pas.

## 3. Cohérence

- Début de D70 (« l'orchestrateur publie sous le même verrou les seules sorties hebdomadaires déjà présentes dans
  `rapports/selection/` ») et nouvelle clause : la seconde nomme ce push (« ci-dessus ») au lieu de le nier.
- Début de D70 (« avant le capteur X et les étapes ») et clause `raw/` : le capteur X y est décrit, sans contradiction.
- `git grep -n "ne pousse jamais" SPEC.md REGLES.md CLAUDE.md` sur la tête : une seule occurrence, `SPEC.md:427`, dans
  la nouvelle clause (« il ne pousse jamais le commit d'une étape agent […] ni le commit non validé d'une autre étape ») :
  juste, l'arrêt en code 15 (`orchestrateur.py:1255-1257`) l'assure et aucun des trois push ne porte un commit d'étape.
- Signalé, hors de portée (aucune autre décision modifiée) : D83 (`SPEC.md:440`) dit encore « contrôles de
  l'orchestrateur (126, intégrité de `.git/hooks` et `.git/config`, verrou, délais, aucun push, […]) inchangés ». Cette
  liste décrit l'état du 06/10/2026 ; elle n'est pas couverte par le motif demandé.

## 4. Contrôles

- `git diff --name-only cfb70ad..HEAD` : `.gitignore`, `SPEC.md`, `rapports/spec-d70-push-0712.md`.
- `git diff --check cfb70ad..HEAD` : vert.
- Ajouts : aucun chemin personnel, adresse, courriel, nom d'hôte, numéro de registre ni numéro de mission ; seulement
  des Dnn, des chemins du dépôt et des hash courts. L'origine de D137 est écrite « décision du superviseur du
  07/12/2026 », sans numéro de registre. Le contrôle ligne à ligne relève un numéro de mission dans `SPEC.md:427` : il
  figure déjà à la base, dans une autre phrase de D70 (passage sur le code 131) que la mission ne touche pas ; le diff
  mot à mot montre qu'il n'est pas ajouté.

## Pourquoi ce n'est pas une rustine

L'écart était dans le texte de D70 (`SPEC.md:427`), qui niait des push et des écritures sous `raw/` que le code fait
(`selection_auto.py:106`/`:124`, `capteur_x.py:314`, `orchestrateur.py:1088`, `:1320`, `:1321`, `:1338`) ; les deux
clauses sont réécrites d'après cet inventaire, sans toucher au code, le push de masquage reçoit la décision explicite du
superviseur (D137) et le reste sans décision est écrit tel quel, « sans décision de SPEC à ce jour ».
