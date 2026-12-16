# Évolutions prévues — factures fournisseurs

## Dépôt et traitement en ligne

L’API accepte les scans JPEG et PNG, lance l’OCR et retourne un brouillon à vérifier. La validation reçoit les données corrigées, contrôle les totaux et enregistre la facture et ses lignes dans SQLite. Les doublons sont bloqués sur le couple fournisseur et numéro de facture. Le scan reste disponible pour la vérification.

Le site principal devra ajouter la zone de glisser-déposer et le formulaire de correction, puis connecter le routeur et configurer le stockage commun. La documentation de l’API décrit les requêtes à utiliser.

## Export SQL et qualité des données (implémenté)

Ajouter un export vers deux tables SQL à partir des données extraites, tout en conservant les CSV dans `data/clean/` :

- `facture_fournisseur` : `num_facture`, `fournisseur`, `date_facture`, `total_ht`, `taux_tva`, `montant_tva`, `total_ttc`, `fichier_source`, `controle_ok` ;
- `facture_ligne` : `num_facture`, `ref_fournisseur`, `designation`, `quantite`, `pu_ht`, `montant_ht`.

Le script exporte les deux tables dans `data/clean/factures.sqlite3` et conserve les CSV. Il remplace les tables lors d'un import complet. `controle_ok` vérifie la somme des lignes (tolérance 0,05 €), HT + TVA = TTC et les champs nécessaires. Les anomalies sont conservées dans `facture_fournisseur`. Les champs illisibles sont `NULL` en base et seule la référence au scan est stockée. L'intégration à la future base commune reste à faire.

## Données déduites à confirmer (implémenté)

Le script propose la quantité 7 de `PF-PVC` sur la facture `2026/5758` à partir du total HT. La quantité validée et son montant restent `NULL` et `controle_ok` reste faux. Une étape de validation humaine sera nécessaire pour confirmer ou corriger les champs proposés.
