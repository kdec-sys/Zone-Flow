"""Pure market-analysis functions. No I/O here: everything is computed from bars.

Pipeline per stock (mirrors the published methodology):
  1. aggregate finished 1-minute bars into 5-minute candles
  2. one-directional strength from the open / average daily range
  3. order blocks on finished 5-minute candles (last opposite candle + displacement + BOS)
  4. zone invalidation on 5-minute closes
  5. liquidity pools (unclosed swing highs/lows, day extremes, opposing blocks)
  6. levels: Z, stop (S1/R1), targets (R1/R2 or S1/S2), liquidity levels, R:R, VWAP
  7. picks: top 3 per side, max 2 per sector, event-risk excluded
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

import math

IST = ZoneInfo("Asia/Kolkata")
CFG = {
    "lookback": 12,
    "ob_max_scan": 5,
    "disp_mult": 1.0,
    "stop_buffer_pct": 0.0012,
    "stop_buffer_range": 0.15,
    "event_gap_pct": 4.0,
    "event_strength": 4.0,
    "sector_pick_cap": 2,
    "pick_count": 3,
    "board_size": 20,
    "adr_sessions": 35,
    "rank_start_minute": 5,
}


@dataclass
class Bar:
    t: datetime  # bar start in IST
    o: float
    h: float
    l: float
    c: float
    v: float


@dataclass
class DailyBar:
    h: float
    l: float
    prev_close: float


@dataclass
class Zone:
    side: str                 # 'bull' | 'bear'
    lo: float                 # body low
    hi: float                 # body high
    wick_lo: float
    wick_hi: float
    ob_time: datetime         # open time of the order-block candle
    formed_idx: int           # 5-min candle index of the breakout candle
    formed_at: datetime       # close time of the breakout candle
    status: str = "active"    # 'active' | 'broken'
    broken_at: Optional[datetime] = None
    touches: int = 0
    volume: float = 0.0
    ob_side: str = ""         # red | green


def r2(x: float) -> float:
    return round(float(x) + 1e-12, 2)


def chart_time(dt: datetime) -> int:
    """Wall-clock epoch seconds so charts display IST session times directly."""
    return int(datetime(dt.year, dt.month, dt.day, dt.hour, dt.minute, tzinfo=timezone.utc).timestamp())


# ---------------------------------------------------------------------------
# Indicators
# ---------------------------------------------------------------------------

def aggregate_5m(bars: list[Bar]) -> list[Bar]:
    """Aggregate only *finished* groups of five 1-minute bars."""
    out: list[Bar] = []
    n = (len(bars) // 5) * 5
    for i in range(0, n, 5):
        grp = bars[i:i + 5]
        out.append(Bar(
            t=grp[0].t,
            o=grp[0].o,
            h=max(b.h for b in grp),
            l=min(b.l for b in grp),
            c=grp[-1].c,
            v=sum(b.v for b in grp),
        ))
    return out


def vwap_series(bars: list[Bar]) -> list[float]:
    out: list[float] = []
    pv = 0.0
    vv = 0.0
    for b in bars:
        tp = (b.h + b.l + b.c) / 3.0
        pv += tp * b.v
        vv += b.v
        out.append(pv / vv if vv > 0 else b.c)
    return out


def compute_adr_pct(daily: list[DailyBar]) -> float:
    """Average daily range as a percentage of previous close (~35 sessions)."""
    vals = [(d.h - d.l) / d.prev_close * 100.0 for d in daily if d.prev_close > 0]
    if not vals:
        return 2.0
    return sum(vals) / len(vals)


def compute_strength(open_: float, high: float, low: float, close: float, adr_pct: float):
    """Published strength score with the 2x one-sidedness rule.

    Returns (side, strength, net_move, up_excursion, down_excursion).
    """
    net = close - open_
    up_exc = high - open_
    down_exc = open_ - low
    adr_move = open_ * adr_pct / 100.0
    if adr_move <= 0:
        return None, 0.0, net, up_exc, down_exc
    if net > 0 and up_exc > 2.0 * down_exc:
        return "bull", net / adr_move, net, up_exc, down_exc
    if net < 0 and down_exc > 2.0 * up_exc:
        return "bear", -net / adr_move, net, up_exc, down_exc
    return None, 0.0, net, up_exc, down_exc


# ---------------------------------------------------------------------------
# Order blocks
# ---------------------------------------------------------------------------

def detect_zones(c5: list[Bar], cfg: dict = CFG) -> list[Zone]:
    n = len(c5)
    if n < 4:
        return []
    lookback = cfg["lookback"]
    max_scan = cfg["ob_max_scan"]
    disp_mult = cfg["disp_mult"]
    zones: list[Zone] = []
    seen: set[tuple] = set()

    for i in range(3, n):
        c = c5[i]
        start = max(0, i - lookback)
        prior = c5[start:i]
        prior_high = max(x.h for x in prior)
        prior_low = min(x.l for x in prior)
        ref = c5[3:i] if i > 3 else c5[:i]
        avg_range = sum(x.h - x.l for x in ref) / len(ref) if ref else 0.0

        # ---------------- bullish: close above recent swing high -------------
        if c.c > prior_high:
            j = i - 1
            while j >= 0 and j >= i - max_scan and c5[j].c >= c5[j].o:
                j -= 1
            if j >= 0 and j >= i - max_scan and c5[j].c < c5[j].o:
                ob = c5[j]
                lo, hi = min(ob.o, ob.c), max(ob.o, ob.c)
                disp = c.c - hi
                fvg = False
                for k in range(j, i):
                    if k - 1 >= 0 and k + 1 <= i and c5[k + 1].l > c5[k - 1].h:
                        fvg = True
                        break
                if (avg_range > 0 and disp >= disp_mult * avg_range) or fvg:
                    key = ("bull", j)
                    if key not in seen:
                        seen.add(key)
                        zones.append(Zone(
                            side="bull", lo=lo, hi=hi, wick_lo=ob.l, wick_hi=ob.h,
                            ob_time=ob.t, formed_idx=i, formed_at=c5[i].t + timedelta(minutes=5),
                            volume=ob.v, ob_side="red",
                        ))

        # ---------------- bearish: close below recent swing low ---------------
        if c.c < prior_low:
            j = i - 1
            while j >= 0 and j >= i - max_scan and c5[j].c <= c5[j].o:
                j -= 1
            if j >= 0 and j >= i - max_scan and c5[j].c > c5[j].o:
                ob = c5[j]
                lo, hi = min(ob.o, ob.c), max(ob.o, ob.c)
                disp = lo - c.c
                fvg = False
                for k in range(j, i):
                    if k - 1 >= 0 and k + 1 <= i and c5[k + 1].h < c5[k - 1].l:
                        fvg = True
                        break
                if (avg_range > 0 and disp >= disp_mult * avg_range) or fvg:
                    key = ("bear", j)
                    if key not in seen:
                        seen.add(key)
                        zones.append(Zone(
                            side="bear", lo=lo, hi=hi, wick_lo=ob.l, wick_hi=ob.h,
                            ob_time=ob.t, formed_idx=i, formed_at=c5[i].t + timedelta(minutes=5),
                            volume=ob.v, ob_side="green",
                        ))

    # invalidation + touch count on finished 5-minute closes
    for z in zones:
        for k in range(z.formed_idx + 1, n):
            c = c5[k]
            if z.side == "bull":
                if c.c < z.lo:
                    z.status = "broken"
                    z.broken_at = c.t + timedelta(minutes=5)
                    break
                if c.l <= z.hi and c.h >= z.lo:
                    z.touches += 1
            else:
                if c.c > z.hi:
                    z.status = "broken"
                    z.broken_at = c.t + timedelta(minutes=5)
                    break
                if c.h >= z.lo and c.l <= z.hi:
                    z.touches += 1
    return zones


def avg_range_of(c5: list[Bar]) -> float:
    if not c5:
        return 0.0
    ref = c5[3:] if len(c5) > 4 else c5
    return sum(x.h - x.l for x in ref) / len(ref)


# ---------------------------------------------------------------------------
# Liquidity pools
# ---------------------------------------------------------------------------

def pivot_levels(c5: list[Bar]) -> tuple[list[float], list[float]]:
    """Unclosed swing highs/lows: pivots that no later 5-minute close exceeded."""
    highs: list[float] = []
    lows: list[float] = []
    n = len(c5)
    if n < 3:
        return highs, lows
    for k in range(1, n - 1):
        c = c5[k]
        if c.h >= c5[k - 1].h and c.h >= c5[k + 1].h:
            if all(x.c <= c.h for x in c5[k + 1:]):
                highs.append(c.h)
        if c.l <= c5[k - 1].l and c.l <= c5[k + 1].l:
            if all(x.c >= c.l for x in c5[k + 1:]):
                lows.append(c.l)
    return highs, lows


def merge_levels(levels: list[float], tol_pct: float = 0.0012, keep_high: bool = True) -> list[float]:
    if not levels:
        return []
    s = sorted(levels, reverse=keep_high)
    out: list[float] = []
    for lv in s:
        if not out or abs(out[-1] - lv) / max(out[-1], 1e-9) > tol_pct:
            out.append(lv)
    return out


# ---------------------------------------------------------------------------
# Levels / setup
# ---------------------------------------------------------------------------

def build_setup(side: str, zone: Zone, c5: list[Bar], *, last: float, day_open: float, prev_close: float,
                day_high: float, day_low: float, vwap: float, avg_range: float,
                all_zones: list[Zone], cfg: dict = CFG) -> dict:
    highs, lows = pivot_levels(c5)
    # the day extremes are obvious resting pools too
    highs.append(day_high)
    lows.append(day_low)
    # opposing order blocks
    for z in all_zones:
        if z.side == "bear" and z.status == "active":
            highs.append(z.lo)
        if z.side == "bull" and z.status == "active":
            lows.append(z.hi)

    if side == "bull":
        z = zone.hi
        buf = max(z * cfg["stop_buffer_pct"], cfg["stop_buffer_range"] * avg_range)
        stop = zone.lo - buf
        risk = z - stop
        if risk <= 0:
            risk = max(z * 0.002, 0.01)
            stop = z - risk
        ref = max(z, last) * 1.0008
        merged = merge_levels([h for h in highs if h > ref], keep_high=False)
        merged.sort()
        if len(merged) >= 2:
            t1, t2 = merged[0], merged[1]
        elif len(merged) == 1:
            t1 = merged[0]
            t2 = max(t1 + 0.5 * risk, z + 2.5 * risk)
        else:
            t1, t2 = z + 1.5 * risk, z + 2.5 * risk
        if t2 <= t1 * 1.0008:
            t2 = max(t1 + 0.5 * risk, z + 2.5 * risk)
        # liquidity levels met on the way down
        liquidity_candidates: list[tuple[str, float]] = []
        if day_open < stop:
            liquidity_candidates.append(("Day open", day_open))
        if day_open > prev_close and day_low > prev_close and prev_close < stop:
            liquidity_candidates.append(("Gap fill", prev_close))
        for lv in merge_levels([l for l in lows if l < stop * 0.999], keep_high=True):
            liquidity_candidates.append(("Swing low", lv))
        liquidity_candidates.sort(key=lambda x: -x[1])
        # de-duplicate near-equal liquidity prices
        liquidity: list[dict] = []
        label_i = 2
        for name, price in liquidity_candidates:
            if any(abs(a["price"] - price) / price < 0.0015 for a in liquidity):
                continue
            liquidity.append({"label": f"S{label_i}", "price": r2(price), "kind": name})
            label_i += 1
            if label_i > 4:
                break

        rr = (t2 - z) / risk if risk > 0 else 0.0
        return {
            "side": "bull",
            "zone_lo": r2(zone.lo), "zone_hi": r2(zone.hi),
            "ob_time": zone.ob_time.isoformat(), "formed_at": zone.formed_at.isoformat(),
            "z": r2(z), "stop_label": "S1", "stop": r2(stop),
            "t1_label": "R1", "t1": r2(t1), "t2_label": "R2", "t2": r2(t2),
            "rr": round(rr, 2), "risk": r2(risk), "reward": r2(t2 - z),
            "risk_pct": round(risk / z * 100, 2) if z else 0.0,
            "liquidity": liquidity,
            "vwap": r2(vwap), "above_vwap": last > vwap,
            "touches": zone.touches,
            "zone_status": zone.status,
        }

    # ---------------------------- bearish mirror ----------------------------
    z = zone.lo
    buf = max(z * cfg["stop_buffer_pct"], cfg["stop_buffer_range"] * avg_range)
    stop = zone.hi + buf
    risk = stop - z
    if risk <= 0:
        risk = max(z * 0.002, 0.01)
        stop = z + risk
    ref = min(z, last) * 0.9992
    merged = merge_levels([l for l in lows if l < ref], keep_high=True)
    merged.sort(reverse=True)
    if len(merged) >= 2:
        t1, t2 = merged[0], merged[1]
    elif len(merged) == 1:
        t1 = merged[0]
        t2 = min(t1 - 0.5 * risk, z - 2.5 * risk)
    else:
        t1, t2 = z - 1.5 * risk, z - 2.5 * risk
    if t2 >= t1 * 0.9992:
        t2 = min(t1 - 0.5 * risk, z - 2.5 * risk)
    liquidity_candidates = []
    if day_open > stop:
        liquidity_candidates.append(("Day open", day_open))
    if day_open < prev_close and day_high < prev_close and prev_close > stop:
        liquidity_candidates.append(("Gap fill", prev_close))
    for lv in merge_levels([h for h in highs if h > stop * 1.001], keep_high=False):
        liquidity_candidates.append(("Swing high", lv))
    liquidity_candidates.sort(key=lambda x: x[1])
    liquidity = []
    label_i = 2
    for name, price in liquidity_candidates:
        if any(abs(a["price"] - price) / price < 0.0015 for a in liquidity):
            continue
        liquidity.append({"label": f"R{label_i}", "price": r2(price), "kind": name})
        label_i += 1
        if label_i > 4:
            break

    rr = (z - t2) / risk if risk > 0 else 0.0
    return {
        "side": "bear",
        "zone_lo": r2(zone.lo), "zone_hi": r2(zone.hi),
        "ob_time": zone.ob_time.isoformat(), "formed_at": zone.formed_at.isoformat(),
        "z": r2(z), "stop_label": "R1", "stop": r2(stop),
        "t1_label": "S1", "t1": r2(t1), "t2_label": "S2", "t2": r2(t2),
        "rr": round(rr, 2), "risk": r2(risk), "reward": r2(z - t2),
        "risk_pct": round(risk / z * 100, 2) if z else 0.0,
        "liquidity": liquidity,
        "vwap": r2(vwap), "above_vwap": last < vwap,
        "touches": zone.touches,
        "zone_status": zone.status,
    }


def zone_to_dict(z: Zone, current: bool) -> dict:
    return {
        "side": z.side, "lo": r2(z.lo), "hi": r2(z.hi),
        "wick_lo": r2(z.wick_lo), "wick_hi": r2(z.wick_hi),
        "ob_time": z.ob_time.isoformat(), "formed_at": z.formed_at.isoformat(),
        "ob_time_ct": chart_time(z.ob_time), "formed_at_ct": chart_time(z.formed_at),
        "status": z.status, "broken_at": z.broken_at.isoformat() if z.broken_at else None,
        "broken_at_ct": chart_time(z.broken_at) if z.broken_at else None,
        "touches": z.touches, "current": current,
    }


# ---------------------------------------------------------------------------
# Per-stock analysis (used by snapshot + detail)
# ---------------------------------------------------------------------------

@dataclass
class Analysis:
    symbol: str
    sector: str
    prev_close: float
    open: float
    last: float
    day_high: float
    day_low: float
    vwap: float
    pct: float
    gap_pct: float
    adr_pct: float
    side: Optional[str]
    strength: float
    net: float
    up_exc: float
    down_exc: float
    event_risk: bool
    c5: list[Bar]
    zones: list[Zone]
    setup: Optional[dict]
    current_zone: Optional[Zone]
    avg_range: float
    spark: list[float]
    bars: list[Bar] = field(repr=False, default_factory=list)


def analyze_stock(symbol: str, sector: str, prev_close: float, daily: list[DailyBar], bars: list[Bar],
                  cfg: dict = CFG) -> Optional[Analysis]:
    if not bars:
        return None
    o = bars[0].o
    last = bars[-1].c
    day_high = max(b.h for b in bars)
    day_low = min(b.l for b in bars)
    vs = vwap_series(bars)
    vwap = vs[-1]
    adr = compute_adr_pct(daily)
    side, strength, net, up_exc, down_exc = compute_strength(o, day_high, day_low, last, adr)
    gap = (o - prev_close) / prev_close * 100.0 if prev_close else 0.0
    pct = (last - prev_close) / prev_close * 100.0 if prev_close else 0.0
    event_risk = (gap <= -cfg["event_gap_pct"]) or (gap >= cfg["event_gap_pct"] * 1.15) or (strength >= cfg["event_strength"])
    c5 = aggregate_5m(bars)
    zones = detect_zones(c5, cfg) if c5 else []
    avg_range = avg_range_of(c5)
    setup = None
    current_zone = None
    if side and not event_risk and zones:
        side_zones = [z for z in zones if z.side == side and z.status == "active"]
        if side_zones:
            current_zone = max(side_zones, key=lambda z: z.formed_idx)
            setup = build_setup(
                side, current_zone, c5, last=last, day_open=o, prev_close=prev_close,
                day_high=day_high, day_low=day_low, vwap=vwap, avg_range=avg_range,
                all_zones=zones, cfg=cfg,
            )
    # sparkline: up to 24 evenly-spaced 1-minute closes
    n = len(bars)
    step = max(1, n // 24)
    spark = [round(b.c, 2) for b in bars[::step][-24:]]
    if spark and spark[-1] != round(last, 2):
        spark.append(round(last, 2))
    return Analysis(
        symbol=symbol, sector=sector, prev_close=prev_close, open=o, last=last,
        day_high=day_high, day_low=day_low, vwap=vwap, pct=pct, gap_pct=gap, adr_pct=adr,
        side=side, strength=strength, net=net, up_exc=up_exc, down_exc=down_exc,
        event_risk=event_risk, c5=c5, zones=zones, setup=setup, current_zone=current_zone,
        avg_range=avg_range, spark=spark, bars=bars,
    )
