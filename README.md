# Multi-Agent Healthcare Information Assistant

Patient-centred decision support built on FastAPI, LangGraph and React. Clinicians register a patient,
upload that patient's reports and chest X-rays, run a multi-agent analysis, and review the results over
time. **It is research / educational decision support, not a medical device and not a diagnosis.**

## Workflow

1. **Patients** – create a patient (a permanent `pat_<12 hex>` ID is generated once and never changes), search
   by name or ID, open the profile.
2. **Upload inside the profile** – every file is linked to the selected patient by URL, never by file content.
   A Patient ID printed in a document is only optional metadata:
   - no ID in the document → accepted, identity marked *not independently verified*;
   - same ID → marked verified;
   - **different ID → warning that blocks analysis** until you confirm the file belongs to this patient or remove it.
     The file is never silently re-assigned.
3. **Validate, then analyse** – `POST /patients/{id}/validate` lists warnings, blocking files, duplicates and what
   will be analysed. Each run gets a unique `run_id`; earlier analyses are never overwritten.
4. **Review** – Case Overview (current vs historical medications), Timeline, detected Changes (proposals you
   accept or dismiss), Evidence Explorer (View Source highlights the text on the source page), X-ray pipeline with
   Grad-CAM, Drug Interactions, Smart Medical Chat, and a professional PDF report.

## Agents

`document_agent` (text, OCR, rule-based extraction) → `patient_history_agent` + `drug_interaction_agent`;
`xray_agent` (DenseNet121 `densenet121-res224-all` + Grad-CAM); `evidence_agent`; `report_agent`.
The former *Medical Knowledge Agent* was **replaced** by Smart Medical Chat (below); Redis (used only by its cache)
was removed.

### Smart Medical Chat (floating chat bubble)
One chat, two kinds of questions:
- **About the open patient** ("What medicines does the patient take?", "Compare the glucose results") – facts are
  looked up deterministically in that patient's records only; the LLM (if `OPENROUTER_API_KEY` is set) rewrites them as
  friendly Markdown and its text is rejected if it adds any number or citation not in the facts.
- **General medical questions** ("What are the symptoms of pneumonia?", "Is there an interaction between X and Y?") –
  answered **only from documented sources**: the bundled MedlinePlus notes (`app/rag/knowledge_base`), live MedlinePlus
  and FDA drug-label lookups (`MEDICAL_SOURCES_ONLINE=true`), and the drug-interaction dataset. Every statement carries a
  numbered, clickable source; if no source is found the chat says so. Arabic questions are supported when the LLM is on.
General medical questions **require the LLM**: if it is not configured or unreachable the chat shows a clear red error
(`status: llm_unavailable`) instead of guessing; `GET /chat/status` reports whether the AI is configured and really responding.
Questions that are neither about the patient nor medical get a friendly "I only help with medical topics" reply, and asking
the same question again (or "explain again") makes the assistant change its wording.
Follow-up questions are understood in context ("and her allergies?", "why?"). Identical LLM and source lookups are cached
(**Redis** when `REDIS_URL` is set — `docker compose` starts one — otherwise an in-memory cache); cache keys contain the patient
facts, so changed records are never answered from stale text, and re-asking a question re-words it instead of replaying the cache.
It never diagnoses or advises starting/stopping medicines.

### Design rules enforced in code
- Facts come from deterministic database lookups; an LLM (optional) may only rephrase retrieved excerpts and its
  output is validated against them.
- Extraction never guesses: dose, frequency and route are separate fields; IDs, filenames and headings are never
  medications; a lab reference range and abnormal flag appear **only if the document states the range**.
- Drug interactions have three states: `interaction_found`, `no_interaction_found`, `not_evaluated`. Missing data
  is never reported as safe. Each pair is evaluated once and "Losartan" equals "Losartan 50 mg once daily".
- A changed lab value or medication is a *proposal* for review, never a diagnosis; only an explicit accept changes the profile.
- X-ray scores are model outputs, not diagnoses or calibrated probabilities. Pipeline stages show what actually ran.

## API (main routes)

