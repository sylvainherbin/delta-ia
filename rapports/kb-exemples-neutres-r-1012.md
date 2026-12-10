# Chemins d’exemple dans la base de référence

- Date et heure `2026-12-10_1524 CET`
- Agent Codex
- Base `4a1c6ed8`
- Commit de livraison indiqué dans la ligne `FIN` de la passation
- `contexte_empreinte` de `CONTEXTE.md` calculée par `sha1sum` : `f31885a4b115df67c61b82e0b5344f4125f03f7e`

## Compte et quotas

Relevé de 15 h 33 CET dans `rapports/usage.json` du dépôt principal. Claude 5 h, mesure et remise à zéro inconnues. Claude semaine, 61 %, et Claude Fable semaine, 67 %, avec remise à zéro le 13/12 à 17 h 00 CET. ChatGPT semaine, 6 %, avec remise à zéro le 17/12 à 08 h 27 CET.

## Causes et corrections

**Pourquoi ce n'est pas une rustine**

1. T6 injectait le chemin dans `exemple`, classé hors de la génération commune par `scripts/deltalib/couches/classement.py:55` et écarté de l’export dans `scripts/deltalib/couches/projection.py:171-194`. Le témoin s’arrêtait à sa recherche de ligne. `tests/test_couches_l2.py:288-301` injecte maintenant dans `usage`, classé commun à `classement.py:49`. Après l’import normal, le témoin exige le refus nommé par `scripts/deltalib/couches/publication.py:77-80`, puis vérifie la liste des fichiers et l’index. Une seconde génération portant l’exemple neutralisé doit être publiée.
2. À `scripts/deltalib/kb/catalogue.py:515` sur la base, la comparaison confrontait l’usage publié, masqué à l’écriture à la ligne 110, et l’usage brut extrait. Une lecture identique suffisait à remettre « Hook CwdChanged » à commenter. Le premier commit a aligné la comparaison de l’usage sur le masquage aux lignes 516-519 de `44a38d32`. La relecture c1 a retrouvé le même défaut sur `description_source` à la ligne 525 de cette révision.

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

`python3 -I -m py_compile` passe sur les quatre fichiers Python touchés au premier tour. `git diff --check` passe. Le contrôle des lignes ajoutées couvre les chemins de dossier personnel, les adresses IP, les courriels et les identifiants locaux ou de mission. Zéro ajout correspondant, avec le chemin du témoin construit à partir d’un nom d’exemple de la documentation.

## Tour c1

- Date et heure `2026-12-10_1537 CET`
- Révision relue `44a38d32`, parent direct du commit indiqué dans la dernière ligne `FIN`

**Pourquoi ce n'est pas une rustine**

Pour chaque champ masqué comparé à une extraction, `fusionner` juge les deux termes sous la règle d’écriture. Le témoin conserve le compte fictif `exemple` et vérifie que le masquage a bien modifié les deux champs avant le second passage.

L’écriture du catalogue utilise `scripts/deltalib/kb/catalogue.py:104-110`. `scripts/deltalib/identifiants.py:554-564` applique `masquer_valeur` à la copie sérialisée. La base du catalogue est servie sous `docs/` par `scripts/deltalib/kb/catalogue.py:45-46` et `scripts/deltalib/identifiants.py:454-470`.

| Champ ou comparaison | Traitement |
|---|---|
| `usage`, `description_source` | `scripts/deltalib/kb/catalogue.py:500-504,530-543` applique la même comparaison `differe` avec `servi=True`. Les valeurs précédentes restent disponibles pour l’historique d’un changement réel. |
| `id` | `scripts/deltalib/kb/catalogue.py:506-522,553-554` rapproche et suit les fiches par la forme publiée des deux identifiants. Le dictionnaire, la fiche et les listes de modifications utilisent cette clé. |
| `origine` | `scripts/deltalib/kb/catalogue.py:510-511,553-564` juge l’origine enregistrée et les ensembles de sources extraites ou désactivées sous le même masquage. |
| `sources[].url`, `impact_equipe.url` | `scripts/deltalib/kb/catalogue.py:545-546,565-568` emploie `differe` pour filtrer les doublons d’URL et vérifier la présence de la source citée par l’impact. |
| `retiree`, `commentee`, `sources[].officielle` | Les états sont des booléens conservés par `scripts/deltalib/identifiants.py:415,432-433`. Les transitions et la vérification d’impact les lisent à `scripts/deltalib/kb/catalogue.py:524-528,534-548,553-568`. Le drapeau de la source principale est affecté à la ligne 545. |
| `nom`, `groupe`, `usage_nature`, `sources[].libelle` | `scripts/deltalib/kb/catalogue.py:544-547` les remplace à partir de la source. Pour dater la catégorie, les lignes 59-83 comparent l’ancienne publication à la nouvelle copie déjà masquée aux lignes 104-107. Les autres champs communs, dont `id`, `categorie`, `produit`, `gabarit` et `systemes`, suivent cette même comparaison, selon `scripts/deltalib/couches/classement.py:46-50`. |

`_dedoublonner` compare deux extractions avant lecture du catalogue publié (`scripts/deltalib/kb/catalogue.py:226,229-243,630-633`). `recommande` lit le verdict de la fiche existante pour conserver la provenance et l’historique quand la documentation change (`scripts/deltalib/kb/catalogue.py:484-492,529,848-850`).

T7 vérifie les valeurs publiées, les deux listes de modifications vides, l’absence de la fiche dans `a_commenter` et la persistance du commentaire et de l’historique (`tests/test_kb.py:419-445`). Le témoin à `tests/test_kb.py:263-287` couvre le rapprochement par identifiant, les retraits par origine, la déduplication d’URL et la conservation de l’impact après relecture du catalogue.

### Prédictions transmises avant application des patches

| Révision ou mutant | Résultat attendu de T7 |
|---|---|
| `4a1c6ed8` avec le témoin de la livraison | FAIL sur `usage_modifie`, 0 ERROR |
| `44a38d32` avec le témoin de la livraison | FAIL sur `description_source_modifiee`, 0 ERROR. La relecture c1 a constaté l’échec du témoin précédent sur `a_commenter`. |
| Commit de livraison | PASS |
| `kenr5` | FAIL sur `usage_modifie`, 0 ERROR |
| `kenr6`, comparaison brute de la description | FAIL sur `description_source_modifiee`, 0 ERROR |

Le fichier original `mutants/kenr5.patch` reste inchangé et s’applique à `44a38d32`. `mutants/c1/kenr5.patch` porte la même mutation sur le comparateur partagé du tour c1. Sur la livraison, `git apply --check` passe pour ce recalage, pour `kenr6.patch` et pour `ken1.patch` à `ken4.patch`. Pour les deux révisions historiques, le banc reprend `tests/test_kb.py` de la livraison et sélectionne `test_t7_usage_d_exemple_neutralise_ne_remet_pas_la_fiche_a_commenter`.

Le brief réserve l’exécution des témoins, des mutants et des CI `tests.yml` et `pages.yml` au banc du chef. La compilation isolée de `catalogue.py` et `test_kb.py`, `git diff --check` et `python3 -I scripts/valider.py --publication docs/commun/v1` passent. `valider.py --kb` valide les 1 194 fiches Claude et 774 fiches OpenAI, avec quatre avertissements de révision documentaire côté Claude. Le contrôle des lignes ajoutées relève zéro identifiant privé.
