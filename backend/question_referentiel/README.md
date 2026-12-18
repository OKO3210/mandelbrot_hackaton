# Question au référentiel

**Trajet d'une question :** ingestion → graphe → ner → retrieval → regles_metier → orchestration

```
question_referentiel/
  modeles.py        types partagés (Pydantic) : produits, règles, accords, chantiers, requête, réponse
  ingestion/        lire et contrôler les sources : Excel du référentiel, correspondances.toml
  graphe/           le graphe de connaissances Neo4j : accès, requêtes Cypher, chargement
  ner/              texte libre → entités → graphe : notes de chantier, puis liaison aux produits
  retrieval/        retrouver les bons nœuds : recherche plein texte des produits
  regles_metier/    décisions déterministes : TVA, accords, faits tirés de la question
  orchestration/    LLM, outil, agent et routes de l'API : de la question à la réponse écrite
```

Les tests suivent la même arborescence dans `backend/tests/question_referentiel/`.

Bruno pose une question en français sur la TVA, un produit, une règle ou un accord fournisseur.
L'API répond et cite sa source. Une question peut nommer un client (« la baie alu des Gaudin ») :
l'âge, l'usage et le remplacement viennent alors de sa note de chantier.

**Principe :** le LLM comprend la question et en extrait les demandes. Il ne rédige pas la réponse
et ne décide jamais d'un taux, d'un seuil ou d'un accord : le code décide, à partir du graphe Neo4j
et de fonctions Python testées, puis écrit lui-même la réponse.

## Fonctionnement

```
question ──► LLM (Groq), 1 seul appel ──► interroger_referentiel(demandes = [
                                             {sujet: tva,    produit, bâtiment, usage},
                                             {sujet: accord, fournisseur, date}, …])
                                    │        (passages recopiés tels quels de la question)
                                    ▼
          code : vérifie chaque passage ── recherche plein texte ── graphe Neo4j ── règles métier
                                    │
                                    ▼
question ◄── réponse écrite par le code : une phrase par sujet, statut, sources, réserves
```

