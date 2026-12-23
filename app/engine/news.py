"""Live news desk: engine-generated market headlines from the same tape.

Headlines are mechanical, plain-English summaries of what the engine computed
for the current session: breadth, sector flow, clean-strength leaders, picks,
order-block status and event-risk flags. They are generated locally from the
configured feed. When the provider is the built-in simulator every item is
marked ``simulated`` so nothing is mistaken for real-world reporting.
"""
from __future__ import annotations

import threading
from collections import OrderedDict
from datetime import datetime
from typing import Optional

from ..config import IST, NEWS


class NewsDesk:
    def __init__(self, engine, settings: dict | None = None) -> None:
        self.engine = engine
        self.cfg = dict(NEWS)
        if settings:
            self.cfg.update(settings)
        self._lock = threading.RLock()
        self._items: "OrderedDict[str, dict]" = OrderedDict()
        self._seq = 0
        self._cursor = 0
        self._last_bootstrap = False
        self._updated_at: Optional[str] = None

    # ------------------------------------------------------------------ util
    @property
    def simulated(self) -> bool:
        return getattr(self.engine.provider, "name", "") == "mock"

    def _now(self) -> datetime:
        return datetime.now(IST)

    @staticmethod
    def _sector_flow_word(avg_move: float) -> str:
        return "leads" if avg_move >= 0 else "is the weakest"

    def _push(self, key: str, *, category: str, severity: str, headline: str, body: str,
              symbols: list[str] | None = None, sector: str = "", snap: dict, now: datetime,
              as_of: str | None = None) -> Optional[dict]:
        with self._lock:
            self._seq += 1
            item = {
                "id": self._seq,
                "key": key,
                "category": category,
                "severity": severity,
                "pill": {"up": "up", "down": "down", "warn": "warn", "info": "blue"}.get(severity, ""),
                "headline": headline,
                "body": body,
                "symbols": symbols or [],
                "sector": sector or None,
                "published_at": now.isoformat(timespec="seconds"),
                "time_label": now.strftime("%H:%M:%S IST"),
                "as_of": as_of or snap.get("as_of") or "",
                "session_date": snap.get("session_date") or "",
                "simulated": self.simulated,
                "source": "ZoneFlow engine · simulated tape" if self.simulated else "ZoneFlow engine · live feed",
            }
            if key in self._items:
                del self._items[key]
            self._items[key] = item  # newest appended last; reversed on read
            max_items = int(self.cfg.get("max_items", 48))
            while len(self._items) > max_items:
                self._items.popitem(last=False)
            self._updated_at = item["published_at"]
            return item

    # -------------------------------------------------------------- builders
    def _candidates(self, snap: dict, now: datetime) -> list[dict]:
        """A rotating stream of snapshot-derived headline candidates."""
        sim = self.simulated
        out: list[dict] = []
        breadth = snap.get("breadth") or {}
        up, dn, flat = breadth.get("bullish", 0), breadth.get("bearish", 0), breadth.get("neutral", 0)
        total = up + dn + flat or 1
        session_label = "simulated tape" if sim else "live feed"

        out.append(dict(
            key="tape:breadth",
            category="Breadth",
            severity="up" if up > dn else ("down" if dn > up else "info"),
            headline=f"Market breadth: {up} advancing vs {dn} declining across the F&O universe",
            body=(f"{up} of {total} names are trading above the previous close and {dn} are below it "
                  f"({flat} flat). {round(max(up, dn) / total * 100)}% of the universe is leaning one way on the {session_label}. "
                  "Breadth is context, not a signal: check whether the strong side is broad or carried by one sector."),
            symbols=[],
        ))

        leaders = snap.get("leaders") or {}
        for role, word, sev in (("leading", "leads", "up"), ("lagging", "lags", "down")):
            sec = leaders.get(role)
            if not sec:
                continue
            name, mv = sec["name"], float(sec.get("avg_move", 0.0))
            if role == "leading":
                headline = f"{name} leads sector flow at {mv:+.2f}% average move"
                body = (f"{sec.get('up', 0)} of {sec.get('total', 0)} {name} names are advancing. "
                        f"The sector's average clean-strength reading is {sec.get('avg_strength', 0):+.2f}. "
                        "Stocks in the leading sector get the tailwind; avoid assuming every constituent is equally clean.")
            else:
                headline = f"{name} lags every sector, averaging {mv:+.2f}%"
                body = (f"Only {sec.get('up', 0)} of {sec.get('total', 0)} {name} names are holding gains. "
                        f"The sector's average clean-strength reading is {sec.get('avg_strength', 0):+.2f}. "
                        "Weak-sector names can still bounce, but the engine keeps ranking them on their own evidence.")
            out.append(dict(key=f"tape:sector:{name}", category="Sector flow", severity=sev,
                            headline=headline, body=body, symbols=[], sector=name))

        # Strongest and weakest clean movers on the picture.
        pic = snap.get("picture") or []
        if pic:
            top = sorted(pic, key=lambda p: p.get("pct", 0.0), reverse=True)[:3]
            bottom = sorted(pic, key=lambda p: p.get("pct", 0.0))[:3]
            for i, row in enumerate(top):
                sym, pct = row["symbol"], float(row.get("pct", 0.0))
                if pct > 0.05:
                    out.append(dict(
                        key=f"tape:gainer:{sym}", category="Strength", severity="up",
                        headline=f"{sym} tops the gainers list, up {pct:+.2f}% with strength {float(row.get('strength') or 0):.2f}",
                        body=(f"{sym} is showing the strongest percentage move in the universe right now. "
                              f"Board status: {'pick' if row.get('is_pick') else ('on the board' if row.get('in_board') else 'not on the top-20 board')}"
                              f"{'; event-risk flag active' if row.get('event_risk') else ''}. "
                              "The engine only counts clean one-directional moves, so a big move without structure does not qualify."),
                        symbols=[sym],
                    ))
            for row in bottom:
                sym, pct = row["symbol"], float(row.get("pct", 0.0))
                if pct < -0.05:
                    out.append(dict(
                        key=f"tape:loser:{sym}", category="Weakness", severity="down",
                        headline=f"{sym} is the weakest name on the tape at {pct:+.2f}%",
                        body=(f"{sym} is leading the downside in the universe on the current {session_label}. "
                              f"Board status: {'bearish pick' if row.get('is_pick') else ('on the bearish board' if row.get('in_board') else 'not on the top-20 board')}. "
                              "On weak days the bearish board is where clean one-directional moves appear."),
                        symbols=[sym],
                    ))

        # Picks and order-block rows from both boards.
        for side in ("bull", "bear"):
            rows = (snap.get("boards") or {}).get(side) or []
            picks = [r for r in rows if r.get("is_pick")]
            if picks:
                names = ", ".join(f"{r['symbol']} (#{r.get('pick_rank')})" for r in picks[:3])
                out.append(dict(
                    key=f"tape:picks:{side}",
                    category="Picks",
                    severity="up" if side == "bull" else "down",
                    headline=f"{'Bullish' if side == 'bull' else 'Bearish'} picks refreshed: {names}",
                    body=(f"Three strongest clean {side} names sit at the top of the {'bullish' if side == 'bull' else 'bearish'} board, "
                          "capped at two per sector and with event-risk stocks excluded. "
                          f"First pick strength: {float(picks[0].get('strength') or 0):.2f}. "
                          "Picks are a shortlist for chart review, not an instruction to trade."),
                    symbols=[r["symbol"] for r in picks[:3]],
                ))
            setups = [r for r in rows if r.get("has_setup")]
            if setups:
                best = max(setups, key=lambda r: (float(r.get("strength") or 0), float(r.get("rr") or 0)))
                rr = best.get("rr")
                out.append(dict(
                    key=f"tape:setup:{side}:{best['symbol']}", category="Order blocks",
                    severity="up" if side == "bull" else "down",
                    headline=(f"{best['symbol']} holds an active {'bullish' if side == 'bull' else 'bearish'} order block"
                              + (f" with R:R {float(rr):.2f}" if rr is not None else "")),
                    body=(f"Rank #{best.get('rank')} on the {side} board with strength {float(best.get('strength') or 0):.2f} "
                          f"({float(best.get('pct') or 0):+.2f}%). "
                          f"The order-block zone and invalidation level are drawn on its 5-minute chart; "
                          f"{best['symbol']} is still {('above' if side == 'bull' else 'below')} the zone per the current tape. "
                          "A finished 5-minute close beyond invalidation invalidates the setup."),
                    symbols=[best["symbol"]],
                ))
            events = [r for r in rows if r.get("event_risk")][:2]
            for row in events:
                sym = row["symbol"]
                out.append(dict(
                    key=f"tape:event:{sym}", category="Event risk", severity="warn",
                    headline=f"Event risk flagged on {sym} — levels suppressed",
                    body=(f"{sym} shows an abnormal gap or an extreme strength reading ({float(row.get('strength') or 0):.2f}) "
                          f"and is excluded from picks. Its move is real on the tape but the engine will not draw levels "
                          "because the risk of an outsized reversal is elevated."),
                    symbols=[sym],
                ))

        # Rotating stock spotlights across the whole scored universe.
        if pic:
            n = len(pic)
            start = self._cursor % n
            step = max(1, n // 12)
            picks_rot = [pic[(start + k * step) % n] for k in range(min(6, n))]
            for row in picks_rot:
                sym = row["symbol"]
                side = row.get("side")
                side_word = "bullish" if side == "bull" else ("bearish" if side == "bear" else "neutral")
                status = (
                    "one of the day's picks" if row.get("is_pick") else
                    ("on the top-20 board" if row.get("in_board") else "outside the top-20 board")
                )
                out.append(dict(
                    key=f"tape:spot:{sym}",
                    category="Stock watch",
                    severity="up" if (row.get("pct") or 0) > 0.05 else ("down" if (row.get("pct") or 0) < -0.05 else "info"),
                    headline=(f"{sym}: {float(row.get('pct') or 0):+.2f}% · {side_word}"
                              + (f" · strength {float(row.get('strength') or 0):.2f}" if side else "")),
                    body=(f"{sym} is {status} on the current tape. "
                          + ("It passes the one-directional cleanliness rule and is ranked by strength. " if side else
                             "It fails the cleanliness rule right now, so no rank or levels are assigned. ")
                          + ("An active order block is being tracked for it." if row.get("in_board") and not row.get("event_risk") else
                             "Levels are only drawn for top-20 names without event risk.")),
                    symbols=[sym],
                ))

        # Rotate the order of candidates each tick so the desk feels alive.
        if out:
            shift = self._cursor % len(out)
            out = out[shift:] + out[:shift]
        self._cursor += 7
        return out

    # ------------------------------------------------------------------ tick
    def tick(self, bootstrap: bool = False) -> list[dict]:
        """Generate new/refreshed headlines. Returns the new items, newest first."""
        snap = self.engine.snapshot()
        now = self._now()
        cands = self._candidates(snap, now)
        limit = 14 if bootstrap or not self._items else int(self.cfg.get("max_new_per_tick", 4))
        added: list[dict] = []
        for cand in cands:
            if len(added) >= limit:
                break
            item = self._push(
                cand["key"], category=cand["category"], severity=cand["severity"],
                headline=cand["headline"], body=cand["body"], symbols=cand.get("symbols"),
                sector=cand.get("sector", ""), snap=snap, now=now,
            )
            if item:
                added.append(item)
        added.reverse()
        return added

    # ----------------------------------------------------------------- reads
    def _live_items(self) -> list[dict]:
        max_age = float(self.cfg.get("max_age_hours", 72)) * 3600
        now = self._now()
        fresh: list[dict] = []
        with self._lock:
            for item in reversed(self._items.values()):
                try:
                    age = (now - datetime.fromisoformat(item["published_at"])).total_seconds()
                except (KeyError, ValueError):
                    age = 0
                if age <= max_age:
                    fresh.append(dict(item))
        return fresh

    def latest(self, limit: int | None = None) -> list[dict]:
        items = self._live_items()
        if limit is not None:
            items = items[: max(0, int(limit))]
        return items

    def count(self) -> int:
        return len(self._live_items())

    def meta(self) -> dict:
        now = self._now()
        sim = self.simulated
        return {
            "provider": getattr(self.engine.provider, "name", "unknown"),
            "simulated": sim,
            "source": "ZoneFlow engine · simulated tape" if sim else "ZoneFlow engine · live feed",
            "disclaimer": (
                "Simulated mode: every headline is generated mechanically from the built-in simulator's "
                "synthetic tape. These are not real-world news events or reports about actual companies."
                if sim else
                "Headlines are generated mechanically from the configured market-data feed. They describe "
                "engine readings only and are not news reporting or investment advice."
            ),
            "count": self.count(),
            "updated_at": self._updated_at,
            "updated_label": now.strftime("%H:%M:%S IST"),
            "home_limit": int(self.cfg.get("home_limit", 3)),
            "page_limit": int(self.cfg.get("page_limit", 30)),
        }

    def payload(self, limit: int | None = None) -> dict:
        meta = self.meta()
        if limit is None:
            limit = meta["page_limit"]
        items = self.latest(limit)
        meta["items"] = items
        return meta
