"""Upstox live-data adapter (free broker API).

How it works
------------
* On load it fetches, for every mapped symbol: daily candles (~50 calendar days)
  for the average-range baseline, plus intraday 1-minute candles (today, or the
  most recent session when the market is closed).
* After that it polls `/v2/market-quote/ohlc` in batches every UPSTOX_POLL_SECONDS
  and folds `last_price` into the current 1-minute bar, so the engine keeps the
  same bar-based interface it uses with the simulator.

Requirements
------------
1. An Upstox account and a personal access token:  UPSTOX_ACCESS_TOKEN in .env
2. A symbol -> instrument_key map: run scripts/fetch_upstox_universe.py once
   (downloads Upstox's public NSE instrument master and writes
   data/universe_upstox.json).

Only the standard library + httpx are used. Nothing here executes trades or
reads account data beyond public market quotes.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, date, timedelta
from typing import Optional
from urllib.parse import quote

import httpx

from .core import Bar, DailyBar, IST
from .mockfeed import SESSION_MIN, SESSION_START, SymbolData, prev_trading_day
from ..config import UPSTOX_API, UPSTOX_UNIVERSE_FILE, UPSTOX_POLL_SECONDS

log = logging.getLogger("zoneflow.upstox")


def _parse_ts(s: str) -> datetime:
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


class UpstoxProvider:
    name = "upstox"
    supports_replay = False

    def __init__(self, rows: list[dict], token: str, timeout: float = 12.0) -> None:
        if not token:
            raise RuntimeError("UPSTOX_ACCESS_TOKEN is not set")
        self.rows = rows
        self.token = token
        self.client = httpx.Client(
            base_url=UPSTOX_API,
            timeout=timeout,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        )
        self.keys: dict[str, str] = {}
        if UPSTOX_UNIVERSE_FILE.exists():
            raw = json.loads(UPSTOX_UNIVERSE_FILE.read_text(encoding="utf-8"))
            for sym, v in raw.items():
                key = v.get("instrument_key") if isinstance(v, dict) else v
                if key:
                    self.keys[sym] = key
        self.session_date: Optional[date] = None
        self.mode = "closed"
        self.series: dict[str, SymbolData] = {}
        self._cum_volume: dict[str, float] = {}
        self._lock = threading.Lock()
        self._last_poll = 0.0

    # -- REST helpers --------------------------------------------------------
    def _get(self, path: str, params: dict | None = None) -> dict:
        r = self.client.get(path, params=params)
        if r.status_code == 401:
            raise RuntimeError("Upstox rejected the access token (401). Tokens expire daily — refresh UPSTOX_ACCESS_TOKEN.")
        r.raise_for_status()
        data = r.json()
        if data.get("status") != "success":
            raise RuntimeError(f"Upstox error: {data}")
        return data.get("data") or {}

    def _intraday(self, key: str) -> list[list]:
        k = quote(key, safe="")
        try:
            d = self._get(f"/historical-candle/intraday/{k}/1minute")
            c = d.get("candles") or []
            if c:
                return c
        except Exception as exc:  # noqa: BLE001
            log.debug("intraday failed for %s: %s", key, exc)
        return []

    def _historical_1m(self, key: str, frm: date, to: date) -> list[list]:
        k = quote(key, safe="")
        d = self._get(f"/historical-candle/{k}/1minute/{to.isoformat()}/{frm.isoformat()}")
        return d.get("candles") or []

    def _daily(self, key: str, frm: date, to: date) -> list[list]:
        k = quote(key, safe="")
        d = self._get(f"/historical-candle/{k}/day/{to.isoformat()}/{frm.isoformat()}")
        return d.get("candles") or []

    # -- load ---------------------------------------------------------------
    def load(self) -> None:
        now = datetime.now(IST)
        today = now.date()
        frm = today - timedelta(days=75)
        last_done = today if now.time() > datetime.strptime("15:30", "%H:%M").time() else prev_trading_day(today)
        series: dict[str, SymbolData] = {}
        errors = 0
        for row in self.rows:
            sym = row["symbol"]
            key = self.keys.get(sym) or row.get("instrument_key")
            if not key:
                continue
            try:
                daily_raw = self._daily(key, frm, today)
                if not daily_raw:
                    continue
                daily_sorted = sorted(daily_raw, key=lambda c: c[0])  # oldest first
                daily: list[DailyBar] = []
                prev_close_daily = None
                for c in daily_sorted:
                    ts, _o, h, l, close = c[0], c[1], c[2], c[3], c[4]
                    d = _parse_ts(ts).date()
                    if d >= today:
                        continue
                    if prev_close_daily is not None:
                        daily.append(DailyBar(h=float(h), l=float(l), prev_close=float(prev_close_daily)))
                    prev_close_daily = float(close)

                raw1 = self._intraday(key)
                if not raw1:
                    raw1 = self._historical_1m(key, today - timedelta(days=7), last_done)
                parsed: dict[date, list[Bar]] = {}
                for c in sorted(raw1, key=lambda x: x[0]):
                    ts = _parse_ts(c[0])
                    if ts.time() < SESSION_START or ts.time() > datetime.strptime("15:30", "%H:%M").time():
                        continue
                    b = Bar(t=ts.replace(tzinfo=None, second=0, microsecond=0), o=float(c[1]), h=float(c[2]),
                            l=float(c[3]), c=float(c[4]), v=float(c[5] or 0))
                    parsed.setdefault(b.t.date(), []).append(b)
                if not parsed:
                    continue
                sdate = max(parsed)
                bars = sorted(parsed[sdate], key=lambda b: b.t)[:SESSION_MIN]
                # keep only the most recent session across the whole universe
                daily_before = [d for d in daily_sorted if _parse_ts(d[0]).date() < sdate]
                prev_close = float(daily_before[-1][4]) if daily_before else float(bars[0].o)
                daily_use = []
                pc = None
                for c in daily_before:
                    h, l, close = float(c[2]), float(c[3]), float(c[4])
                    if pc is not None:
                        daily_use.append(DailyBar(h=h, l=l, prev_close=pc))
                    pc = close
                daily_use = daily_use[-35:]
                series[sym] = SymbolData(symbol=sym, sector=row["sector"], prev_close=round(prev_close, 2),
                                         daily=daily_use, bars=bars, adr_pct=0.0)
                self._cum_volume[sym] = sum(b.v for b in bars)
            except Exception as exc:  # noqa: BLE001
                errors += 1
                log.warning("Upstox load failed for %s: %s", sym, exc)
        if not series:
            raise RuntimeError("Upstox returned no data. Check the token and data/universe_upstox.json (run scripts/fetch_upstox_universe.py).")
        dates = [sd.bars[-1].t.date() for sd in series.values()]
        sdate = max(dates)
        for sym in list(series):
            if series[sym].bars[-1].t.date() != sdate:
                del series[sym]
        self.series = series
        self.session_date = sdate
        self.mode = "live" if (sdate == today and now.time() <= datetime.strptime("15:30", "%H:%M").time()) else "closed"
        log.info("Upstox loaded %d symbols for session %s (%d errors)", len(series), sdate, errors)

    # -- live refresh --------------------------------------------------------
    def refresh(self) -> bool:
        now = datetime.now(IST)
        today = now.date()
        if today.weekday() >= 5 or now.time() < SESSION_START or now.time() > datetime.strptime("15:30", "%H:%M").time():
            self.mode = "closed"
            return False
        if self.session_date != today:
            return False
        import time as _time
        if _time.time() - self._last_poll < max(5, UPSTOX_POLL_SECONDS - 2):
            return False
        self._last_poll = _time.time()
        keys = [(sym, self.keys.get(sym) or "") for sym in self.series]
        keys = [(s, k) for s, k in keys if k]
        cur_min = now.replace(second=0, microsecond=0, tzinfo=None)
        changed = False
        for i in range(0, len(keys), 45):
            batch = keys[i:i + 45]
            try:
                data = self._get("/market-quote/ohlc", {"instrument_key": ",".join(k for _, k in batch), "interval": "1d"})
            except Exception as exc:  # noqa: BLE001
                log.warning("Upstox quote poll failed: %s", exc)
                break
            by_symbol = {}
            for k, v in data.items():
                sym = k.split(":")[-1]
                by_symbol[sym] = v
            with self._lock:
                for sym, key in batch:
                    v = by_symbol.get(sym)
                    sd = self.series.get(sym)
                    if not v or sd is None:
                        continue
                    ltp = float(v.get("last_price") or 0)
                    if ltp <= 0:
                        continue
                    ohlc = v.get("ohlc") or {}
                    vol = float(v.get("volume") or 0)
                    prev_cum = self._cum_volume.get(sym, 0.0)
                    dv = max(0.0, vol - prev_cum)
                    self._cum_volume[sym] = max(prev_cum, vol)
                    if ohlc.get("close"):
                        sd.prev_close = round(float(ohlc["close"]), 2)
                    last = sd.bars[-1] if sd.bars else None
                    if last is not None and last.t == cur_min:
                        last.c = ltp
                        last.h = max(last.h, ltp)
                        last.l = min(last.l, ltp)
                        last.v += dv
                    elif last is not None and cur_min > last.t and len(sd.bars) < SESSION_MIN:
                        # fill any skipped minute with flat bars at ltp's opening level
                        prev_t = last.t
                        while cur_min - prev_t > timedelta(minutes=1) and len(sd.bars) < SESSION_MIN:
                            prev_t = prev_t + timedelta(minutes=1)
                            sd.bars.append(Bar(t=prev_t, o=ltp, h=ltp, l=ltp, c=ltp, v=0.0))
                        if cur_min not in (b.t for b in sd.bars[-2:]):
                            sd.bars.append(Bar(t=cur_min, o=ltp, h=ltp, l=ltp, c=ltp, v=dv))
                    changed = True
        return changed

    def live_index(self) -> int:
        if not self.series:
            return 0
        return max(len(sd.bars) for sd in self.series.values())

    def status(self) -> dict:
        now = datetime.now(IST)
        is_open = (self.session_date == now.date() and now.weekday() < 5
                   and SESSION_START <= now.time() <= datetime.strptime("15:30", "%H:%M").time())
        return {
            "session_date": self.session_date.isoformat() if self.session_date else "",
            "market_open": bool(is_open),
            "mode": "live" if is_open else "closed",
            "now_ist": now.strftime("%H:%M:%S"),
            "provider": self.name,
            "supports_replay": False,
            "label": "Live (Upstox)" if is_open else "Last session (Upstox)",
        }