| Fichier | Rôle |
|---|---|
| `modeles.py` | Types partagés (Pydantic) ; propriétés Neo4j en camelCase. |
| `ingestion/referentiel_excel.py` | Lit les 3 onglets et vérifie que chaque seuil de la config est bien celui de l'Excel. |
| `ingestion/correspondances.toml` | Seuils, catégories, réserves, délai d'alerte, mots qui désignent un bâtiment, vocabulaire des notes : ce que l'Excel écrit en texte, transcrit en valeurs. À relire. |
| `ingestion/correspondances.py` | Lecture de ce fichier. |
| `graphe/acces_neo4j.py` | Connexion à AuraDB et requêtes Cypher écrites d'avance, toujours paramétrées : chargement, lecture du référentiel et des chantiers, recherche plein texte. |
| `graphe/chargement.py` | Charge l'Excel dans Neo4j (MERGE, relançable) et crée l'index plein texte. |
| `ner/extraction_entites.py` | Notes de chantier → entités (règles d'abord, LLM ensuite), extraction hors ligne et chargement. |
| `ner/liaison_entites.py` | Entity linking : ouvrage relevé → produits (attributs comparés), client cité → chantier. |
| `ner/notes_chantier.json` | Résultat de l'extraction des 4 notes, relu et validé avant chargement. Versionné. |
| `retrieval/recherche_plein_texte.py` | Des mots de Bruno aux références produit (index plein texte). |
| `regles_metier/tva_et_accords.py` | TVA et accords : fonctions pures, sans base, sans LLM, sans date implicite. Contient aussi des outils de texte partagés (`normaliser`, `nombre_fr`, `pourcent`). |
| `regles_metier/faits_question.py` | Âge du bâtiment, usage et date demandée, à partir des passages recopiés de la question ; complément par la note de chantier. |
| `orchestration/client_llm.py` | Appels à Groq : compteur sur 60 s, nouvelles tentatives, quota du jour, comptage des requêtes. |
| `orchestration/outils.py` | L'outil unique du LLM, l'exécution de chaque demande et la phrase écrite pour chaque type de réponse. |
| `orchestration/agent.py` | Un appel au LLM, puis assemblage de la réponse. |
| `orchestration/routes_api.py` | `POST /api/referentiel/question` et `GET /health`. |

### Ce que le code garantit, quoi que dise le LLM

- **Le texte affiché est écrit par le code**, à partir des seuls résultats : taux, règle, faits
  retenus, accords, remises, dates, produits. Le texte libre du LLM n'est jamais montré : il ne peut
  ni citer une mauvaise règle, ni inventer une remise, ni obéir à une consigne glissée dans la question.
- **Un seul appel au LLM par question**, même quand la question porte sur plusieurs sujets (TVA et
  remise, par exemple) : une phrase par sujet.
- **Le statut** est le plus prudent des résultats (`precision_requise`, puis `donnee_manquante`, puis
  `repondu`). Sans demande exploitable, la réponse est `non_trouve`, avec un message fixe.
- **Les sources et les réserves** sont remplies par le code.
- **Plusieurs produits possibles :** on demande lequel, sauf si la décision (taux, règle, réserves)
  est la même pour tous.

### Âge du bâtiment, usage et date

Le LLM recopie des passages exacts de la question. Il ne conclut jamais « plus de 2 ans ». Le code :
1. vérifie que chaque passage figure dans la question, sinon il l'ignore ;
2. ne retient une année ou un âge que s'il est rattaché à un bâtiment : « maison de 1978 »,
   « appartement construit en 1978 », « construit en 1978 », « extension de 2026 », « maison de
   40 ans ». Jamais « 1978 fenêtres », « posée en 1995 » ou « devis de 2019 » (liste des mots dans
   `correspondances.toml`, section `[batiment]`) ;
3. calcule l'écart avec la date du jour : 3 ans ou plus = plus de 2 ans, 0 ou 1 = 2 ans ou moins,
   2 = on demande une précision ;
4. deux années de construction différentes : il demande laquelle correspond à l'endroit des
   travaux, sans donner de taux ;
5. traduit « maison », « appartement », « logement », « habitation » par habitation ; tant que
   l'usage est inconnu, il écrit « bâtiment de 1980 », pas « logement de 1980 » ;
6. donne la priorité aux champs de la requête (`logement_plus_de_2_ans`, `usage`). Si ces champs
   contredisent la question, il demande une précision ;
7. pour un accord, convertit la date recopiée (« le 15 janvier », « 15/01/2027 », « 2027-01-15 »).
   Sans année, c'est la prochaine occurrence : « le 15 janvier », dit en décembre 2026, veut dire
   2027. Date incomprise : il demande une précision au lieu de répondre pour aujourd'hui.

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

## Notes de chantier

Les 4 notes de Bruno (`data/raw/05-Notes-de-chantier/note_01.txt` à `note_04.txt`, jamais modifiées)
sont transformées une seule fois, hors ligne, en chantiers dans le graphe. Méthode : reconnaissance
d'entités nommées (NER) avec une liste fermée de types, puis rattachement au référentiel (entity
linking), d'après le cours « NLP et entités nommées » de Marine Prost.

### Méthode

1. **Types fermés :** CLIENT, OUVRAGE, MATERIAU, COTES, QUANTITE, ANNEE_LOGEMENT, USAGE, REMPLACEMENT.
   Chaque entité garde son passage exact ; un passage absent de la note est rejeté, avec son motif.
