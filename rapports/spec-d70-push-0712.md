# spec-d70-push-0712 — D70 : les clauses « ne pousse jamais » et « ne touche jamais à `raw/` » remplacées par l'inventaire, D72 amendée, D137 et D138 ajoutées

- Date : 2026-12-07, 08 h 52, mis à jour à 08 h 55 pour l'avenant 1, à 08 h 57 pour l'avenant 2, à 09 h 07 pour c1 et à 09 h 10 pour c2 (heures lues par `date`).
- Agent : Claude Code (Opus 5.5), développeur de la mission, piloté par chef-ia.
- Base : `cfb70ad`. Branche : `dev/spec-d70-push-0712`.
- Commits : `3453d18` (clause push, première version du rapport), `0418dcb` (avenant 1 : D137, clause `raw/`),
  `3c86cd3` (avenant 2 : D138, D72, renvois de D70), `c6373a8` (c1), puis le commit c2 (corrections après seconde
  lecture), dont le hash figure dans la ligne FIN. Aucun amend.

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
| 2 | `scripts/deltalib/capteur_x.py:314` | `scripts/orchestrateur.py:1330` (`releve_x`, appelé à `:1352`), après un relevé réussi de `scripts/capteur_x.py` (`:1321`) | commit dédié `delta(x): AAAA-MM-JJ — <n> identifiants`, créé par `commit-tree` sur un index temporaire, du seul `docs/data/actu/x-ids.json` (au plus 30 identifiants numériques, re-sérialisés), poussé vers `refs/heads/main` avant le fast-forward local ; pas de `valider.py` | `.git/delta-passage.lock` (chaîne) | clé `chaine.capteur_x` présente (`scripts/orchestrateur.toml:21`) ; arbre propre, sur `main`, `HEAD` égal à `origin/main` ; push seulement avec un distant (`capteur_x.py:297`) ; échec non bloquant | à la base, **aucune décision de SPEC** (D70 nomme seulement « le capteur X » ; la docstring de `orchestrateur.py:1310` cite des « décisions du 22/10/2026 » absentes de SPEC) ; désormais **D138** (avenant 2) ; push entré par `2b9f762` (23/10/2026), capteur par `3f08baa` |
| 3 | `scripts/orchestrateur.py:1088` | `masquer_passage` (`:1066`), appelé à `:1287` après chaque étape agent réussie (code 0, hors supervision) | commit `delta(<étape>): masquage identifiants-locaux — <n> fichier(s)` des seuls fichiers de l'étape sous `docs/data/` que `masquer_identifiants.masquer_chemins` a changés ; `HEAD` vers `refs/heads/main` | `.git/delta-passage.lock` (chaîne) | étape en code 0 et sans commit en avance (`:1255`) ; un fichier masqué ; distant activé (`self.distant`) et `git remote` non vide ; **le push précède la relance de `valider.py` (`:1296`)**, dont un échec donne ensuite 131 « déjà poussé » | à la base, **aucune décision de SPEC** (ni « masquage » ni `identifiants-locaux` dans SPEC) ; désormais **D137** (avenant 1) ; entré par `72ed0b4` (04/12/2026) |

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

### Push sans décision de SPEC au départ : analyse, puis décisions (avenants 1 et 2)

- (a) Masquage, `orchestrateur.py:1088`, aucune décision de SPEC au départ, entré par `72ed0b4`. Le commit est poussé
  par l'appel de `:1287`, avant la relance de `valider.py` à `:1296` ; si elle échoue, l'étape passe en 131 et le
  commit reste sur `main` (« déjà poussé », `:1297`). Contraire, à la lettre, à REGLES §6 (« Ne pas pousser si
  `scripts/valider.py` échoue ») et au critère d'arrêt de D70 (« un seul push non validé »).
  **Décision du superviseur : admis.** Fondement écrit par la nouvelle décision D137 (texte en §2).
