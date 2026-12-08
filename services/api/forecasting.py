"""Load the bundled forecast model lazily so other API routes work without ML dependencies."""
import logging
import sys
from functools import lru_cache
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
FORECAST_DIR = REPOSITORY_ROOT / "services" / "forecast"
log = logging.getLogger("api.forecast")


@lru_cache(maxsize=1)
def load_forecast_model():
    repository_root = str(REPOSITORY_ROOT)
    if repository_root not in sys.path:
        sys.path.insert(0, repository_root)

    try:
        from services.forecast.predict import try_load
    except ImportError as exc:
        log.error("Forecast dependencies are unavailable: %s", exc)
        return None

    return try_load(FORECAST_DIR)
