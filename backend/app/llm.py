"""Thin wrapper around the local Ollama models (chat + embeddings), with fallback to the second model."""
import json
from typing import Optional

import ollama

from app import config

_client = ollama.Client(host=config.OLLAMA_HOST)
KEEP_ALIVE = "4h"    # keep the model loaded in GPU memory between calls (covers a long wait before the panel slot)


def chat(system: str, user: str, schema: Optional[dict] = None, temperature: float = 0.0,
         model: Optional[str] = None) -> str | dict:
    """One chat turn. With `schema` the model is forced to return JSON matching it, and a dict is returned."""
    models = [model] if model else [config.LLM_MODEL, config.FALLBACK_LLM_MODEL]
    last_error = None
    for m in models:
        try:
            resp = _client.chat(
                model=m,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                format=schema,
                options={"temperature": temperature},
                keep_alive=KEEP_ALIVE,
            )
            content = resp["message"]["content"]
            return json.loads(content) if schema else content
        except Exception as e:  # try the fallback model
            last_error = e
    raise RuntimeError(f"All models failed: {last_error}")


def embed(texts: list[str]) -> list[list[float]]:
    resp = _client.embed(model=config.EMBED_MODEL, input=texts, keep_alive=KEEP_ALIVE)
    return resp["embeddings"]
