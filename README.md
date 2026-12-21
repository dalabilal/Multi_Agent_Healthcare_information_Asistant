# HealthSync: Multi-Agent Healthcare Information Assistant

> Graduation project for the **AI Engineer Internship at Cellula Technologies**.

HealthSync organizes a patient's medical files into one reviewable picture. You upload PDF reports, scanned documents
and chest X-rays to a patient's profile. A team of specialized AI agents then reads them, checks medication
interactions, scores the X-ray with a deep-learning model and produces a consolidated, source-linked PDF report.

> ⚠️ **Disclaimer:** this is a research and educational decision-support tool. It is **not** a medical device,
> it does **not** diagnose, and it never advises starting or stopping a medicine. Always confirm results with a clinician.

---

## Features

- **Patient management**: every patient gets a permanent system ID (`pat_…`), and an optional national ID or passport
  number prevents duplicate registrations (stored separately and shown masked).
- **Document understanding**: text from digital PDFs (PyMuPDF), OCR for scanned pages (Tesseract, English + Arabic),
  and rule-based extraction of medications, allergies, conditions, lab results and dates, each linked to its page.
- **Chest X-ray analysis**: pretrained DenseNet121 (TorchXRayVision) gives 18 finding scores, with Grad-CAM heatmaps.
- **Drug interaction check**: every medication pair is checked against a DrugBank-derived dataset, with three honest
  states: `interaction_found`, `no_interaction_found` and `not_evaluated`.
- **Evidence verification**: every claim is re-checked against its source before it reaches the report.
- **Change detection and timeline**: new or changed labs and medications become proposals to accept or dismiss.
- **Smart Medical Chat**: answers questions about the open patient from their records, and general medical
  questions from cited sources (RAG with ChromaDB, MedlinePlus and openFDA).
- **PDF report**: one consolidated report with patient overview, findings, interactions, X-ray results, evidence and limitations.

---

## Architecture

```mermaid
flowchart LR
    UI[React frontend] -->|REST / JSON| API[FastAPI backend]
    API --> WF[LangGraph workflow]
    API --> CHAT[Smart Medical Chat]
    WF --> SUP[Supervisor]
    SUP --> XR[X-ray agent]
    SUP --> DOC[Document agent]
    DOC --> HIS[Patient History agent]
    DOC --> DRG[Drug Interaction agent]
    XR --> EV[Evidence agent]
    HIS --> EV
    DRG --> EV
    EV --> REP[Report + PDF]
    API --- DB[(SQLite)]
    CHAT --- KB[(ChromaDB knowledge base)]
    DRG --- DDB[(Drug interaction DB)]
```

The **Supervisor** runs only the agents that have input; the others are marked `skipped` with a reason.
The X-ray and Document agents run in parallel. All agents share one workflow state, and each one reports its status
(`completed`, `skipped` or `failed`) and execution time live to the UI.

| Agent            | Responsibility                                                                |
| ---------------- | ----------------------------------------------------------------------------- |
| Supervisor       | Plans which agents run based on the available inputs                          |
| Document         | PDF text / OCR, then structured medical facts with page references            |
| X-ray            | Preprocessing, DenseNet121 inference (18 scores), Grad-CAM                    |
| Patient History  | Merges saved profile with document facts (only from safely matched documents) |
| Drug Interaction | Normalizes medication names and checks every pair once                        |
| Evidence         | Verifies each claim against its cited source                                  |
| Report           | Builds the final report (optional LLM summary that may not add facts)         |