- (b) Identifiants X, `capteur_x.py:314`, aucune décision de SPEC, entré par `2b9f762`. Publication dédiée d'un seul
  fichier dont le format est contrôlé par `publier_ids` (identifiants numériques triés, 30 au plus, deux champs
  re-sérialisés), sans `valider.py`. Avenant 1 : aucune légitimation, « sans décision de SPEC à ce jour ». **Avenant 2 :
  la source est retrouvée, ce sont des décisions de Sylvain des 22 et 23/10/2026 ; elles sont écrites en D138**, et D70
  y renvoie. La mention « sans décision de SPEC » ne reste nulle part pour le capteur X.

## 2. Les deux clauses de D70 (`SPEC.md:427`), D72 (`SPEC.md:429`), D137 (`SPEC.md:494`) et D138 (`SPEC.md:495`)

### Ancien texte (fin de phrase de D70, base `cfb70ad`)

> sinon la chaîne s'arrête ; l'orchestrateur ne pousse jamais et ne touche jamais à `raw/` (D72).

### Nouveau texte

> sinon la chaîne s'arrête ; l'orchestrateur ne pousse lui-même vers `main`, avec un distant, que trois commits dédiés :
> les sorties hebdomadaires de `rapports/selection/` ci-dessus, par `scripts/selection_auto.py` après `valider.py`
> (D125) ; les seuls identifiants de la liste X (`delta(x):`, le seul fichier `docs/data/actu/x-ids.json`, sans
> relance de `valider.py`) (D138) ; le masquage des identifiants dans les fichiers
> `docs/data/` d'une étape réussie (`delta(<étape>): masquage`), poussé avant la relance de `valider.py` (D137) ; il ne
> pousse jamais le commit d'une étape agent, que l'agent pousse lui-même (D129(4)), ni le commit non validé d'une autre
> étape (code 15). Sous `raw/`, pour le capteur X (D138), l'orchestrateur supprime
> `raw/x-ids.json` avant le relevé (`scripts/orchestrateur.py:1320`), lance `scripts/capteur_x.py` (`:1321`), qui écrit
> `raw/x-liste.json` et `raw/x-ids.json` et ajoute une ligne à `raw/x-cout.jsonl`, puis, en fin de chaîne
> (`:1334-1339`, `scripts/deltalib/capteur_x.py:325-348`), supprime `raw/x-liste.json` et vide le texte des posts X dans
> `raw/*-nouveautes.json` et dans l'historique du brut `raw/historique/` (D72) ; il n'y écrit ni n'y supprime rien
> d'autre (les autres écritures de `raw/` pendant la chaîne sont celles des agents des étapes).

Clause push : les trois push de l'inventaire, chacun décrit par son fait et son fondement (D125, D138, D137). Clause `raw/` : l'affirmation « ne touche jamais » est retirée ; restent les accès prouvés du capteur X et la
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

### D72 : exception nommée et bornée (avenant 2)

Fin de D72, ancien texte :

> `raw/` étant ignoré, `raw/historique/` l'est aussi et la garde (code 13) ne le voit pas | §4, §6, `scripts/fetch.py` |

Nouveau texte :

> `raw/` étant ignoré, `raw/historique/` l'est aussi et la garde (code 13) ne le voit pas ; exception (D138) : le texte
> des posts X ne se conserve pas, ni dans les bruts du jour ni dans `raw/historique/` ; leurs seuls identifiants publics
> restent | §4, §6, `scripts/fetch.py` |

Rien d'autre ne change dans D72 : l'historique garde « jamais d'écrasement », « jamais de suppression » pour tout autre
contenu.

### D138 (ligne ajoutée après D137)

> | D138 | Capteur de la liste X (22 et 23/10/2026, décisions de Sylvain des 22 et 23/10/2026). (1) « ORQYRA peut récupérer les publications X pour les analyser en interne » : un capteur interne relève la liste par l'API X avant la première étape de la chaîne (`scripts/capteur_x.py`, entré par `3f08baa`). (2) « les textes originaux des posts ne sont pas archivés durablement » : en fin de chaîne, la purge supprime le brut du capteur et vide le texte des posts X dans les bruts du jour et dans `raw/historique/` (`scripts/orchestrateur.py:1334-1339` → `scripts/deltalib/capteur_x.py:325-348`). (3) Les vrais tweets de la liste s'affichent dans l'onglet Actu IA de Delta-IA (23/10/2026), ce qui « remplace […] la règle « texte non archivé durablement » pour l'affichage » : la chaîne en publie les seuls identifiants, au plus 30 et sans texte, par commit dédié avant les étapes (`scripts/deltalib/capteur_x.py:263-314`, entré par `2b9f762`). | D70, D72 |

