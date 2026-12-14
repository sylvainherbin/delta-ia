# Main rouge du serveur MCP après la génération g-ff30f95bec3ffc29 (14/12/2026)

Base : main 4f7d511e2a491cb66ba6627f1c3621b13569a968. CI de main rouge sur ce commit : 29 échecs `npm test` (mcp) = 1 dans `mcp/test/couches.test.js:85`, 27 dans `mcp/test/local.test.js` (TypeError sur `ELEMENT.identite`, l.66, plus le hook `after`), 1 dans `mcp/test/preuve-p15c.test.js:107` (M76) en cascade, ce test exécutant `local.test.js`.

## 1. Antériorité

- `git log --grep` (identite, generation, commun, index.json, mcp) : rien sur un dernier jour de veille vide. Seul résultat voisin : le mutant `r3c-identite`, sans rapport.
- Rapports `rapports/*commun*` et `rapports/*mcp*` à la base : rien.
- CI : la même cause était déjà rouge le 27/11, sur le commit a8437841 (`tests/test_site_l3.py::test_generation_commune_reelle`, assertion « éléments du jour listés », l.513 : les trois périmètres avaient un dernier jour vide). D'autres échecs pytest la masquaient : l'étape mcp n'était jamais atteinte. Le test n'a pas changé depuis 9048d2a. Les 28/11 et 29/11 étaient rouges pour d'autres causes.
- registre : rien sur un jour vide ni sur la génération commune. Un cas de même classe le 04/12 : un test local cassé par un changement des données vivantes (une fiche retirée), corrigé dans `mcp/test/local.test.js`.

## 2. Cause

**(a) Les tests sont fautifs. La génération et le lecteur sont corrects.**
- `mcp/test/local.test.js:27-28` (base) : `JOUR = veilleClaude.jours[0].date`, puis `ELEMENT` = première entrée publiée ce jour-là. Quand le dernier jour claude n'a aucune publication, `ELEMENT` vaut `undefined` et la l.66 lève sur `ELEMENT.identite` : 27 échecs, plus M76 en cascade.
- `mcp/test/couches.test.js:80-85` (base) : il résume le dernier jour claude et exige `elements.length > 0`.
- `tests/test_site_l3.py:513` (base) : il exige un compte `[1-9]` dans le titre de l'onglet Aujourd'hui. Il est rouge depuis le 27/11, pour la même raison.
- g-ff30f95b est fidèle à sa source : `docs/data/claude/2026-12-13.json` a 0 élément, 0 source en échec, et sa synthèse dit qu'il n'y a pas de nouveauté. Un jour vide est un état normal du contrat : la génération en compte 9 pour claude, 14 pour openai et 25 pour actu.
- Le lecteur traite déjà ce cas. `mcp/api/mcp.js:114` (`resumeCommun`) prend le jour le plus récent ; un jour présent sans publication y vaut `total: 0, elements: []`, et un jour inconnu vaut `absent`. Côté site, `docs/assets/app.js:216` (`adapterVeille`) garde les jours annoncés, et l'onglet affiche « (0) ».
- Constat sur une copie des données : les 7 outils de la route commune renvoient `isError=false`. claude au 2026-12-13 : `total=0`. Au 2026-12-12 : `total=10`.

**(b) La chaîne n'a pas publié une génération illisible : aucune garde ne manque.** `scripts/commun_auto.py:96` (`publication.valider_route`, `scripts/deltalib/couches/publication.py:141-160` : schémas et empreintes) a validé une génération que le serveur lit. Une garde qui refuserait un dernier jour vide bloquerait une donnée légitime. Ce serait une rustine.

**(c) La prémisse est fausse : le service public sert bien g-ff30f95b sur la route commune.** Constaté en direct : avec `?source=commun`, `resume_du_jour` rend `generation: g-ff30f95bec3ffc29`, claude au 2026-12-13 avec un total de 0, openai avec un total de 2. L'index public `commun/v1/index.json` pointe sur g-ff30f95b. Sans `?source`, le service lit l'ancienne route par conception : `mcp/lib/couches.js:19` (`DELTA_SOURCE`). La bascule L5 n'est pas faite. Ce choix n'est pas un retard de la génération.

## 3. Témoins (rouges sur main sans correctif, verts avec)