<<<<<<< HEAD
### Access from another device (Tailscale)
1. Install [Tailscale](https://tailscale.com/download) on both machines and share the server machine.
2. On the server, add the UI address to `.env`:
   `CORS_ORIGINS=["http://localhost:3000","http://<tailscale-ip>:3000"]`
3. Start the API on all interfaces:
   `uvicorn app.main:app --host 0.0.0.0 --port 8000` (Docker already does this).
4. Start the UI pointing at the server:
   `REACT_APP_API_URL=http://<tailscale-ip>:8000 npm start`
   (PowerShell: `$env:REACT_APP_API_URL="http://<tailscale-ip>:8000"; npm start`)
5. From the other device, open `http://<tailscale-ip>:3000`.

The app has no login, so share it only through a private network like Tailscale, never through a public link.

### Data you must provide (not in the repository)
- **Drug interaction database** (Kaggle DrugBank interaction dataset): put the CSV files in
  `data/drug_interactions/raw/`. The app builds `data/drug_interactions/processed/drug_interactions.db` automatically on
  first use (or run `python scripts/build_drug_database.py`). Column names are auto-detected; only the interaction file
  (two drug-name columns) is required. Without it only the small curated list is available and most pairs are
  honestly reported as `not_evaluated`.
- **Knowledge base index** (legacy RAG module only): `python scripts/build_knowledge_base.py`.
=======
---
>>>>>>> a29861eca8605d10ee286e4d9ceec704d39cd62b

## Tech stack

| Area                | Tools                                                                           |
| ------------------- | ------------------------------------------------------------------------------- |
| Backend             | Python 3.12, FastAPI, Pydantic, SQLite                                          |
| Orchestration       | LangGraph                                                                       |
| Frontend            | React 19, JavaScript                                                            |
| Documents           | PyMuPDF, Tesseract OCR (pytesseract)                                            |
| Computer vision     | PyTorch, TorchXRayVision (DenseNet121 `densenet121-res224-all`), Grad-CAM       |
| Knowledge / RAG     | ChromaDB, `all-MiniLM-L6-v2` embeddings, keyword fallback, MedlinePlus, openFDA |
| LLM (optional)      | OpenRouter                                                                      |
| Reports and caching | ReportLab, Redis (or in-memory)                                                 |
| Deployment          | Docker, Docker Compose                                                          |

---

## Project structure

```
├── app/
│   ├── api/routes/      # REST endpoints (patients, analysis, reports, chat)
│   ├── workflows/       # LangGraph state, nodes and graph
│   ├── agents/          # Supervisor + specialized agents
│   ├── documents/       # PDF reading, OCR, information extraction
│   ├── cv/              # X-ray model, preprocessing, inference, Grad-CAM
│   ├── drugs/           # Medication normalizer, interaction lookup, dataset builder
│   ├── rag/             # Knowledge base, chunking, embeddings, ChromaDB
│   ├── services/        # Business logic (files, analysis, chat, timeline, PDF, …)
│   ├── database/        # SQLite connection and versioned migrations
│   └── main.py          # FastAPI app
├── shared/schemas.py    # Shared data models used by all agents
├── frontend/            # React app
├── scripts/             # Build drug DB / knowledge base, backups
├── tests/               # Backend tests
├── Dockerfile
└── docker-compose.yml
```

---

## Getting started

### Prerequisites

- Python 3.12+ and Node.js 18+
- [Tesseract OCR](https://github.com/tesseract-ocr/tesseract), including the Arabic language pack if you need Arabic OCR
- _(Optional)_ an [OpenRouter](https://openrouter.ai) API key for the chat's general medical answers and LLM summaries

### 1. Backend

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
uvicorn app.main:app --reload      # http://127.0.0.1:8000  (API docs: /docs)
```

The X-ray model weights download automatically on first use.

### 2. Drug interaction data (not included in the repository)

Put the Kaggle DrugBank interaction CSV files in `data/drug_interactions/raw/`. The database is built automatically
on first use, or you can build it manually:

```bash
python scripts/build_drug_database.py
```

### 3. Frontend

```bash
cd frontend
npm install
npm start                          # http://localhost:3000
```

To use a backend on another machine, set `REACT_APP_API_URL` (for example `http://<server-ip>:8000`) before
`npm start`, and add the frontend address to `CORS_ORIGINS` in `.env`.

### Docker (backend + Redis)

```bash
docker compose up -d --build
```

Data is kept in the `app-data` volume. After changing the code, rebuild with `--build`.
Never use `docker compose down -v`: it deletes the volumes and all saved patients.

---

## Configuration

Main settings in `.env` (see `.env.example`):

| Variable                                      | Purpose                                                   |
| --------------------------------------------- | --------------------------------------------------------- |
| `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`      | Optional LLM for chat answers and report summaries        |
| `USE_LLM_MEDICAL_QA`, `USE_LLM_POLISHING`     | Turn LLM features on or off                               |
| `MEDICAL_SOURCES_ONLINE`                      | Live MedlinePlus / openFDA lookups for the chat           |
| `USE_VECTOR_STORE`                            | ChromaDB semantic search (keyword search is the fallback) |
| `DATABASE_PATH`, `UPLOAD_DIR`, `ARTIFACT_DIR` | Storage locations                                         |
| `REDIS_URL`                                   | Cache (in-memory when empty)                              |
| `CORS_ORIGINS`                                | Allowed frontend addresses (JSON list)                    |

Never commit your `.env` file.

---

## How to use

1. **Create a patient**: name, age and sex, plus an optional ID number.
2. **Upload files** in the patient's _Files_ tab: PDF reports or PNG/JPEG chest X-rays (max 10 MB).
   Documents whose printed patient ID differs from the patient are blocked until you confirm or remove them.
3. **Analyze**: watch each agent's progress live.
4. **Review** the tabs: Overview, Timeline, Files, Analyses, Chest X-ray (with Grad-CAM), Medicine safety, Evidence
   and What changed?
5. **Download the PDF report**, or ask follow-up questions in the floating chat.

---

## Testing

```bash
python -m pytest -q
cd frontend && CI=true npm test -- --watchAll=false
```

Tests use synthetic data only (a generated drug database and X-ray image). They verify the software, not clinical accuracy.

---

## Limitations

- X-ray scores are model outputs: they are **not diagnoses** and not calibrated probabilities. The model was used
  pretrained; it was not fine-tuned or formally evaluated in this project.
- Grad-CAM shows where the model looked; it is an interpretability aid, not proof of a finding.
- "No interaction found" does **not** mean a combination is safe: the dataset's coverage is incomplete.
- Extraction is rule-based and English-oriented; OCR quality depends on the scan.
- There is no user authentication yet: run it only on a trusted or private network.

---

## Acknowledgments

- **Cellula Technologies**, for the AI Engineer Internship and project guidance
- [TorchXRayVision](https://github.com/mlmed/torchxrayvision), for the pretrained chest X-ray models
- DrugBank-derived interaction dataset (Kaggle)
- [MedlinePlus](https://medlineplus.gov) and [openFDA](https://open.fda.gov), for medical reference content

## Team

- _Name_: Maymona Khanfar
- _Name_: Dalah Al-Hashlamon
