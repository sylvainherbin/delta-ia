# Chemins d’exemple dans la base de référence

- Date et heure `2026-12-10_1524 CET`
- Agent Codex
- Base `4a1c6ed8`
- Commit de livraison indiqué dans la ligne `FIN` de la passation
- `contexte_empreinte` de `CONTEXTE.md` calculée par `sha1sum` : `f31885a4b115df67c61b82e0b5344f4125f03f7e`

## Compte et quotas

La mission ne modifie aucun comportement lié aux quotas. Le relevé `rapports/usage.json` est absent du worktree.

## Causes et corrections

**Pourquoi ce n'est pas une rustine**

1. T6 injectait le chemin dans `exemple`, classé hors de la génération commune par `scripts/deltalib/couches/classement.py:55` et écarté de l’export dans `scripts/deltalib/couches/projection.py:171-194`. Le témoin s’arrêtait à sa recherche de ligne. `tests/test_couches_l2.py:288-301` injecte maintenant dans `usage`, classé commun à `classement.py:49`. Après l’import normal, le témoin exige le refus nommé par `scripts/deltalib/couches/publication.py:77-80`, puis vérifie la liste des fichiers et l’index. Une seconde génération portant l’exemple neutralisé doit être publiée.
2. À `scripts/deltalib/kb/catalogue.py:515` sur la base, la comparaison confrontait l’usage publié, masqué à l’écriture à la ligne 110, et l’usage brut extrait. Une lecture identique suffisait à remettre « Hook CwdChanged » à commenter. Les lignes 516-519 comparent les deux termes par la même fonction `identifiants.masquer_valeur` avec `servi=True`. La valeur d’origine est conservée pour l’historique lorsque l’usage change réellement. La comparaison de la description d’origine conserve son comportement. Les gardes et leurs exemptions sont intactes.

T1 et les deux variantes de T3 reçoivent une identité de test injectée à `tests/test_valider_chemins_personnels.py:24-26`. T6 fournit son détecteur aux trois imports. T7 (`tests/test_kb.py:392`) écrit un document de test dans un cache temporaire et fait deux appels à `catalogue.mettre_a_jour`, comme `scripts/fetch.py:238`. La fiche existe sous sa forme neutralisée avant le second appel, qui doit rendre `usage_modifie` vide, garder `commentee` à `True` et conserver l’historique. T2, T4 et T5 sont repris tels quels.

## Parité et données servies

La garde globale applique la parité hors route commune à `scripts/valider.py:590-591`. La publication contrôle les octets avant la copie à `scripts/deltalib/couches/publication.py:69-97`. Les données sources neutralisées et les générations présentes dans `docs/commun/v1/` sont celles de la base.

`python3 -I scripts/valider.py --publication docs/commun/v1` retourne 0 avec la sortie `valider.py : route commune docs/commun/v1 valide`.

Temps 2 : `scripts/valider.py:640`, étendre la parité dans `verifier_route_publiee` après renouvellement des générations active et précédente par la chaîne.

## Mutants et vérifications

| Patch | Mutation | Échec attendu au banc |
|---|---|---|
| `ken1.patch` | Rétablit l’exemption des exemples à l’écriture et restaure les données initiales | T1 sur la parité du masquage, T5 sur les données servies |
| `ken2.patch` | Retire la parité à la publication | T6 sur le refus attendu (`DID NOT RAISE PublicationImpossible`) |
| `ken3.patch` | Remplace le chemin d’exemple par `~` | T1 sur la conservation du nom et du suffixe |
| `ken4.patch` | Retire la parité de la garde des fichiers servis | T3 sur le refus attendu |
| `kenr5.patch` | Rétablit exactement la comparaison brute de la base | T7 sur `usage_modifie` non vide |

Les cinq patches passent `git apply --check` et leurs échecs nommés sont attendus sans `ERROR`. `kenr5` conserve le nouveau témoin et restaure le code de comparaison de la base, pour éprouver le rouge de T7. L’exécution des suites et des mutants est réservée au banc, avec `tests.yml` et `pages.yml` sur la tête.

`python3 -I -m py_compile` passe sur les quatre fichiers Python touchés. `git diff --check` passe. Le contrôle des lignes ajoutées couvre les chemins de dossier personnel, les adresses IP, les courriels et les identifiants locaux ou de mission. Zéro ajout correspondant, avec le chemin du témoin construit à partir d’un nom d’exemple de la documentation.
