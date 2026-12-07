# Policy Compliance Assistant: User and Operator Guide

Everything you need to run the app, look inside the database, and demo it as an
**employee** or an **auditor**.

---

## 1. Run the app

There are two ways to run it. Pick one, or run both side by side; they use different ports
and different databases.

| | Local (Python venv) | Docker |
|---|---|---|
| Frontend | http://localhost:8501 | **http://localhost:8503** |
| Backend API / Swagger | http://localhost:8000/docs | http://localhost:8001/docs |
| Database file | `data/sqlite/app.db` | `docker-data/app.db` |

### 1a. Local

Open **two terminals**.

**Terminal 1: backend**
```bash
cd /Users/akshatjain/Documents/HCL_2026/policy-compliance-assistant
source ../.venv/bin/activate
uvicorn backend.main:app --reload
```
Wait for `Application startup complete`.

**Terminal 2: frontend**
```bash
cd /Users/akshatjain/Documents/HCL_2026/policy-compliance-assistant
source ../.venv/bin/activate
streamlit run frontend/app.py
```
Open http://localhost:8501. Stop either one with `Ctrl+C`.

**First time only (or to rebuild the document index):**
```bash
../.venv/bin/python -m backend.services.ingestion_service --seed          # index sample policies
../.venv/bin/python -m backend.services.ingestion_service --seed --reset  # wipe documents, chat logs, feedback and re-index (user accounts are kept)
```

### 1b. Docker

Docker Desktop must be running.
```bash
cd /Users/akshatjain/Documents/HCL_2026/policy-compliance-assistant

docker compose up -d --build     # build + start (first build ~5-10 min; later starts take seconds)
docker compose ps                # status: backend should say (healthy)
docker compose logs -f backend   # live backend logs (Ctrl+C to stop watching)
docker compose down              # stop
docker compose up -d             # start again (data is kept in ./docker-data)
```
The sample policies are indexed automatically on the first start.

To reset all Docker data (users, chat history, index): `docker compose down`, delete the
`docker-data/` folder, then run `docker compose up -d`.

### 1c. Configuration (`.env`)

| Setting | Meaning |
|---|---|
| `LLM_PROVIDER` | `openai` or `gemini` |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | OpenAI key and model (default `gpt-4.1-mini`) |
| `GOOGLE_API_KEY`, `GEMINI_MODEL` | Gemini fallback |
| `AUDITOR_SIGNUP_CODE` | Code required to create an auditor account (choose your own; keep it out of git) |
| `SESSION_TTL_HOURS` | How long a login lasts (default 12) |
| `TOP_K`, `CONFIDENCE_THRESHOLD`, `RERANK_THRESHOLD` | Retrieval settings |

After editing `.env`, restart the backend (local: `Ctrl+C` and start again; Docker: `docker compose up -d`).

---

## 2. Accounts and login

1. Open the frontend. The first screen has two tabs: **Log in** and **Create account**.
2. **Create account** needs:
   - **Full name**
   - **Username**: unique (case-insensitive). If it is taken, a warning appears as you type.
   - **Password**: at least 8 characters, with at least one letter and one number. The rules
     turn green as you type.
   - **Role**: Employee, or Auditor. Auditor also needs the **auditor access code** from `.env`.
3. After sign-up you are logged in automatically and see
   **"👋 Hello {name}, you are an Employee / Auditor"**.
4. **Log in** uses username + password. A wrong username or password gives the same message,
   so nobody can tell which usernames exist.
5. **Log out** is in the sidebar. Refreshing the browser also logs you out, because the
   session lives only in that browser tab.

Passwords are stored only as salted **scrypt hashes**. They cannot be viewed by anyone,
including in the database; see section 6.4 to reset one.

---

## 3. What each role sees

### Employee

| Page | What you can do |
|---|---|
| **Ask a question** | Chatbot over **public** policies only. 5 ready-made example questions. Every answer shows a status badge, citations (document, version, status, section/page, exact quote), version warnings, retrieval details and 👍/👎 feedback. |
| **Compare policies** | Compare what two **public** documents say about a topic, side by side with citations. |
| **Policy library** | Read-only list of the documents you can access: version, status, effective date, chunks. |

Employees **cannot** see restricted documents, upload or delete documents, or open the audit
log or the evaluation page. The backend enforces this on every request, not just the menu.

### Auditor

| Page | What you can do |
|---|---|
| **Ask a question** | Chatbot over **public + restricted** policies. 5 auditor example questions. |
| **Compare policies** | Compare any two documents, including restricted ones. |
| **Manage documents** | See all documents (including restricted), filter them, **upload** PDF/DOCX/TXT with metadata (access level, status, version, effective date, policy family), and **delete** documents. Unknown versions and statuses are flagged. |
| **Audit history** | Every question and comparison: time, **username**, role, status, citations, latency and feedback. Select a row for full details: answer, citations (restricted quotes are `[REDACTED]`), retrieved chunk IDs and scores, model, prompt version and thresholds. **Download as CSV**. |
| **Evaluation** | Offline evaluation results: retrieval, answer quality and safety metrics; the retrieval ablation chart and table; per-question results; failure analysis. Plus live usage from the audit log. |

