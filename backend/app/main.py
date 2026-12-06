"""FastAPI entry point. Run from backend/:  .venv\\Scripts\\uvicorn app.main:app --reload"""
import json

import httpx
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app import config
from app.engine.models import Shock, load_company, load_terms
from app.engine.simulate import compare, simulate

app = FastAPI(title="What-If Financial Simulator")


class SimulateRequest(BaseModel):
    shock: Shock = Shock()
    extra_credit_line: float = 0.0


@app.get("/api/baseline")
def baseline() -> dict:
    company, terms = load_company(), load_terms()
    return {"company": company.name, "result": simulate(company, terms).to_dict()}


@app.post("/api/simulate")
def simulate_endpoint(req: SimulateRequest) -> dict:
    """Pure calculator: no AI. The full agent pipeline gets its own endpoint in Phase 4."""
    company, terms = load_company(), load_terms()
    base = simulate(company, terms)
    shocked = simulate(company, terms, req.shock, req.extra_credit_line)
    return {"comparison": compare(base, shocked), "baseline": base.to_dict(), "shocked": shocked.to_dict()}


class ScenarioRequest(BaseModel):
    question: str
    constraints: list[dict] = []
    overrides: dict = {}


@app.post("/api/scenario/stream")
def scenario_stream(req: ScenarioRequest):
    """Full agent pipeline. Server-sent events: one 'step' event per finished step, then the 'report'."""
    from app.agents.graph import run_stream

    def events():
        try:
            for ev in run_stream(req.question, req.constraints, req.overrides):
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@app.post("/api/scenario")
def scenario(req: ScenarioRequest) -> dict:
    from app.agents.graph import run
    return run(req.question, req.constraints, req.overrides)


@app.get("/api/health")
def health() -> dict:
    """Report whether the backend is up and which Ollama models are available."""
    ollama_ok, installed = False, []
    try:
        r = httpx.get(f"{config.OLLAMA_HOST}/api/tags", timeout=3)
        r.raise_for_status()
        installed = [m["name"] for m in r.json().get("models", [])]
        ollama_ok = True
    except Exception:
        pass

    def has(model: str) -> bool:
        base = model if ":" in model else f"{model}:latest"
        return base in installed

    return {
        "backend": "ok",
        "ollama": ollama_ok,
        "offline_mode": config.OFFLINE_MODE,
        "models": {
            config.LLM_MODEL: has(config.LLM_MODEL),
            config.FALLBACK_LLM_MODEL: has(config.FALLBACK_LLM_MODEL),
            config.EMBED_MODEL: has(config.EMBED_MODEL),
        },
    }
