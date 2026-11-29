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