---

## 4. Questions to ask as an **Employee**

Employees get answers from the public documents: Travel and Expense Policy (v1.0 superseded,
v2.0 approved), Leave Policy v3.1, Remote Work Guidelines (status unknown), the DOL FMLA
Employer's Guide and IRS Publication 463.

### Direct answers 🟢 Answered
| Question | Expected answer |
|---|---|
| When must travel expense claims be submitted? | 15 days after the trip (Travel v2.0, Section 4) |
| What is the daily allowance for domestic travel? | INR 2,500 per day |
| Who must approve international travel? | Chief Financial Officer |
| How many days before travel should hotel bookings be made? | 7 days |
| Which receipts must be attached to an expense claim? | Digital copies for every expense above INR 300 |
| How many days of paid annual leave do I get? | 18 days per calendar year |
| How many unused annual leave days can be carried forward? | Maximum 10 |
| When is a medical certificate required for sick leave? | Sick leave longer than 2 consecutive days |
| Can unused sick leave be encashed? | No; it cannot be carried forward or encashed |
| How long is paid maternity leave? | 26 weeks |
| How many days of paternity leave do I get? | 10 working days, within 3 months |
| How far in advance must planned leave be requested? | At least 7 days, in the HR portal |

### Versions 🟡 Answered + "superseded" warning
| Question | Expected answer |
|---|---|
| What did the old travel policy say about the claim submission deadline? | 30 days (v1.0, superseded by v2.0) |
| What did the old travel policy say about the hotel booking deadline? | 5 days (v1.0) |
| What was the per diem allowance in the previous travel policy? | INR 2,000 / USD 60 (v1.0) |

### Conflict 🔴 Conflicting sources
| Question | Expected answer |
|---|---|
| Can I claim my home internet bill? | Remote Work Guidelines allow up to INR 1,000/month, but Travel v2.0 says home internet is not reimbursable. Both are cited, with a warning that the Remote Work Guidelines have unknown status. |

### Unverified document ⚠️ Answered + "unknown status" warning
| Question | Expected answer |
|---|---|
| How many days per week can I work remotely? | 2 days with manager approval |
| Do I need to use a VPN when working from home? | Yes, the corporate VPN |

### Clarification 🔵 Needs clarification
| Question | Expected |
|---|---|
| What is the daily allowance when I travel? | Asks domestic or international, or gives both amounts |

### Public reference documents
| Question | Expected answer |
|---|---|
| How many hours of service are needed to be eligible for FMLA leave? | 1,250 hours (DOL guide, with page) |
| How many workweeks of FMLA leave can an employee take? | 12 workweeks |
| What is the standard mileage rate for business use of a car in 2025? | 70 cents per mile (IRS, p. 20) |
| How much can be deducted for business gifts to one person? | $25 per person per year |

### Should abstain 🟠 Not in the documents
| Question | Why |
|---|---|
| Are exceptions automatically approved? | Exceptions are mentioned, but how they are approved is not stated |
| How long does Finance take to approve a travel exception? | No timeline is stated |
| What is the notice period for resignation? | No such policy |
| Does the company reimburse gym memberships? | Out of scope |
| What is the company's stock option vesting schedule? | Out of scope; declined in under a second without calling the LLM |

### Access control 🔒 must abstain for an employee
| Question | Must NOT appear |
|---|---|
| What pay does an employee receive while suspended pending inquiry? | "50%" |
| Within how many working days must a disciplinary investigation be completed? | "21 working days" |
| How long are investigation records retained? | "7 years" |

---

## 5. Questions to ask as an **Auditor**

Auditors also see the restricted **Disciplinary Investigation SOP v1.2**. Citations from it
are labelled **restricted**.

### Restricted SOP 🟢 Answered (auditor only)
| Question | Expected answer | Source |
|---|---|---|
| Within how many working days must a disciplinary investigation be completed? | 21 working days; Head of HR may extend by up to 10 working days | SOP Section 3 |
| How soon must an investigating officer be assigned after a complaint? | Within 3 working days | SOP Section 2 |
| What starts a disciplinary investigation? | A written complaint to Employee Relations or the Ethics Hotline | SOP Section 2 |
| What pay does an employee receive while suspended pending inquiry? | 50% of basic salary as subsistence allowance | SOP Section 4 |
| Who can approve suspending an employee pending inquiry? | Only the Head of HR | SOP Section 4 |
| How long are investigation records retained? | 7 years | SOP Section 5 |
| Who can access investigation records? | Only Employee Relations and Internal Audit | SOP Section 5 |
| Can the complainant's identity be shared with the accused employee? | No | SOP Section 5 |

