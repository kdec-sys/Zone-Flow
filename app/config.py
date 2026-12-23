"""Central configuration for the ZONEFLOW local build."""
import os
from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent.parent
APP_DIR = BASE_DIR / "app"


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (KEY=VALUE lines); real environment variables win."""
    try:
        if not path.is_file():
            return
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except OSError:
        pass


_load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
STATIC_DIR = APP_DIR / "static"
TEMPLATES_DIR = APP_DIR / "templates"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = Path(os.getenv("OB_DB_PATH", str(DATA_DIR / "zoneflow.db")))

IST = ZoneInfo("Asia/Kolkata")
SESSION_START = time(9, 15)
SESSION_END = time(15, 30)
# The board restarts its strength reading after the opening rush (published: ~09:20)
RANK_START_MINUTE = 5
SESSION_MINUTES = 375  # 09:15 -> 15:30
CANDLE_MINUTES = 5


def _env_bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


# ---- runtime settings -------------------------------------------------------
DATA_PROVIDER = os.getenv("OB_DATA_PROVIDER", "mock").strip().lower()  # mock | upstox
APP_NAME = "ZONEFLOW"
APP_TAGLINE = "Order Flow & Liquidity Terminal"

# The app is a local single-user workspace: no login, no accounts, no payments.
# CSRF keeps the double-submit cookie pattern for state-changing API calls.
CSRF_COOKIE = "ob_csrf"

# Upstox (free broker API)
UPSTOX_ACCESS_TOKEN = os.getenv("UPSTOX_ACCESS_TOKEN", "").strip()
UPSTOX_API = "https://api.upstox.com/v2"
UPSTOX_UNIVERSE_FILE = DATA_DIR / "universe_upstox.json"  # symbol -> instrument_key
UPSTOX_POLL_SECONDS = int(os.getenv("UPSTOX_POLL_SECONDS", "20"))

# Live news desk (engine-generated market headlines derived from the same tape)
NEWS = {
    "max_items": 48,            # rolling headlines kept in memory
    "home_limit": 3,            # headlines shown on the marketing home page
    "page_limit": 30,           # headlines shown on /news
    "max_age_hours": 72,        # drop stale items after this window
    "max_new_per_tick": 4,      # cap headlines added per engine tick
}

# ---- engine tunables --------------------------------------------------------
ENGINE = {
    "lookback": 12,            # 5-min candles used for break-of-structure
    "ob_max_scan": 5,          # how many candles back to look for the last opposite candle
    "disp_mult": 1.0,          # displacement must exceed this many average 5-min ranges
    "stop_buffer_pct": 0.0012, # buffer beyond zone far edge
    "stop_buffer_range": 0.15, # or this fraction of average 5-min range (whichever larger)
    "event_gap_pct": 4.0,      # gap beyond this marks event risk
    "event_strength": 4.0,     # strength beyond this marks event risk
    "sector_pick_cap": 2,
    "pick_count": 3,
    "board_size": 20,
    "adr_sessions": 35,
}