- `mcp/test/local.test.js` et `mcp/test/couches.test.js` (tests existants) : rouges à 4f7d511 sur les données publiées (29 échecs CI ci-dessus) ; les fixtures prennent désormais le dernier jour **publié**.
- Témoins hermétiques, indépendants des données de demain (chacun construit sa veille claude avec un jour vide en tête, ses empreintes et son index ou pointeur réécrits) :
  - `couches.test.js`, « dernier jour vide (main rouge du 13/12) » : `resume_du_jour` sans date → jour vide rendu, `total 0`, `affichees 0`, liste vide, ni `absent` ni erreur ; le dernier jour publié reste lisible ; `dernierJourPublie(doc)` = dernier jour publié ;
  - `local.test.js`, « dernier jour vide au miroir » : même contrat au miroir local, `compte` à zéro, et l'avis personnel du dernier jour publié reste rendu (`impact: fort`) ;
  - `tests/test_site_l3.py`, `test_dernier_jour_commun_vide_liste_zero_element_sans_erreur` : trois veilles à dernier jour vide → « Items (0) » / « Éléments (0) » sans erreur ; une publication ajoutée ce jour-là → « (1) ».
- `tests/test_site_l3.py:513` (voisin) : le compte exact attendu se calcule depuis la génération (0 si le dernier jour est vide), au lieu de `[1-9]`. C'est plus strict.

## 4. Correction

Elle porte sur les tests seulement, la cause (a) ne mettant en faute ni la génération ni le lecteur. Rien n'a été régénéré, et aucune donnée publiée n'a été touchée.
- Les fixtures choisissent le dernier jour publié (`dernierJourPublie`, défini dans chaque fichier : `mcp/preuve-p15c.sh` ne copie que `mcp.test.js` et `local.test.js` dans sa copie « avant », et un module partagé y manquerait).
- `local.test.js`, test « sans profil personnel » : `resume_du_jour {}` devient `{ date: JOUR }`. Ce test vérifie le tri sans profil sur un jour qui a des éléments, et le comportement sans date est couvert par le témoin « dernier jour vide au miroir ».
- `couches.test.js`, « résumé commun » : il contrôle en plus que le jour par défaut est le dernier jour annoncé, avec son compte exact.
- Aucun test retiré. Aucune assertion affaiblie : chaque assertion `> 0` porte maintenant sur un jour publié, et le dernier jour vide a ses assertions exactes.

## 5. Mutants

- **m1**, le correctif retiré : `dernierJourPublie = (veille) => veille.jours[0].date` dans les deux fichiers mcp, et dans `test_site_l3.py` le dernier jour publié (`max(pubs)`) au lieu du dernier jour annoncé.
- **m2**, un lecteur qui ne rend rien pour un jour vide : `mcp/api/mcp.js:114` écarte les jours sans publication, et `docs/assets/app.js:216` aussi (`adapterVeille`).

Prédictions, écrites avant la CI :
- m1 → rouge.
  - `local.test.js` retombe sur `ELEMENT` undefined : environ 27 échecs, plus M76 en cascade.
  - `couches.test.js` : « résumé commun » (`elements.length > 0`) et le témoin « dernier jour vide » (`dernierJourPublie(doc)` ≠ dernier jour publié).
  - `test_site_l3.py` : `test_generation_commune_reelle` (attendu 13, affiché 2) et le témoin site (`elements_du_dernier_jour` = 13 au lieu de 0).
- m2 → rouge.
  - Le témoin couches et le témoin local échouent : `claude.date` vaut 2026-12-12 au lieu du jour vide.
  - `test_generation_commune_reelle` affiche « (13) » au lieu de « (2) ».
  - Le témoin site affiche 13 au lieu de 0, et 4 au lieu de 1.

Résultats :
- Avec des lecteurs ponctuels sur des copies (sans suite de tests au poste) :
  - m2 côté serveur : sur la veille à jour vide, `resume_du_jour` rend claude au 2026-12-12 (`total=10`). C'est l'échec prévu de `claude.date`.
  - m2 côté site : « (13) » sur la génération réelle, sur la veille vide et avec une publication (« (4) »). Ce sont les échecs prévus.
  - Sans mutant : le serveur rend le jour vide avec un total de 0. Le site affiche « (2) » sur la génération réelle, « (0) » sur la veille vide et « (1) » avec une publication, sans erreur.
- m1 : sur les données publiées, il rétablit exactement l'état de main (29 échecs CI à 4f7d511).
- Le verdict de la CI sur la branche, et sur ses deux mutants, reste à relever au banc.

## Pourquoi ce n'est pas une rustine

La cause est un défaut des tests : ils supposent que le dernier jour de veille est non vide (`mcp/test/local.test.js:27-28`, `mcp/test/couches.test.js:80-85`, `tests/test_site_l3.py:513`). Ils sont corrigés pour respecter le contrat réel, où un jour vide est légitime. Aucun test n'est retiré, aucune borne élargie, aucune donnée régénérée, aucune garde ajoutée pour refuser une donnée valide. Des témoins hermétiques fixent ce contrat (jour vide = liste vide, ni absent ni erreur) contre une régression du lecteur (m2) comme du test (m1).