2. **Règles d'abord, LLM ensuite.**
   - Règles seules pour les formes stables : année rattachée à un bâtiment (« maison 1978 »), cotes
     (« 115x125 env. », « 240 »), quantité en tête d'ouvrage (« 3 VR »).
   - Client : nom propre en tête de note, ou après « visite », « chez », « M. », « Mme » (« SCI »,
     « Copro. », « Mairie de » font partie du nom). Le LLM ne sert que si la règle échoue. Si les deux
     se contredisent, le client reste vide et c'est signalé.
   - Type d'ouvrage : mots et abréviations de l'onglet « tarifs perso » de Bruno (PE = porte d'entrée,
     PF = porte-fenêtre, VR = volet roulant, VB = volet battant, fen = fenêtre). Le LLM ne sert que si la
     règle échoue ; un désaccord est noté.
   - LLM (Groq, un appel par note, schéma d'outil imposé) pour le reste : découpage des ouvrages,
     matériau, usage, remplacement.
3. **Garde-fous du code sur le LLM :** un usage doit nommer un local (« pour la cuisine » ne suffit
   pas) ; un passage ne porte qu'un ouvrage ; un remplacement doit contenir un mot qui le dit
   (« remplace », « dépose »… ou « neuf », « création »…) ; un client avec « ? » est rejeté.
4. **Incertain = jamais complété :** « env. », « ?? » et forme spéciale (« cintrée ») deviennent des
   incertitudes, lues sur la ligne entière de la note. Une quantité absente reste vide, jamais 1.
   Deux années ou deux usages différents restent inconnus.
5. **Rattachement aux produits, attributs comparés :** produits du même type d'ouvrage (type lu dans
   leur désignation avec la même règle), sauf ceux qui contredisent un attribut de la note : nombre de
   vantaux (« 2v », « 1 vantail »), matériau, marque citée (« somfy »). Un attribut inconnu d'un côté
   ne contredit rien. Plusieurs produits, ou une note incertaine : `confiance: "a_valider"`. Aucun
   produit : pas de lien, motif « aucun produit du catalogue ne correspond ».
6. **Relecture humaine :** le résultat est écrit dans `notes_chantier.json`, relu et validé avant
   d'être chargé. On ne corrige jamais le JSON à la main : on corrige l'outil et on relance.

### Ce que le LLM a raté, et ce qui a été corrigé dans l'outil

| Passage | Erreur du LLM | Correction |
|---|---|---|
| tous | 2 refus de Groq (400) : objets imbriqués rendus en texte | schéma de l'outil à plat |
| note_01, note_04 | client vide pour « visite Gaudin » et « Rouxel mémo vocal », même avec une consigne précisée | règle d'abord pour le client |
| « 3 VR élec » | ouvrage oublié | consigne : abréviations, un passage par ouvrage |
| « 12 fen alu 1v + 6 PE » | deux fenêtres avec le même passage | un passage ne porte qu'un ouvrage ; type par règle (PE) |
| « pour la cuisine » | usage « habitation » | l'usage doit nommer un local |
| fenêtre PVC 2v (note_01, note_02) | candidats à 1 vantail et porte-fenêtre | attributs comparés : PVC-FEN-CONF-04 seul |
| « 4 fenêtres pvc 2v, dont 1 cintrée » | passage coupé avant « (?? demander kpro) » | incertitudes lues sur la ligne ; « cintrée » = forme spéciale |
| « il veut garder le bois » | `remplacement: false` | un remplacement doit contenir un mot qui le dit |

**Provenance du JSON :** les notes 02 et 04 viennent de la dernière relance, avec la réponse brute du
LLM conservée (`analyse_llm`). Les notes 01 et 03 viennent du passage précédent, sans réponse brute
conservée (le champ a été ajouté ensuite). Les deux dernières règles ne les changent pas :
- incertitudes lues sur la ligne entière et formes spéciales : leurs lignes ne contiennent ni « ?? »
  ni forme spéciale (« env. » de la note 01 était déjà dans le passage) ;
- remplacement justifié par un mot : le seul remplacement relevé, « remplace ancienne bois » (note 01),
  contient « remplace » ; la note 03 n'en a aucun.

Les autres règles (client, type, attributs) étaient déjà en place lors de ce passage. Une nouvelle
extraction de ces deux notes conserverait la réponse brute.

### Résultat chargé (validé le 18/12/2026)

