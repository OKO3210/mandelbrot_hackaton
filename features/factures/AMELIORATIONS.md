# Évolutions prévues — factures fournisseurs

## Dépôt et traitement en ligne

Permettre au menuisier de déposer une facture fournisseur par glisser-déposer sur le site. Réutiliser `features/factures/factures_fournisseurs.py` pour extraire les données du scan et afficher la facture, ses lignes et les alertes dans un formulaire modifiable.

Avant l'enregistrement, demander une validation humaine des champs extraits ou déduits, notamment des quantités calculées à partir du total HT. Après validation, enregistrer la facture et ses lignes dans la base de données du projet, puis actualiser la liste affichée sur le site.

À prévoir : accepter les formats de fichiers choisis pour l'interface, gérer les erreurs OCR, détecter les doublons (fournisseur + numéro de facture), conserver le lien avec le scan d'origine et éviter qu'une facture non validée soit enregistrée comme définitive.

**État :** à développer. Le traitement actuel produit `data/clean/Factures.csv` et `data/clean/Lignes_facture.csv` à partir des scans de `data/raw/`.
