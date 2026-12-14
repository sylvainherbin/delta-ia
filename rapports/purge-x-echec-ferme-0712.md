# Purge du texte X : échec fermé (purge-x-echec-ferme-0712)

- Base : `4c324ec` (main du départ), puis fusion de `origin/main` à `ad58e32` (entrée de spec-d70-push : D137, D138), sans
  rebase. Branche `dev/purge-x-echec-ferme-0712`.
- Agent : Claude Code (opus, effort high), session de développement hors passage.
- Aucun test exécuté sur le poste de développement : témoins et mutants joués au banc par le pilote, puis CI.

## Cause

Trois échecs silencieux de la purge de fin de chaîne (lignes de la base) :

- `scripts/deltalib/capteur_x.py:336-339` : un brut illisible était sauté par un `continue` muet ; son texte X restait.
- `scripts/orchestrateur.py:1334-1340` : une exception de `purger` était journalisée, mais le code de la chaîne (`:1363-1374`) ne
  regardait que les étapes et la sélection : la chaîne finissait en « toutes les étapes terminées sans échec ».
- `scripts/deltalib/capteur_x.py:224-239` : `raw/x-liste.json.tmp`, laissé si le renommage échoue, n'était pas regardé.

## Attendus (lignes de la tête livrée)

1. **Compte exact** — `scripts/deltalib/capteur_x.py:326-374`. `purger` rend `Purge(touches, restes)`. Elle ne s'arrête pas au
   premier échec ; chaque reste est un « chemin relatif au dépôt : motif », avec le seul nom de l'exception, jamais son message
   (qui peut citer un chemin absolu) ni le texte d'un post :
   - `raw/x-liste.json` et `raw/x-liste.json.tmp` : supprimés ; suppression impossible nommée (`:341-349`) ;
   - brut illisible, `OSError` ou `ValueError` (`:353-357`), ou au format inattendu, `nouveautes` qui n'est pas une liste
     (`:358-361`) ;
   - écriture impossible (`:368-372`).
   Les candidats sont triés (`:350`) : le compte est déterministe. Le CLI `scripts/capteur_x.py --purger` nomme les restes sur
   la sortie d'erreur et sort en code 1 (`scripts/capteur_x.py:33-39`).
2. **Chaîne en échec fermé** — `scripts/orchestrateur.py:1334-1350` : une purge qui lève ou qui laisse un reste donne une ligne
   `capteur-x-purge` en code 1, avec la cause (`purge du texte X impossible (<Exception>)`, ou `purge du texte X incomplète,
   <n> fichier(s) non purgé(s) : <chemin> : <motif> ; …`), et la rend. `:1373` et `:1381-1389` : la ligne `chaine` passe en
   code 1 avec une cause qui nomme la purge, seule (`étapes terminées, purge du texte X en échec`) ou ajoutée à celle des
   étapes ou de la sélection (`… ; purge du texte X en échec`). Le code de retour de `executer` suit.
   Moment inchangé : après la supervision (`3f08baa`). La ligne `chaine` en code 1 est dans `rapports/passages.log`, que lit le
   relevé de 08:00 le matin même ; aucune question posée sur le moment.
3. **Aucune autre conséquence** — la purge reste lancée après l'échec d'une étape (appel inchangé, après les boucles). La
   référence d'empreinte git (`ecrire_reference_git`) reste liée aux seules étapes et sélection (`:1376-1380`) : la purge ne
   touche que `raw/`, ignoré par git, et retenir la référence ferait refuser (126) les unités commun et selection à leur
   ExecStartPre, conséquence hors du brief. Rien n'est annulé ni repoussé.
4. **Témoins** — `tests/test_capteur_x.py`, utilisateur injecté, racine temporaire `tmp_path`, journal réel
   `<tmp>/rapports/passages.log`, relevé X neutralisé (aucun réseau, aucun trousseau) :
   - T-PURGE-ILLISIBLE : `test_purge_illisible_nommee_et_chaine_rouge` (`:381`) — un brut d'historique tronqué
     (`JSONDecodeError`) et un brut au format inattendu sont nommés ; le brut lisible suivant est purgé ; chaîne en code 1,
     cause `capteur-x-purge` sans texte du post ni chemin absolu ;
   - T-PURGE-LEVE : `test_purge_qui_leve_rend_la_chaine_rouge` (`:418`) — `purger` qui lève : `capteur-x-purge` = (1,
     `purge du texte X impossible (OSError)`), `chaine` = (1, `étapes terminées, purge du texte X en échec`) ;
   - T-PURGE-TMP : `test_purge_du_temporaire_du_brut` (`:441`) — `raw/x-liste.json.tmp` purgé ; s'il ne peut pas l'être
     (dossier non vide), il est nommé et la chaîne est en code 1 ;
   - T-PURGE-OK : `test_purge_complete_laisse_la_chaine_a_zero` (`:457`) — purge complète, aucune ligne `capteur-x-purge`,
     `chaine` = (0, `toutes les étapes terminées sans échec`), aucun texte restant sous `raw/` ;
   - complémentaires : `test_purge_ecriture_impossible_nommee` (`:403`), `test_purge_en_echec_apres_une_etape_en_echec_reste_lancee_et_nommee`
     (`:429`).
   Test existant adapté au nouveau retour, renforcé (`restes == []`, `== ([], [])`) : `:304-320`. Aucun test retiré ni affaibli.