| Note | Client | Bâtiment | Ouvrage → produits |
|---|---|---|---|
| note_01 | Gaudin | maison de 1978, habitation | baie 240 alu, remplacement établi → KL-BAIE-ALU-02, KL-BAIE-GALAND-14 (`a_valider`) ; fenêtre 2v pvc 115x125 env. → PVC-FEN-CONF-04 (`a_valider`) ; 3 VR élec somfy → VR-ELEC-SOMFY-09 |
| note_02 | Pasquier | habitation, âge absent | 4 fenêtres pvc 2v dont 1 cintrée → PVC-FEN-CONF-04 (`a_valider`) |
| note_03 | SCI Tilleuls | usage inconnu (logements et local commercial) | 12 fen alu 1v → aucun ; 6 PE → BOIS-PORTE-MASSIF-07, KL-PORTE-ALU-03 (`a_valider`) |
| note_04 | Rouxel | inconnu | porte d'entrée alu → KL-PORTE-ALU-03 ; volets battants bois → aucun |

Ajouts au graphe : 16 nœuds (4 Chantier, 4 Client, 8 OuvrageReleve) et 20 relations (4 POUR_CLIENT,
8 CONTIENT, 8 CORRESPOND_A).

### À la question

- Le LLM recopie le nom du client (champ `client`). Le code le cherche dans le graphe sans tenir
  compte de la casse, des accents, ni de « M. », « Mme », « les », « des », « SCI »
  (« SCI Les Tilleuls » = « les Tilleuls »). Client inconnu : `non_trouve`, sans deviner. Un nom
  absent de la question est ignoré.
- Seuls les produits rattachés aux ouvrages du chantier sont gardés. Aucun : `non_trouve`, avec les
  ouvrages sans produit cités.
- L'âge et l'usage viennent de la note ; ceux de la question priment ; une contradiction fait
  demander une précision. Si la note ne donne pas l'âge, la réponse le dit.
- Si la note établit le remplacement pour l'ouvrage, la réserve de remplacement disparaît et la
  réponse cite le passage. Sinon la réserve reste, et la réponse dit pour quel ouvrage la note ne le
  précise pas.
- La note est ajoutée aux sources. Les règles métier (`regles_metier/tva_et_accords.py`) ne changent pas.

Essai réel du 18/12/2026 (2 requêtes) :
- « Quelle TVA pour la baie alu des Gaudin ? » → 5,5 %, RGE-BAIE-02, « maison de 1978 (note_01.txt) »,
  « Remplacement établi par la note : « remplace ancienne bois » », aucune réserve, note_01.txt en source.
- « Quelle TVA pour la fenêtre de Mme Pasquier ? » → `precision_requise` : « Le bâtiment est-il achevé
  depuis plus de 2 ans ? La note note_02.txt ne donne pas l'âge du logement. »

### Chemin complet des Gaudin dans Neo4j

```cypher
MATCH chemin = (cl:Client {nom: "Gaudin"})<-[:POUR_CLIENT]-(ch:Chantier)-[:CONTIENT]->(o:OuvrageReleve)
OPTIONAL MATCH lien = (o)-[:CORRESPOND_A]->(p:Produit)-[:APPARTIENT_A]->(:Categorie)<-[:S_APPLIQUE_A]-(r:Regle)
WHERE r.type <> "majoration"
RETURN chemin, lien
```

## Schéma du graphe

```
(:Produit {ref, designation, dimensions, prixAchatHtCentimes, prixVenteHtCentimes, tempsPoseHeures,
           performance, typePerformance, sourceCatalogue})
   ├─[:APPARTIENT_A]─►(:Categorie {nom})◄─[:S_APPLIQUE_A]─(:Regle {code, type, condition, tauxTva,
   │                                                       seuil, operateur, majorationPosePct,
   │                                                       mentionObligatoire, sourceReglementaire})
   └─[:FOURNI_PAR]──►(:Fournisseur {nom})─[:A_NEGOCIE]─►(:Accord {id, actifDeclare, remisePct,
                                                                  dateFin, note})

(:Client {nom})◄─[:POUR_CLIENT]─(:Chantier {note, annee, logement, usage, incertitudes})
                                     │
                                     └─[:CONTIENT]─►(:OuvrageReleve {passage, ouvrage, quantite, materiau,
                                                       cotes, remplacement, remplacementPassage,
                                                       incertitudes, motif})
                                                       └─[:CORRESPOND_A {confiance}]─►(:Produit)

(:Client)◄─[:POUR_CLIENT]─(:Devis {num, date, ville, montant, tva, statut, relance, remarque})
    ▲                          └─[:COMPREND]─►(:Ouvrage {nom})─[:CORRESPOND_A {confiance}]─►(:Produit)
    └──────[:POUR_CLIENT]─(:Pose {id, date, equipe, ville, heuresPrevues,      ▲
                                  heuresReelles, ecartPct, note})─[:POSE_DE]───┘
```

