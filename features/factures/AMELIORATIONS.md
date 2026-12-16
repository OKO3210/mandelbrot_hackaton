# Évolutions prévues — factures fournisseurs

## Dépôt et traitement en ligne

Permettre au menuisier de déposer une facture fournisseur par glisser-déposer sur le site. Réutiliser `features/factures/factures_fournisseurs.py` pour extraire les données du scan et afficher la facture, ses lignes et les alertes dans un formulaire modifiable.

Avant l'enregistrement, demander une validation humaine des champs extraits ou déduits, notamment des quantités calculées à partir du total HT. Après validation, enregistrer la facture et ses lignes dans la base de données du projet, puis actualiser la liste affichée sur le site.

À prévoir : accepter les formats de fichiers choisis pour l'interface, gérer les erreurs OCR, détecter les doublons (fournisseur + numéro de facture), conserver le lien avec le scan d'origine et éviter qu'une facture non validée soit enregistrée comme définitive.

**État :** à développer. Le traitement actuel produit `data/clean/Factures.csv` et `data/clean/Lignes_facture.csv` à partir des scans de `data/raw/`.

## Export SQL et qualité des données (implémenté)

Ajouter un export vers deux tables SQL à partir des données extraites, tout en conservant les CSV dans `data/clean/` :

- `facture_fournisseur` : `num_facture`, `fournisseur`, `date_facture`, `total_ht`, `taux_tva`, `montant_tva`, `total_ttc`, `fichier_source`, `controle_ok` ;
- `facture_ligne` : `num_facture`, `ref_fournisseur`, `designation`, `quantite`, `pu_ht`, `montant_ht`.

Le script exporte les deux tables dans `data/clean/factures.sqlite3` et conserve les CSV. Il remplace les tables lors d'un import complet. `controle_ok` vérifie la somme des lignes (tolérance 0,05 €), HT + TVA = TTC et les champs nécessaires. Les anomalies sont conservées dans `facture_fournisseur`. Les champs illisibles sont `NULL` en base et seule la référence au scan est stockée. L'intégration à la future base commune reste à faire.

## Données déduites à confirmer (implémenté)

Le script propose la quantité 7 de `PF-PVC` sur la facture `2026/5758` à partir du total HT. La quantité validée et son montant restent `NULL` et `controle_ok` reste faux. Une étape de validation humaine sera nécessaire pour confirmer ou corriger les champs proposés.
