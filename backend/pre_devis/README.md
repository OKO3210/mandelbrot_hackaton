# Pré-devis · Ateliers Michel

Bruno colle une note de chantier, vérifie les ouvrages extraits, choisit les références du catalogue et confirme les règles applicables. Le calcul Python utilise le référentiel Excel pour chiffrer les lignes.

## Lancer en local

Depuis la racine du projet, avec Python 3.11 ou plus.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn backend.main:app --reload
```

Ouvrir <http://127.0.0.1:8000/pre-devis/>. Le bouton **Charger l’exemple Gaudin** utilise une extraction préparée et permet de tester le calcul sans clé. La référence du volet Somfy est présélectionnée et son estimation HT s’affiche. Les deux autres ouvrages affichent leur catégorie et restent à chiffrer après sélection de leur référence.

Le bouton **Tester une note sans référence** charge une note fictive et des champs d’extraction préparés. Le moteur retrouve une référence dans l’Excel à partir de la catégorie, des dimensions et des caractéristiques disponibles. Il propose ensuite la TVA. Une référence reste à choisir si plusieurs produits conviennent ou si les dimensions fournies ne correspondent pas au catalogue.

Le bouton **Extraire les ouvrages** envoie la note et les catégories disponibles à Groq. Après extraction, il utilise le même rapprochement catalogue que les exemples. Pour tester une note inédite de bout en bout, renseigner `GROQ_API_KEY` dans le fichier `.env` à la racine (modèle : `.env.example`, jamais versionné) ou dans le terminal avant de lancer Uvicorn. Utiliser uniquement des notes fictives. Avec zsh sur macOS, saisir la clé sans l’afficher ni l’inscrire dans l’historique.

Si une mention générique au singulier suit immédiatement le descriptif chiffrable d’un ouvrage du même type, elle peut être signalée à part pour vérification. Les mentions d’un autre ouvrage ou d’une autre pièce conservent leur ligne.

```zsh
read -rs 'GROQ_API_KEY?Clé Groq : '
export GROQ_API_KEY
python -m uvicorn backend.main:app --reload
```

## Intégration

- `backend/pre_devis/calcul.py` contient le calcul réutilisable depuis Python ou Streamlit.
- `backend/pre_devis/api.py` expose un `router` (calcul et extraction sous `/api/pre-devis/`), inclus dans l’application unique `backend/main.py`. La documentation interactive est disponible sous `/docs`.
- `frontend/pre-devis/` contient la page de démo servie par la même application. Une interface séparée peut appeler l’API. Pour un site sur un domaine distinct, configurer CORS pour ce domaine.
- `backend/pre_devis/referentiel.py` lit les onglets `Grille_Tarifs_Fournisseurs` et `Regles_RGE_2026`.

## Ajouter un produit au catalogue

Ajoute une ligne dans `Grille_Tarifs_Fournisseurs` du classeur `data/referentiels/2-Referentiels-Ateliers-Michel.xlsx`. Renseigne une référence unique, sa catégorie, ses dimensions standard, ses tarifs, ses données de pose et les caractéristiques techniques nécessaires. Redémarre le service pour relire le classeur.

| Ajout | Donnée à renseigner |
|---|---|
| Produit d’une catégorie déjà associée à une règle | Les caractéristiques et tarifs du produit. Le rattachement de la catégorie s’applique par défaut. |
| Produit d’une nouvelle catégorie auquel une règle existante s’applique | Une colonne facultative `Code_Regle_TVA` dans le même onglet. Par exemple, `RGE-PORTE-03` rattache un bloc-porte admissible à la règle des portes d’entrée. L’application continue à vérifier ses critères. |
| Nouvelle règle avec des critères encore absents du moteur | Formaliser les critères de la règle et ajouter un scénario de test avant d’automatiser la proposition. |

## Tester les changements de TVA

Depuis la racine du projet, avec l’environnement virtuel actif :

```bash
python -m unittest discover -s backend/tests -t . -v
```

Duplique un objet de `backend/tests/cas_tva.json`. Donne-lui un nom, renseigne la ligne de devis et indique la règle et le taux attendus (`null` si la TVA reste à confirmer). Les champs `motif_tva_contient` et `action_tva_contient` servent à vérifier les informations utiles dans le dépliant sans figer la phrase complète.

Pour simuler un nouveau produit, renseigne `ajout_catalogue` avec une référence modèle et les colonnes à modifier. Le test ajoute alors cette ligne à une copie temporaire de l’Excel. Les tests utilisent le moteur Python sans lancer le site ni appeler l’IA.

## Déployer sur Render

Créer un **Web Service** gratuit à partir du dépôt GitHub, à la racine du dépôt (là où se trouve `requirements.txt`).

| Paramètre | Valeur |
|---|---|
| Runtime | Python |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `uvicorn backend.main:app --host 0.0.0.0 --port $PORT` |
| Environment | `GROQ_API_KEY`, si vous souhaitez activer l’extraction libre |

Render fournit l’URL publique et redémarre automatiquement le service à la première visite après une mise en veille. Prévoir un délai de démarrage d’environ une minute.

## Hypothèses et limites

- Le tarif HT de vente du catalogue et la pose sont additionnés. Les majorations sélectionnées s’additionnent sur le temps de pose. Valider ces deux hypothèses métier avant tout autre usage.
- La TVA automatique applique les règles fictives du pack. Le module `backend/pre_devis/tva.py` associe des catégories aux règles, vérifie les critères et récupère les taux dans l’onglet `Regles_RGE_2026`. Les critères de logement, de rénovation et d’éligibilité sont vérifiés par ouvrage. L’année ou la date d’achèvement est commune au chantier.
- Une règle peut être choisie manuellement après vérification. Les dimensions standard apparaissent à côté de la référence et le détail explique les critères manquants. Le montant HT peut être calculé tant que la TVA est en attente. L’ancienneté à la limite des deux ans nécessite une vérification.
- Un produit d’une catégorie connue reprend ses règles. Le catalogue peut être enrichi avec des colonnes numériques `Sw`, `Ud` et `Delta_R` pour compléter les fiches techniques. Le `Uw` existant reste employé pour les fenêtres et baies. Redémarrer le service après une mise à jour du fichier.
- Le montant TTC complet est accessible avec une référence, une quantité et une règle TVA proposée ou choisie pour chaque ligne. Pour valider le brouillon, Bruno doit également confirmer chaque référence et ses dimensions. Le brouillon et sa validation sont affichés dans la session de la démo.
- Ce module couvre le pré-devis. Le tableau de bord, le graphe du projet et le stockage durable restent à intégrer avec le groupe.