| Area | Routes |
|---|---|
| Patients | `POST/GET /patients` (`?search=`), `GET/PATCH/DELETE /patients/{id}` (409 `possible_duplicate`, retry with `?confirm_duplicate=true`) |
| Files | `POST/GET /patients/{id}/files`, `GET …/files/{fid}`, `…/content`, `…/pages/{n}/image?highlight=`, `POST …/acknowledge-identity`, `DELETE …/files/{fid}` |
| Analysis | `POST /patients/{id}/validate`, `POST /patients/{id}/analyses` (202; 409 on blocking files), `GET …/analyses[/{run_id}]`, `GET /analysis/{run_id}/status`, `GET /analysis/{run_id}/artifacts/{name}` |
| Views | `GET /patients/{id}/overview`, `/timeline?order=asc\|desc`, `/changes`, `POST …/changes/{cid}/resolve`, `/evidence?category=&verification=` |
| Chat | `POST /patients/{id}/chat` (patient-scoped; `/chat` requires a `patient_id`) |
| Reports | `GET /reports/{id}`, `GET /reports/{id}/pdf` |

Interactive docs: `http://127.0.0.1:8000/docs`. The legacy `/analysis/run` endpoint is kept.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt            # installs torch, torchxrayvision, pymupdf, reportlab, …
cp .env.example .env                        # add OPENROUTER_API_KEY only if you want optional LLM features
uvicorn app.main:app --reload               # API on :8000

cd frontend && npm install && npm start     # UI on :3000 (REACT_APP_API_URL defaults to http://127.0.0.1:8000)
```

OCR for scanned PDFs needs the **Tesseract** binary (`apt install tesseract-ocr`, optionally `tesseract-ocr-ara`).
Without it, scanned PDFs raise a *blocking* `ocr_unavailable` warning instead of silently returning nothing.
The X-ray weights download automatically from GitHub on first use (cached in `~/.torchxrayvision`).

### Docker
`docker compose up --build` starts the API on :8000 with a volume for `data/`. (Frontend is run with npm as above.)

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

## Database, migrations and backups

SQLite, versioned with `PRAGMA user_version`. On start-up `init_db()` applies pending migrations in a transaction;
**before migrating a database that contains data, a consistent copy is written next to it as
`<db>.bak-v<N>-<timestamp>`**. Migration 1 is additive only (new tables `patient_files`, `run_files`, `run_agents`,
`extracted_findings`, `detected_changes`, `timeline_events`, new columns, indexes, back-filled names and timeline
events); existing patients, runs and reports are preserved. Deleting a patient removes its files, runs, reports,
findings, changes, timeline events and stored images; a file that was used in an analysis cannot be deleted (409)
so saved reports stay traceable.

Manual backup (safe while the API runs):
```bash
python -m scripts.backup_database --output-dir backups --include-files
```
Restore: stop the API, copy the `.db` backup over `DATABASE_PATH`, extract the archives into `UPLOAD_DIR` / `ARTIFACT_DIR`.

## Configuration (environment variables)
`DATABASE_PATH`, `UPLOAD_DIR`, `ARTIFACT_DIR`, `CHROMA_PATH`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`,
`USE_LLM_POLISHING`, `USE_LLM_MEDICAL_QA`, `MEDICAL_SOURCES_ONLINE`, `MEDICAL_SOURCES_TIMEOUT`, `REDIS_URL`, `CACHE_TTL_SECONDS`, `CORS_ORIGINS`. Never commit `.env`.

## Tests
```bash
python -m pytest -q                         # backend + 18-step integration scenario
cd frontend && CI=true npm test -- --watchAll=false && npm run build
```
Tests never depend on files in `data/`: a synthetic DrugBank-shaped database and a synthetic X-ray image are generated
by fixtures (clearly labelled test data; they verify plumbing, not clinical quality). See `docs/VALIDATION_REPORT.md`
for what was and was not verified.


## Retrieval (RAG): ChromaDB + keyword fallback

General medical questions use **hybrid retrieval** over the curated knowledge base (`app/rag/knowledge_base`):
1. **ChromaDB** semantic search (HuggingFace `all-MiniLM-L6-v2` embeddings). The index is built automatically on first use into `CHROMA_PATH` (or run `python scripts/build_knowledge_base.py`). The model is downloaded once from huggingface.co.
2. **Keyword search** adds matches Chroma missed and is the automatic fallback if the model or Chroma is unavailable.

Then MedlinePlus / openFDA / the interaction dataset are added, and the LLM answers only from these sources with validated `[n]` citations.
Settings: `USE_VECTOR_STORE`, `VECTOR_MAX_DISTANCE`. Tested with a real Chroma store and a small test embedder; the real HuggingFace model was not downloadable in the build sandbox.
