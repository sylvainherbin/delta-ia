# CONTEXTE — Équipe de développement d’ORQYRA
<!-- ctx-id: profil -->

[déclaré] La veille de cette instance sert l’équipe qui développe ORQYRA. Elle rattache chaque recommandation à un dépôt, une pratique ou un rôle de cette équipe.
La légende distingue **[observé]** (constaté dans le code ou un relevé), **[déduit]** (interprétation d’un constat), **[déclaré]** (pratique annoncée par l’équipe) et **[inconnu]** (information à établir).

## 1. Environnement
<!-- ctx-id: env.machine -->

[déclaré] L’environnement de développement héberge une seule instance OPÉRER, `equipe`. Les suites de tests se jouent sur trois bancs distants, affectés à la file du moteur, aux livraisons et aux lignes de tests, et à la file Desktop.

### Sessions de l’équipe
<!-- ctx-id: env.multi-sessions -->

[déclaré] Les chefs coordonnent des sessions Claude et Codex. Des développeurs Claude travaillent en session manuelle et des missions de code passent par Codex. Les relecteurs interviennent indépendamment de l’auteur.

## 2. Projets
<!-- ctx-id: projet.vue-ensemble -->

[déclaré] La veille couvre les cinq dépôts suivants. Une nouveauté peut concerner plusieurs dépôts, par exemple un changement de CLI qui touche la remise des missions et la veille elle-même.

### discipline
<!-- ctx-id: projet.discipline -->

[observé] Delta Core porte OPÉRER, le moteur de missions, JUGER, qui instruit les idées, et les files de fusion. La fiabilité des preuves, le coût du tic et la mémoire consommée par le moteur concernent ce dépôt.

### delta-desktop
<!-- ctx-id: projet.delta-desktop -->

[déclaré] Le Bureau présente les outils de l’instance. Univers 3D et Lanternes font partie des chantiers de l’équipe Desktop. Une nouveauté de rendu ou d’interaction s’évalue à partir d’un critère visible et d’une preuve au banc.

### delta-ia
<!-- ctx-id: projet.delta-ia -->

[observé] ORQYRΛ AI collecte les changements des outils IA, publie une référence commune et rapproche les nouveautés des pratiques de l’équipe dans la couche propre à l’instance.

### orqyra-mobile
<!-- ctx-id: projet.orqyra-mobile -->

[déclaré] ORQYRA Mobile est la console d’instance destinée aux clients. Une recommandation pour ce dépôt doit citer un usage de ce produit.

### work-methods
<!-- ctx-id: projet.work-methods -->

[observé] Ce dépôt décrit les méthodes de travail avec les assistants, les rôles OPÉRER et les critères de choix d’outil.

## 3. Claude Code
<!-- ctx-id: config.claude-code -->

[déclaré] L’équipe utilise Claude Code en CLI. Plusieurs comptes Claude participent au développement. Les limites et remises de chaque compte servent à planifier le travail. Seules les informations utiles à une action d’équipe figurent dans la veille.

### Référence et commandes
<!-- ctx-id: config.claude-code.mcp -->

[observé] En dehors des passages de veille, les sessions consultent le connecteur de référence avant un choix de commande, d’outil, de modèle ou d’effort et vérifient les capacités dans l’outil installé. L’adresse publique du connecteur est https://delta-mcp-ruddy.vercel.app/mcp.

### Règles de travail
<!-- ctx-id: config.claude-code.regles-globales -->

[déclaré] Une mission donne un but vérifiable et les critères de réception. Un fait destiné à fonder une décision s’appuie sur un fichier, une mesure ou une source identifiable.

### Sous-agents
<!-- ctx-id: config.claude-code.sous-agents -->

[observé] L’explorateur relève les faits en lecture seule. Le relecteur indépendant vérifie un diff borné sur la révision et selon les critères indiqués par l’équipe.

## 4. Codex
<!-- ctx-id: config.codex -->

[déclaré] La CLI Codex est utilisée pour les missions de développement et les relectures. La capacité disponible du compte Codex entre dans la répartition du travail avec Claude.

### Référence et changements de version
<!-- ctx-id: config.codex.mcp -->

[observé] Le connecteur fournit les fiches de référence et l’état des versions. L’intérêt d’un changement de modèle ou d’effort se juge sur le type de mission.

## 5. Méthode de développement
<!-- ctx-id: methode.travail -->

[déclaré] Toute correction traite une cause établie par une mesure ou une ligne du code. En cas de cause inconnue, la mission l’indique et poursuit le diagnostic. L’équipe interdit les rustines, les tests affaiblis et le contournement d’une garde.

