# 🌀 LoopBreaker

> *Recognise the pattern. Rewire the response. Become who you choose to be.*

**LoopBreaker** is a personal behavioral loop-breaking and self-reflection app designed to help you notice self-reinforcing behavioral loops in the moment, interrupt them with a targeted circuit breaker, and learn which responses work best for you over time.

- 📖 **[User Manual (USER_GUIDE.md)](USER_GUIDE.md)** — Complete guide to all four tabs (`Journal`, `History`, `Exercises`, `Learn`), the 8-node loop cycle, and data/privacy disclosures.
- 📜 **[Development History (HISTORY.md)](HISTORY.md)** — Chronological story of LoopBreaker's development, architecture pivots, and production hardening.

---

## 🛠 The Stack

- **Frontend:** Flutter (Web / Mobile / Desktop) — 4-tab navigation (`Journal`, `History`, `Exercises`, `Learn`).
- **Backend:** Python + FastAPI — Modular routers (`journal`, `history`, `exercises`), domain logic (`domain.py`), and crisis safety (`crisis.py`).
- **Intelligence:** Google **Gemini Interactions API** (`gemini-3.5-flash-lite` via `GEMINI_API_KEY`) for cloud/low-RAM deployments, or local **Ollama** (`llama3.2:1b`) for offline setups.
- **Database:** Dual-backend storage behind a unified 32-method `Repository` protocol (`repository.py`): **Neo4j** (`db.py`, including AuraDB on Cloud Run) or **SQLite** (`sqlite_db.py`, `DB_BACKEND=sqlite` for local/Raspberry Pi).

---

## 🏗 Project Structure

```text
loop-breaker/
├── .github/workflows/         # CI (pytest + flutter test) & Cloud Run deploy
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app, auth/rate-limit middleware, /analyze
│   │   ├── domain.py          # Arc mapping, adaptive intervention ranking, education
│   │   ├── repository.py      # 32-method Repository Protocol (Neo4j & SQLite parity)
│   │   ├── crisis.py          # Deterministic keyword crisis detection
│   │   ├── ai.py              # Gemini Interactions API & Ollama classification
│   │   ├── db.py              # Neo4j BehavioralStateManager
│   │   ├── sqlite_db.py       # SQLiteStateManager (DB_BACKEND=sqlite)
│   │   └── routers/           # Modular FastAPI routers (journal, history, exercises)
│   └── tests/                 # 368 backend unit, integration & parity tests
├── frontend/
│   ├── lib/
│   │   ├── screens/           # 4-tab HomeShell, Journal, HistoryHub, Exercises, Library
│   │   ├── services/          # ApiClient (with cache invalidation), GoalService, PreferencesService
│   │   └── widgets/           # InterruptionSuccessCard, AiInsightCard, dialogs & charts
│   └── test/                  # 250 Flutter widget & unit tests
├── docs/                      # Architecture, API, Cloud Run & Raspberry Pi guides
├── USER_GUIDE.md              # End-user manual
├── HISTORY.md                 # Project development history
└── README.md
```

---

## 📚 Documentation

- [USER_GUIDE.md](USER_GUIDE.md) — End-user manual & privacy disclosures
- [HISTORY.md](HISTORY.md) — Development history & engineering crises
- [docs/CLOUD_RUN_DEPLOY.md](docs/CLOUD_RUN_DEPLOY.md) — Google Cloud Run deployment guide
- [docs/RASPBERRY_PI_SETUP.md](docs/RASPBERRY_PI_SETUP.md) — Raspberry Pi / low-RAM SQLite + Gemini setup
- [docs/api.md](docs/api.md) — Backend REST API reference
- [docs/overview.md](docs/overview.md) — System overview
- [docs/backend.md](docs/backend.md) — Backend architecture
- [docs/frontend.md](docs/frontend.md) — Frontend architecture
- [docs/data-model.md](docs/data-model.md) — Graph & relational data model
- [docs/runbook.md](docs/runbook.md) — Operations runbook

---

## 🧪 Running Tests

**Backend (368 tests):**
```bash
cd backend
uv run --with-requirements requirements.txt --with pytest --with httpx pytest -v
```

**Frontend (250 tests):**
```bash
cd frontend
flutter analyze && flutter test
```

---

## 🧠 Key Product Capabilities

### 1. Real-Time Loop Interruption & Behavioural Outcomes (`Journal`)
- Classifies free-text entries across the **8-Node Rewire Loop** (`1 Stress`, `2 Coping struggle`, `3 Procrastination`, `4 Neglecting needs`, `5 Hypervigilance`, `6 Restlessness`, `7 Numbness`, `8 Shame`).
- Presents state-aware **Activation cues** and frames AI observations as **Reflection Hypotheses (Not a Diagnosis)**.
- Captures distinct **Behavioural progress** (*I took action despite discomfort*, *I interrupted the automatic pattern*) separately from **Emotional relief** (*I feel better*).
- **Adaptive Intervention Ranking:** Automatically promotes your highest-performing interventions once an option has 3+ rated outcomes.

### 2. Longitudinal Intelligence & Progress (`History`)
- Combines the **Dashboard** and chronological **My Journal** under a single `History` tab.
- **Interruption Success Rate Card:** Tracks overall `broken / attempted` rate, separates **Behavioural shifts** from **Emotional relief**, and highlights your single **Most effective** intervention.
- Includes **Weekly Scorecard**, **Weekly Pattern Narrative**, **30-Day Loop Path Chart**, and one-tap **Export Journey** JSON backup.

### 3. Proactive Practice & Cognitive Reframing (`Exercises` & `Learn`)
- **4-Step CBT Thought Record Wizard** and **Environment Friction Audit**.
- **3-Minute Daily Practice** and **Daily Check-In** (sleep, hydration, food quality, movement, stress).
- **Three-Stage Rewire Library:** Organizes the 7 state education cards under *01 — Ditch the Negative*, *02 — Shift Your Narrative*, and *03 — Boost the Positive*, alongside the interactive **8-Node Loop Walkthrough**.

### 4. Deterministic Crisis Safety Layer
- Scans entries for explicit crisis indicators before calling the AI model.
- Immediately displays the **Crisis Safety Dialog** with 24/7 resources for **Ireland** (**112 / 999**, **Samaritans Ireland `116 123`**, **Text About It `50808`**), the **United States** (**988**, **Crisis Text Line `741741`**, **911**), and the **IASP** international directory.
- Logs matched keywords and timestamp to the crisis audit table without recording client IP addresses.

---

## 🔒 Data, Security & Privacy

- **Single-User Passcode Protection:** Cloud deployments support `APP_PASSCODE` (verified via constant-time `hmac.compare_digest` with sliding-window brute-force rate limiting on `/auth/verify`). A single deployment shares one journal database—treat your deployment URL and passcode as a personal single-user instance.
- **Storage & AI Processing:** Journal entries, check-ins, thought records, practice sessions, profile, and environment audits are stored on your configured server database (Neo4j or SQLite). When `GEMINI_API_KEY` is configured, journal text submitted to `/analyze` is sent to Google's Gemini API; when using local Ollama, inference runs on your local machine.
- **Non-Clinical Tool:** LoopBreaker supports personal self-reflection and behavioral learning and is not a medical device, diagnostic tool, or substitute for professional mental-health care.
