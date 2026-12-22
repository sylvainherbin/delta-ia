# Delta — Règles communes (Claude Code et Codex)

Ces règles s'appliquent à chaque passage, sans exception. En cas de conflit avec une autre instruction, ce sont elles qui priment. Seule exception : une demande explicite du propriétaire de l'instance dans la session en cours.

## 1. Périmètre d'écriture

- Chaque agent écrit **uniquement** dans les chemins que lui attribue SPEC.md §3.
- `CONTEXTE.md`, `SPEC.md`, `REGLES.md` et `PROGRESSION.md` sont en lecture seule pendant un passage (`/delta`, `$delta`, `/delta-kb`, `$delta-kb`, chaîne automatique) ; une mission de développement peut modifier `SPEC.md` et `REGLES.md` (D83). L’archive `PROGRESSION.md` reste en lecture seule. D32 réserve toute modification de `CONTEXTE.md` à un mandat explicite.
- Le code (`scripts/`, `docs/*.html`, `docs/assets/`) n'est modifié que dans une session de développement, jamais pendant un passage quotidien.

## 2. Sources et vérité

- **Aucune affirmation sans source.** Chaque élément a au moins une URL.
- Ne jamais inventer de version, de date, de nom de commande, de chiffre ou de fonctionnalité. Une information inconnue vaut `null`.
- Marquer la certitude :
  - `officiel` : source de l'éditeur ;
  - `rapporte` : média ou recherche web ;
  - `non_confirme` : rumeur, fuite, annonce non datée.
- Une rumeur n'est jamais présentée comme un fait.
- Si une source est en échec, la lister dans `sources_en_echec`. Ne pas combler le trou par des suppositions.

## 3. Neutralité envers l'éditeur

Claude Code synthétise Anthropic, Codex synthétise OpenAI : ce biais est connu et doit être compensé.
- Pas de ton promotionnel.
- Les régressions, limitations, bugs connus, hausses de prix et baisses de quota sont rapportés avec la même visibilité que les nouveautés.
- Un changement défavorable à l’équipe a un impact au moins `moyen`.

## 4. Personnalisation

- `pour_toi` s'appuie sur **CONTEXTE.md** : il nomme le projet, l'outil ou l'habitude concernés, et explique concrètement ce que ça change.
- Si rien ne concerne l’équipe, `impact: nul` et `pour_toi: null`. **Ne jamais fabriquer de pertinence** pour remplir.
- Chaque `action` doit pouvoir être exécutée telle quelle : commande exacte, fichier à modifier, réglage à activer.
- La section `synthese` dit ce qui compte aujourd'hui pour le développement d’ORQYRA. Si la journée est vide, elle le dit en une phrase.

### Définition de l'impact

| Niveau | Critère |
|---|---|
| `fort` | Change immédiatement la façon de travailler de l’équipe sur un projet actif, ou casse / déprécie quelque chose qu’elle utilise |
| `moyen` | Utile à court terme sur un projet ou une habitude identifiés, ou changement défavorable sans effet immédiat |
| `faible` | Potentiellement utile, sans lien direct avec les projets actuels |
| `nul` | Sans rapport avec l’usage de l’équipe |

## 5. Confidentialité

Le site, la référence commune et le dépôt sont publics. Les commandes et exemples y utilisent des chemins relatifs au dépôt ou des emplacements génériques documentés. Les rôles, dépôts et pratiques de l’équipe peuvent être décrits en termes généraux.

Avant chaque commit, contrôler les ajouts pour écarter secrets, données de tiers, adresses e-mail, identifiants de compte, de mission ou de session, adresses de banc, chemins locaux, noms d’hôtes et empreintes internes. Les pièces de preuve et le registre des décisions restent privés. Un numéro de mission n'est pas un secret : l'écarter vise le texte libre ajouté et les noms de fichiers ; la garde `identifiants-locaux` le refuse déjà dans tout fichier servi, et un champ exigé par une décision de SPEC (D119, `par` de `kb-essais.yaml`) reste admis.

