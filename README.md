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
│   ├── index.html           accueil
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

Sans le référentiel, le pré-devis ne démarre pas et les tests échouent.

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

Puis <http://127.0.0.1:8000> (accueil), `/pre-devis/`, `/factures/` et `/docs` (documentation de l'API).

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