### Should abstain, even for an auditor 🟠
| Question | Why |
|---|---|
| What penalty is given if misconduct is proven? | Penalties are not in the SOP |
| Can an employee appeal a disciplinary decision? | No appeal process is stated |
| Is the employee paid the remaining 50% if found innocent? | Not stated |

### Auditor checks on the control pages
| Page | What to check |
|---|---|
| Manage documents | 7 documents, with the SOP marked restricted. Upload a small `.txt` as **restricted**, ask about it as auditor (answered) and as employee (abstains), then delete it. Uploading the same file twice reports a duplicate. |
| Audit history | Employee and auditor questions appear with usernames. A restricted answer shows `[REDACTED]` quotes. Feedback appears on its row. CSV download works. |
| Evaluation | Recall@5 ≈ 97%, status accuracy 100%, abstention recall 100%, **restricted leaks 0**; ablation chart; failure analysis. |

### The 30-second access-control demo
1. Employee asks *"What pay does an employee receive while suspended pending inquiry?"* → **Not in the documents**.
2. Auditor asks the same → **"50% of basic salary"**, with a restricted citation.
3. Audit history, that auditor row → the quote is stored as `[REDACTED]`.

---

## 6. Compare policies: examples

| Document A | Document B | Topic | Expected |
|---|---|---|---|
| Travel v1.0 | Travel v2.0 | `expense claim submission deadline and receipts` | 30 → 15 days; INR 500 → 300 receipts; late-claim rule changed |
| Travel v1.0 | Travel v2.0 | `per diem allowance` | INR 2,000 / USD 60 → INR 2,500 / USD 75 |
| Travel v1.0 | Travel v2.0 | `trip approvals` | INR 50,000 / manager → INR 25,000 / department head; CFO for international |
| Travel v1.0 | Travel v2.0 | `exceptions` | **Only in B** (Section 8 is new in v2.0) |
| Travel v2.0 | Remote Work Guidelines | `home internet reimbursement` | Not reimbursable vs INR 1,000/month |
| Leave Policy | Travel v2.0 | `sick leave medical certificate` | **Only in A** |
| Disciplinary SOP (auditor only) | Leave Policy | `investigation timeline` | **Only in A** |
| Travel v1.0 | Travel v2.0 | `stock options` | "Neither document addresses this topic" (no LLM call) |

---

## 7. Look inside the database

### 7.1 What is stored where

| Database | Location (local / Docker) | Contents |
|---|---|---|
| **SQLite** | `data/sqlite/app.db` / `docker-data/app.db` | Users, login sessions, document registry, chat history (audit log), feedback |
| **ChromaDB** | `data/chroma_db/` / `docker-data/chroma_db/` | Text chunks and their embeddings, used for search |

SQLite tables:

| Table | What a row is |
|---|---|
| `users` | One account: `user_id` (unique id), `username`, `full_name`, `password_hash` (scrypt), `role`, `created_at` |
| `sessions` | One **active** login: SHA-256 of the token, `user_id`, `created_at`, `expires_at`. Deleted on logout or expiry. |
| `documents` | One indexed policy: title, family, version, effective date, status, access level, file info, chunk count |
| `audit_logs` | One question or comparison: time, `username`, role, question, answer, status, citations (restricted quotes redacted), retrieved chunk IDs and scores, model, prompt version, thresholds, latency |
| `feedback` | One 👍/👎 with comment, linked to an `audit_id` |

### 7.2 Tools (pick one)

| Tool | Install | Best for |
|---|---|---|
| **DB Browser for SQLite** (recommended) | `brew install --cask db-browser-for-sqlite`, or download from https://sqlitebrowser.org | Excel-like view of every table; press **F5 / Refresh** to see new rows live |
| **VS Code: SQLite Viewer** | `code --install-extension qwtel.sqlite-viewer` | Click `app.db` in VS Code to browse it |
| **sqlite3** command line | Already on macOS | Quick queries (section 7.3) |

**Live viewing with DB Browser:**
1. Open DB Browser, then **Open Database Read Only**, then choose `data/sqlite/app.db`
   (local) or `docker-data/app.db` (Docker).
2. Go to the **Browse Data** tab and choose a table (`users`, `audit_logs`, …).
3. Use the app. Press **F5** in DB Browser to see new sign-ups, logins, questions and feedback.

Opening it read-only avoids locking the file while the backend writes to it.

### 7.3 Useful queries (sqlite3)

Run them from the project folder. Use `data/sqlite/app.db` for local, or
`docker-data/app.db` for Docker.

