import sys, time
sys.path.insert(0, r"C:\Users\Lenovo\Desktop\order-block")
from app.seed_data import UNIVERSE
from app.engine.market import MockProvider, MarketEngine
rows = [{"symbol": s.symbol, "sector": s.sector, "base_price": s.base_price, "adr_pct": s.adr_pct} for s in UNIVERSE]
t0 = time.time()
p = MockProvider(rows)
e = MarketEngine(p)
print("symbols", len(p.series), "date", p.session_date, "mode", p.mode, "gen %.2fs" % (time.time()-t0))
t0 = time.time()
snap = e.snapshot()
print("snapshot %.3fs" % (time.time()-t0), "idx", snap["minute_idx"], "phase", snap["phase"], "scored", snap["scored"])
print("breadth", snap["breadth"])
print("leaders", snap["leaders"]["leading"]["name"], snap["leaders"]["leading"]["avg_move"], "| lagging", snap["leaders"]["lagging"]["name"], snap["leaders"]["lagging"]["avg_move"])
print("picks bull", snap["picks"]["bull"], "bear", snap["picks"]["bear"])
for side in ("bull", "bear"):
    print("===", side, "board")
    for r in snap["boards"][side][:8]:
        print(r["rank"], r["symbol"], r["sector"], r["pct"], "str", r["strength"], "p", r["percentile"], r["rule"], "setup", r["has_setup"], "rr", r["rr"], "delta", r["rank_delta"])
    setups = sum(1 for r in snap["boards"][side] if r["has_setup"])
    risks = [r["event_risk"] for r in snap["boards"][side]]
    print("board setups", setups, "/", len(snap["boards"][side]), "event risk in board", sum(risks))
# detail of pick
for side in ("bull","bear"):
    if snap["picks"][side]:
        sym = snap["picks"][side][0]
        t0=time.time(); d = e.detail(sym); print("detail", sym, "%.3fs" % (time.time()-t0), "zones", len(d["zones"]), "candles", len(d["candles5"]), "setup", {k:d["setup"][k] for k in ("z","stop_label","stop","t1_label","t1","t2_label","t2","rr","risk")} if d["setup"] else None, "reason", d["reason"], "liquidity", d["setup"]["liquidity"] if d["setup"] else None)
# replay different minutes
for idx in (2, 10, 40, 120, 240):
    s = e.snapshot(idx)
    print("idx", idx, "phase", s["phase"], "scored", s["scored"], "picks", s["picks"]["bull"], s["picks"]["bear"], "setups", sum(1 for r in s["boards"]["bull"] if r["has_setup"]), sum(1 for r in s["boards"]["bear"] if r["has_setup"]))
