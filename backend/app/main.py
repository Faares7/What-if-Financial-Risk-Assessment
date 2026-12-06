"""FastAPI entry point. Run from backend/:  .venv\\Scripts\\python.exe -m uvicorn app.main:app --port 8000"""
import json
import threading
import time
from contextlib import asynccontextmanager
from typing import Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app import config, db
from app.engine.models import Shock, load_company, load_terms
from app.engine.simulate import compare, simulate
from app.examples import EXAMPLES

WARMUP = {"status": "not started", "seconds": None}


def _warm_up():
    """Load the AI models into GPU memory and open the contract library, so the first demo run is not slow."""
    WARMUP["status"] = "warming"
    t = time.time()
    try:
        from app.llm import chat, embed
        from app.rag.retrieve import all_chunks, search
        chat("Reply with OK.", "OK")
        embed(["warm up"])
        all_chunks()
        search("loan covenant", k=1)
        WARMUP.update(status="ready", seconds=round(time.time() - t, 1))
    except Exception as e:
        WARMUP.update(status=f"failed: {e}")


@asynccontextmanager
async def lifespan(_app):
    threading.Thread(target=_warm_up, daemon=True).start()
    yield


app = FastAPI(title="What-If Financial Simulator", lifespan=lifespan)


# ---------- Calculator only ----------

class SimulateRequest(BaseModel):
    shock: Shock = Shock()
    extra_credit_line: float = 0.0


@app.get("/api/baseline")
def baseline() -> dict:
    company, terms = load_company(), load_terms()
    return {"company": company.name, "result": simulate(company, terms).to_dict()}


@app.post("/api/simulate")
def simulate_endpoint(req: SimulateRequest) -> dict:
    """Pure calculator: no AI."""
    company, terms = load_company(), load_terms()
    base = simulate(company, terms)
    shocked = simulate(company, terms, req.shock, req.extra_credit_line)
    return {"comparison": compare(base, shocked), "baseline": base.to_dict(), "shocked": shocked.to_dict()}


# ---------- CFO rules (feedback loop) ----------

class FeedbackRequest(BaseModel):
    text: str


@app.get("/api/constraints")
def constraints() -> list[dict]:
    return db.list_constraints()


@app.post("/api/constraints")
def add_constraint(req: FeedbackRequest) -> dict:
    text = req.text.strip()
    if not text:
        raise HTTPException(400, "Empty feedback")
    from app.agents.feedback import interpret
    rule = interpret(text)
    return db.add_constraint(rule["type"], rule["value"], text, rule["summary"])


@app.delete("/api/constraints/{cid}")
def delete_constraint(cid: int) -> dict:
    db.delete_constraint(cid)
    return {"deleted": cid}


# ---------- Full pipeline ----------

class ScenarioRequest(BaseModel):
    question: str
    overrides: dict = {}
    use_saved: bool = True                       # replay a saved result for the same question + rules
    constraints: Optional[list[dict]] = None     # None = use the CFO rules saved in the database


@app.get("/api/examples")
def examples() -> list[dict]:
    rules = db.list_constraints()
    return [{**e, "saved": db.get_result(db.result_key(e["question"], rules, {})) is not None} for e in EXAMPLES]


def _events(req: ScenarioRequest):
    from app.agents.graph import STEP_LABELS, run_stream

    rules = db.list_constraints() if req.constraints is None else req.constraints
    key = db.result_key(req.question, rules, req.overrides)

    saved = db.get_result(key) if req.use_saved else None
    if saved:                                    # instant replay: same steps, quickly
        report = saved["report"]
        for step, secs in report.get("timings", {}).items():
            time.sleep(0.12)
            team = report.get("team", {}).get(step.removesuffix("_agent"), {})
            yield {"type": "step", "step": step, "label": STEP_LABELS.get(step, step), "seconds": secs,
                   "skipped": step.endswith("_agent") and not team.get("ran", True)}
        yield {"type": "report", "report": {**report, "saved_at": saved["saved_at"], "from_saved": True}}
        return

    for ev in run_stream(req.question, rules, req.overrides):
        if ev["type"] == "report":
            db.save_result(key, req.question, ev["report"])
            ev = {**ev, "report": {**ev["report"], "from_saved": False}}
        yield ev


@app.post("/api/scenario/stream")
def scenario_stream(req: ScenarioRequest):
    """Server-sent events: one 'step' event per finished step, then the 'report'."""
    def stream():
        try:
            for ev in _events(req):
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
    return StreamingResponse(stream(), media_type="text/event-stream")


@app.post("/api/scenario")
def scenario(req: ScenarioRequest) -> dict:
    report = None
    for ev in _events(req):
        if ev["type"] == "report":
            report = ev["report"]
        elif ev["type"] == "error":
            raise HTTPException(500, ev["message"])
    return report


# ---------- Health ----------

@app.get("/api/health")
def health() -> dict:
    """Report whether the backend is up, which Ollama models are available, and whether they are warmed up."""
    ollama_ok, installed = False, []
    try:
        r = httpx.get(f"{config.OLLAMA_HOST}/api/tags", timeout=3)
        r.raise_for_status()
        installed = [m["name"] for m in r.json().get("models", [])]
        ollama_ok = True
    except Exception:
        pass

    def has(model: str) -> bool:
        return (model if ":" in model else f"{model}:latest") in installed

    return {
        "backend": "ok",
        "ollama": ollama_ok,
        "offline_mode": config.OFFLINE_MODE,
        "warmup": WARMUP,
        "models": {m: has(m) for m in (config.LLM_MODEL, config.FALLBACK_LLM_MODEL, config.EMBED_MODEL)},
    }
