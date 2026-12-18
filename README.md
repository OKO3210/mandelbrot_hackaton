# Copilote · Ateliers Michel

Hackathon MD5 Data & IA × Mandelbrot (décembre 2026). Un copilote web pour Bruno, menuisier : pré-devis à partir d'une note de chantier, lecture des factures fournisseurs, données nettoyées en SQL, alertes et tableau de bord. Toutes les données sont **fictives** (kit pédagogique).

**En ligne** : <https://copilote-ateliers-michel-2bkf.onrender.com> (instance gratuite : la première page met environ une minute à se réveiller).

Équipe : Harold, Jiek, Nassim, Rodrigue, Omar.

## Vidéos de présentation

- [Présentation sérieuse du projet](docs/videos/Presentation%20serieuse.mp4)
- [Présentation humoristique de la mascotte Woody](docs/videos/Presentation%20mascotte%20IA%20-%20humoristique.mp4)


## Architecture

```
mandelbrot_hackaton/
├── backend/                 API FastAPI (Python)
│   ├── main.py              une seule application : branche les routers et sert frontend/
│   ├── demarrer.py          démarrage en ligne : données du Secret File → base.db → API
│   ├── config.py            tous les chemins + lecture du .env
│   ├── pre_devis/           note de chantier → pré-devis validé      /api/pre-devis, /api/referentiel
│   ├── factures/            scans de factures → OCR → validation     /api/factures
│   ├── donnees/             nettoyage des tableurs → data/clean/base.db
│   ├── alertes/             accords expirés, poses en dépassement
│   ├── tableau_de_bord/     indicateurs (devis, CA, produits, équipes)
│   ├── question_referentiel/ question au référentiel : graphe Neo4j + Groq   /api/referentiel/question
│   ├── chatbot/             Woody, l'assistant de chaque page               /api/woody/question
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
│   ├── factures/
│   └── chatbot/             bulle de Woody, injectée sur chaque page
├── data/
│   ├── referentiels/        référentiel Excel (produits, règles RGE/TVA, accords)   à copier, jamais sur GitHub
│   ├── raw/                 données brutes du kit                                   à copier, jamais sur GitHub
│   ├── exemples/            exemples de démonstration du pré-devis                  versionné
│   ├── clean/               sorties des scripts + base.db                           ignoré
│   └── factures-local/      factures déposées depuis l'appli                        ignoré
├── Dockerfile               image pour Render (Python 3.12 + Tesseract)
├── requirements.txt
└── .env.example             variables d'environnement à copier en .env
```

```
navigateur ──► /                 frontend/index.html
           ──► /pre-devis/       frontend/pre-devis/      ──► /api/pre-devis/*  ──► Groq (extraction) · Whisper (dictée)
           ──► /factures/        frontend/factures/       ──► /api/factures/*   ──► Tesseract (OCR)
           ──► Woody (chaque page)                        ──► /api/woody/*      ──► Neo4j + Groq, regex en secours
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
- Le filtre de période porte sur les indicateurs, le graphique et les derniers devis. Les délais des alertes sont comptés à la dernière date des données (1er déc. 2026), pas à la date du jour. Le menu Paramètres conserve les seuils dans le navigateur.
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

## Mettre en ligne (Render)

Service web **Docker** sur Render, construit depuis `main` avec le `Dockerfile`. Les données ne vont pas sur GitHub : Render les reçoit dans un **Secret File**.

1. Sur son PC : `python -m backend.demarrer emballer` crée `donnees.zip.b64` (référentiel + kit, sans les scans, 57 Ko, ignoré par Git).
2. Render → Environment → Secret Files : fichier `donnees.zip.b64`, coller son contenu.
3. Variables d'environnement : celles de `.env.example` (`GROQ_API_KEY`, `NEO4J_*`, `GROQ_URL`, `GROQ_MODELE`), plus `WHISPER_MODELE=tiny` (512 Mo de mémoire sur l'offre gratuite).
4. Au démarrage, `python -m backend.demarrer` extrait les données, reconstruit `base.db` puis lance l'API.

Le graphe Neo4j (AuraDB) est chargé une fois depuis un PC, avec les commandes du [README du référentiel](backend/question_referentiel/README.md).

## Tester

```bash
python -m pytest -m "not neo4j and not groq"   # sans réseau
python -m pytest -m "not groq"                 # avec Neo4j, sans appel au LLM
```

## Documentation des modules

- [Pré-devis](backend/pre_devis/README.md)
- [Factures fournisseurs](backend/factures/README.md)
- [Données](backend/donnees/README.md)
- [Question au référentiel et graphe](backend/question_referentiel/README.md)

## Limites connues

- Le pré-devis validé est affiché dans la page mais n'est pas encore enregistré.
- La dictée télécharge le modèle Whisper « small » au premier usage (plusieurs centaines de Mo).
- L'OCR des factures utilise le modèle anglais de Tesseract (`-l eng`).
- Aucune authentification pour l'instant.
- En ligne, le disque de Render est effacé à chaque redémarrage : la base est reconstruite depuis le kit et les factures validées en ligne sont perdues.
- En ligne, la dictée utilise le modèle Whisper « tiny », moins précis que « small » en local.
- Woody et l'extraction des notes partagent le quota gratuit de Groq : au-delà, Woody répond par son moteur de secours.
