---
name: verify
description: Vérification d’une livraison de code pour l’équipe ORQYRA sur la révision exacte soumise au banc distant.
---

# Vérifier une livraison

## Hors champ

Les passages `/delta`, `$delta`, `/delta-kb` et `$delta-kb` suivent leurs propres validateurs sur `docs/data/` et `state/` et consignent les passages dans `rapports/`. Cette skill s’applique aux missions de développement.

## Livraison et preuve au banc

Le développeur livre une branche et sa révision exacte au chef dev. Le chef-banc organise les suites sur le banc distant. Aucun test au K8. De 03 h 30 à 08 h 00, aucun commit de développement. Respecter le verrou de la chaîne.

Sur le banc distant, `.venv/bin/python scripts/verifier.py --cible` sélectionne les tests du diff. Le mode ciblé ne lance jamais la suite complète. La suite complète exécute `pytest -q` puis `valider.py` pour les trois périmètres `claude`, `openai` et `actu`. Le banc exécute aussi les tests du MCP quand la livraison touche ce contrat.

Le lanceur du dépôt peut prendre le verrou commun sous la forme `verrou-tests --depot <racine> --nom delta-ia -- …`. Pour le MCP, la commande correspondante est `verrou-tests --depot mcp -- npm test`. Sous `VERIFY_VERROU_TENU`, le lanceur garde la prise existante. Code 75 signifie que la file est déjà occupée. Le chef-banc reprend selon la file prévue. La CI (D87, D94) n'est pas concernée par ce verrou.

## Relecture et intégration

1. Communiquer la branche et son hash exact. Un échec est analysé sur la révision en cause. Une cause établie est corrigée avant la nouvelle preuve.
2. Le chef dev vérifie que la preuve du banc correspond au hash exact. Si une CI complète la preuve, vérifier aussi `headSha` et le statut sur cette révision.
3. Le relecteur indépendant remet son verdict sur cette même tête. Les changements protégés suivent la voie protégée.
4. Le chef d’intégration vérifie `origin/main` et réalise la fusion en avance rapide (`git merge --ff-only`). Si la base avance et exige une nouvelle tête, produire la preuve sur la nouvelle tête, jamais `--force`. Pas de `git pull --rebase` entre la fusion et le push.

## Preuve par la CI (dépôt public)

Le dépôt delta-ia est public : sa preuve est la CI GitHub (`.github/workflows/tests.yml`), dans cet ordre (CI-PREUVE, D94) : ciblé, push de la branche, CI verte sur le hash exact, contrôle machine, fusion en avance rapide.

1. `.venv/bin/python scripts/verifier.py --cible` sur le banc distant, jamais au K8.
2. Le chef dev pousse la branche : `git push origin <branche>` (`claude/**` ou `operer/**`, les seules branches que la CI suit avec `main`). La CI fait la suite complète et `valider.py` sur le commit poussé.
3. `.venv/bin/python scripts/verifier.py --ci <branche>` : code 0 seulement si un run terminé `success` a pour `headSha` le hash exact de la branche (pas le dernier run). Équivalent manuel : `gh run list --branch <branche> --json conclusion,headSha`.
4. `.venv/bin/python scripts/verifier.py --local` sur le banc : les tests marqués `local` (état réel de la machine, D87), que la CI ne fait pas. Aucun test marqué : succès.
5. Le chef d’intégration fusionne, enchaîné sur `main` : `git fetch origin && git merge --ff-only <branche> && git push origin main`. Le hash poussé est celui qui a la CI verte. Si le fast-forward ou le push est refusé parce que `main` a avancé : `git rebase --abort` si un rebase est en cours, puis rebase de la branche sur `origin/main` sous un nouveau nom (`<branche>-r2`, jamais `--force`) et nouvelle CI verte sur ce hash (étape 3).

**Repli** : sans CI verte exploitable (`--ci` code 1 : aucun run, run en cours ou en échec, `gh` illisible, hash rebasé sans CI), la suite complète redevient exigée sur le banc avant la fusion : `.venv/bin/python scripts/verifier.py`.