- Notes : unicité de `Client.nom` et `Chantier.note` ; un ouvrage est identifié par son passage dans
  son chantier. `MERGE … ON CREATE SET` : relançable sans doublon, un nœud déjà chargé ne change pas.

- Contrainte d'unicité par type de nœud : `ref`, `nom`, `code`, `nom`, `id`.
- Montants en centimes entiers, dates au format Date de Neo4j.
- Une valeur inconnue est une propriété absente.
- Index plein texte `recherche_referentiel` (analyseur `french`) sur les produits, les catégories
  et les fournisseurs.
- Effectifs : 14 produits, 9 règles, 5 accords, 6 fournisseurs, 7 catégories.
- **Choix :** les 3 règles MAJ-CHNT (majorations du temps de pose) sont chargées **sans `tauxTva`**.
  L'Excel leur donne 5,5 %, mais elles ne servent jamais à déterminer une TVA. Un test vérifie
  cette absence.

## Activité de l'atelier : devis et poses

Les 95 devis, leurs 175 lignes et les 109 poses de la base SQLite des imports (`data/clean/base.db`)
sont chargés dans le graphe, sans LLM (`ingestion/activite_sqlite.py`, `graphe/chargement_activite.py`).

- **Un seul client par personne :** « M. et Mme Gaudin » (suivi des devis) est ramené au client
  « Gaudin » de la note de chantier (même règle sans titre, casse ni accent que pour les questions).
  Un devis des Gaudin est donc relié à leur note, et la note à ses produits et à leurs règles.
- **Types d'ouvrage :** les lignes de devis et les poses nomment un type (« Fenêtre PVC 2 vantaux »),
  pas une référence. Chaque type est relié aux produits par la règle des notes (`lier`) : type,
  matériau, vantaux. « Fenêtre alu 1 vantail » n'a aucun produit (KL-FEN-ALU-01 a 2 vantaux) : pas de
  lien approchant.
- **Rien n'est complété :** un statut vide reste inconnu (22 devis), une pose sans heures réelles
  n'est pas comptée dans les dépassements.
- **Relançable :** `MERGE` sur `Devis.num`, `Pose.id` (date|équipe|client|ouvrage) et `Ouvrage.nom` ;
  les propriétés sont remplacées (un statut qui change est mis à jour) et les liens refaits.

À la question, deux sujets s'ajoutent à l'outil du LLM, toujours un seul appel :
- `devis` : filtres client, statut (`en_attente` = envoyé ou relancé), ouvrage, `a_relancer` (envoyé ou
  relancé depuis au moins 10 jours, la règle des alertes) ; calcul liste, nombre, total, plus élevé,
  plus faible ;
- `pose` : filtres client, équipe, ouvrage, `depassement` (écart de plus de 10 %, la règle des alertes).

Le code filtre, compte et rédige ; chaque devis cité est en source, et la note du client est ajoutée
quand il en a une. La page ouverte (`page` dans la requête, envoyée par Woody) est donnée au LLM :
sur la page Devis, « combien sont signés ? » est une demande sur les devis.

## Lancement

Depuis la racine du projet, avec le venv :

```bash
python -m backend.question_referentiel.graphe.chargement  # charge l'Excel dans Neo4j (relançable)
python -m backend.question_referentiel.ner.extraction_entites extraire  # notes → notes_chantier.json (1 requête Groq par note)
python -m backend.question_referentiel.ner.extraction_entites extraire note_02.txt  # seulement cette note, les autres gardées
python -m backend.question_referentiel.ner.extraction_entites charger   # notes_chantier.json validé → Neo4j (relançable)
python -m backend.question_referentiel.graphe.chargement_activite  # devis et poses de data/clean/base.db → Neo4j (relançable)
python -m uvicorn backend.main:app --reload           # API sur http://127.0.0.1:8000 (/docs)
```

