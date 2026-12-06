"""External market data: live USD/EGP from a free API, with the saved snapshot as fallback."""
import json
from datetime import datetime, timezone

import httpx

from app import config

SNAPSHOT_PATH = config.DATA_DIR / "market_snapshot.json"


def load_snapshot() -> dict:
    return json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))


def _save_snapshot(snap: dict, fx: dict) -> None:
    """Keep the offline backup as fresh as the last successful live reading."""
    new = {"usd_egp": fx["usd_egp"], "as_of": fx["as_of"], "source": "open.er-api.com (saved snapshot)"}
    if snap["fx"] == new:
        return
    try:
        SNAPSHOT_PATH.write_text(json.dumps({**snap, "fx": new}, indent=2), encoding="utf-8")
    except OSError:
        pass                                   # a failed save must never break a scenario run


def get_market() -> dict:
    """Live FX on every question (falls back silently to the last saved reading), plus benchmark data."""
    snap = load_snapshot()
    fx = {**snap["fx"], "live": False}
    if not config.OFFLINE_MODE:
        try:
            r = httpx.get(config.FX_API_URL, timeout=4)
            r.raise_for_status()
            data = r.json()
            fx = {
                "usd_egp": float(data["rates"]["EGP"]),
                "as_of": datetime.fromtimestamp(data["time_last_update_unix"], tz=timezone.utc).isoformat(),
                "source": "open.er-api.com (live)",
                "live": True,
            }
            _save_snapshot(snap, fx)
        except Exception:
            fx["source"] += " - live API unreachable"
    return {"fx": fx, "benchmarks": snap["benchmarks"]}