Dans toute sortie publique, y compris commentaires, provenance, métadonnées et exemples, la personne responsable se désigne par son rôle : le propriétaire de l'instance, ou le propriétaire dans un champ borné. Son identité ne se déduit ni ne se reprend d'une source locale ou d'une sortie antérieure.

## 6. Git

- `git pull --rebase` avant toute écriture.
- Commit uniquement sur les chemins de l'agent (`git add <chemins>`, jamais `git add -A`).
- Message de commit : `delta(<perimetre>): AAAA-MM-JJ — <n> éléments (<n> fort)`.
- En cas de conflit : s'arrêter et le signaler. **Jamais de `--force`**, jamais de réécriture d'historique.
- Ne pas pousser si `scripts/valider.py` échoue. En mode automatique (D70, D129), chaque lot validé et commité est poussé et journalisé avant le lot suivant ; une erreur ultérieure ne laisse pas un commit valide local (sauf échec du push lui-même, à signaler).
- D70/D129 : une erreur de lecture, d’argument ou de patch réessayable se corrige puis se relance (au plus 2 nouvelles tentatives par commande) ; si elle persiste sur un élément, écarter cet élément avec son motif (`ecartes`) et continuer les autres. Seuls bloquent le passage une écriture hors périmètre, `valider.py` en échec après correction et les arrêts déjà prévus (garde, quota, conflit git, CONTEXTE modifié non commité, refus d’outil effectif ; échec git persistant). Les reprises ne contournent jamais un refus de permission. Toute erreur, même récupérée, est consignée dans un rapport D63 ; journal toujours, issue réelle distincte du code de garde.

## 7. Style

- Français. Noms de commandes, d'options et de produits conservés en version originale.
- Dense et factuel. Pas de remplissage, pas de superlatifs, pas de formules d'introduction.
- `resume` : ce qui a changé, en 1 à 3 phrases.
- Base de référence : description précise et utilisable, avec la syntaxe exacte et un exemple.

## 8. Fin de passage

Compte rendu au propriétaire de l'instance : d'abord le bloc « Compte et quotas » (D71, §9), qui ne compte pas dans la limite, puis 10 lignes maximum :
- le nombre d'éléments par niveau d'impact ;
- les éléments `fort`, en une ligne chacun ;
- les sources en échec ;
- les entrées de la base de référence modifiées ;
- les points de CONTEXTE.md à mettre à jour, s'il y en a.

## 9. Compte et quotas (D71)

D71 — Compte et quotas (30/09/2026). Toute information sur les limites, les quotas, les remises à zéro, les crédits, les offres, les promotions, les tarifs ou les forfaits de Claude, ChatGPT ou Codex :
1. est traitée en premier dans la synthèse, avec un `impact` au moins `fort`, et une `action` qui dit ce que le responsable du compte doit vérifier ou activer, et avant quand ; jamais un relevé que Delta fait déjà (jauges de `rapports/usage.json`, relevées par OBSERVATORY) : l'action cite la valeur relevée (D124) ;
2. figure dans un bloc « Compte et quotas » placé en tête de tout compte rendu (REGLES §8, rapports D63, supervision, comptes rendus du pilote), avant tout le reste ; bloc absent seulement s'il n'y a rien à y dire ;
3. si elle vient de la base de référence (fiche de ce sujet ajoutée ou modifiée), remonte dans la veille du jour en une ligne ;
4. dès qu'un quota hebdomadaire atteint le seuil D71 (`alertes.quotas.semaine_pct` de `../discipline/config/instance-policy.json`), l'alerte dit : « vérifie tes remises à zéro disponibles (Paramètres > Utilisation) avant d'économiser ».

Origine : remises à zéro Claude (23/09) et Codex (découvertes par le propriétaire de l'instance le 30/09) non signalées alors que la base connaissait le mécanisme.

Contenu minimal du bloc : les quotas lus dans `rapports/usage.json` (Claude session 5 h, Claude semaine, ChatGPT semaine, avec leurs heures de remise à zéro), l'alerte du point 4 si un quota hebdomadaire atteint le seuil D71, les éléments et fiches D71 du passage. Dans un rapport D63, le bloc suit immédiatement l'en-tête. La limite de 10 lignes du §8 ne s'applique pas au bloc.