Tests :

```bash
python -m pytest -m "not groq"                        # tout sauf l'appel réel : 298 tests
python -m pytest -m "not neo4j and not groq"          # sans réseau : 270 tests
python -m pytest -m groq -s                           # le test réel avec Groq (1 requête)
```

Essai réel sur 17 questions, dont 7 pièges (vrai Groq, vraie base, une requête par question) :

```bash
python -m backend.question_referentiel.evaluation.essai_reel            # toutes les questions
python -m backend.question_referentiel.evaluation.essai_reel 3 7        # seulement les questions 3 et 7
```

Les réponses brutes sont ajoutées à `data/clean/essai_reel_groq.jsonl` (ignoré par Git). Le verdict
« juste » est proposé par le script et se valide à la main. La variable `ESSAI_BUDGET` (40 par
défaut) plafonne les requêtes d'un lancement.

**Résultat de l'essai du 17/12/2026 :** 10 questions justes sur 10 **après les corrections apportées
pendant l'essai, sur ces mêmes questions** (schéma des outils qui refusait `null`, date de fin et
compte des accords transmis au LLM). Ce n'est donc pas une évaluation indépendante : elle reste à
faire sur des questions que le module n'a jamais vues (`backend/question_referentiel/evaluation/evaluation_ab.py`).

**Questions pièges (11 à 17), même jour, après le passage à une réponse écrite par le code :** 7 justes
sur 7, là encore **après des corrections apportées pendant l'essai, sur ces mêmes questions** (champs
de l'outil rendus obligatoires, catégories du catalogue listées dans la description du produit).

Évaluation A/B (référentiel entier dans le prompt, contre ce module), à lancer quand
`backend/question_referentiel/evaluation/questions.csv` existe :

