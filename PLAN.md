# Financial "What-If" Simulator — 8-Hour MVP Plan

**Goal:** a reliable, impressive live demo at the panel. A CFO types a plain-English shock and gets a Baseline-vs-Shocked dashboard. Every number comes from deterministic Python. The local agents add contract citations, market context and 2–3 mitigation options.

**Rule for the whole build:** working end-to-end first, polish second. Every phase ends with something runnable.

---

## 1. Decisions (locked)

| Area | Choice |
|---|---|
| LLM | Local, Ollama on RTX 4060 (8 GB). Main model **`qwen2.5:7b`** (strong at JSON output); fallback **`llama3.1:8b`** (already installed). The model is a config variable. |
| Embeddings | `nomic-embed-text` (already installed) |
| Orchestration | LangGraph (small graph, see §4) |
| Backend | FastAPI (Python 3.12) |
| Frontend | React + Vite + Recharts (plain CSS, no heavy UI kit) |
| Storage | SQLite (constraints, run history, result cache) + ChromaDB (contract chunks) |
| OCR | RapidOCR (pip-only, no system install) on generated image-based PDFs |
| Market data | `open.er-api.com` (free, no key, has EGP) + `market_snapshot.json` fallback |
| Language | English |

---

## 2. The mock company: "Delta Nile Manufacturing" (fictional)

Egyptian manufacturer of packaged goods. Reports in EGP and imports most raw materials in USD.

| Item | Baseline (annual) |
|---|---|
| Revenue | EGP 1,200M (100% local, EGP) |
| COGS | 60% of revenue; **70% of materials USD-priced** |
| Opex | EGP 220M (of which wages EGP 110M) |
| Cash | EGP 150M |
| USD loan | USD 8M, floating SOFR + 3.5%, 5-yr amortizing |
| EGP loan | EGP 300M, floating CBE overnight + 2%, bullet |
| Baseline USD/EGP | 50.0 |
| Receivables / payables | DSO 60 days / DPO 45 days |

**Contracts (generated as scanned PDFs):**
1. **USD term loan agreement.** Covenants: DSCR ≥ 1.25x, Net Debt/EBITDA ≤ 3.0x, minimum cash EGP 50M; cross-default clause.
2. **EGP revolving facility.** Interest step-up if leverage > 2.5x; change-of-margin clause.
3. **Main raw-material supplier contract.** USD-priced; **FX-sharing clause: the supplier absorbs 50% of any USD/EGP move above 10%**; 45-day terms; minimum volume commitment.
4. **Key distributor/customer contract.** Price increases capped at 10% per year with 60 days' notice.
5. **Board treasury policy.** Hedging limits and liquidity floor.

The numbers are tuned so a USD/EGP move to ~70 *just* breaches the DSCR covenant. That gives the demo its "aha" moment.

---

## 3. Shock model (general, any combination)

The parser LLM fills **one schema**. Fields the user doesn't mention stay at baseline:

```json
{
  "usd_egp_rate": 70.0,
  "egp_rate_change_bps": 200,
  "usd_rate_change_bps": null,
  "revenue_change_pct": null,
  "volume_change_pct": null,
  "input_cost_change_pct": null,
  "wage_change_pct": null,
  "dso_change_days": null,
  "assumptions": ["Interpreted 'rates rise 2%' as +200 bps on EGP facility"],
  "unsupported": []
}
```

- The UI shows **"I understood: …"** before the numbers, so the parse is visible.
- Something the levers can't express (e.g. "supplier goes bankrupt") is either mapped to the closest lever and listed in `assumptions`, or put in `unsupported` and answered qualitatively only. No made-up numbers.
- **KPIs computed (baseline vs shocked):** revenue, gross margin, EBITDA, interest expense, net income, operating cash flow, DSCR, Net Debt/EBITDA, cash runway (months), headroom on each covenant.
- Pure functions in `engine/` with **pytest tests**, so every figure can be defended on stage.

---

## 4. Pipeline: agents → simulation → agents (LangGraph)

Agents run **before** the math, to collect the internal and external facts that change the numbers, and **after** it, to explain the results.

```
                     ┌─► Internal Context (contract terms) ─┐
question ─► Parser ──┤                                      ├─► Simulation ─┬─► Internal Risk Review ─┐
 (+ constraints)     └─► External Context (market data)   ──┘   (Python)    │   (RAG, citations)      ├─► Synthesis ─► Mitigation check ─► report
                                                                            └─────────────────────────┘                  (engine re-run)
```

