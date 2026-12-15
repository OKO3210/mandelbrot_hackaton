# Évolutions prévues — factures fournisseurs

## Dépôt et traitement en ligne

Permettre au menuisier de déposer une facture fournisseur par glisser-déposer sur le site. Réutiliser `features/factures/factures_fournisseurs.py` pour extraire les données du scan et afficher la facture, ses lignes et les alertes dans un formulaire modifiable.

Avant l'enregistrement, demander une validation humaine des champs extraits ou déduits, notamment des quantités calculées à partir du total HT. Après validation, enregistrer la facture et ses lignes dans la base de données du projet, puis actualiser la liste affichée sur le site.

À prévoir : accepter les formats de fichiers choisis pour l'interface, gérer les erreurs OCR, détecter les doublons (fournisseur + numéro de facture), conserver le lien avec le scan d'origine et éviter qu'une facture non validée soit enregistrée comme définitive.

**État :** à développer. Le traitement actuel produit `data/clean/Factures.csv` et `data/clean/Lignes_facture.csv` à partir des scans de `data/raw/`.

## Export SQL et qualité des données

Ajouter un export vers deux tables SQL à partir des données extraites, tout en conservant les CSV dans `data/clean/` :

- `facture_fournisseur` : `num_facture`, `fournisseur`, `date_facture`, `total_ht`, `taux_tva`, `montant_tva`, `total_ttc`, `fichier_source`, `controle_ok` ;
- `facture_ligne` : `num_facture`, `ref_fournisseur`, `designation`, `quantite`, `pu_ht`, `montant_ht`.

Calculer `controle_ok` à partir de la somme des montants des lignes comparée au total HT à 0,05 € près, du contrôle total HT + TVA = TTC, et de la présence des champs nécessaires. Afficher les anomalies et enregistrer les champs illisibles à `NULL` en base. Ne stocker que le nom ou le chemin du scan, jamais l'image dans la base. Intégrer le module à la base de données du projet ; pour un import initial complet, prévoir `to_sql(if_exists="replace")`.

## Données déduites à confirmer

Le script actuel déduit la quantité 7 de `PF-PVC` sur la facture `2026/5758` à partir du total HT. Conserver cette quantité comme proposition distincte de la valeur validée : tant qu'un humain ne l'a pas confirmée, enregistrer `NULL` pour la quantité définitive et garder `controle_ok` à faux. Un contrôle arithmétique seul ne suffit pas à valider un champ illisible sur le scan.
