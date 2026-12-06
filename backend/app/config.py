"""Central settings. Every value can be overridden with an environment variable."""
import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
DATA_DIR = BACKEND_DIR / "data"
CONTRACTS_PDF_DIR = PROJECT_DIR / "docs" / "contracts"
CHROMA_DIR = BACKEND_DIR / ".chroma"
SQLITE_PATH = BACKEND_DIR / "simulator.db"

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:7b")
FALLBACK_LLM_MODEL = os.getenv("FALLBACK_LLM_MODEL", "llama3.1:8b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")

# Offline mode: never call external APIs, use data/market_snapshot.json instead.
OFFLINE_MODE = os.getenv("OFFLINE_MODE", "0") == "1"
FX_API_URL = os.getenv("FX_API_URL", "https://open.er-api.com/v6/latest/USD")
