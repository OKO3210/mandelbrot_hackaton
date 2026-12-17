# Question au référentiel

Bruno pose une question en français sur la TVA, un produit, une règle ou un accord fournisseur.
L'API répond et cite sa source.

**Principe :** le LLM comprend la question et rédige la réponse. Il ne décide jamais d'un taux,
d'un seuil ou d'un accord : ces réponses viennent du graphe Neo4j et de fonctions Python testées.

## Fonctionnement

```
question ──► LLM (Groq) ──────► choisit un outil, recopie des mots de la question
                                    │
                 ┌──────────────────┼────────────────────┬───────────────────┐
           chercher_produit   determiner_tva       consulter_accords     lire_regle
                 │                  │                    │                   │
                 └───── recherche plein texte ── graphe Neo4j ── règles métier (fonctions pures)
                                    │
             résultats des outils : statut, sources, réserves, taux autorisés, faits
                                    │
question ◄── réponse ◄── contrôles du code ◄── texte rédigé par le LLM
```

| Fichier | Rôle |
|---|---|
| `correspondances.toml` | Seuils, catégories, réserves, délai d'alerte : ce que l'Excel écrit en texte, transcrit en valeurs. À relire. |
| `excel.py` | Lit les 3 onglets et vérifie que chaque seuil de la config est bien celui de l'Excel. |
| `chargement.py` | Charge l'Excel dans Neo4j (MERGE, relançable) et crée l'index plein texte. |
| `graphe.py` | Connexion et requêtes Cypher écrites d'avance, toujours paramétrées. |
| `regles.py` | TVA et accords : fonctions pures, sans base, sans LLM, sans date implicite. |
| `faits.py` | Âge du logement et usage à partir des faits extraits de la question. |
| `recherche.py` | Des mots de Bruno aux références produit (index plein texte). |
| `outils.py` | Les 4 outils du LLM : exécution et remplissage des sources et réserves. |
| `llm.py` | Appels à Groq : espacement, nouvelles tentatives, quota du jour, comptage des requêtes. |
| `agent.py` | Boucle LLM ↔ outils, puis contrôles finaux. |
| `api.py` | `POST /api/referentiel/question` et `GET /health`. |

### Ce que le code garantit, quoi que dise le LLM

- **Le statut** vient des résultats des outils. Sans résultat d'outil, la réponse est `non_trouve`,
  avec un message fixe, sans culture générale.
- **Les sources et les réserves** sont remplies par le code, jamais par le LLM.
- **Les taux cités** (`5,5 %`, `15 %`…) doivent provenir d'un outil. Sinon, le texte du LLM est
  remplacé par le résumé écrit par le code.
- **Les faits retenus** (« logement de 1978, habitation ») sont rappelés dans la réponse.
- **Plusieurs produits possibles :** on demande lequel, sauf si la décision (taux, règle, réserves)
  est la même pour tous. Pour une demande de choix, les références sont toujours citées.

### Âge du logement et usage

Le LLM recopie une année, un âge ou un mot de la question. Il ne conclut jamais « plus de 2 ans ».
Le code :
1. vérifie que le nombre ou le mot figure bien dans la question, sinon il l'ignore ;
2. calcule l'écart avec la date du jour : 3 ans ou plus = plus de 2 ans, 0 ou 1 = 2 ans ou moins,
   2 = on demande une précision ;
3. traduit « maison », « appartement », « logement », « habitation » par habitation ;
4. donne la priorité aux champs de la requête (`logement_plus_de_2_ans`, `usage`). Si ces champs
   contredisent la question, il demande une précision.

### Ordre de décision de la TVA

1. Agencement sur mesure : 20 %, TVA-NEUF-AGENC-06, quel que soit le logement.
2. Local professionnel, ou logement de 2 ans ou moins : 20 %, TVA-NEUF-AGENC-06.
3. Âge ou usage inconnu : pas de taux, on demande l'information manquante.
4. Habitation de plus de 2 ans, seuil RGE de la catégorie respecté : 5,5 %, code de la règle RGE.
5. Habitation de plus de 2 ans, seuil non respecté : 10 %, TVA-RENO-STD-05.

