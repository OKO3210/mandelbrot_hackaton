# Copilote · Ateliers Michel

Hackathon MD5 Data & IA × Mandelbrot (décembre 2026). Un copilote web pour Bruno, menuisier : pré-devis à partir d'une note de chantier, lecture des factures fournisseurs, données nettoyées en SQL, alertes et tableau de bord. Toutes les données sont **fictives** (kit pédagogique).

## Architecture

```
mandelbrot_hackaton/
├── backend/                 API FastAPI (Python)
│   ├── main.py              une seule application : branche les routers et sert frontend/
│   ├── config.py            tous les chemins + lecture du .env
│   ├── pre_devis/           note de chantier → pré-devis validé      /api/pre-devis, /api/referentiel
│   ├── factures/            scans de factures → OCR → validation     /api/factures
│   ├── donnees/             nettoyage des tableurs → data/clean/base.db
│   ├── alertes/             accords expirés, poses en dépassement
│   ├── tableau_de_bord/     indicateurs (devis, CA, produits, équipes)
│   └── tests/
├── frontend/                pages HTML/JS servies par FastAPI
│   ├── index.html           tableau de bord
│   ├── atelier.js           navigation, recherche et paramètres communs
│   ├── style.css            thème et affichage mobile
│   ├── devis/               historique des devis
│   ├── planning/            suivi des poses
│   ├── catalogue/           référentiel produits
│   ├── alertes/             alertes et seuils
│   ├── pre-devis/
│   └── factures/
├── data/
│   ├── referentiels/        référentiel Excel (produits, règles RGE/TVA, accords)   à copier, jamais sur GitHub
│   ├── raw/                 données brutes du kit                                   à copier, jamais sur GitHub
│   ├── exemples/            exemples de démonstration du pré-devis                  versionné
│   ├── clean/               sorties des scripts + base.db                           ignoré
│   └── factures-local/      factures déposées depuis l'appli                        ignoré
├── requirements.txt
└── .env.example             variables d'environnement à copier en .env
```

```
navigateur ──► /                 frontend/index.html
           ──► /pre-devis/       frontend/pre-devis/      ──► /api/pre-devis/*  ──► Groq (extraction) · Whisper (dictée)
           ──► /factures/        frontend/factures/       ──► /api/factures/*   ──► Tesseract (OCR)
scripts    ──► python -m backend.donnees.*                ──► data/clean/base.db ◄── alertes, tableau de bord
```

## Récupérer les données (à la main)

Règle de l'équipe : **aucun fichier de données ne va sur GitHub**, seuls les dossiers existent (`.gitkeep`). Chacun copie le kit `Pack-Marine-Michel-MD5` (posé à côté du dépôt) :

```powershell
Copy-Item ..\Pack-Marine-Michel-MD5\2-Referentiels-Ateliers-Michel.xlsx data\referentiels\
Copy-Item -Recurse ..\Pack-Marine-Michel-MD5\3-Donnees-Ateliers-Michel-FICTIF\* data\raw\
```

Sans le référentiel, le catalogue et le calcul des pré-devis sont indisponibles. Le reste de l’application peut démarrer. Les tests de calcul nécessitent le référentiel.

## Installer

Python 3.11 ou plus. Depuis la racine du projet.

PowerShell (Windows) :
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env      # puis mettre la clé Groq dans .env
```

Bash (macOS, Linux) :
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env             # puis mettre la clé Groq dans .env
```

Le module factures a besoin de [Tesseract](https://github.com/tesseract-ocr/tesseract) installé sur la machine (ce n'est pas un paquet pip).

## Lancer

```bash
python -m uvicorn backend.main:app --reload
```

Ouvrir <http://127.0.0.1:8000>. FastAPI sert directement les pages, les modules JavaScript et les ressources graphiques. Aucun serveur Node ni étape de compilation ne sont nécessaires. La documentation de l’API est disponible sur `/docs`.

Le tableau de bord et les devis utilisent `/api/tableau-de-bord`. Le planning utilise `/api/planning`. Construire la base ci-dessous pour les alimenter et activer les alertes.

- Le graphique compare les ventes facturées du journal VE aux devis signés, par mois ou trimestre. Le taux de signature se calcule sur les devis signés et perdus. Les devis envoyés ou relancés sont en attente.
- Le filtre de période porte sur les indicateurs, le graphique et les derniers devis. Les alertes restent calculées à la date du jour. Le menu Paramètres conserve les seuils dans le navigateur.
- La recherche (Ctrl K ou ⌘ K) ouvre une page, une fiche de devis ou un produit.
- Les exemples de pré-devis et la saisie manuelle fonctionnent sans clé Groq. L’extraction automatique d’une nouvelle note nécessite `GROQ_API_KEY` dans le fichier `.env`.

## Construire la base de données

Dans cet ordre, depuis la racine :
```bash
python -m backend.donnees.nettoyage_referentiel
python -m backend.donnees.nettoyage_devis
python -m backend.donnees.nettoyage_poses
python -m backend.donnees.nettoyage_compta
python -m backend.alertes.alertes                 # affiche les alertes
python -m backend.tableau_de_bord.indicateurs     # affiche les indicateurs
```

Détail des tables et des transformations : [backend/donnees/README.md](backend/donnees/README.md).

## Tester

```bash
python -m unittest discover -s backend/tests -t . -v
```

## Documentation des modules

- [Pré-devis](backend/pre_devis/README.md)
- [Factures fournisseurs](backend/factures/README.md)
- [Données](backend/donnees/README.md)

## Limites connues

- Le pré-devis validé est affiché dans la page mais n'est pas encore enregistré.
- La dictée télécharge le modèle Whisper « small » au premier usage (plusieurs centaines de Mo).
- L'OCR des factures utilise le modèle anglais de Tesseract (`-l eng`).
- Aucune authentification pour l'instant.
