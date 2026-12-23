"""Market engine: owns the symbol series, builds board snapshots and stock details."""
from __future__ import annotations

import asyncio
import threading
from collections import OrderedDict
from datetime import date, datetime, timedelta
from typing import Optional

from .core import (
    Analysis, CFG, IST, analyze_stock, chart_time, r2, vwap_series, zone_to_dict,
)
from . import mockfeed
from .mockfeed import SESSION_MIN, SESSION_START


class EventBus:
    """Tiny in-process pub/sub used by the SSE endpoint."""

    def __init__(self) -> None:
        self.subscribers: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=8)
        self.subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.subscribers.discard(q)

    def publish(self, message: dict) -> None:
        for q in list(self.subscribers):
            try:
                q.put_nowait(message)
            except asyncio.QueueFull:
                pass


bus = EventBus()


# ---------------------------------------------------------------------------
# Mock provider
# ---------------------------------------------------------------------------

class MockProvider:
    """Built-in simulator. No credentials, always available."""
    name = "mock"
    supports_replay = True

    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows
        self.loaded_at = datetime.now(IST)
        self.session_date: Optional[date] = None
        self.mode = "closed"
        self.series = {}
        self._roll()

    def _roll(self, now: datetime | None = None) -> bool:
        sd, mode = mockfeed.session_date_and_mode(now)
        changed = self.session_date != sd
        if changed:
            self.session_date = sd
            self.series = mockfeed.build_mock_universe(self.rows, sd)
        self.mode = mode
        return changed

    def refresh(self) -> bool:
        return self._roll()

    def live_index(self) -> int:
        sd, mode = mockfeed.session_date_and_mode()
        if sd != self.session_date:
            self._roll()
            sd, mode = mockfeed.session_date_and_mode()
        if mode == "live" and sd == self.session_date:
            return mockfeed.live_minutes(datetime.now(IST), self.session_date)
        return SESSION_MIN

    def status(self) -> dict:
        sd_now, mode_now = mockfeed.session_date_and_mode()
        now = datetime.now(IST)
        is_live = mode_now == "live" and sd_now == self.session_date
        return {
            "session_date": self.session_date.isoformat(),
            "market_open": is_live,
            "mode": "live" if is_live else "closed",
            "now_ist": now.strftime("%H:%M:%S"),
            "provider": self.name,
            "supports_replay": self.supports_replay,
            "label": "Simulated live session" if is_live else "Last session",
        }


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------