| # | Node | Type | Output |
|---|---|---|---|
| 1 | Parser | LLM, JSON mode | shock schema |
| 2a | Internal Context | lookup in `contract_terms.json` | the contract terms that change the math, each with a citation (FX-sharing %, rate step-ups, price caps) |
| 2b | External Context | API + snapshot (+ LLM for the demand estimate) | live rate, benchmarks, demand-reaction assumption (labeled as estimated) |
| 3 | Simulation | Python | baseline / shocked KPIs + covenant checks, using shock + context + constraints |
| 4 | Internal Risk Review | LLM + RAG | red flags, each with `{doc, page, clause, quote}` |
| 5 | Synthesis | LLM, JSON mode | executive brief + 2–3 mitigations as counter-shocks |
| 6 | Mitigation check | Python | engine re-runs each mitigation; options that break a constraint are capped or rejected |

**Setup-time term extraction:** contracts don't change between questions, so `scripts/extract_terms.py` runs the LLM over the OCR text **once**. It writes `data/contract_terms.json`: each term has a value, a clause reference and a verbatim quote. Python verifies each quote appears in the OCR text, and you review the file once by hand. Step 2a is then a fast, deterministic lookup during the demo.

**Grounding rules:**
- A number may enter the engine only if it has a source: a contract clause, an API value, or a CFO constraint. Python verifies the source.
- Estimates (e.g. how much demand falls when prices rise) are shown in an **"Assumptions used" panel** with their source and can be edited there. They are never hidden.
- Covenant breaches are detected **in Python**. Agents only explain them and cite the clause, and each citation's quote is string-checked against the retrieved text.
- Agents never compute new figures. Every mitigation's effect comes from an engine re-run.

**Worked example:** "USD/EGP → 70". Internal Context finds Supplier §5.3 (50% sharing above 10%), so the effective cost rise is 25% instead of 40%: **+63M instead of +101M**. The engine computes the KPIs and finds the DSCR breach. The review cites USD Loan §7.2 and the cross-default in §11.3. Synthesis proposes "+10% price (cap) + credit line", and the engine re-run shows the actual DSCR it reaches.

### 4b. Version 2: richer data + a team of specialist agents (built after Phase 6)

**Principle:** all data goes to the calculator (exact, never loses focus); each AI agent reads only its own slice plus the calculator's results for its area, so prompts stay small and the 7B model stays accurate.

```
 question ─► ① Question agent (AI) ─► ② Context (Python: contract rules, live FX, data files)
                                              │
                         ③ Calculator (Python): all data, month by month, knock-on effects, break-even points
                                              │
                         Router (Python rules) picks who is needed
             ┌───────────────┬────────────────┼─────────────────┬──────────────────┐
       Workforce agent  Customers & suppliers  Treasury agent   Contracts agent   (Market agent ran in ②)
        (HR file)          (customer/supplier    (monthly cash,   (5 contracts,
                            books, products)      loans, break-even) RAG, citations)
             └───────────────┴────────────────┼─────────────────┴──────────────────┘
                         Python checks every finding (numbers from its data, source from its list)
                                              │
                         ⑥ CFO brief agent (reads only the checked findings) ─► ⑦ option re-test (Python)
```

**New data files** (`backend/data/`, fictional, checked at startup against `company.json` totals by `engine/checks.py`):

| File | Holds | Used by the calculator for |
|---|---|---|
| `workforce.json` | 5 departments: headcount, salary cost, tenure, spare capacity; union raise, severance, notice rules | staff cuts by department (saving after 1 month notice, severance, lost output beyond spare capacity); union raise knock-on |
| `customers.json` | top 15 customers + others: share of sales, payment days, contract end, overdue | "lose customer X": sales gone, new average payment days |
| `suppliers.json` | suppliers with backup, premium, ramp-up weeks; stock cover | "supplier X fails": backup premium, weeks without supply, loss of the FX clause |
| `products.json` | 4 product lines: margin, imported content, capacity | Commercial agent only |
| `monthly_plan.json` | seasonality, collection/payment lags, interest/repayment/tax months, capex timing | month-by-month cash; the minimum-cash promise is now checked every month ("at all times", 7.1(c)) |
| `history.json` | 2016 and 2024 devaluations, past results, FX→inflation pass-through | knock-on: dollar → inflation → union raise and local prices |

New contract rule used by the calculator: supplier minimum volume (Raw Material Supply Agreement 8.2, 15% fee below 80% of forecast).

**Break-even finder** (`engine/breakeven.py`): bisection over the calculator for the dollar rate, units sold, Egypt interest rate and material prices: how far each can move before a promise breaks, or must move to fix one.

**Typed question time:** about 45-60 s (the router skips specialists that are not needed). Saved examples stay instant.

---

## 5. Feedback loop

- The CFO types e.g. *"We cannot raise prices more than 10%"* or *"Assume an extra 5M EGP credit line."*
- The LLM turns it into a structured constraint: `{type: "max_price_increase_pct", value: 10}` / `{type: "extra_credit_line_egp", value: 5_000_000}`, plus the original text.
- Saved in SQLite and shown as removable chips in the UI.
- **Numeric constraints feed the engine** (e.g. the credit line adds liquidity to runway). **Policy constraints are injected into the Synthesis prompt**, and the brief cites which constraint shaped each recommendation.

---