```bash
python -m backend.question_referentiel.evaluation.evaluation_ab         # une seule passe, réponses brutes dans data/clean/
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
  8 000 tokens par minute. Une question coûte une seule requête : environ 100 questions par jour. Le pré-devis utilise la même clé avec un autre
  modèle (`openai/gpt-oss-20b`) ; la documentation de Groq dit que les limites s'appliquent « au
  niveau de l'organisation » mais les donne modèle par modèle, sans dire si les deux modèles
  partagent le quota du jour. Un compteur sur les 60 dernières secondes laisse partir les appels
  tout de suite et ne fait attendre que si 10 requêtes ou 8 000 tokens sont déjà atteints : une
  question prend en général moins de 2 s, plus en cas de rafale. Limite par minute atteinte quand
  même : attente puis nouvel essai. Quota du jour épuisé : erreur 503 « Quota du jour Groq épuisé ».

- **Accords :** pas d'historique, un seul accord par fournisseur (identifiant = nom du fournisseur).
  Les accords du référentiel sont des données de démonstration.
- **Chargement :** il ajoute et met à jour, mais ne supprime rien. Une ligne retirée de l'Excel, ou
  un produit qui change de catégorie, laisse l'ancien nœud ou l'ancien lien. Dans ce cas, vider la
  base puis recharger.
- **Conditions non vérifiables :** Sw ≥ 0,3, remplacement d'un élément existant, porte donnant sur
  l'extérieur. Elles sont signalées en réserve, pas vérifiées.
- **Recherche par mots-clés :** elle trouve les mots du catalogue (désignation, référence,
  catégorie, fournisseur). Quand le nom d'une catégorie correspond, seuls ses produits sont gardés
  (« baie » ne propose pas le volet « bloc-baie »). Un synonyme absent du catalogue ne trouve rien :
  pas de recherche sémantique, le mode hybride avec embeddings a été abandonné.
- **Extraction par le LLM :** il peut reformuler au lieu de recopier. Observé en réel : pour « une
  bibliothèque sur mesure », il a envoyé « Agencement sur mesure » ; la réponse a alors porté sur les
  deux agencements (même taux, donc juste, mais moins précise). S'il omet le produit, le code demande
  « De quel produit s'agit-il ? ».
- **Bâtiment :** une année n'est retenue qu'après un des mots de `[batiment]`, à trois mots au plus
  (« maison individuelle construite en 1978 »). Une tournure plus éloignée est ignorée, et l'âge est
  alors demandé.
- **Dates d'accord :** formats compris : « 15 janvier », « 1er mars 2027 », « 15/01 », « 15/01/2027 »,
  « 2027-01-15 », « aujourd'hui ». « Dans trois semaines » ou « à Noël » donnent une demande de précision.
- **Âge du logement :** seuls une année ou un âge chiffrés sont compris. « Maison ancienne » ne
  suffit pas et donne une demande de précision. Le calcul se fait en années civiles, à la date du
  serveur.
- **Plusieurs sujets dans une même question :** le statut retenu est le plus prudent :
  `precision_requise`, puis `donnee_manquante`, puis `repondu`.
- **Demande « produit » :** elle renvoie tous les produits trouvés. L'obligation de demander lequel
  ne s'applique qu'à la TVA.
- **Prix :** ils ne sont pas transmis au LLM, le calcul de prix est hors périmètre.
- **Référentiel relu à chaque question :** c'est adapté à 14 produits, à revoir pour un gros
  catalogue.
- **Analyse par le LLM :** elle n'est pas déterministe. Un seul test la vérifie réellement (marqué
  `groq`) ; les essais réels ont servi à corriger le module, l'évaluation indépendante est à venir.
- **Syntaxe Neo4j :** `db.index.fulltext.queryNodes` fonctionne mais est signalé comme déprécié
  par AuraDB (Cypher 25), au profit de la clause `SEARCH`. Le pilote affiche un avertissement à
  chaque recherche. À migrer quand la syntaxe `SEARCH` du plein texte aura été vérifiée.
- **Connexion à AuraDB sous Windows :** la racine SSL.com manque dans le magasin de certificats de
  Python. Le bundle `certifi` est utilisé, et la vérification TLS reste active.
- **AuraDB Free** se met en pause après 72 h sans activité. `/health` et la route de question
  renvoient alors une erreur 503 explicite.
- **Notes de chantier :**
  - extraction faite sur 4 notes seulement, et corrigée sur ces mêmes notes : les règles (client,
    type, attributs, garde-fous) n'ont pas été éprouvées sur des notes jamais vues ;
  - la règle du client attend une majuscule (« gaudin » écrit en minuscules n'est pas reconnu) et ne
    lit qu'un seul nom : deux noms propres après « chez » ou « M. » la font échouer, et le LLM décide ;
  - le rattachement compare type, vantaux, matériau et marque ; pas les cotes ni la couleur. Les liens
    `a_valider` sont gardés tels quels : la TVA est donnée si tous les candidats ont la même décision ;
  - le remplacement n'est lu que dans la note : la question ne peut pas l'établir ;
  - une `precision_requise` n'a pas de source, même quand l'âge manque dans la note (comportement
    existant du module) ;
  - le chargement ne modifie pas un nœud existant : une note relue après correction de l'outil exige
    de supprimer son chantier avant de recharger ;
  - les notes 01 et 03 n'ont pas de réponse brute du LLM conservée (voir « Provenance du JSON »).
- **Base partagée :** l'instance AuraDB contient aussi des nœuds `Attestation`, `Condition`, une
  relation `EXIGE` et des liens `S_APPLIQUE_A` des majorations vers les catégories, créés hors de ce
  module (probablement la branche `feat/25-woody-graphe`). Les 3 tests de `graphe/test_chargement.py` qui
  comparent les effectifs et les règles à l'Excel échouent tant que ces liens existent. La TVA n'est
  pas touchée : une majoration n'est jamais choisie pour une catégorie.
- **Pré-devis :** le module pré-devis calcule la TVA avec sa propre logique. Les deux modules
  peuvent donner des résultats différents tant qu'ils ne partagent pas `determiner_tva`.