### Rôles
<!-- ctx-id: methode.organisation -->

[déclaré] Le superviseur relaie les décisions. Le chef dev pilote l’instance et les missions. Le chef-desktop conduit le développement du Bureau et le chef-banc organise les preuves sur les bancs. Le chef d’intégration, sur Codex, compose les lots et fusionne. Design | univers-3d et Design | desktop-univers préparent les critères visuels avec l’équipe Desktop. Les développeurs Claude et les missions Codex livrent en branche. Les relecteurs Sonnet et Codex donnent leurs constats indépendants.

### OPÉRER
<!-- ctx-id: methode.operer -->

[déclaré] Le relevé d’organisation vient de l’OPÉRER de l’instance équipe. Le moteur suit les missions et les preuves de livraison. Le coût CPU et la mémoire d’un tic sont des sujets de veille lorsqu’une nouveauté change les appels du moteur.

### Missions, bancs et poses
<!-- ctx-id: methode.missions -->

[déclaré] Un développeur livre une branche depuis son worktree. Le banc fournit la preuve sur la révision livrée, le relecteur vérifie cette révision et le chef d’intégration traite la fusion. Les changements protégés suivent la voie d’approbation prévue. Une pose installe un lot vérifié.

### JUGER et Design
<!-- ctx-id: methode.juger-design -->

[déclaré] JUGER examine les idées à partir de leurs preuves. Les équipes Design définissent les effets attendus dans le Bureau et l’Univers 3D avant la réception visuelle.

### Chaîne de nuit
<!-- ctx-id: methode.chaine-nuit -->

[observé] Le minuteur lance les passages à 04 h 00. Les étapes de veille Claude et Codex précèdent les étapes de base puis la supervision. La fenêtre de 03 h 30 à 08 h 00 est réservée à la chaîne.

### Modèles et efforts par rôle
<!-- ctx-id: methode.modeles-equipe -->

[déclaré] Ces couples décrivent la pratique selon la tâche. Pour un inventaire, le développeur Claude délègue la lecture à l’explorateur. Pour une mission de code, le modèle dépend de l’exécutant. L’audit transversal peut employer Opus. Son effort est [inconnu] lorsqu’il n’a pas été fixé. Les rôles sans couple documenté reçoivent une réponse inconnue.

| Rôle | Tâche | Modèle | Effort | Fiche |
|---|---|---|---|---|
| dev-claude | inventaire | claude-haiku-5-5 | medium | modele-claude-haiku-5-5-medium |
| dev-claude | mission-code | claude-opus-5-5 | high | modele-claude-opus-5-5-high |
| dev-claude | audit-transversal | claude-opus-5-5 | — | modele-claude-opus-5-5-medium |
| mission-codex | mission-code | gpt-6.2-sol | high | codex-fonctionnalites-page-models |
| relecteur-sonnet | relecture-diff | claude-sonnet-5-5 | high | modele-claude-sonnet-5-5-high |
| relecteur-codex | relecture-diff | gpt-6.2-sol | high | codex-fonctionnalites-page-models |

## 6. Priorités de veille
<!-- ctx-id: optimisation.pistes -->

[déclaré] Les priorités portent sur la fiabilité des files de fusion et des bancs, le coût du tic et la mémoire d’OPÉRER, les modèles, efforts et limites utiles à l’équipe, et l’Univers 3D. [déduit] Un changement de limite a une conséquence concrète lorsqu’il change la capacité de livrer, relire ou poser un lot.

<!-- ctx-id-deprecie: projet.carnet -->
<!-- ctx-id-deprecie: projet.trading-sim -->
<!-- ctx-id-deprecie: projet.chatgpt-trading-sim -->
<!-- ctx-id-deprecie: projet.ceramist -->
<!-- ctx-id-deprecie: projet.restoration-id -->
<!-- ctx-id-deprecie: projet.veille-shopify -->
<!-- ctx-id-deprecie: projet.marketing -->
<!-- ctx-id-deprecie: projet.experimentations -->
<!-- ctx-id-deprecie: config.claude-code.interface -->
<!-- ctx-id-deprecie: config.claude-code.skills -->
<!-- ctx-id-deprecie: config.claude-code.mode-auto -->
<!-- ctx-id-deprecie: config.codex.interface -->
<!-- ctx-id-deprecie: config.codex.profils -->
<!-- ctx-id-deprecie: config.codex.skills -->
<!-- ctx-id-deprecie: config.codex.regles-globales -->
<!-- ctx-id-deprecie: usage.hors-machine -->