class MarketEngine:
    def __init__(self, provider, cfg: dict | None = None) -> None:
        self.provider = provider
        self.cfg = dict(CFG)
        if cfg:
            self.cfg.update(cfg)
        self.version = 0
        self.ranks_prev: dict[str, int] = {}
        self.ranks_last: dict[str, int] = {}
        self.ranks_idx: Optional[int] = None
        self.replay_cache: "OrderedDict[int, dict]" = OrderedDict()
        self.last_snapshot: Optional[dict] = None
        self.last_idx: Optional[int] = None
        self._lock = threading.RLock()

    @property
    def session_date(self) -> date:
        return self.provider.session_date

    @property
    def series(self):
        return self.provider.series

    def live_idx(self) -> int:
        return int(self.provider.live_index())

    def status(self) -> dict:
        st = self.provider.status()
        st.update({"version": self.version, "universe": len(self.series)})
        idx = self.live_idx()
        st["minute_idx"] = idx
        st["as_of"] = self._idx_label(idx) + " IST"
        st["last_updated"] = (self.last_snapshot or {}).get("computed_at") or st.get("now_ist")
        return st

    @staticmethod
    def _idx_label(idx: int) -> str:
        start = datetime.combine(date(2000, 1, 1), SESSION_START) + timedelta(minutes=idx)
        return start.strftime("%H:%M")

    # -- core computation ---------------------------------------------------
    def _compute(self, idx: int, track: bool) -> tuple[dict, dict]:
        cfg = self.cfg
        rank_start = cfg["rank_start_minute"]
        analyses: list[Analysis] = []
        for sym, sd in self.series.items():
            bars = sd.bars[:idx] if idx < len(sd.bars) else sd.bars
            if not bars:
                continue
            a = analyze_stock(sym, sd.sector, sd.prev_close, sd.daily, bars, cfg)
            if a is None:
                continue
            if idx < rank_start:
                a.side = None
                a.strength = 0.0
                a.setup = None
                a.current_zone = None
            analyses.append(a)

        scored = [a for a in analyses if a.side]
        scored.sort(key=lambda a: a.strength)
        n_scored = len(scored)
        pctile_raw: dict[str, float] = {}
        for i, a in enumerate(scored):
            pctile_raw[a.symbol] = 100.0 * i / (n_scored - 1) if n_scored > 1 else 100.0

        bulls = sorted([a for a in scored if a.side == "bull"], key=lambda a: a.strength, reverse=True)
        bears = sorted([a for a in scored if a.side == "bear"], key=lambda a: a.strength, reverse=True)
        sides = {"bull": bulls, "bear": bears}
        ranks: dict[str, int] = {}
        for lst in sides.values():
            for i, a in enumerate(lst):
                ranks[a.symbol] = i + 1

        deltas = self._deltas(ranks, idx, track)

        # picks: strongest first, event risk skipped, max 2 per sector
        pick_info: dict[str, tuple[str, int]] = {}
        skip_reason: dict[str, str] = {}
        for s, lst in sides.items():
            chosen = 0
            sector_count: dict[str, int] = {}
            for a in lst:
                if a.event_risk:
                    skip_reason[a.symbol] = "EVENT RISK · no levels"
                    continue
                if sector_count.get(a.sector, 0) >= cfg["sector_pick_cap"]:
                    skip_reason[a.symbol] = "NOT PICKED · sector cap"
                    continue
                if chosen >= cfg["pick_count"]:
                    skip_reason[a.symbol] = "NOT PICKED · outside top 3"
                    continue
                chosen += 1
                sector_count[a.sector] = sector_count.get(a.sector, 0) + 1
                pick_info[a.symbol] = (s, chosen)

        board_size = cfg["board_size"]
        board_syms: dict[str, set[str]] = {
            "bull": {a.symbol for a in bulls[:board_size]},
            "bear": {a.symbol for a in bears[:board_size]},
        }

        def rule_text(a: Analysis, in_board: bool) -> str:
            if a.event_risk:
                return "EVENT RISK · no levels"
            pi = pick_info.get(a.symbol)
            if pi is not None:
                return f"PICK · {pi[0].upper()} #{pi[1]}"
            if not in_board:
                return "NOT ON BOARD"
            return skip_reason.get(a.symbol, "NOT PICKED · outside top 3")

        def make_row(a: Analysis, in_board: bool) -> dict:
            pdisp = pctile_raw.get(a.symbol, 50.0)
            if a.side == "bear":
                pdisp = 100.0 - pdisp
            pi = pick_info.get(a.symbol)
            has_levels = bool(in_board and not a.event_risk)
            return {
                "rank": ranks.get(a.symbol),
                "side": a.side,
                "side_count": len(sides.get(a.side, [])),
                "symbol": a.symbol,
                "sector": a.sector,
                "ltp": r2(a.last),
                "pct": round(a.pct, 2),
                "strength": round(a.strength, 2),
                "percentile": round(pdisp, 1),
                "rank_delta": int(deltas.get(a.symbol, 0)),
                "is_pick": pi is not None,
                "pick_rank": pi[1] if pi else None,
                "rule": rule_text(a, in_board),
                "event_risk": bool(a.event_risk),
                "in_board": in_board,
                "has_setup": bool(a.setup is not None and has_levels),
                "rr": a.setup["rr"] if (a.setup and has_levels) else None,
                "spark": a.spark,
            }

        bull_board = [make_row(a, True) for a in bulls[:board_size]]
        bear_board = [make_row(a, True) for a in bears[:board_size]]

        up = sum(1 for a in analyses if a.pct > 0.05)
        dn = sum(1 for a in analyses if a.pct < -0.05)
        flat = len(analyses) - up - dn

        sec_map: dict[str, list[Analysis]] = {}
        for a in analyses:
            sec_map.setdefault(a.sector, []).append(a)
        sectors = []
        for name, lst in sec_map.items():
            avg_move = sum(a.pct for a in lst) / len(lst)
            signed = [(a.strength if a.side == "bull" else (-a.strength if a.side == "bear" else 0.0)) for a in lst]
            sectors.append({
                "name": name,
                "avg_move": round(avg_move, 2),
                "avg_strength": round(sum(signed) / len(signed), 2),
                "up": sum(1 for a in lst if a.pct > 0),
                "total": len(lst),
                "stocks": [{"symbol": a.symbol, "pct": round(a.pct, 2)} for a in sorted(lst, key=lambda x: x.pct, reverse=True)],
            })
        sectors.sort(key=lambda s: s["avg_move"], reverse=True)
        leaders = {"leading": sectors[0] if sectors else None, "lagging": sectors[-1] if sectors else None}

        picture = []
        for a in analyses:
            in_board = a.symbol in board_syms.get(a.side or "", set())
            picture.append({
                "symbol": a.symbol, "pct": round(a.pct, 2), "side": a.side,
                "is_pick": a.symbol in pick_info, "event_risk": bool(a.event_risk),
                "in_board": in_board, "strength": round(a.strength, 2),
            })
        picture.sort(key=lambda p: p["pct"])

        market_open = bool(self.provider.status().get("market_open"))
        phase = "opening" if idx < rank_start else ("live" if market_open else "closed")
        snap = {
            "as_of": self._idx_label(idx) + " IST",
            "session_date": self.session_date.isoformat(),
            "minute_idx": idx,
            "session_minutes": SESSION_MIN,
            "phase": phase,
            "market_open": market_open,
            "provider": self.provider.name,
            "supports_replay": bool(getattr(self.provider, "supports_replay", False)),
            "version": self.version,
            "computed_at": datetime.now(IST).strftime("%H:%M:%S"),
            "universe": len(self.series),
            "scored": n_scored,
            "breadth": {"bullish": up, "bearish": dn, "neutral": flat},
            "picture": picture,
            "sectors": sectors,
            "leaders": leaders,
            "boards": {"bull": bull_board, "bear": bear_board},
            "picks": {
                "bull": [sym for sym, (s, _) in pick_info.items() if s == "bull"],
                "bear": [sym for sym, (s, _) in pick_info.items() if s == "bear"],
            },
        }
        ctx = {
            "analyses": {a.symbol: a for a in analyses},
            "ranks": ranks, "pctile_raw": pctile_raw, "pick_info": pick_info,
            "skip_reason": skip_reason, "board_syms": board_syms, "sides": sides,
        }
        return snap, ctx

    def _deltas(self, ranks: dict[str, int], idx: int, track: bool) -> dict[str, int]:
        if not track:
            return {}
        if self.ranks_idx is not None and self.ranks_idx != idx and self.ranks_last:
            self.ranks_prev = dict(self.ranks_last)
        out = {}
        for sym, r in ranks.items():
            prev = self.ranks_prev.get(sym)
            out[sym] = (prev - r) if prev is not None else 0
        self.ranks_last = dict(ranks)
        self.ranks_idx = idx
        return out

    def _resolve_idx(self, idx: Optional[int]) -> tuple[int, bool]:
        live = self.live_idx()
        if idx is None:
            return live, True
        idx = max(0, min(int(idx), SESSION_MIN))
        return idx, idx == live

    # -- public API ---------------------------------------------------------
    def snapshot(self, idx: Optional[int] = None) -> dict:
        with self._lock:
            idx, track = self._resolve_idx(idx)
            if not track:
                cached = self.replay_cache.get(idx)
                if cached is not None:
                    self.replay_cache.move_to_end(idx)
                    return cached
            snap, _ctx = self._compute(idx, track)
            if not track:
                self.replay_cache[idx] = snap
                while len(self.replay_cache) > 40:
                    self.replay_cache.popitem(last=False)
            else:
                self.last_snapshot = snap
                self.last_idx = idx
            return snap

    def detail(self, symbol: str, idx: Optional[int] = None) -> Optional[dict]:
        sd = self.series.get(symbol)
        if sd is None:
            return None
        with self._lock:
            idx, track = self._resolve_idx(idx)
            snap, ctx = self._compute(idx, track)
            a: Optional[Analysis] = ctx["analyses"].get(symbol)
            if a is None:
                return None
            pick_info = ctx["pick_info"]
            skip_reason = ctx["skip_reason"]
            pctile_raw = ctx["pctile_raw"]
            in_board = bool(a.side and symbol in ctx["board_syms"].get(a.side, set()))
            rank = ctx["ranks"].get(symbol)
            side_count = len(ctx["sides"].get(a.side, []) or []) if a.side else None

            pi = pick_info.get(symbol)
            if a.event_risk:
                rule = "EVENT RISK · no levels"
            elif pi is not None:
                rule = f"PICK · {pi[0].upper()} #{pi[1]}"
            elif not in_board:
                rule = "NOT ON BOARD"
            else:
                rule = skip_reason.get(symbol, "NOT PICKED · outside top 3")
            pdisp = pctile_raw.get(symbol)
            if pdisp is not None and a.side == "bear":
                pdisp = 100.0 - pdisp

            rank_start = self.cfg["rank_start_minute"]
            show_levels = bool(in_board and not a.event_risk and a.side and idx >= rank_start)

            bars = sd.bars[:idx] if idx < len(sd.bars) else sd.bars
            c5 = a.c5
            vs = vwap_series(bars)
            candles = []
            vwap_line = []
            for k, c in enumerate(c5):
                ct = chart_time(c.t + timedelta(minutes=5))
                candles.append({"time": ct, "open": r2(c.o), "high": r2(c.h), "low": r2(c.l), "close": r2(c.c), "volume": int(c.v)})
                end_bar = min(len(vs) - 1, (k + 1) * 5 - 1)
                vwap_line.append({"time": ct, "value": round(vs[end_bar], 2)})

            zones_out: list[dict] = []
            setup = None
            reason = ""
            if idx < rank_start:
                reason = "Board restarts at 09:20 IST — opening moves do not count."
            elif not a.side:
                reason = "Not a clean one-directional move right now (failed the 2x one-sidedness rule)."
            elif a.event_risk:
                reason = "Event risk (abnormal gap or move) — no levels are drawn."
            elif not in_board:
                reason = "Order blocks and levels are drawn only for the top 20 on each side."
            else:
                cur = a.current_zone
                for i, z in enumerate(a.zones):
                    is_cur = cur is not None and z is cur
                    zd = zone_to_dict(z, is_cur)
                    zd["index"] = i
                    zones_out.append(zd)
                if a.setup is not None:
                    setup = dict(a.setup)
                    setup["zone_index"] = next((z["index"] for z in zones_out if z["current"]), None)
                else:
                    side_word = "bullish" if a.side == "bull" else "bearish"
                    reason = f"No intact {side_word} order block right now — waiting for a fresh break of structure."

            return {
                "symbol": symbol,
                "sector": sd.sector,
                "ltp": r2(a.last),
                "pct": round(a.pct, 2),
                "change": r2(a.last - a.prev_close),
                "prev_close": r2(a.prev_close),
                "open": r2(a.open),
                "day_high": r2(a.day_high),
                "day_low": r2(a.day_low),
                "vwap": r2(a.vwap),
                "adr_pct": round(a.adr_pct, 2),
                "gap_pct": round(a.gap_pct, 2),
                "strength": round(a.strength, 2),
                "side": a.side,
                "percentile": round(pdisp, 1) if pdisp is not None else None,
                "rank": rank,
                "side_count": side_count,
                "rule": rule,
                "is_pick": pi is not None,
                "pick_rank": pi[1] if pi else None,
                "event_risk": bool(a.event_risk),
                "in_board": in_board,
                "show_levels": show_levels,
                "reason": reason,
                "as_of": snap["as_of"],
                "minute_idx": idx,
                "session_date": snap["session_date"],
                "candles5": candles,
                "vwap_line": vwap_line,
                "zones": zones_out,
                "setup": setup,
                "spark": a.spark,
                "level_style": {"zone_body": "candle body (open-close)", "buffer_pct": self.cfg["stop_buffer_pct"]},
            }