Seuils : Uw ≤ 1,30 (fenêtres), Uw ≤ 1,40 (baies), Ud ≤ 1,40 (portes), Delta R > 0,22 (volets,
strictement). Ils sont lus dans `correspondances.toml`, et non écrits dans le code.

### Exemple de la présentation

La slide de lancement montre une version simplifiée de l'échange :
« Quelle TVA pour la baie alu des Gaudin ? → 5,5 % : Uw 1,2 ≤ 1,30, règle RGE-FEN-01 ».

Notre réponse suit le référentiel Excel. Les baies vitrées y relèvent de la règle **RGE-BAIE-02**
(Uw ≤ 1,40), et les deux baies alu du catalogue ont un Uw de 1,40 :

```
POST /api/referentiel/question  {"question": "Quelle TVA pour une baie alu, logement de 1978 ?"}
→ statut repondu, 5,5 %, règle RGE-BAIE-02, sources KL-BAIE-ALU-02 et KL-BAIE-GALAND-14,
  réserve « La règle vise le remplacement de baies existantes : à confirmer pour ce chantier. »
```

Les deux baies correspondent à « baie alu ». Elles ont la même décision, donc l'API répond sans
demander laquelle.

## Schéma du graphe

```
(:Produit {ref, designation, dimensions, prixAchatHtCentimes, prixVenteHtCentimes, tempsPoseHeures,
           performance, typePerformance, sourceCatalogue})
   ├─[:APPARTIENT_A]─►(:Categorie {nom})◄─[:S_APPLIQUE_A]─(:Regle {code, type, condition, tauxTva,
   │                                                       seuil, operateur, majorationPosePct,
   │                                                       mentionObligatoire, sourceReglementaire})
   └─[:FOURNI_PAR]──►(:Fournisseur {nom})─[:A_NEGOCIE]─►(:Accord {id, actifDeclare, remisePct,
                                                                  dateFin, note})
```

- Contrainte d'unicité par type de nœud : `ref`, `nom`, `code`, `nom`, `id`.
- Montants en centimes entiers, dates au format Date de Neo4j.
- Une valeur inconnue est une propriété absente.
- Index plein texte `recherche_referentiel` (analyseur `french`) sur les produits, les catégories
  et les fournisseurs.
- Effectifs : 14 produits, 9 règles, 5 accords, 6 fournisseurs, 7 catégories.
- **Choix :** les 3 règles MAJ-CHNT (majorations du temps de pose) sont chargées **sans `tauxTva`**.
  L'Excel leur donne 5,5 %, mais elles ne servent jamais à déterminer une TVA. Un test vérifie
  cette absence.

## Lancement

Depuis la racine du projet, avec le venv :

```bash
python -m backend.question_referentiel.chargement     # charge l'Excel dans Neo4j (relançable)
python -m uvicorn backend.main:app --reload           # API sur http://127.0.0.1:8000 (/docs)
```

Tests :

```bash
python -m pytest -m "not groq"                        # tout sauf l'appel réel : 183 tests, ~5 s
python -m pytest -m "not neo4j and not groq"          # sans réseau
python -m pytest -m groq -s                           # le test réel avec Groq (2 à 4 requêtes)
```

Essai réel sur 10 questions types (vrai Groq, vraie base, environ 20 requêtes) :

```bash
python -m evaluation.essai_reel            # toutes les questions
python -m evaluation.essai_reel 3 7        # seulement les questions 3 et 7
```

Les réponses brutes sont ajoutées à `data/clean/essai_reel_groq.jsonl` (ignoré par Git). Le verdict
« juste » est proposé par le script et se valide à la main. La variable `ESSAI_BUDGET` (40 par
défaut) plafonne les requêtes d'un lancement.

**Résultat de l'essai du 17/12/2026 :** 10 questions justes sur 10 **après les corrections apportées
pendant l'essai, sur ces mêmes questions** (schéma des outils qui refusait `null`, date de fin et
compte des accords transmis au LLM). Ce n'est donc pas une évaluation indépendante : elle reste à
faire sur des questions que le module n'a jamais vues (`evaluation/evaluation_ab.py`).

Évaluation A/B (référentiel entier dans le prompt, contre ce module), à lancer quand
`evaluation/questions.csv` existe :

```bash
python -m evaluation.evaluation_ab         # une seule passe, réponses brutes dans data/clean/
```

