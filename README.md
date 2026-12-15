# Mandelbrot Hackaton - Nettoyage de Données

Projet de nettoyage et consolidation des données pour **Ateliers Michel** (menuiserie).

## 📂 Structure du Projet

```
mandelbrot_hackaton/
├── data/
│   ├── raw/                    # Données brutes (ne jamais modifier)
│   │   ├── 2-Referentiels-Ateliers-Michel.xlsx
│   │   └── 01-Tableurs-de-Bruno/
│   │       ├── SUIVI DEVIS 2026 v3 FINAL (2).xlsx
│   │       └── planning poses 2026.xlsx
│   └── clean/                  # Données nettoyées (sorties)
│       ├── *.csv               # Fichiers CSV
│       └── base.db             # Base SQLite consolidée
├── features/
│   ├── nettoyage_referentiel.py    # Nettoyage des règles RGE, accords, produits
│   ├── nettoyage_devis.py          # Nettoyage des devis + ligne_devis
│   ├── nettoyage_poses.py          # Nettoyage du planning des poses
│   ├── sql.py                      # Requêtes SQL de test
│   └── alertes.py                  # Alertes consolidées (accords, poses)
└── README.md                       # Ce fichier
```

## 🚀 Étapes pour Créer la Base de Données

### 1. Préparation des données source

Les fichiers source doivent être dans `data/raw/` :

```
data/raw/
├── 2-Referentiels-Ateliers-Michel.xlsx
│   ├── Onglet 1 : Grille_Tarifs_Fournisseurs (produits)
│   ├── Onglet 2 : Regles_RGE_2026
│   └── Onglet 3 : Accords_Fournisseurs
│
└── 01-Tableurs-de-Bruno/
    ├── SUIVI DEVIS 2026 v3 FINAL (2).xlsx
    │   └── Onglet 1 : [première feuille] (avec header=1)
    │
    └── planning poses 2026.xlsx
        └── Onglet 1 : planning poses (avec header=1)
```

**⚠️ Important :** Ne pas modifier `data/raw/` directement. Ces fichiers sont la source de vérité.

### 2. Exécuter les nettoyages (ordre important)

**Étape 1 : Nettoyage du référentiel**
```bash
python features/nettoyage_referentiel.py
```

Crée dans `data/clean/` et `base.db` :
- `categorie_regle.csv` → table `categorie_regle`
- `accord_fournisseur.csv` → table `accord_fournisseur`
- `regle_rge.csv` → table `regle_rge`
- `produit.csv` → table `produit`

**Étape 2 : Nettoyage des devis**
```bash
python features/nettoyage_devis.py
```

Crée dans `data/clean/` et `base.db` :
- `devis.csv` → table `devis` (95 devis, 0 date NULL, 12 clients distincts)
- `ligne_devis.csv` → table `ligne_devis` (produits éclatés, 8 types)

**Étape 3 : Nettoyage du planning des poses**
```bash
python features/nettoyage_poses.py
```

Crée dans `data/clean/` et `base.db` :
- `planning_pose.csv` → table `planning_pose` (planning détaillé, écarts calculés)

### 3. Résultat : Base Consolidée

`data/clean/base.db` contient maintenant **7 tables** :

| Table | Lignes | Colonnes | Rôle |
|-------|--------|----------|------|
| `categorie_regle` | 7 | (categorie_produit, id_regle) | Mapping catégories → règles RGE |
| `accord_fournisseur` | ~15 | (fournisseur, remise %, date fin, actif) | Accords commerciaux |
| `regle_rge` | ~15 | (id_regle, seuil Uw, TVA, majorations) | Règles d'éligibilité RGE |
| `produit` | ~200 | (ref_produit, fournisseur, prix, Uw, etc.) | Catalogue produits |
| `devis` | 95 | (num_devis, date, client, montant, TVA, statut) | Suivi des devis |
| `ligne_devis` | ~200 | (num_devis, produit) | Produits par devis |
| `planning_pose` | ~300 | (date, equipe, client, heures prévues/réelles, écart) | Planning des poses |

## 🔍 Tester et Analyser

### Requêtes SQL de test
```bash
python features/sql.py
```

Affiche des requêtes de test (produits, devis, prix remisés).

### Alertes consolidées
```bash
python features/alertes.py
```

Affiche :
- 📛 Accords expirés ou inactifs
- ⏰ Accords expirés dans 30 jours
- 📦 Produits avec accord expiré
- ⏱️ Poses avec dépassement de temps
- 📊 Analyse des causes de dépassement

## 📋 Transformations Appliquées

### Nettoyage du Référentiel
- Numériques : "1 470,00 €" → 1470.0, "2,5 h" → 2.5
- Dates : jour en premier, défaut année 2026
- Pourcentages : "5,5%" → 5.5
- Booléens : "Oui"/"Non" → True/False
- Noms colonnes : snake_case
- Espaces : strip sur toutes les colonnes

### Nettoyage des Devis
- Num devis : "D2", "D2026-034" → "D2026-XXX" (3 chiffres)
- Dates : formats mixtes → "AAAA-MM-JJ"
- Client : casse normalisée (titre si majuscules)
- Montant : suppression €, espaces
- Statut : normalisation (signé, envoyé, relancé, brouillon, perdu)
- Doublons : suppression automatique (sauf "doublon ?")

### Nettoyage des Poses
- Semaine : "S2" → 2
- Jour : normalisation (lundi, mardi, mercredi, jeudi, vendredi)
- Date pose : reconstruction depuis semaine ISO + jour
- Heures : float, vide → NULL (jamais 0)
- Écart % : (réelles - prévues) / prévues × 100, arrondi 1 décimale

## ⚠️ Notes Importantes

1. **Pas de modification manuelle** : toutes les données passent par les scripts
2. **Valeurs illisibles** : deviennent NULL + avertissement (jamais inventées)
3. **Dates jour-en-premier** : format "JJ/MM" ou "JJ-MM" accepté
4. **SQLite** : base légère, idéale pour les requêtes analytiques
5. **CSV export** : chaque table est aussi sauvegardée en CSV pour Excel

## 🛠️ Dépendances

- `pandas` : manipulation de données
- `openpyxl` : lecture Excel
- `sqlite3` : base de données (inclus Python)

Installation :
```bash
pip install pandas openpyxl
```

## 📞 Questions ?

Consulte les docstrings des fonctions pour plus de détails.