5. **SPEC** — spec-d70-push n'était pas dans la base ; sur décision du chef, `origin/main` fusionné à son entrée (`ad58e32`),
   puis réécriture sur ce texte :
   - D138 (2) : la limite datée « à ce jour (07/12/2026), un brut illisible n'est pas purgé … n'arrête pas la chaîne ni ne la
     fait échouer » est remplacée par l'échec fermé : compte des fichiers non purgés (`capteur_x.py:341-372`), lignes
     `capteur-x-purge` et `chaine` en code 1 (`orchestrateur.py:1334-1350`, `:1373-1389`), aucune autre conséquence, référence
     git non retenue (`:1376-1380`) ; suppression de `raw/x-liste.json.tmp` ajoutée ;
   - D72 : la limite datée n'y figure pas dans le texte entré ; la phrase de la purge dit maintenant qu'une copie de
     `raw/historique/` illisible ou non réécrite est nommée et rend la chaîne rouge (`capteur_x.py:353-372`) ;
   - D70 : la limite datée de même nature sur le temporaire (« à ce jour (07/12/2026), celui de `raw/x-liste.json` reste si
     son renommage échoue ») est remplacée : il est supprimé par la purge ou nommé, chaîne en code 1 (`capteur_x.py:341-349`) ;
   - renvois de lignes décalés par le changement, remis à jour dans D70, D72 et D138 (`capteur_x.py:212-216`, `:264-315`,
     `:219-230`, `:233-240`, `:363-366`, `:333-374` ; `orchestrateur.py:1334-1350`). Aucune autre limite datée sur la purge ne
     reste dans SPEC.

## Mutants : prédictions (écrites avant le banc et la CI)

Correctifs `mutant-m1.patch` et `mutant-m2.patch` remis au pilote, appliqués par `git apply` à la tête livrée.

| Mutant | Changement | Témoins prévus rouges | Prévus verts |
|---|---|---|---|
| m1 | `continue` muet rétabli : retrait de `capteur_x.py:356` | T-PURGE-ILLISIBLE (le compte n'a plus que la ligne « format inattendu ») | T-PURGE-LEVE, T-PURGE-TMP, T-PURGE-OK, écriture impossible, étape + purge |
| m2 | purge retirée du code de la chaîne : retrait de `orchestrateur.py:1387` | T-PURGE-ILLISIBLE, T-PURGE-LEVE, T-PURGE-TMP (chaîne à 0) | T-PURGE-OK, écriture impossible, étape + purge (code 1 venu de l'étape) |

## Mutants : résultats

À remplir après le banc.

## Contrôles

- `python3 -I -m py_compile` des quatre `.py` touchés : vert.
- `git diff --check` : vert.
- Lignes ajoutées : aucun identifiant, chemin personnel, adresse, courriel, numéro de mission ni texte de post.

## Points fragiles

- La réécriture d'un brut n'est pas atomique (`write_text`, inchangé) : une écriture interrompue tronque le fichier ; la
  purge le nomme alors « écriture impossible », puis « illisible » les nuits suivantes, jusqu'à intervention.
- `prompts/supervision.md` dit « La chaîne vaut 0 si aucune étape n'a échoué, 1 sinon », déjà inexact depuis l'échec de la
  sélection ; la purge ajoute un troisième cas. Non modifié (hors du brief).

## Pourquoi ce n'est pas une rustine

La cause est l'échec silencieux de la purge (`continue` muet, exception journalisée hors du code de la chaîne, temporaire
non regardé) ; chacun est fermé à sa ligne : chaque fichier non purgé est nommé et la chaîne passe au rouge. Aucune borne
élargie, aucune garde relâchée, aucun échec masqué.