## Variables d'environnement

| Variable | Rôle |
|---|---|
| `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE` | Instance AuraDB |
| `GROQ_API_KEY` | Clé de l'API Groq (la même que le pré-devis) |
| `GROQ_URL` | `https://api.groq.com/openai/v1/chat/completions` |
| `GROQ_MODELE` | `openai/gpt-oss-120b` |

Les valeurs vont dans `.env`, exclu de Git. `.env.example` donne les noms, sans valeur.

## Limites connues

- **Quota Groq (offre gratuite, `openai/gpt-oss-120b`) :** 10 requêtes par minute, 100 par jour,
  8 000 tokens par minute. Une question coûte 1 à 4 requêtes (un tour par outil, puis la
  rédaction) : environ 25 à 50 questions par jour. Le pré-devis utilise la même clé avec un autre
  modèle (`openai/gpt-oss-20b`) ; la documentation de Groq dit que les limites s'appliquent « au
  niveau de l'organisation » mais les donne modèle par modèle, sans dire si les deux modèles
  partagent le quota du jour. Un compteur sur les 60 dernières secondes laisse partir les appels
  tout de suite et ne fait attendre que si 10 requêtes ou 8 000 tokens sont déjà atteints : une
  question prend en général 1 à 4 s, plus en cas de rafale. Limite par minute atteinte quand
  même : attente puis nouvel essai. Quota du jour épuisé : erreur 503 « Quota du jour Groq épuisé ».

- **Accords :** pas d'historique, un seul accord par fournisseur (identifiant = nom du fournisseur).
  Les accords du référentiel sont des données de démonstration.
- **Chargement :** il ajoute et met à jour, mais ne supprime rien. Une ligne retirée de l'Excel, ou
  un produit qui change de catégorie, laisse l'ancien nœud ou l'ancien lien. Dans ce cas, vider la
  base puis recharger.
- **Conditions non vérifiables :** Sw ≥ 0,3, remplacement d'un élément existant, porte donnant sur
  l'extérieur. Elles sont signalées en réserve, pas vérifiées.
- **Recherche par mots-clés :** elle trouve les mots du catalogue (désignation, référence,
  catégorie, fournisseur). Un synonyme absent du catalogue ne trouve rien : pas de recherche
  sémantique, le mode hybride avec embeddings a été abandonné.
- **Âge du logement :** seuls une année ou un âge chiffrés sont compris. « Maison ancienne » ne
  suffit pas et donne une demande de précision. Le calcul se fait en années civiles, à la date du
  serveur.
- **Contrôle des taux :** il porte sur les nombres suivis de `%`. Un taux écrit en toutes lettres
  n'est pas contrôlé.
- **Plusieurs outils pour une même question :** le statut retenu est le plus prudent :
  `precision_requise`, puis `donnee_manquante`, puis `repondu`.
- **`chercher_produit` :** il renvoie tous les produits trouvés. L'obligation de demander lequel
  ne s'applique qu'à la TVA.
- **Prix :** ils ne sont pas transmis au LLM, le calcul de prix est hors périmètre.
- **Référentiel relu à chaque question :** c'est adapté à 14 produits, à revoir pour un gros
  catalogue.
- **Réponses du LLM :** elles ne sont pas déterministes. Un seul test les vérifie réellement (marqué
  `groq`) ; l'essai réel a servi à corriger le module, l'évaluation indépendante est à venir.
- **Syntaxe Neo4j :** `db.index.fulltext.queryNodes` fonctionne mais est signalé comme déprécié
  par AuraDB (Cypher 25), au profit de la clause `SEARCH`. Le pilote affiche un avertissement à
  chaque recherche. À migrer quand la syntaxe `SEARCH` du plein texte aura été vérifiée.
- **Connexion à AuraDB sous Windows :** la racine SSL.com manque dans le magasin de certificats de
  Python. Le bundle `certifi` est utilisé, et la vérification TLS reste active.
- **AuraDB Free** se met en pause après 72 h sans activité. `/health` et la route de question
  renvoient alors une erreur 503 explicite.
- **Pré-devis :** le module pré-devis calcule la TVA avec sa propre logique. Les deux modules
  peuvent donner des résultats différents tant qu'ils ne partagent pas `determiner_tva`.
