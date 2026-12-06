"""FastAPI entry point. Run from backend/:  .venv\\Scripts\\uvicorn app.main:app --reload"""
import httpx
from fastapi import FastAPI

from app import config

app = FastAPI(title="What-If Financial Simulator")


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