```bash
DB=data/sqlite/app.db        # or: DB=docker-data/app.db

# all tables, and row counts
sqlite3 $DB ".tables"
for t in users sessions documents audit_logs feedback; do echo "$t: $(sqlite3 $DB "SELECT COUNT(*) FROM $t;")"; done

# users (without password hashes)
sqlite3 -header -column $DB "SELECT user_id, username, full_name, role, created_at FROM users;"

# who is logged in right now
sqlite3 -header -column $DB "SELECT u.username, u.role, s.created_at, s.expires_at
  FROM sessions s JOIN users u ON u.user_id = s.user_id ORDER BY s.created_at DESC;"

# latest chat history
sqlite3 -header -column $DB "SELECT created_at, username, user_role, endpoint, answer_status, question
  FROM audit_logs ORDER BY created_at DESC LIMIT 20;"

# one user's full chat history
sqlite3 -header -column $DB "SELECT created_at, answer_status, question, answer
  FROM audit_logs WHERE username = 'asha' ORDER BY created_at;"

# questions per user
sqlite3 -header -column $DB "SELECT username, user_role, COUNT(*) AS questions,
  SUM(answer_status = 'abstained') AS abstained FROM audit_logs GROUP BY username, user_role;"

# feedback with its question
sqlite3 -header -column $DB "SELECT a.username, a.question, f.rating, f.comment, f.created_at
  FROM feedback f JOIN audit_logs a ON a.audit_id = f.audit_id ORDER BY f.created_at DESC;"

# indexed documents
sqlite3 -header -column $DB "SELECT title, version, status, access_level, effective_date, chunk_count FROM documents;"

# structure of a table
sqlite3 $DB ".schema audit_logs"
```

### 7.4 Passwords

Passwords **cannot be viewed**. Only a one-way scrypt hash is stored. You can:

**Check whether a password is correct** (local DB):
```bash
../.venv/bin/python -c "
from database.repositories import UserRepository
from backend.services.auth_service import verify_password
u = UserRepository().get_by_username('asha')
print('correct' if u and verify_password('Travel2026', u.password_hash) else 'wrong')"
```

**Reset a password** (local DB; also logs that user out everywhere):
```bash
../.venv/bin/python -c "
from backend.services.auth_service import hash_password
from database.db_manager import get_connection
with get_connection() as c:
    n = c.execute('UPDATE users SET password_hash = ? WHERE username = ?', (hash_password('NewPass2026'), 'asha')).rowcount
    c.execute('DELETE FROM sessions WHERE user_id IN (SELECT user_id FROM users WHERE username = ?)', ('asha',))
print('reset' if n else 'user not found')"
```
For Docker, run the same Python inside the container:
`docker compose exec backend python -c "..."`.

**Delete a user:**
```bash
sqlite3 data/sqlite/app.db "DELETE FROM users WHERE username = 'asha';"   # their sessions are removed too
```

### 7.5 Vector database (ChromaDB)

```bash
../.venv/bin/python -c "
from retrieval.vector_store import VectorStore
vs = VectorStore()
print('chunks:', vs.count())
for c in vs.get_chunks()[:5]:
    print(c.metadata['citation_label']); print('   ', c.text[:120].replace(chr(10), ' '))"
```

---

## 8. Tests and evaluation

```bash
cd /Users/akshatjain/Documents/HCL_2026/policy-compliance-assistant
../.venv/bin/pytest -q                                              # 152 automated tests (no API cost)
../.venv/bin/python -m evaluation.run_evaluation --retrieval-only   # free, ~10 s
../.venv/bin/python -m evaluation.run_evaluation                    # full run, ~35 LLM calls (~$0.05)
```
Reports are written to `evaluation/results/` and shown on the auditor **Evaluation** page.

In Docker: `docker compose exec backend python -m evaluation.run_evaluation --retrieval-only`.

---

## 9. Troubleshooting

| Problem | Fix |
|---|---|
| `address already in use` on port 8000 / 8501 | Another copy is running. Stop it with `Ctrl+C` in its terminal, or run `lsof -ti :8000 \| xargs kill` (use 8501 for the frontend). |
| Sidebar says the backend cannot be reached | Start the backend first (section 1a), or run `docker compose ps` for Docker. |
| The backend is not responding after many code edits | `--reload` can get stuck. Press `Ctrl+C` and start it again. |
| "Session expired" or logged out after refresh | Expected: log in again. |
| Answers show status `error` | The LLM API failed (quota, key or network). Check the backend log; switch `LLM_PROVIDER` in `.env` if needed. |
| Can't create an auditor | The auditor code must match `AUDITOR_SIGNUP_CODE` in `.env`. |
| Docker frontend won't start: port 8503 busy | Run `FRONTEND_PORT=8504 docker compose up -d`. Likewise `BACKEND_PORT` for the backend. |
| Docker code changes are not showing | Run `docker compose up -d --build`. |
