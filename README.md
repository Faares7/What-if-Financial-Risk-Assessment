# Financial "What-If" Simulator

Ask a plain-English question like *"What if USD/EGP jumps from 50 to 70?"* and get a CFO dashboard that compares baseline and shocked results. It shows covenant checks, red flags citing the company's contracts, and mitigation options tested against the numbers.

It runs fully locally, using a local LLM through [Ollama](https://ollama.com). The company is a fictional Egyptian manufacturer, **Delta Nile Manufacturing**.

## How it works

- **Every number comes from deterministic Python** (`backend/app/engine/`), and the calculations are covered by pytest tests. The AI agents never compute figures.
- **AI agents** (LangGraph) read the question and collect context before the calculation. Afterwards they explain the results:
  1. **Question agent**: turns the question into a structured shock (FX rate, interest rates, sales, wages, …).
  2. **Context**: contract terms that affect the math (e.g. the supplier absorbs 50% of FX moves above 10%), the live FX rate and the company data files.
  3. **Calculator**: month-by-month results, knock-on effects, covenant checks and break-even points.
  4. **Specialist agents** (workforce, customers & suppliers, treasury, contracts): each one reads only its own data. Python checks every finding before it is used.
  5. **CFO brief**: an executive summary and mitigation options. Python re-runs each option, so only its real effect is shown.
- **Contracts are scanned PDFs** (`docs/contracts/`). They are read with OCR, stored in ChromaDB, and every citation's quote is string-checked against the source text.
- **CFO rules** such as *"we can't raise prices more than 10%"* are saved and shape later answers.

## Tech stack

| Part | Tools |
|---|---|
| Backend | Python 3.12, FastAPI, LangGraph, SQLite, ChromaDB, RapidOCR, PyMuPDF |
| LLM | Ollama: `qwen2.5:7b` (main), `llama3.1:8b` (fallback), `nomic-embed-text` (embeddings) |
| Frontend | React, Vite, Recharts |

## Setup

**Requirements:** Python 3.12, Node.js 18+, Ollama, and a GPU with at least 8 GB VRAM (recommended).

```powershell
# 0. Get the code
git clone https://github.com/Faares7/What-if-Financial-Risk-Assessment.git
cd What-if-Financial-Risk-Assessment

# 1. Models
ollama pull qwen2.5:7b
ollama pull llama3.1:8b
ollama pull nomic-embed-text

# 2. Backend
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m scripts.ingest_contracts   # OCR the contracts into ChromaDB
.venv\Scripts\python -m scripts.warm_cache         # optional: precompute the example questions

# 3. Frontend
cd ..\frontend
npm install
```

## Run

From the project root:

```powershell
.\start.ps1            # normal mode (live FX rate)
.\start.ps1 -Offline   # offline mode: uses data/market_snapshot.json, no internet needed
```

This starts the API on http://localhost:8000 and the dashboard on http://localhost:5173, then opens the dashboard in your browser.

## Useful scripts

Run these from `backend/`:

| Command | What it does |
|---|---|
| `.venv\Scripts\python -m pytest` | Run the calculation tests |
| `.venv\Scripts\python -m scripts.run_scenario --usd-egp 70` | Print baseline vs shocked numbers straight from the calculator |
| `.venv\Scripts\python -m scripts.run_pipeline "What if ..."` | Run the full agent pipeline on a question from the command line |
| `.venv\Scripts\python -m scripts.generate_contracts` | Regenerate the scanned contract PDFs from `data/contracts_src/` |
| `.venv\Scripts\python -m scripts.extract_terms` | Have the LLM extract contract terms and verify them against the reviewed file |
| `.venv\Scripts\python -m scripts.rehearse` | Rehearse the demo against the running server |

## Project structure

```
backend/
  app/engine/     calculator: company model, shocks, KPIs, covenants, monthly cash, break-even
  app/agents/     LangGraph pipeline and specialist agents
  app/rag/        OCR, ingestion and retrieval for the contracts
  app/main.py     FastAPI endpoints (/api/scenario, /api/constraints, /api/baseline, ...)
  data/           fictional company data, contract texts, market snapshot
  scripts/        setup and utility scripts
  tests/          pytest tests for the calculator
frontend/         React dashboard
docs/contracts/   generated scanned-contract PDFs
PLAN.md           full design and build plan
```

## Note

All company data, contracts and figures are **fictional** and made for demonstration purposes.
