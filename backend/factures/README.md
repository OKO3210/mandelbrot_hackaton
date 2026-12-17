# API des factures fournisseurs

Depuis la racine du dépôt, avec Tesseract et son modèle `eng` installés :

```sh
python -m pip install -r requirements.txt
python -m uvicorn backend.main:app
```

La page est sur <http://127.0.0.1:8000/factures/> et la [documentation interactive](http://127.0.0.1:8000/docs). Pour déposer un scan en ligne de commande :

```sh
curl --fail-with-body http://127.0.0.1:8000/api/factures/depots \
  -H 'Content-Type: image/jpeg' -H 'Nom-Fichier: facture.jpg' \
  --data-binary '@chemin/vers/facture.jpg'
```

| Action dans le futur site | Requête |
| --- | --- |
| Déposer un JPEG ou un PNG de 10 Mio maximum | `POST /api/factures/depots`, avec le fichier comme corps brut et le type MIME dans `Content-Type`. L’en-tête facultatif `Nom-Fichier` accepte un nom ASCII. |
| Afficher le brouillon OCR et ses anomalies | `GET /api/factures/depots/{id}` |
| Afficher le scan pendant la vérification | `GET /api/factures/depots/{id}/scan` |
| Valider après correction humaine | `POST /api/factures/depots/{id}/validation` avec le JSON complet des champs corrigés. Le schéma est dans `/docs`. |
| Actualiser les factures validées | `GET /api/factures?limite=50&decalage=0`. La liste exprime les montants en centimes. |

Le dépôt crée un brouillon. Une quantité proposée par l’OCR doit être reportée dans le formulaire seulement après vérification sur le scan. La validation recalcule les montants des lignes, contrôle les totaux et écrit la facture et ses lignes dans la même transaction. Une facture déjà validée pour le même fournisseur et le même numéro renvoie une erreur 409. La comparaison ignore la casse et les espaces répétés.

Les fichiers sont stockés sur disque et leur chemin est conservé dans SQLite. Par défaut, la base et les scans sont dans `data/factures-local/`. Configure `FACTURES_DB_PATH` et `FACTURES_SCAN_DIR` sur des emplacements persistants pour l’intégration. Les tables de validation sont distinctes des exports de traitement par lot. Une reprise des factures historiques ou un changement de moteur SQL sera à adapter à la base principale.

Le `router` de `backend/factures/api.py` est inclus dans l’application unique `backend/main.py`. La page est `frontend/factures/index.html`. L’authentification reste à gérer.
