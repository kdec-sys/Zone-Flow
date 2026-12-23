"""Map the local F&O universe to Upstox instrument keys.

Downloads Upstox's public NSE instrument master, matches symbols from the local
universe, and writes data/universe_upstox.json:

    {"RELIANCE": {"instrument_key": "NSE_EQ|INE002A01018", "name": "RELIANCE INDUSTRIES", "lot_size": 500}, ...}

Usage:
    python scripts/fetch_upstox_universe.py
"""
from __future__ import annotations

import gzip
import io
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.seed_data import UNIVERSE  # noqa: E402

URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
OUT = ROOT / "data" / "universe_upstox.json"


def main() -> None:
    wanted = {s.symbol for s in UNIVERSE}
    print("Downloading Upstox NSE instrument master...")
    r = httpx.get(URL, timeout=60, follow_redirects=True)
    r.raise_for_status()
    raw = r.content
    try:
        text = gzip.decompress(raw).decode("utf-8")
    except OSError:
        text = raw.decode("utf-8")
    rows = json.loads(text)
    print(f"Instruments in master: {len(rows)}")

    mapping: dict[str, dict] = {}
    for row in rows:
        seg = (row.get("segment") or "").upper()
        itype = (row.get("instrument_type") or "").upper()
        tsym = (row.get("trading_symbol") or "").upper().strip()
        if seg == "NSE_EQ" and itype == "EQ" and tsym in wanted:
            mapping[tsym] = {
                "instrument_key": row.get("instrument_key"),
                "name": row.get("name") or tsym,
                "lot_size": row.get("lot_size") or 1,
            }
    OUT.write_text(json.dumps(mapping, indent=1), encoding="utf-8")
    missing = sorted(wanted - set(mapping))
    print(f"Matched {len(mapping)}/{len(wanted)} universe symbols -> {OUT}")
    if missing:
        print("Not found in NSE_EQ master (check ticker renames):", ", ".join(missing))


if __name__ == "__main__":
    main()
