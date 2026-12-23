"""Deterministic market simulator.

Generates a realistic, repeatable trading session for every stock in the universe:
35 sessions of daily history (for the average-range baseline) plus 375 one-minute
bars from 09:15 to 15:30 IST. Each symbol is assigned a behaviour (clean trend,
dip-then-rally, choppy, round trip, event gap, ...) so the boards, filters and
order-block engine have something meaningful to work on at any time of day.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import datetime, date, time, timedelta

from .core import Bar, DailyBar, IST

SESSION_MIN = 375
SESSION_START = time(9, 15)


@dataclass
class SymbolData:
    symbol: str
    sector: str
    prev_close: float
    daily: list[DailyBar]
    bars: list[Bar]
    adr_pct: float = 0.0


def prev_trading_day(d: date) -> date:
    d = d - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def session_date_and_mode(now: datetime | None = None) -> tuple[date, str]:
    """Return (session date, mode). mode: 'live' during 09:15-15:30 on a weekday else 'closed'."""
    now = now or datetime.now(IST)
    today = now.date()
    if today.weekday() >= 5:
        return prev_trading_day(today), "closed"
    t = now.time()
    if t < SESSION_START:
        return prev_trading_day(today), "closed"
    if t <= time(15, 30):
        return today, "live"
    return today, "closed"


def live_minutes(now: datetime, session_date: date) -> int:
    now = now or datetime.now(IST)
    if now.date() != session_date:
        return SESSION_MIN
    start = datetime.combine(session_date, SESSION_START, tzinfo=IST)
    elapsed = int((now - start).total_seconds() // 60)
    return max(0, min(SESSION_MIN, elapsed))


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------

def generate_history(symbol: str, base_price: float, adr_pct: float, session_date: date, n: int = 35):
    rng = random.Random(f"hist|{symbol}|{session_date.isoformat()}")
    adr = adr_pct / 100.0
    drift = rng.gauss(0.0, 0.0006)
    price = base_price * math.exp(-drift * n) * (1 + rng.gauss(0, 0.015))
    daily: list[DailyBar] = []
    for _ in range(n):
        day_range = adr * rng.uniform(0.8, 1.2)
        pc = price
        ret = drift + rng.gauss(0, day_range * 0.42)
        c = pc * (1 + ret)
        o = pc * (1 + rng.gauss(0, day_range * 0.12))
        hi = max(o, c) * (1 + abs(rng.gauss(0, day_range * 0.28)))
        lo = min(o, c) * (1 - abs(rng.gauss(0, day_range * 0.28)))
        # make sure the range is close to the intended daily range
        if hi - lo < pc * day_range * 0.6:
            hi = max(hi, max(o, c) + pc * day_range * 0.2)
            lo = min(lo, min(o, c) - pc * day_range * 0.2)
        daily.append(DailyBar(h=hi, l=lo, prev_close=pc))
        price = c
    return daily, price


# ---------------------------------------------------------------------------
# Session path
# ---------------------------------------------------------------------------

_REGIMES = [
    ("trend_up", 0.27),
    ("trend_down", 0.27),
    ("dip_buy", 0.11),
    ("sell_rally", 0.10),
    ("choppy", 0.10),
    ("round_trip", 0.06),
    ("grind", 0.06),
    ("event_down", 0.025),
    ("event_up", 0.015),
]


def _smooth(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _piecewise(points: list[tuple[float, float]], t: float) -> float:
    """Cosine-interpolated curve through (t, value) anchors; t in [0, 75]."""
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if t <= t1:
            if t1 == t0:
                return v1
            u = (t - t0) / (t1 - t0)
            u = max(0.0, min(1.0, u))
            return v0 + (v1 - v0) * (0.5 - 0.5 * math.cos(math.pi * u))
    return points[-1][1]


def _make_curve(regime: str, rng: random.Random):
    """Return (curve_points, gap_pct, noise_scale). curve values are in ADR units from the open."""
    gap = rng.gauss(0.0, 0.0022)
    amp = rng.uniform(0.14, 0.34)
    cycles = rng.uniform(1.3, 2.6)
    phase = rng.uniform(0, 2 * math.pi)

    def wig(t: float) -> float:
        return amp * math.sin(2 * math.pi * cycles * t / 75.0 + phase) * (1 - 0.35 * t / 75.0)

    if regime == "trend_up":
        end = rng.uniform(0.95, 2.05)
        pts = [(0.0, 0.0)] + [(t, end * (t / 75.0) + wig(t)) for t in range(2, 76, 2)]
        return pts, gap, 1.0
    if regime == "trend_down":
        end = -rng.uniform(0.95, 2.05)
        pts = [(0.0, 0.0)] + [(t, end * (t / 75.0) + wig(t)) for t in range(2, 76, 2)]
        return pts, gap, 1.0
    if regime == "dip_buy":
        end = rng.uniform(0.95, 1.65)
        dip = end * rng.uniform(0.2, 0.42)
        dip_t = rng.uniform(8, 16)
        pts = [(0.0, 0.0), (dip_t, -dip), (dip_t + 14, end * 0.55), (dip_t + 26, end * 0.8 + wig(dip_t + 26) * 0.5), (75.0, end)]
        return pts, gap - rng.uniform(0.0, 0.002), 0.9
    if regime == "sell_rally":
        end = -rng.uniform(0.95, 1.65)
        pop = -end * rng.uniform(0.2, 0.42)
        pop_t = rng.uniform(8, 16)
        pts = [(0.0, 0.0), (pop_t, pop), (pop_t + 14, end * 0.55), (pop_t + 26, end * 0.8 + wig(pop_t + 26) * 0.5), (75.0, end)]
        return pts, gap + rng.uniform(0.0, 0.002), 0.9
    if regime == "choppy":
        end = rng.uniform(-0.18, 0.18)
        a2 = rng.uniform(0.45, 0.75)
        cyc2 = rng.uniform(3.2, 4.6)
        ph2 = rng.uniform(0, 2 * math.pi)
        pts = [(0.0, 0.0)] + [(t, end * (t / 75.0) + a2 * math.sin(2 * math.pi * cyc2 * t / 75.0 + ph2) * (1 - 0.3 * t / 75.0)) for t in range(1, 76)]
        return pts, gap, 1.15
    if regime == "round_trip":
        peak = rng.uniform(1.2, 1.85)
        peak_t = rng.uniform(30, 44)
        end = rng.uniform(-0.12, 0.12)
        pts = [(0.0, 0.0), (peak_t * 0.5, peak * 0.72), (peak_t, peak), (peak_t + 14, peak * 0.55 + wig(peak_t + 14)), (75.0, end)]
        return pts, gap + rng.uniform(0.0, 0.002), 1.0
    if regime == "grind":
        end = rng.choice([-1, 1]) * rng.uniform(0.22, 0.55)
        amp = rng.uniform(0.05, 0.12)
        pts = [(0.0, 0.0)] + [(t, end * (t / 75.0) + amp * math.sin(2 * math.pi * 1.4 * t / 75.0 + phase) * (1 - 0.3 * t / 75.0)) for t in range(1, 76)]
        return pts, gap * 0.4, 0.55
    if regime == "event_down":
        gap = -rng.uniform(0.042, 0.055)
        end = -rng.uniform(0.55, 0.95)
        pts = [(0.0, 0.0)] + [(t, end * (t / 75.0) + wig(t) * 0.5) for t in range(1, 76)]
        return pts, gap, 0.95
    # event_up
    gap = rng.uniform(0.048, 0.06)
    end = rng.uniform(0.55, 0.95)
    pts = [(0.0, 0.0)] + [(t, end * (t / 75.0) + wig(t) * 0.5) for t in range(1, 76)]
    return pts, gap, 0.95


def generate_session(symbol: str, prev_close: float, adr_pct: float, session_date: date) -> tuple[list[Bar], str]:
    rng = random.Random(f"sess|{symbol}|{session_date.isoformat()}")
    regime = rng.choices([r[0] for r in _REGIMES], weights=[r[1] for r in _REGIMES])[0]
    pts, gap, noise_scale = _make_curve(regime, rng)
    adr = adr_pct / 100.0
    open_ = prev_close * (1 + gap)
    start = datetime.combine(session_date, SESSION_START, tzinfo=IST)

    sigma = adr * 0.065 * noise_scale
    dev = 0.0
    prev_c = open_
    bars: list[Bar] = []
    base_vol = rng.uniform(60_000, 420_000)
    # occasional micro impulse candle (makes the tape look less Gaussian)
    burst_left = 0
    burst_dir = 0
    for m in range(SESSION_MIN):
        t = (m + 1) / 5.0  # anchor time at the end of the minute
        curve_val = _piecewise(pts, t)
        target = open_ * (1 + curve_val * adr)
        if burst_left > 0:
            dev += burst_dir * sigma * 1.6
            burst_left -= 1
        else:
            dev = dev * 0.86 + rng.gauss(0, sigma)
            if rng.random() < 0.012:
                burst_left = rng.randint(1, 3)
                burst_dir = rng.choice([-1, 1])
        c = target * (1 + dev)
        o = prev_c
        wick_up = abs(rng.gauss(0, sigma * 0.55))
        wick_dn = abs(rng.gauss(0, sigma * 0.55))
        h = max(o, c) * (1 + wick_up)
        l = min(o, c) * (1 - wick_dn)
        u_shape = 0.75 + 1.0 * ((m - 187) / 187.0) ** 2
        ret = abs(c / o - 1) if o else 0.0
        vol = base_vol * u_shape * (0.55 + 0.9 * rng.random()) * (1 + 4.5 * ret / max(sigma, 1e-6))
        bars.append(Bar(t=start + timedelta(minutes=m), o=round(o, 2), h=round(h, 2), l=round(l, 2), c=round(c, 2), v=round(vol)))
        prev_c = c
    return bars, regime


def build_mock_universe(universe_rows: list[dict], session_date: date) -> dict[str, SymbolData]:
    out: dict[str, SymbolData] = {}
    for row in universe_rows:
        sym = row["symbol"]
        daily, prev_close = generate_history(sym, float(row["base_price"]), float(row["adr_pct"]), session_date)
        bars, _regime = generate_session(sym, prev_close, float(row["adr_pct"]), session_date)
        out[sym] = SymbolData(symbol=sym, sector=row["sector"], prev_close=round(prev_close, 2), daily=daily, bars=bars, adr_pct=float(row["adr_pct"]))
    return out