## 6. Project structure

```
backend/
  app/main.py              FastAPI: /scenario (SSE progress), /constraints, /baseline, /health
  app/config.py            model names, paths, live/offline switch
  app/engine/              company model, shock application, KPIs, covenants
  app/agents/              llm.py, graph.py, parser.py, internal.py, external.py, synthesis.py, prompts/
  app/rag/                 ocr.py, ingest.py, retrieve.py
  app/db.py                SQLite: constraints, runs, cache
  data/company.json, market_snapshot.json, contract_terms.json, contracts_src/*.md
  scripts/                 generate_contracts.py, ingest.py, extract_terms.py, warm_cache.py
  tests/test_engine.py
frontend/                  Vite + React + Recharts
docs/contracts/*.pdf       generated "scanned" PDFs
```

---

## 7. Timeline (~8 hours)

| Time | Phase | Done when |
|---|---|---|
| 0:00–0:30 | **Setup**: pull `qwen2.5:7b` (background), venv, scaffold backend + Vite app | `/health` returns OK, React page loads |
| 0:30–1:30 | **Company data + math engine + tests** | `pytest` green; FX 70 scenario shows DSCR breach |
| 1:30–2:45 | **Contracts → scanned PDFs → OCR → ChromaDB + term extraction** | retrieval query "DSCR covenant" returns the right clause with page; `contract_terms.json` verified |
| 2:45–4:15 | **LangGraph pipeline** (parser → context → simulation → review → synthesis → mitigation check) | CLI script prints full report JSON for 3 test questions |
| 4:15–5:30 | **FastAPI + React dashboard** | KPI cards, Baseline-vs-Shocked chart, assumptions panel, red flags with citations, brief, mitigations, live agent-progress steps |
| 5:30–6:30 | **Feedback loop + demo hardening** | constraints persist and change the next run; golden scenarios cached |
| 6:30–8:00 | **Rehearsal + buffer** | full demo script run 3× without issues |

**If we fall behind, cut in this order:** SSE progress (use a spinner) → LLM demand estimate (use a fixed default assumption) → live FX API (snapshot only) → editable assumptions (read-only) → React polish.

---

## 8. Live-demo hardening

- **Speed:** on a 4060, a full run takes ~30–60 s with a 7B model. The UI streams progress ("Parsing… Calculating… Checking contracts…") so the wait looks intentional.
- **Golden scenarios:** 4 preloaded buttons (FX 70, rates +2%, sales −20%, combined), precomputed with `warm_cache.py` and served instantly from cache. Live typing stays available, with the cache as a safety net.
- **Warm the model** before going on stage (`keep_alive`), close other GPU apps, and set **offline mode** so venue Wi-Fi can't break the demo.
- One command starts everything (`start.ps1`).

**Event morning (online, ~15 min):** in `backend/`, `$env:PYTHONIOENCODING='utf-8'; .venv\Scripts\python.exe -m scripts.warm_cache --fresh`
re-saves all 8 examples with today's exchange rate, both without rules and with the demo rule.
**Before going on stage:** `.\start.ps1 -Offline` (ready in ~12–21 s; the model then stays loaded for 4 hours).
Optional check: `.venv\Scripts\python.exe -m scripts.rehearse` runs the whole script below and prints PASS/FAIL per step
(rehearsed 3× on 6 Dec 2026: all steps passed; saved steps ~4 s, live questions 38–65 s).

**Demo script (≈5 min):** (⚡ = saved, instant; every example is saved both with and without the price rule)
1. Baseline dashboard: the 4-step intro cards; point at "AI ready · local" and offline mode.
2. ⚡ "Dollar jumps to 70" → verdict "2 of 3 loan promises broken"; the gauges swing from today to the scenario; the
   assumptions panel shows the supplier FX-sharing clause 5.3 softening the hit (materials at 62.50 instead of 70).
3. Add the CFO rule, typed exactly "We cannot raise prices by more than 10%" (a typo still works, but runs live
   ~60 s) → click "Dollar jumps to 70" again (⚡) → options now
   respect the cap and are re-tested by the calculator. ("Run fresh with the live AI" shows it live: ~60 s.)
4. Free-form question typed live (~45–65 s): watch the pipeline diagram; the knock-on chain (dollar → inflation →
   union raise) appears under "I understood".
5. ⚡ "Lose biggest customer" → the router skips the Workforce agent; Treasury: December below the minimum cash.
6. ⚡ "Cut production staff" → saving vs severance and lost output; the Customers agent is skipped; "How much room is
   left?" shows how thin the margin is (coverage breaks if the dollar reaches ~50.7, from the budget rate of 50).
7. Remove the CFO rule (✕) so the next run starts clean.

---

## 9. Do right now (before coding)

```powershell
ollama pull qwen2.5:7b
```

Runs in the background (~4.7 GB) while we scaffold. If it fails or is slow, we use `llama3.1:8b`, which is already installed.
