# Policy Compliance Assistant

**HCLTech Future Ready AI Engineer Hackathon, Use Case 2: AI-powered policy document Q&A and compliance evidence assistant**

A document-grounded assistant for employees and auditors. It answers policy questions **only from
the indexed documents**, shows the exact document, version, section, page and quote behind every
statement, flags superseded, unknown or conflicting versions, compares clauses across documents,
and **abstains** when the documents do not support an answer. Access is role-based, and every answer
is written to an audit log.

> It provides document-grounded information, not legal or compliance approval.

![Architecture and request flow](architecture.png)

---

## Contents

1. [Highlights](#highlights)
2. [Quick start](#quick-start)
3. [Using the app](#using-the-app)
4. [How it works](#how-it-works)
5. [Functional requirements](#functional-requirements)
6. [Evaluation](#evaluation)
7. [API](#api)
8. [Project structure](#project-structure)
9. [Configuration](#configuration)
10. [Security assumptions](#security-assumptions)
11. [Limitations and next steps](#limitations-and-next-steps)
12. [Data sources](#data-sources)

More detail: **[GUIDE.md](GUIDE.md)** has every command, the questions to ask per role, and how to inspect the database.

---

## Highlights

- **Cited, verified answers.** The model may only cite a passage ID and an exact quote. Each quote is checked against the source text, and the document, version, section and page are filled from the index, never generated.
- **Hybrid retrieval.** Dense embeddings and BM25 keyword search are fused with Reciprocal Rank Fusion, then reranked by a cross-encoder.
- **Abstains instead of guessing.** A confidence gate declines weak matches before the LLM is called. A grounding check turns inferred or unverifiable answers into abstentions.
- **Version-aware.** It prefers the current approved version, flags superseded, unknown, draft and not-yet-effective documents, and pulls in the current version when only an old one was retrieved.
- **Conflict detection.** When two documents disagree, it reports a conflict with both sources instead of merging them.
- **Clause comparison.** Shows side-by-side differences between two documents or versions, with citations from each side.
- **Accounts and roles.** Sign-up and login with scrypt password hashing and session tokens. The role is read from the account on the server. Employees see public documents only; auditors also see restricted ones. Creating an auditor account needs an access code.
- **Audit trail.** Every answer and comparison is logged: who asked, the sources, model, prompt version and thresholds. Restricted quotes are redacted in the log.
- **Measured.** A 49-item golden set covers retrieval, citations, grounding, abstention and leakage, with a retrieval ablation.
- **Runs anywhere.** As a local Python app or with Docker Compose.

---

## Quick start

### Prerequisites

- Python 3.11
- An **OpenAI** API key (default `gpt-4.1-mini`) or a **Google Gemini** API key
- Docker Desktop (optional, for the container setup)

### 1. Install

```bash
git clone <repo-url> policy-compliance-assistant
cd policy-compliance-assistant
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then edit .env: add your API key and choose an AUDITOR_SIGNUP_CODE
```

### 2. Index the sample policies

```bash
python -m backend.services.ingestion_service --seed
```
This indexes 7 documents into 852 chunks, in about 10 seconds. The embedding and reranker models
download on the first run.

### 3. Run

```bash
# terminal 1: backend
uvicorn backend.main:app --reload            # http://localhost:8000/docs

# terminal 2: frontend
streamlit run frontend/app.py                # http://localhost:8501
```

### Or with Docker

```bash
docker compose up -d --build
```

| Service | URL |
|---|---|
| Frontend | http://localhost:8503 |
| Backend / Swagger | http://localhost:8001/docs |

The backend indexes the sample policies on its first start. Data is kept in `./docker-data/`.
Stop with `docker compose down`. The Docker host ports (8001 / 8503) avoid clashing with a local
run on 8000 / 8501; change them with `BACKEND_PORT` / `FRONTEND_PORT`.

---

## Using the app

1. Open the frontend and **create an account**: full name, a unique username, a password of at
   least 8 characters with a letter and a number, and a role. Choosing **Auditor** requires the
   `AUDITOR_SIGNUP_CODE` from `.env`.
2. After login the app greets you: **"Hello {name}, you are an Employee / Auditor"**.

| Page | Employee | Auditor |
|---|---|---|
| Ask a question | ✅ public documents, 5 example questions | ✅ public + restricted, 5 example questions |
| Compare policies | ✅ public documents | ✅ all documents |
| Policy library / Manage documents | View only | Upload (PDF, DOCX, TXT + metadata), delete |
| Audit history | – | All questions with user, sources, settings, feedback; CSV export |
| Evaluation | – | Offline metrics, ablation chart, failure analysis, live usage |

### Try these questions

| Question | Role | Expected behaviour |
|---|---|---|
| When must travel expense claims be submitted? | Employee | **15 days**, citing Travel Policy v2.0, Section 4 |
| What did the old travel policy say about the claim deadline? | Employee | 30 days, with a "superseded by v2.0" warning |
| Can I claim my home internet bill? | Employee | **Conflict**: Remote Work Guidelines vs Travel Policy v2.0, with an unknown-status warning |
| Are exceptions automatically approved? | Employee | **Abstains**: exceptions are mentioned, but approval is not stated |
| What pay does an employee receive while suspended pending inquiry? | Employee | **Abstains**: the answer is in a restricted SOP |
| Same question | Auditor | **50% of basic salary**, citing the restricted SOP; the audit log stores the quote as `[REDACTED]` |

[GUIDE.md](GUIDE.md) has about 40 more questions with their expected answers.

---

## How it works

### Ingestion
`backend/services/ingestion_service.py`, `document_processing/`

1. **Upload** a PDF, DOCX or TXT file with optional metadata. A SHA-256 hash rejects duplicates.
2. **Parse** with PyMuPDF (font-based heading detection; repeated headers, page numbers and table-of-contents pages removed; ligatures and curly quotes normalised), python-docx (heading styles and tables) or plain text.
3. **Extract metadata** (version, effective date, status, classification, "supersedes") from the document and merge it with the form. The form wins; disagreements produce warnings; the **most restrictive access level always wins**.
4. **Chunk by section**: text is grouped under its heading, then split with `RecursiveCharacterTextSplitter` (800 characters, 120 overlap). A chunk never spans two sections. Text broken by a page break is re-joined, and each chunk keeps its page range and a citation label.
5. **Embed** with `all-MiniLM-L6-v2` (384 dimensions, normalised; the title and section are prepended for context) into **ChromaDB** (cosine). Register the document in **SQLite**. A failure at any step rolls back all three stores.

### Answering a question
`backend/services/generation_service.py`

| # | Step | What happens |
|---|---|---|
| 1 | Access filter | The role (read from the account) maps to allowed access levels; the filter is applied inside the vector and keyword search |
| 2 | Hybrid search | ChromaDB cosine top 20 plus BM25 top 20 (BM25 is built only from chunks the role may see), fused with RRF |
| 3 | Rerank | Cross-encoder `ms-marco-MiniLM-L-6-v2` scores each passage; keep the top 5 |
| 4 | Confidence gate | Abstain without calling the LLM unless best similarity ≥ 0.35 **and** best relevance ≥ 0.05 |
| 5 | Version resolver | Registry lookup: flag superseded / unknown / draft / future / multiple-approved; add the current approved version's passage |
| 6 | LLM | LangChain + `gpt-4.1-mini` (or Gemini), temperature 0, structured output: status, answer, citations as `chunk_id` + exact quote, `directly_stated` |
| 7 | Grounding check | Drop citations to passages that were not provided; verify each quote verbatim; downgrade to abstain if the answer was inferred or no quote verifies |
| 8 | Audit + respond | Write the audit record (restricted quotes redacted) and return the answer with citations and warnings |

Possible outcomes: `answered`, `conflict`, `needs_clarification`, `abstained`, `error`.

### Clause comparison
`backend/services/comparison_service.py`

Both documents must be visible to the role (otherwise 404). The top 3 passages per document are
retrieved with a per-side relevance gate, so a side that does not address the topic is reported as
"not stated", never guessed. The LLM returns aspects (`changed`, `only_in_a`, `only_in_b`, `same`).
Each citation must come from its own side and its quote must verify. A version note says which
document is current.

---

## Functional requirements

| ID | Requirement | Status | Implementation |
|---|---|---|---|
| FR-01 | Document ingestion | ✅ Done | PDF / DOCX / TXT parsers; title, version, effective date kept or flagged `unknown` |
| FR-02 | Indexing / retrieval | ✅ Done | Section-aware chunks; ChromaDB + BM25 + RRF + cross-encoder |
| FR-03 | Grounded Q&A | ✅ Done | Citations with document, version, section, page and a verified quote |
| FR-04 | Version awareness | ✅ Done | `version_service`: approved preferred; superseded, unknown and conflicting versions flagged |
| FR-05 | Clause comparison | ✅ Done | `/api/compare`, side by side with per-side citations |
| FR-06 | No-answer handling | ✅ Done | Confidence gate, `directly_stated` check, grounding check, clarification status |
| FR-07 | Access controls | ✅ Done | Accounts, server-side roles, pre-retrieval filtering, redacted logs |
| FR-08 | Feedback / audit | ✅ Done | `audit_logs` + `feedback` tables; Audit history page |
| FR-09 | Evaluation metrics | ✅ Done | `evaluation/run_evaluation.py`; Evaluation page |

---

## Evaluation

```bash
python -m evaluation.run_evaluation                  # full run, ~35 LLM calls
python -m evaluation.run_evaluation --retrieval-only # no LLM calls
python -m evaluation.run_evaluation --judge          # adds LLM-judge faithfulness
```

**Golden set** (`evaluation/datasets/`):
- 20 Q&A questions (direct, version, conflict, unknown version, clarification, public PDFs, auditor-only)
- 11 abstention and leakage probes
- 3 comparisons
- 15 retrieval-only paraphrase and keyword queries

Expected passages are identified by file name and section or text, so they survive re-indexing.

**Latest results** (`gpt-4.1-mini`, prompt `qa-v3`; full report in `evaluation/results/`):

| Area | Metric | Result |
|---|---|---|
| Retrieval | Recall@5 / Hit@1 / MRR / nDCG@5 | 0.97 / 0.77 / 0.87 / 0.90 |
| Answers | Status accuracy / answer correctness | 100% / 100% |
| Citations | Citation hit rate / precision / quotes verified / numeric grounding | 100% / 0.90 / 100% / 100% |
| Abstention | Recall / precision / false-abstention rate | 100% / 100% / 0% |
| Security | Restricted leaks (4 employee probes) | **0** |
| Comparison | Accuracy (3 cases) | 100% |
| Latency | Median per request | 2.8 s |

**Retrieval ablation** (35 queries):

| Set-up | Hit@3 | Recall@5 | MRR | nDCG@5 |
|---|---|---|---|---|
| Dense only | 0.91 | 0.93 | 0.85 | 0.86 |
| + BM25 (hybrid, RRF) | 0.94 | 0.94 | 0.87 | 0.89 |
| + Cross-encoder rerank | **0.97** | **0.97** | **0.87** | **0.90** |

**Known weaknesses:**
- **Hit@1 is 0.77.** v1 and v2 of the travel policy rerank equally; the version resolver still produces the current answer.
- **Citation precision is 0.90.** One company-policy answer also cited an IRS passage with similar wording.
- **One retrieval miss.** "CFO sign-off for foreign trips" was a synonym gap.
- **Small dataset.** The set is small and mostly synthetic, so treat these numbers as a sanity check, not a production guarantee.

### Tests

```bash
pytest -q                                   # 152 tests, no API calls (fake LLM)
RUN_LIVE_TESTS=1 pytest -m live             # 1 test against the real LLM
```

---

## API

All routes except `/api/health` and `/api/auth/*` need `Authorization: Bearer <token>`. Interactive docs are at `/docs`.

| Method | Route | Role | Purpose |
|---|---|---|---|
| POST | `/api/auth/signup` | – | Create an account (auditor needs the access code) |
| POST | `/api/auth/login` | – | Returns a session token and the user |
| GET | `/api/auth/username-available` | – | Live username check |
| GET | `/api/auth/me` · POST `/api/auth/logout` | any | Current user · revoke the token |
| POST | `/api/ask` | any | Grounded answer with citations and `audit_id` |
| POST | `/api/compare` | any | Clause comparison of two documents on a topic |
| GET | `/api/docs`, `/api/docs/{id}` | any | Documents visible to the role (restricted ones return 404 for employees) |
| POST | `/api/docs/upload` · DELETE `/api/docs/{id}` | auditor | Upload and index · delete |
| POST | `/api/feedback` | any | Rate an answer (employees: their own answers only) |
| GET | `/api/audit-logs`, `/api/audit-logs/{id}` | auditor | Audit trail with feedback |
| GET | `/api/evaluation/runs`, `/api/evaluation/runs/{id}` | auditor | Evaluation reports |
| GET | `/api/health` | – | Status, indexed chunks, active model |

---

## Project structure

```
policy-compliance-assistant/
├── backend/
│   ├── main.py                 FastAPI app, routers, error handlers
│   ├── api/routes/             auth, documents, chat (/ask), comparison, feedback, audit, evaluation
│   ├── core/                   config (pydantic-settings), security (bearer token -> user -> role), dependencies
│   ├── schemas/                Pydantic request/response and LLM output models
│   └── services/               ingestion, retrieval, generation, version, grounding, comparison,
│                               access, audit, auth
├── document_processing/        PDF / DOCX / TXT parsers, text cleaning, metadata extraction, chunking
├── retrieval/                  embeddings, ChromaDB store, BM25, RRF, hybrid retriever, reranker
├── llm/                        chat-model factory (OpenAI / Gemini), answer generator, prompt manager, prompts/
├── database/                   SQLite schema + migrations, repositories
├── frontend/
│   ├── app.py                  entry point: login gate + role-based navigation
│   ├── views/                  Login, Ask, Compare, Documents, Audit history, Evaluation
│   ├── components/             sidebar/session, answer display, citations, feedback, uploader
│   └── api_client.py           HTTP client (bearer token)
├── evaluation/                 datasets/, retrieval/, generation/, abstention/, run_evaluation.py, results/
├── tests/                      152 tests (API, access control, auth, ingestion, retrieval, versioning, ...)
├── data/sample_policies/       5 synthetic + 2 public documents, seed_metadata.json, generator script
├── Dockerfile, docker-compose.yml, .dockerignore
├── architecture.png / .svg     architecture and request-flow diagram
├── GUIDE.md                    operator and demo guide
└── requirements.txt, .env.example, pytest.ini
```

The Streamlit pages live in `frontend/views/`, not `pages/`: Streamlit treats a `pages/` folder as an
old-style multipage app whose pages can be opened directly, which would bypass the login gate.

---

## Configuration

Settings are read from `.env` (see `.env.example`).

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `openai` | `openai` or `gemini` |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | – , `gpt-4.1-mini` | OpenAI access |
| `GOOGLE_API_KEY`, `GEMINI_MODEL`, `LLM_THINKING_BUDGET` | – , `gemini-3.5-flash`, `1024` | Gemini access |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Changing it requires re-indexing (`--seed --reset`) |
| `RERANKER_MODEL` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | Cross-encoder |
| `TOP_K` | `5` | Passages given to the LLM |
| `CONFIDENCE_THRESHOLD` / `RERANK_THRESHOLD` | `0.35` / `0.05` | Confidence gate |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `800` / `120` | Chunking |
| `AUDITOR_SIGNUP_CODE` | empty (auditor sign-up disabled) | Required to create auditor accounts |
| `SESSION_TTL_HOURS` | `12` | Login session lifetime |
| `CHROMA_DIR`, `SQLITE_PATH`, `UPLOAD_DIR` | `data/...` | Storage locations |
| `BACKEND_URL` | `http://localhost:8000` | Used by the frontend |

---

## Security assumptions

- **Passwords** are stored only as salted scrypt hashes and cannot be recovered; they can be reset.
- **Sessions** use random bearer tokens. Only their SHA-256 hash is stored; they expire after 12 hours and are revoked on logout.
- **Roles** come from the user record on the server; client headers cannot change them. Auditor accounts need an access code.
- **Restricted content** is filtered before retrieval: the vector search filters on access level, and the BM25 index is built only from permitted chunks. It never reaches an employee's prompt or answer. Restricted documents return 404 rather than 403, so their existence is not revealed.
- **Audit logs** store chunk IDs, not chunk text. Quotes from restricted documents are redacted. Answer summaries are kept so auditors can review them; only auditors can read the logs.
- **Prompt injection.** Passage text is treated as data; the system prompt tells the model to ignore instructions inside passages.
- **Secrets** live in `.env`, which is excluded from git and from the Docker image. Containers run as a non-root user.
- **Data** is synthetic or public-domain only.

---

## Limitations and next steps

- Local accounts instead of SSO; no rate limiting or login-attempt history.
- No OCR: scanned PDFs are rejected with a clear error.
- DOCX files have no fixed pages, so their citations go to section level.
- Heading detection is heuristic; complex layouts such as IRS tables can create extra headings.
- The evaluation set is small and mostly synthetic.
- The frontend session lives in the browser tab, so a refresh requires logging in again.

Next: SSO, OCR, a larger real-world evaluation set, rate limiting and login history.

---

## Data sources

| Document | Type | Access | Notes |
|---|---|---|---|
| Travel and Expense Policy v1.0 (PDF) | Synthetic | Public | Superseded; 30-day claims |
| Travel and Expense Policy v2.0 (DOCX) | Synthetic | Public | Approved; 15-day claims |
| Leave Policy v3.1 (TXT) | Synthetic | Public | Approved |
| Remote Work Guidelines (DOCX) | Synthetic | Public | No version or status, on purpose; conflicts with Travel v2.0 |
| Disciplinary Investigation SOP v1.2 (PDF) | Synthetic | **Restricted** | Auditor only |
| The Employer's Guide to the FMLA (PDF, 76 pages) | U.S. Department of Labor | Public | U.S. Government work (public domain), via govinfo.gov |
| IRS Publication 463 (2025, PDF, 62 pages) | Internal Revenue Service | Public | U.S. Government work (public domain), via irs.gov |

The synthetic documents describe a fictional company, Nimbus Retail Pvt Ltd. Regenerate them with
`python data/sample_policies/generate_synthetic.py`.

---

## Tech stack

Streamlit · FastAPI + Pydantic · LangChain · OpenAI `gpt-4.1-mini` / Google Gemini · ChromaDB · SQLite ·
sentence-transformers (`all-MiniLM-L6-v2` embeddings, `ms-marco-MiniLM-L-6-v2` cross-encoder) ·
rank-bm25 · PyMuPDF · python-docx · pytest · Docker