Seuls les mots du registre donnés par l'avenant 2 sont cités entre guillemets ; le reste décrit le code (`3f08baa`,
`2b9f762`, purge, publication). Aucune adresse ni aucun identifiant de la liste X, aucun numéro de registre.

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

Références corrigées d'après le code de la base (avenant 1, et avenant 2 pour la purge) : la mention « déjà poussé » est à
`orchestrateur.py:1297` (et non `:1295`, qui est une ligne `else:`), et `purger` couvre `capteur_x.py:325-348` (et non
`:325-340`, où s'arrête la boucle avant la réécriture des fichiers ; D138 cite donc `:325-348`). La docstring de `masquer_passage` est `:1066-1075`.

### Phrase de REGLES §6 visée (REGLES.md reste en lecture seule ; le superviseur décidera)

`REGLES.md:57` : « Ne pas pousser si `scripts/valider.py` échoue. » Le push de masquage de D137 précède la relance de
`valider.py` : cette phrase devra renvoyer à D137.

### `git diff --word-diff -U0 cfb70ad -- SPEC.md`

Trois blocs seulement (extraits abrégés) :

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
@@ -429 +429 @@
{+; exception (D138) : le texte des posts X ne se conserve pas, ni dans les bruts du jour ni dans `raw/historique/` ; leurs seuls identifiants publics…
@@ -493,0 +494,2 @@
{+| D137 | Masquage d'après étape poussé avant `valider.py` (07/12/2026, décision du superviseur du 07/12/2026…
{+| D138 | Capteur de la liste X (22 et 23/10/2026, décisions de Sylvain des 22 et 23/10/2026). (1) « ORQYRA peut…
```

Dans la ligne 427, tout changement tombe dans la fin de phrase « l'orchestrateur ne pousse jamais et ne touche jamais à
`raw/` (D72). » ; la ligne 429 (D72) ne reçoit que l'exception ajoutée en fin de texte ; les lignes 494 et 495 sont
D137 et D138. Aucune autre phrase de D70 ou de D72 ni aucune autre décision ne change. `REGLES.md` et
`CONTEXTE.md` ne changent pas.

## 3. Cohérence

- Début de D70 (« l'orchestrateur publie sous le même verrou les seules sorties hebdomadaires déjà présentes dans
  `rapports/selection/` ») et nouvelle clause : la seconde nomme ce push (« ci-dessus ») au lieu de le nier.
- Début de D70 (« avant le capteur X et les étapes ») et clause `raw/` : le capteur X y est décrit, sans contradiction.
- D72 et D138 : « jamais de suppression » de D72 reste vrai hors du texte des posts X ; la purge de `raw/historique/`
  par le capteur X est l'exception nommée, et D138 la fonde.
- `git grep -n "sans décision de SPEC" SPEC.md` sur la tête : vide.
- `git grep -n "ne pousse jamais" SPEC.md REGLES.md CLAUDE.md` sur la tête : une seule occurrence, `SPEC.md:427`, dans
  la nouvelle clause (« il ne pousse jamais le commit d'une étape agent […] ni le commit non validé d'une autre étape ») :
  juste, l'arrêt en code 15 (`orchestrateur.py:1255-1257`) l'assure et aucun des trois push ne porte un commit d'étape.
- Signalé, hors de portée (aucune autre décision modifiée) : D83 (`SPEC.md:440`) dit encore « contrôles de
  l'orchestrateur (126, intégrité de `.git/hooks` et `.git/config`, verrou, délais, aucun push, […]) inchangés ». Cette
  liste décrit l'état du 06/10/2026 ; elle n'est pas couverte par le motif demandé.

## 4. Contrôles

- `git diff --name-only cfb70ad..HEAD` : `.gitignore`, `SPEC.md`, `rapports/spec-d70-push-0712.md`.
- `git diff --check cfb70ad..HEAD` : vert.
- Ajouts : aucun chemin personnel, adresse, courriel, nom d'hôte, identifiant ou adresse de la liste X, numéro de
  registre ni numéro de mission ; seulement des Dnn, des chemins du dépôt et des hash courts. Les origines sont écrites
  « décision du superviseur du 07/12/2026 » (D137) et « décisions de Sylvain des 22 et 23/10/2026 » (D138). Le motif
  « registre » ne relève qu'« enregistre », dans une phrase de D70 déjà présente à la base. Le contrôle ligne à ligne relève un numéro de mission dans `SPEC.md:427` : il
  figure déjà à la base, dans une autre phrase de D70 (passage sur le code 131) que la mission ne touche pas ; le diff
  mot à mot montre qu'il n'est pas ajouté.

## c1 — corrections après lecture (texte seulement)

Chaque référence a été relue sur le code de la base (`git diff --quiet cfb70ad HEAD -- scripts` : inchangé).
Ancien et nouveau texte de chaque passage touché :

### Point 1, D70 : les push de la chaîne (`SPEC.md:427`, D70)

Ancien :

> que trois commits dédiés : les sorties hebdomadaires de `rapports/selection/` ci-dessus, par `scripts/selection_auto.py` après `valider.py` (D125) ; les seuls identifiants de la liste X (`delta(x):`, le seul fichier `docs/data/actu/x-ids.json`, sans relance de `valider.py`) (D138) ; le masquage des identifiants dans les fichiers `docs/data/` d'une étape réussie (`delta(<étape>): masquage`), poussé avant la relance de `valider.py` (D137) ;

Nouveau :

> que trois familles de commits dédiés : les sorties hebdomadaires de `rapports/selection/` ci-dessus, par `scripts/selection_auto.py` après `valider.py`, y compris la reprise d'un commit de sélection local dont le push avait échoué (`scripts/selection_auto.py:98-124`, D125) ; un commit dédié des seuls identifiants de la liste X (`delta(x):`, le seul fichier `docs/data/actu/x-ids.json`, sans relance de `valider.py`) (D138) ; le masquage des identifiants dans les fichiers `docs/data/` d'une étape réussie (`delta(<étape>): masquage`), au plus un commit par étape éligible et aucun si le masquage ne change rien (`scripts/orchestrateur.py:1083-1090`, `:1286-1289`), poussé avant la relance de `valider.py` (D137) ;

### Point 2, D70 : la clause `raw/` (`SPEC.md:427`, D70)

Ancien :

> puis, en fin de chaîne (`:1334-1339`, `scripts/deltalib/capteur_x.py:325-348`), supprime `raw/x-liste.json` et vide le texte des posts X dans `raw/*-nouveautes.json` et dans l'historique du brut `raw/historique/` (D72) ; il n'y écrit ni n'y supprime rien d'autre (les autres écritures de `raw/` pendant la chaîne sont celles des agents des étapes).

Nouveau :

> puis, en fin de chaîne (`:1334-1340`, `scripts/deltalib/capteur_x.py:325-348`), supprime `raw/x-liste.json` et vide les champs `contenu` et `empreinte` des éléments de source `x-liste-*` dans `raw/*-nouveautes.json` et dans l'historique du brut `raw/historique/` (`scripts/deltalib/capteur_x.py:341-346`, D72) ; aucune autre sortie durable sous `raw/` dans le périmètre de la chaîne : les fichiers temporaires `.json.tmp` du capteur sont écrits puis renommés en place, celui des identifiants retiré en cas d'échec ; à ce jour (07/12/2026), celui de `raw/x-liste.json` reste si son renommage échoue (`scripts/deltalib/capteur_x.py:224-239`) (les autres écritures de `raw/` pendant la chaîne sont celles des agents des étapes).

### Point 4, D72 : l'exception, règle et effet réel séparés (`SPEC.md:429`, D72)

Ancien :

> exception (D138) : le texte des posts X ne se conserve pas, ni dans les bruts du jour ni dans `raw/historique/` ; leurs seuls identifiants publics restent |

Nouveau :

> exception (D138) : le texte des posts X n'est pas archivé durablement ; en fin de chaîne, la purge vide les champs `contenu` et `empreinte` des éléments de source `x-liste-*` des bruts du jour et de `raw/historique/` et garde leurs autres métadonnées, et la projection publique `docs/data/actu/x-ids.json` ne porte que les identifiants (30 au plus) et l'horodatage `maj` (`scripts/deltalib/capteur_x.py:211-215`) |

### Point 3, D137 phrase (1) : les conditions (`SPEC.md:494`, D137)

Ancien :

> la chaîne masque les identifiants des fichiers `docs/data/` de l'étape, commite les seuls fichiers changés (`delta(<étape>): masquage identifiants-locaux — <n> fichier(s)`) et pousse ce commit vers `main` avec un distant, avant la relance de `valider.py` (`scripts/orchestrateur.py:1066-1094`, push à `:1088`, appel à `:1286-1289`, entré par `72ed0b4`).

Nouveau :

> la chaîne masque les identifiants des fichiers `docs/data/` de l'étape ; si le masquage change des fichiers, elle commite ces seuls fichiers (`delta(<étape>): masquage identifiants-locaux — <n> fichier(s)`) et pousse ce commit vers `main` avec un distant, sinon elle ne commite rien (`scripts/orchestrateur.py:1066-1094`, push à `:1088`, appel à `:1286-1289`, entré par `72ed0b4`) ; elle relance ensuite `valider.py` seulement si l'étape le prévoit (`controles_valider`, `:942-944`, `:1291`).

### Point 3, D137 phrase (3) : 131 et 126 (`SPEC.md:494`, D137)

Ancien :

> (3) Si `valider.py` échoue ensuite, l'étape prend le code 131 : le cas est signalé et rien n'est rétabli. |

Nouveau :

> (3) Seul un `valider.py` exécuté qui échoue ensuite donne le code 131 (`:1296-1298`) : le cas est signalé et rien n'est rétabli ; un échec du masquage lui-même (y compris de son `git add`, `commit` ou `push`) ou du contrôle du binaire de `valider.py` arrête la chaîne avec le code d'état 126 (`:1287-1289`, `:1292-1294`, `:117`). |

### Point 4, D138 phrase (2) : la purge réelle et ses limites, datées (`SPEC.md:495`, D138)

Ancien :

> en fin de chaîne, la purge supprime le brut du capteur et vide le texte des posts X dans les bruts du jour et dans `raw/historique/` (`scripts/orchestrateur.py:1334-1339` → `scripts/deltalib/capteur_x.py:325-348`).

Nouveau :

> en fin de chaîne, la purge supprime `raw/x-liste.json` et vide les champs `contenu` et `empreinte` des éléments de source `x-liste-*` dans les bruts du jour et dans `raw/historique/`, en gardant leurs autres métadonnées (`scripts/orchestrateur.py:1334-1340` → `scripts/deltalib/capteur_x.py:325-348`) ; à ce jour (07/12/2026), un brut illisible n'est pas purgé (`scripts/deltalib/capteur_x.py:336-339`), et un échec de la purge, journalisé (`capteur-x-purge`, code 1), n'arrête pas la chaîne ni ne la fait échouer (`scripts/orchestrateur.py:1334-1340`, `:1363-1374`).

### Point 4, D138 phrase (3) : la projection publique (`SPEC.md:495`, D138)

Ancien :

> la chaîne en publie les seuls identifiants, au plus 30 et sans texte, par commit dédié avant les étapes (`scripts/deltalib/capteur_x.py:263-314`, entré par `2b9f762`).

Nouveau :

> la chaîne en publie les seuls identifiants, au plus 30, avec l'horodatage `maj` et sans texte (`scripts/deltalib/capteur_x.py:211-215`), par commit dédié avant les étapes (`:263-314`, entré par `2b9f762`).

Faits relevés au code, au-delà du texte de c1 :
- le code d'état vaut 126 (`scripts/orchestrateur.py:117`, `CODE_ETAT`) ; un échec du `git add`, du `commit` ou du
  `push` du masquage passe aussi par ce code (`:1089-1093`, retour de `masquer_passage`, puis `:1288-1289`) ;
- la purge couvre `scripts/orchestrateur.py:1334-1340` (la ligne `:1340` porte le journal `capteur-x-purge`) :
  les renvois `:1334-1339` de D70 et D138 deviennent `:1334-1340` ;
- les temporaires du capteur ne sont pas tous nettoyés : celui des identifiants est retiré dans un `finally`
  (`scripts/deltalib/capteur_x.py:225-229`), celui de `raw/x-liste.json` reste si son renommage échoue (`:237-239`).
  Écrit comme un fait daté (07/12/2026), comme les deux limites de la purge (précision du superviseur), sans
  correction : le code est hors de portée.
- la purge ne vide que les éléments dont `contenu` est non vide (`scripts/deltalib/capteur_x.py:342`).

Diff de `SPEC.md` du commit c1 (`git diff -U0`) : trois blocs, lignes 427 (D70), 429 (D72) et 494-495 (D137, D138),
rien d'autre ; `git diff --check` vert ; aucun « admis » ni « par choix » ajouté.

## c2 — corrections après seconde lecture (texte seulement)

Références relues au code de la base (scripts inchangés depuis `cfb70ad`).

### Point 1, D70 : la reprise de la sélection n'est pas une voie de la chaîne (`SPEC.md:427`)

La chaîne n'appelle `selection_auto.publier` que si l'arbre porte des changements (`scripts/orchestrateur.py:796-797`,
retour anticipé sans changement ; `:795` est le retour sur exception), tous sorties de sélection (`:798-799`). La
reprise d'un commit en avance exige au contraire qu'aucune sortie ne soit modifiée (`scripts/selection_auto.py:96-106`,
condition `or modifies` à `:102`, `RuntimeError` à `:103`) : appelée par la chaîne, elle lèverait. Elle ne pousse que
quand `selection_auto.py` tourne seul (`executer`, `:128-141`, minuteur `deploy/systemd/delta-ia-selection.service:26`
ou appel manuel). La ligne 1 de l'inventaire (§1) cite donc à tort `:106` comme push joignable depuis la chaîne : seul
`:124` l'est.

Ancien :

> les sorties hebdomadaires de `rapports/selection/` ci-dessus, par `scripts/selection_auto.py` après `valider.py`, y
> compris la reprise d'un commit de sélection local dont le push avait échoué (`scripts/selection_auto.py:98-124`, D125) ;

Nouveau :

> les sorties hebdomadaires de `rapports/selection/` ci-dessus, par `scripts/selection_auto.py` après `valider.py` (D125) ;

### Point 2, D137 phrase (3) : ce qui donne 131 (`SPEC.md:494`)

Après le contrôle préalable du binaire (`scripts/orchestrateur.py:1292-1294`), `verifier_arbre` rend en échec de
validation un code non nul, un délai dépassé (`CODE_DELAI`) et un lancement impossible (`OSError`, `CODE_BINAIRE`)
(`:953-965`) ; l'appelant donne alors 131 (`:1295-1298`).

Ancien :

> (3) Seul un `valider.py` exécuté qui échoue ensuite donne le code 131 (`:1296-1298`) :

Nouveau :

> (3) Après passage du contrôle préalable du binaire, tout échec de la tentative de validation (code non nul, délai
> dépassé ou lancement impossible) donne le code 131 (`:953-965`, `:1295-1298`) :

Le reste de la phrase (126 pour un échec du masquage ou du contrôle préalable) ne change pas.

Diff de `SPEC.md` du commit c2 : deux blocs, lignes 427 (D70) et 494 (D137) ; depuis la base, toujours les seules
lignes 427, 429, 494 et 495 ; `git diff --check` vert.

## Pourquoi ce n'est pas une rustine

L'écart était dans le texte de D70 (`SPEC.md:427`), qui niait des push et des écritures sous `raw/` que le code fait
(`selection_auto.py:106`/`:124`, `capteur_x.py:314`, `orchestrateur.py:1088`, `:1320`, `:1321`, `:1338`) ; les deux
clauses sont réécrites d'après cet inventaire, sans toucher au code, le push de masquage reçoit la décision explicite du
superviseur (D137), et le capteur X reçoit par écrit les décisions de Sylvain retrouvées (D138), avec l'exception
nommée dans D72, au lieu d'une affirmation contraire au code.
