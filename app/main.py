"""ZONEFLOW local — FastAPI application: pages, JSON API, SSE and scheduler."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Any, Optional

from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import auth, content, db, seed_data
from .config import (
    APP_NAME, APP_TAGLINE, CSRF_COOKIE, DATA_PROVIDER, IST, NEWS, STATIC_DIR,
    TEMPLATES_DIR, UPSTOX_ACCESS_TOKEN,
)
from .engine.market import MarketEngine, MockProvider, bus
from .engine.mockfeed import SESSION_MIN
from .engine.news import NewsDesk

log = logging.getLogger("zoneflow")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

TICK_SECONDS = max(5, int(os.getenv("OB_TICK_SECONDS", "15")))
APP_VERSION = "3.0"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _s(payload: Any, key: str, maxlen: int = 500, required: bool = True, default: str = "") -> str:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid request body.")
    v = payload.get(key, default)
    if v is None:
        v = ""
    if not isinstance(v, (str, int, float)):
        raise HTTPException(status_code=400, detail=f"Invalid value for {key}.")
    s = str(v).strip()
    if required and not s:
        raise HTTPException(status_code=400, detail=f"{key.replace('_', ' ').capitalize()} is required.")
    if len(s) > maxlen:
        raise HTTPException(status_code=400, detail=f"{key.replace('_', ' ').capitalize()} is too long.")
    return s


def _num(payload: Any, key: str, *, required: bool = True, lo: float | None = None, hi: float | None = None,
         default: float = 0.0, integer: bool = False) -> float:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid request body.")
    v = payload.get(key, default)
    if v in (None, ""):
        if required:
            raise HTTPException(status_code=400, detail=f"{key.replace('_', ' ').capitalize()} is required.")
        return default
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"{key.replace('_', ' ').capitalize()} must be a number.")
    if f != f or f in (float("inf"), float("-inf")):
        raise HTTPException(status_code=400, detail=f"{key.replace('_', ' ').capitalize()} must be a number.")
    if integer and int(f) != f:
        raise HTTPException(status_code=400, detail=f"{key.replace('_', ' ').capitalize()} must be a whole number.")
    if lo is not None and f < lo:
        raise HTTPException(status_code=400, detail=f"{key.replace('_', ' ').capitalize()} is too small.")
    if hi is not None and f > hi:
        raise HTTPException(status_code=400, detail=f"{key.replace('_', ' ').capitalize()} is too large.")
    return int(f) if integer else f


def _parse_day(value: str, label: str) -> str:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{label} must be a date (YYYY-MM-DD).")


def _ago(iso_str: str | None) -> str:
    dt = db.parse_iso(iso_str)
    if not dt:
        return ""
    secs = max(0, int((db.utcnow() - dt).total_seconds()))
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{secs // 60}m ago"
    if secs < 86400:
        return f"{secs // 3600}h ago"
    if secs < 86400 * 30:
        return f"{secs // 86400}d ago"
    return dt.strftime("%d %b %Y")


def _blog_html(body: str) -> str:
    """Admin posts may be plain text or HTML. Seed posts are already HTML."""
    if not body:
        return ""
    if "<" in body and ">" in body:
        return body
    parts = [p.strip() for p in body.replace("\r\n", "\n").split("\n\n") if p.strip()]
    out = []
    for p in parts:
        if p.startswith("# "):
            out.append(f"<h2>{p[2:].strip()}</h2>")
        elif p.startswith("## "):
            out.append(f"<h3>{p[3:].strip()}</h3>")
        else:
            out.append("<p>" + p.replace("\n", "<br>") + "</p>")
    return "\n".join(out)


def _slugify(text: str) -> str:
    s = "".join(ch.lower() if ch.isalnum() else "-" for ch in text)
    while "--" in s:
        s = s.replace("--", "-")
    return s.strip("-")[:80] or f"post-{secrets.token_hex(3)}"


# ---------------------------------------------------------------------------
# Engine bootstrap + scheduler
# ---------------------------------------------------------------------------

def build_engine() -> tuple[MarketEngine, str]:
    rows = db.q("SELECT symbol, sector, base_price, adr_pct, instrument_key FROM universe WHERE active=1 ORDER BY symbol")
    warning = ""
    provider = None
    if DATA_PROVIDER == "upstox":
        try:
            from .engine.upstox import UpstoxProvider
            p = UpstoxProvider(rows, UPSTOX_ACCESS_TOKEN)
            p.load()
            provider = p
        except Exception as exc:  # noqa: BLE001
            log.warning("Upstox provider unavailable (%s); falling back to simulator.", exc)
            warning = f"Upstox feed unavailable: {exc}. Running on the simulator."
    if provider is None:
        provider = MockProvider(rows)
    engine = MarketEngine(provider)
    return engine, warning


def _tick_engine(engine: MarketEngine) -> tuple[bool, int, int, dict]:
    provider = engine.provider
    provider_changed = False
    try:
        provider_changed = bool(provider.refresh())
    except Exception:  # noqa: BLE001
        log.exception("Provider refresh failed")
    live = engine.live_idx()
    st = provider.status()
    changed = False
    if engine.last_snapshot is None or engine.last_idx != live or provider_changed:
        engine.version += 1
        engine.snapshot(live)
        changed = True
    return changed, engine.version, live, st


async def scheduler(app: FastAPI) -> None:
    engine: MarketEngine = app.state.engine
    desk: Optional[NewsDesk] = getattr(app.state, "news", None)
    while True:
        try:
            await asyncio.sleep(TICK_SECONDS)
            changed, version, live, st = await asyncio.to_thread(_tick_engine, engine)
            if changed:
                bus.publish({
                    "type": "update", "version": version, "minute": live,
                    "mode": st.get("mode"), "session_date": st.get("session_date"),
                    "as_of": st.get("as_of"),
                })
            if desk is not None:
                fresh = await asyncio.to_thread(desk.tick)
                if fresh:
                    bus.publish({
                        "type": "news", "version": version, "minute": live,
                        "as_of": st.get("as_of"), "items": fresh, "count": desk.count(),
                    })
        except asyncio.CancelledError:
            break
        except Exception:  # noqa: BLE001
            log.exception("Scheduler tick failed")


def _seed_community() -> None:
    if db.q1("SELECT id FROM community_posts LIMIT 1"):
        return
    local = auth.local_user()
    now = db.utcnow()
    posts = [
        ("Welcome to the community board. Use this space to post charts, setups you took, and what you learned. "
         "Keep it constructive: no tips, no pump talk, no personal attacks.", 300),
        ("Process check for today: wait for the board to reset at 09:20, shortlist at most three names, and let the "
         "first fifteen minutes come to you. Which sector is leading on your screen right now?", 120),
        ("Reminder: the faded liquidity levels below the zone are resting pools, not extra targets. If price is trading "
         "below your invalidation level, the trade idea is already wrong.", 45),
    ]
    for body, mins_ago in posts:
        db.ex(
            "INSERT INTO community_posts(user_id, body, created_at, hidden) VALUES(?,?,?,0)",
            (local["id"], body, db.iso(now - timedelta(minutes=mins_ago))),
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    engine, warning = await asyncio.to_thread(build_engine)
    app.state.engine = engine
    app.state.engine_warning = warning
    if warning:
        log.warning(warning)
    await asyncio.to_thread(_tick_engine, engine)
    desk = NewsDesk(engine)
    await asyncio.to_thread(desk.tick, True)
    app.state.news = desk
    _seed_community()
    task = asyncio.create_task(scheduler(app))
    log.info("Engine ready: provider=%s universe=%d session=%s mode=%s news=%d",
             engine.provider.name, len(engine.series), engine.session_date,
             engine.provider.status().get("mode"), desk.count())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass


app = FastAPI(title=f"{APP_NAME} local", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _fmt_money(v: float) -> str:
    sign = "-" if v < 0 else ""
    v = abs(v)
    if v >= 1e7:
        return f"{sign}₹{v / 1e7:.2f} Cr"
    if v >= 1e5:
        return f"{sign}₹{v / 1e5:.2f} L"
    return f"{sign}₹{v:,.0f}"


def _fmt_inr(v: float) -> str:
    try:
        n = int(round(float(v)))
    except (TypeError, ValueError):
        return "₹0"
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if n < 0 else "") + "₹" + s


def _svgy(p: float, lo: float, hi: float) -> float:
    """Maps a price into the 0..210 viewBox y-axis of the illustrative home-page chart."""
    span = (hi - lo) or 1.0
    return round(192 - ((p - lo) / span) * 168 + 6, 1)


templates.env.filters["money"] = _fmt_money
templates.env.filters["inr"] = _fmt_inr
templates.env.filters["ago"] = _ago
templates.env.globals.update({
    "APP_NAME": APP_NAME,
    "APP_TAGLINE": APP_TAGLINE,
    "APP_VERSION": APP_VERSION,
    "year": 2026,
    "svgy": _svgy,
})


# ---------------------------------------------------------------------------
# Middleware: CSRF cookie + basic security headers + lightweight page analytics
# ---------------------------------------------------------------------------
NO_TRACK_PREFIXES = ("/static/", "/api/", "/favicon", "/healthz")


@app.middleware("http")
async def platform_middleware(request: Request, call_next):
    response = await call_next(request)
    token = request.cookies.get(CSRF_COOKIE)
    if not token:
        token = secrets.token_urlsafe(24)
        response.set_cookie(CSRF_COOKIE, token, max_age=60 * 60 * 24 * 30, samesite="lax",
                            httponly=False, secure=False, path="/")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    if request.method == "GET" and not request.url.path.startswith(NO_TRACK_PREFIXES):
        if "text/html" in response.headers.get("content-type", ""):
            try:
                user = auth.current_user(request)
                db.ex("INSERT INTO analytics_events(path, kind, user_id, created_at) VALUES(?,?,?,?)",
                      (request.url.path[:160], "pageview", user["id"] if user else None, db.iso()))
            except Exception:  # noqa: BLE001
                pass
    return response


# ---------------------------------------------------------------------------
# Template rendering
# ---------------------------------------------------------------------------
def render(request: Request, name: str, status_code: int = 200, **ctx):
    user = auth.current_user(request)
    csrf = request.cookies.get(CSRF_COOKIE) or secrets.token_urlsafe(24)
    base = {
        "request": request,
        "user": user,
        "csrf": csrf,
        "path": request.url.path,
        "engine_warning": getattr(request.app.state, "engine_warning", ""),
    }
    base.update(ctx)
    resp = templates.TemplateResponse(request=request, name=name, context=base, status_code=status_code)
    if not request.cookies.get(CSRF_COOKIE):
        resp.set_cookie(CSRF_COOKIE, csrf, max_age=60 * 60 * 24 * 30, samesite="lax", httponly=False, secure=False, path="/")
    return resp


# ===========================================================================
# PUBLIC SITE
# ===========================================================================
@app.get("/healthz")
def healthz(request: Request):
    desk: NewsDesk = request.app.state.news
    return {"ok": True, "provider": request.app.state.engine.provider.name, "news": desk.count()}


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    engine: MarketEngine = request.app.state.engine
    desk: NewsDesk = request.app.state.news
    snap = engine.snapshot()
    bull = snap["boards"]["bull"][:5]
    bear = snap["boards"]["bear"][:5]
    demo = None
    for side in ("bull", "bear"):
        for sym in snap["picks"][side]:
            d = engine.detail(sym)
            if d and d.get("setup"):
                demo = d
                break
        if demo:
            break
    posts = db.q("SELECT slug, title, excerpt, tags, published_at FROM blog_posts WHERE status='published' ORDER BY published_at DESC, id DESC LIMIT 3")
    return render(
        request, "index.html", page="home", snap=snap, bull=bull, bear=bear, posts=posts,
        news=desk.latest(NEWS["home_limit"]), news_meta=desk.meta(),
        faq=seed_data.FAQ, n_posts=db.q1("SELECT COUNT(*) c FROM blog_posts WHERE status='published'")["c"], demo=demo,
    )


@app.get("/news", response_class=HTMLResponse)
def news_page(request: Request):
    desk: NewsDesk = request.app.state.news
    meta = desk.meta()
    return render(request, "news.html", page="news", items=desk.latest(NEWS["page_limit"]), news_meta=meta)


@app.get("/blog", response_class=HTMLResponse)
def blog_list(request: Request):
    tag = (request.query_params.get("tag") or "").strip()
    posts = db.q("SELECT slug, title, excerpt, tags, published_at, cover FROM blog_posts WHERE status='published' ORDER BY published_at DESC, id DESC")
    tags: list[str] = []
    for p in posts:
        for t in (p["tags"] or "").split(","):
            t = t.strip()
            if t and t not in tags:
                tags.append(t)
    if tag:
        posts = [p for p in posts if tag in [t.strip() for t in (p["tags"] or "").split(",")]]
    return render(request, "blog.html", page="blog", posts=posts, tags=tags, active_tag=tag)


@app.get("/blog/{slug}", response_class=HTMLResponse)
def blog_post(request: Request, slug: str):
    post = db.q1("SELECT * FROM blog_posts WHERE slug=? AND status='published'", (slug,))
    if not post:
        return render(request, "not_found.html", status_code=404, page="blog", what="article")
    post["html"] = _blog_html(post["body"])
    post["tag_list"] = [t.strip() for t in (post["tags"] or "").split(",") if t.strip()]
    related = db.q("SELECT slug, title, excerpt, tags, published_at FROM blog_posts WHERE status='published' AND slug<>? ORDER BY published_at DESC LIMIT 3", (slug,))
    return render(request, "blog_post.html", page="blog", post=post, related=related)


@app.get("/about")
def about_page(request: Request):
    return render(request, "page.html", page="about", doc=content.ABOUT)


@app.get("/bio", response_class=HTMLResponse)
def bio_page(request: Request):
    return render(request, "bio.html", page="bio")


# ===========================================================================
# MEMBER APP PAGES (always open — single local admin, no sign-in)
# ===========================================================================
@app.get("/app", response_class=HTMLResponse)
def app_home(request: Request):
    engine: MarketEngine = request.app.state.engine
    status = engine.status()
    snap = dict(engine.snapshot())
    snap["live_idx"] = engine.live_idx()
    snap["replay"] = False
    snap["supports_replay"] = bool(status.get("supports_replay"))
    return render(request, "app/home.html", page="home", title="Terminal", status=status, snap=snap,
                  engine_cfg=engine.cfg)


def _journal_entries(user_id: int) -> list[dict]:
    rows = db.q("SELECT * FROM journal_trades WHERE user_id=? ORDER BY to_date DESC, id DESC", (user_id,))
    out = []
    for r in rows:
        sign = 1.0 if r["side"] == "long" else -1.0
        entry, exit_, qty = float(r["entry"] or 0), float(r["exit"] or 0), float(r["qty"] or 0)
        pnl = (exit_ - entry) * qty * sign
        pct = ((exit_ - entry) / entry * 100.0 * sign) if entry else 0.0
        r2 = dict(r)
        r2["pnl"] = round(pnl, 2)
        r2["pct"] = round(pct, 2)
        out.append(r2)
    return out


def _journal_summary(rows: list[dict]) -> dict:
    n = len(rows)
    wins = [r for r in rows if r["pnl"] > 0]
    losses = [r for r in rows if r["pnl"] < 0]
    gross_win = sum(r["pnl"] for r in wins)
    gross_loss = -sum(r["pnl"] for r in losses)
    net = round(sum(r["pnl"] for r in rows), 2)
    daily: dict[str, float] = {}
    for r in rows:
        daily[r["to_date"]] = round(daily.get(r["to_date"], 0.0) + r["pnl"], 2)
    by_setup: dict[str, dict] = {}
    for r in rows:
        key = r["setup"] or "Untagged"
        item = by_setup.setdefault(key, {"setup": key, "count": 0, "pnl": 0.0, "wins": 0})
        item["count"] += 1
        item["pnl"] = round(item["pnl"] + r["pnl"], 2)
        if r["pnl"] > 0:
            item["wins"] += 1
    by_habit: dict[str, dict] = {}
    for r in rows:
        key = r["habit"] or "Untagged"
        item = by_habit.setdefault(key, {"habit": key, "count": 0, "pnl": 0.0})
        item["count"] += 1
        item["pnl"] = round(item["pnl"] + r["pnl"], 2)
    return {
        "count": n,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": round(100.0 * len(wins) / n, 1) if n else 0.0,
        "net_pnl": net,
        "gross_win": round(gross_win, 2),
        "gross_loss": round(gross_loss, 2),
        "avg_win": round(gross_win / len(wins), 2) if wins else 0.0,
        "avg_loss": round(-gross_loss / len(losses), 2) if losses else 0.0,
        "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else (99.0 if wins else None),
        "avg_r": round(sum(r["pct"] for r in rows) / n, 2) if n else 0.0,
        "best": max((r["pnl"] for r in rows), default=0.0),
        "worst": min((r["pnl"] for r in rows), default=0.0),
        "daily": [{"date": d, "pnl": p} for d, p in sorted(daily.items())],
        "by_setup": sorted(by_setup.values(), key=lambda x: -x["pnl"]),
        "by_habit": sorted(by_habit.values(), key=lambda x: -x["pnl"]),
    }


@app.get("/app/journal", response_class=HTMLResponse)
def journal_page(request: Request):
    user = auth.current_user(request)
    rows = _journal_entries(user["id"])
    return render(request, "app/journal.html", page="journal", title="Journal", trades=rows, summary=_journal_summary(rows))


@app.get("/app/learn", response_class=HTMLResponse)
def learn_page(request: Request):
    user = auth.current_user(request)
    videos = db.q(
        "SELECT v.*, COALESCE(p.completed, 0) AS completed, p.updated_at AS completed_at FROM videos v "
        "LEFT JOIN video_progress p ON p.video_id=v.id AND p.user_id=? ORDER BY v.sort, v.id", (user["id"],),
    )
    done = sum(1 for v in videos if v["completed"])
    return render(request, "app/learn.html", page="learn", title="Learn", videos=videos, done=done)


@app.get("/app/community", response_class=HTMLResponse)
def community_page(request: Request):
    return render(request, "app/community.html", page="community", title="Community")


@app.get("/app/settings", response_class=HTMLResponse)
def settings_page(request: Request):
    return render(request, "app/settings.html", page="settings", title="Settings")


@app.get("/app/admin", response_class=HTMLResponse)
def admin_page(request: Request):
    return render(request, "app/admin.html", page="admin", title="Admin console")


# ===========================================================================
# MARKET API
# ===========================================================================
def _clamp_minute(engine: MarketEngine, minute: Optional[int], supports_replay: bool) -> tuple[Optional[int], bool]:
    """Returns (minute_arg_for_engine, is_replay)."""
    if minute is None:
        return None, False
    if not supports_replay:
        raise HTTPException(status_code=400, detail="Replay is not available with the live market feed.")
    live = engine.live_idx()
    try:
        m = int(minute)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="minute must be a number.")
    m = max(0, min(m, live))
    return m, m != live


@app.get("/api/market/status")
def api_market_status(request: Request):
    engine: MarketEngine = request.app.state.engine
    return engine.status()


@app.get("/api/news")
def api_news(request: Request, limit: Optional[int] = None):
    desk: NewsDesk = request.app.state.news
    if limit is not None:
        limit = max(1, min(int(limit), NEWS["max_items"]))
    data = desk.payload(limit)
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@app.get("/api/board")
def api_board(request: Request, minute: Optional[int] = None, user=Depends(auth.require_access)):
    engine: MarketEngine = request.app.state.engine
    supports_replay = bool(getattr(engine.provider, "supports_replay", False))
    m, is_replay = _clamp_minute(engine, minute, supports_replay)
    snap = dict(engine.snapshot(m))
    snap["live_idx"] = engine.live_idx()
    snap["replay"] = bool(is_replay)
    snap["provider"] = engine.provider.name
    return snap


@app.get("/api/stock/{symbol}")
def api_stock(request: Request, symbol: str, minute: Optional[int] = None, user=Depends(auth.require_access)):
    engine: MarketEngine = request.app.state.engine
    supports_replay = bool(getattr(engine.provider, "supports_replay", False))
    m, is_replay = _clamp_minute(engine, minute, supports_replay)
    detail = engine.detail(symbol.upper().strip(), m)
    if detail is None:
        raise HTTPException(status_code=404, detail="Symbol not found in the universe.")
    detail["live_idx"] = engine.live_idx()
    detail["replay"] = bool(is_replay)
    detail["session_minutes"] = SESSION_MIN
    return detail


@app.get("/api/stream")
async def api_stream(request: Request):
    q = bus.subscribe()

    async def gen():
        try:
            yield ": connected\n\n"
            yield f"data: {json.dumps({'type': 'hello', 'tick': TICK_SECONDS})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"data: {json.dumps(msg)}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            bus.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache, no-transform", "Connection": "keep-alive", "X-Accel-Buffering": "no",
    })


# ===========================================================================
# JOURNAL API
# ===========================================================================
@app.get("/api/journal")
def api_journal_list(request: Request, user=Depends(auth.require_access)):
    rows = _journal_entries(user["id"])
    return {"trades": rows, "summary": _journal_summary(rows)}


@app.post("/api/journal")
def api_journal_create(request: Request, payload: dict = Body(...), user=Depends(auth.require_access), _csrf=Depends(auth.verify_csrf)):
    symbol = _s(payload, "symbol", 20).upper().replace(" ", "")
    side = _s(payload, "side", 10).lower()
    if side not in ("long", "short"):
        raise HTTPException(status_code=400, detail="Side must be long or short.")
    qty = _num(payload, "qty", lo=0.0001, hi=1e9)
    entry = _num(payload, "entry", lo=0.01, hi=1e7)
    exit_ = _num(payload, "exit", lo=0.01, hi=1e7)
    frm = _parse_day(_s(payload, "from_date", 10), "From date")
    to = _parse_day(_s(payload, "to_date", 10), "To date")
    if to < frm:
        raise HTTPException(status_code=400, detail="To date cannot be before from date.")
    setup = _s(payload, "setup", 60, required=False)
    habit = _s(payload, "habit", 60, required=False)
    note = _s(payload, "note", 1500, required=False)
    tid = db.ex(
        "INSERT INTO journal_trades(user_id, symbol, side, qty, entry, exit, from_date, to_date, setup, habit, note, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (user["id"], symbol, side, qty, entry, exit_, frm, to, setup, habit, note, db.iso()),
    )
    rows = _journal_entries(user["id"])
    trade = next((r for r in rows if r["id"] == tid), None)
    return {"ok": True, "trade": trade, "trades": rows, "summary": _journal_summary(rows)}


@app.delete("/api/journal/{trade_id}")
def api_journal_delete(request: Request, trade_id: int, user=Depends(auth.require_access), _csrf=Depends(auth.verify_csrf)):
    row = db.q1("SELECT id FROM journal_trades WHERE id=? AND user_id=?", (trade_id, user["id"]))
    if not row:
        raise HTTPException(status_code=404, detail="Trade not found.")
    db.ex("DELETE FROM journal_trades WHERE id=?", (trade_id,))
    rows = _journal_entries(user["id"])
    return {"ok": True, "trades": rows, "summary": _journal_summary(rows)}


# ===========================================================================
# LEARN API
# ===========================================================================
def _videos_for(user_id: int) -> list[dict]:
    return db.q(
        "SELECT v.*, COALESCE(p.completed, 0) AS completed, p.updated_at AS completed_at FROM videos v "
        "LEFT JOIN video_progress p ON p.video_id=v.id AND p.user_id=? ORDER BY v.sort, v.id", (user_id,),
    )


@app.get("/api/videos")
def api_videos(request: Request, user=Depends(auth.require_access)):
    return {"videos": _videos_for(user["id"])}


@app.post("/api/videos/{video_id}/progress")
def api_video_progress(request: Request, video_id: int, payload: dict = Body(...), user=Depends(auth.require_access), _csrf=Depends(auth.verify_csrf)):
    row = db.q1("SELECT id FROM videos WHERE id=?", (video_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Lesson not found.")
    completed = 1 if payload.get("completed") else 0
    db.ex(
        "INSERT INTO video_progress(user_id, video_id, completed, updated_at) VALUES(?,?,?,?) "
        "ON CONFLICT(user_id, video_id) DO UPDATE SET completed=excluded.completed, updated_at=excluded.updated_at",
        (user["id"], video_id, completed, db.iso()),
    )
    return {"ok": True, "videos": _videos_for(user["id"])}


# ===========================================================================
# COMMUNITY API
# ===========================================================================
def _initials(name: str) -> str:
    parts = [p for p in (name or "T").split() if p]
    return "".join(p[0].upper() for p in parts[:2]) or "T"


def _posts_for(user: dict, include_hidden: bool = False) -> list[dict]:
    rows = db.q(
        "SELECT p.id, p.body, p.created_at, p.hidden, p.user_id, u.name AS author_name, u.avatar AS author_avatar, u.role AS author_role "
        "FROM community_posts p JOIN users u ON u.id=p.user_id " + ("" if include_hidden else "WHERE p.hidden=0 ") +
        "ORDER BY p.created_at DESC, p.id DESC LIMIT 80"
    )
    ids = [r["id"] for r in rows]
    comments: dict[int, list[dict]] = {}
    likes: dict[int, int] = {}
    mine: set[int] = set()
    if ids:
        marks = ",".join("?" for _ in ids)
        for c in db.q(
            f"SELECT c.id, c.post_id, c.body, c.created_at, c.hidden, c.user_id, u.name AS author_name, u.role AS author_role "
            f"FROM community_comments c JOIN users u ON u.id=c.user_id WHERE c.post_id IN ({marks}) ORDER BY c.created_at ASC, c.id ASC", ids,
        ):
            if c["hidden"]:
                continue
            comments.setdefault(c["post_id"], []).append(c)
        for l in db.q(f"SELECT post_id, COUNT(*) c FROM community_likes WHERE post_id IN ({marks}) GROUP BY post_id", ids):
            likes[l["post_id"]] = l["c"]
        for l in db.q(f"SELECT post_id FROM community_likes WHERE user_id=? AND post_id IN ({marks})", [user["id"], *ids]):
            mine.add(l["post_id"])
    out = []
    for r in rows:
        out.append({
            "id": r["id"], "body": r["body"], "created_at": r["created_at"], "ago": _ago(r["created_at"]),
            "author": r["author_name"], "initials": _initials(r["author_name"]), "author_role": r["author_role"],
            "mine": r["user_id"] == user["id"], "can_delete": r["user_id"] == user["id"] or user.get("role") == "admin",
            "hidden": bool(r["hidden"]), "likes": likes.get(r["id"], 0), "liked": r["id"] in mine,
            "comments": [
                {"id": c["id"], "body": c["body"], "author": c["author_name"], "initials": _initials(c["author_name"]),
                 "ago": _ago(c["created_at"]), "mine": c["user_id"] == user["id"],
                 "can_delete": c["user_id"] == user["id"] or user.get("role") == "admin"}
                for c in comments.get(r["id"], [])
            ],
        })
    return out


@app.get("/api/community/posts")
def api_community_posts(request: Request, user=Depends(auth.require_access)):
    return {"posts": _posts_for(user)}


@app.post("/api/community/posts")
def api_community_create(request: Request, payload: dict = Body(...), user=Depends(auth.require_access), _csrf=Depends(auth.verify_csrf)):
    body = _s(payload, "body", 2000)
    if len(body) < 2:
        raise HTTPException(status_code=400, detail="Write a little more.")
    pid = db.ex("INSERT INTO community_posts(user_id, body, created_at) VALUES(?,?,?)", (user["id"], body, db.iso()))
    return {"ok": True, "id": pid, "posts": _posts_for(user)}


@app.delete("/api/community/posts/{post_id}")
def api_community_delete(request: Request, post_id: int, user=Depends(auth.require_access), _csrf=Depends(auth.verify_csrf)):
    row = db.q1("SELECT id, user_id FROM community_posts WHERE id=?", (post_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Post not found.")
    if row["user_id"] != user["id"] and user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="You can only delete your own posts.")
    db.ex("DELETE FROM community_posts WHERE id=?", (post_id,))
    return {"ok": True, "posts": _posts_for(user)}


@app.post("/api/community/posts/{post_id}/like")
def api_community_like(request: Request, post_id: int, user=Depends(auth.require_access), _csrf=Depends(auth.verify_csrf)):
    row = db.q1("SELECT id FROM community_posts WHERE id=? AND hidden=0", (post_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Post not found.")
    existing = db.q1("SELECT post_id FROM community_likes WHERE post_id=? AND user_id=?", (post_id, user["id"]))
    if existing:
        db.ex("DELETE FROM community_likes WHERE post_id=? AND user_id=?", (post_id, user["id"]))
    else:
        db.ex("INSERT INTO community_likes(post_id, user_id, created_at) VALUES(?,?,?)", (post_id, user["id"], db.iso()))
    return {"ok": True, "posts": _posts_for(user)}


@app.post("/api/community/posts/{post_id}/comments")
def api_community_comment(request: Request, post_id: int, payload: dict = Body(...), user=Depends(auth.require_access), _csrf=Depends(auth.verify_csrf)):
    row = db.q1("SELECT id FROM community_posts WHERE id=? AND hidden=0", (post_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Post not found.")
    body = _s(payload, "body", 800)
    db.ex("INSERT INTO community_comments(post_id, user_id, body, created_at) VALUES(?,?,?,?)", (post_id, user["id"], body, db.iso()))
    return {"ok": True, "posts": _posts_for(user)}


@app.delete("/api/community/comments/{comment_id}")
def api_community_comment_delete(request: Request, comment_id: int, user=Depends(auth.require_access), _csrf=Depends(auth.verify_csrf)):
    row = db.q1("SELECT id, user_id FROM community_comments WHERE id=?", (comment_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Comment not found.")
    if row["user_id"] != user["id"] and user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="You can only delete your own comments.")
    db.ex("DELETE FROM community_comments WHERE id=?", (comment_id,))
    return {"ok": True, "posts": _posts_for(user)}


# ===========================================================================
# SETTINGS API
# ===========================================================================
@app.post("/api/settings/profile")
def api_profile(request: Request, payload: dict = Body(...), user=Depends(auth.require_user), _csrf=Depends(auth.verify_csrf)):
    name = _s(payload, "name", 60)
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="Name must be at least 2 characters.")
    db.ex("UPDATE users SET name=? WHERE id=?", (name, user["id"]))
    return {"ok": True, "name": name}


# ===========================================================================
# ADMIN API
# ===========================================================================
def _admin_overview() -> dict:
    now = db.utcnow()
    week_ago = db.iso(now - timedelta(days=7))
    posts = db.q1("SELECT COUNT(*) c FROM community_posts")["c"]
    hidden = db.q1("SELECT COUNT(*) c FROM community_posts WHERE hidden=1")["c"]
    views = db.q1("SELECT COUNT(*) c FROM analytics_events WHERE kind='pageview'")["c"]
    views_7d = db.q1("SELECT COUNT(*) c FROM analytics_events WHERE kind='pageview' AND created_at>=?", (week_ago,))["c"]
    top_paths = db.q("SELECT path, COUNT(*) c FROM analytics_events WHERE kind='pageview' GROUP BY path ORDER BY c DESC LIMIT 8")
    recent_events = db.q("SELECT id, path, kind, user_id, created_at, meta FROM analytics_events ORDER BY id DESC LIMIT 12")
    return {
        "posts": posts, "hidden_posts": hidden, "pageviews": views, "pageviews_7d": views_7d,
        "top_paths": top_paths, "recent_events": recent_events,
        "engine": {"provider": None}, "generated_at": db.iso(now),
    }


@app.get("/api/admin/overview")
def api_admin_overview(request: Request, admin=Depends(auth.require_admin)):
    engine: MarketEngine = request.app.state.engine
    data = _admin_overview()
    desk: NewsDesk = request.app.state.news
    data["engine"] = {
        "provider": engine.provider.name, "universe": len(engine.series), "session_date": engine.session_date.isoformat(),
        "version": engine.version, "snapshot_idx": engine.last_idx, "mode": engine.provider.status().get("mode"),
        "warning": getattr(request.app.state, "engine_warning", ""), "targets": engine.cfg,
        "news_count": desk.count(), "news_simulated": desk.simulated,
    }
    return data


# ---- content CRUD ----------------------------------------------------------
@app.get("/api/admin/blog")
def api_admin_blog_list(request: Request, admin=Depends(auth.require_admin)):
    return {"posts": db.q("SELECT id, slug, title, excerpt, tags, status, published_at, length(body) AS size FROM blog_posts ORDER BY published_at DESC, id DESC")}


@app.get("/api/admin/blog/{post_id}")
def api_admin_blog_get(request: Request, post_id: int, admin=Depends(auth.require_admin)):
    row = db.q1("SELECT * FROM blog_posts WHERE id=?", (post_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Post not found.")
    return {"post": row}


def _blog_payload(payload: dict, existing: dict | None = None) -> dict:
    title = _s(payload, "title", 140)
    slug = _s(payload, "slug", 90, required=False) or _slugify(title)
    slug = _slugify(slug)
    clash = db.q1("SELECT id FROM blog_posts WHERE slug=? AND id<>?", (slug, existing["id"] if existing else 0))
    if clash:
        slug = f"{slug}-{secrets.token_hex(2)}"
    excerpt = _s(payload, "excerpt", 320, required=False)
    body = _s(payload, "body", 60000)
    tags = _s(payload, "tags", 160, required=False)
    status = _s(payload, "status", 12, required=False, default="published") or "published"
    if status not in ("published", "draft"):
        raise HTTPException(status_code=400, detail="Status must be published or draft.")
    published_at = _s(payload, "published_at", 10, required=False) or datetime.now(IST).date().isoformat()
    published_at = _parse_day(published_at, "Published date")
    if not excerpt:
        import re as _re
        text = _re.sub(r"<[^>]+>", " ", body)
        excerpt = " ".join(text.split())[:180]
    return {"title": title, "slug": slug, "excerpt": excerpt, "body": body, "tags": tags, "status": status, "published_at": published_at}


@app.post("/api/admin/blog")
def api_admin_blog_create(request: Request, payload: dict = Body(...), admin=Depends(auth.require_admin), _csrf=Depends(auth.verify_csrf)):
    d = _blog_payload(payload)
    pid = db.ex("INSERT INTO blog_posts(slug, title, excerpt, body, tags, published_at, status) VALUES(?,?,?,?,?,?,?)",
                (d["slug"], d["title"], d["excerpt"], d["body"], d["tags"], d["published_at"], d["status"]))
    return {"ok": True, "id": pid, "slug": d["slug"]}


@app.put("/api/admin/blog/{post_id}")
def api_admin_blog_update(request: Request, post_id: int, payload: dict = Body(...), admin=Depends(auth.require_admin), _csrf=Depends(auth.verify_csrf)):
    existing = db.q1("SELECT * FROM blog_posts WHERE id=?", (post_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="Post not found.")
    d = _blog_payload(payload, existing)
    db.ex("UPDATE blog_posts SET title=?, slug=?, excerpt=?, body=?, tags=?, status=?, published_at=? WHERE id=?",
          (d["title"], d["slug"], d["excerpt"], d["body"], d["tags"], d["status"], d["published_at"], post_id))
    return {"ok": True, "id": post_id, "slug": d["slug"]}


@app.delete("/api/admin/blog/{post_id}")
def api_admin_blog_delete(request: Request, post_id: int, admin=Depends(auth.require_admin), _csrf=Depends(auth.verify_csrf)):
    db.ex("DELETE FROM blog_posts WHERE id=?", (post_id,))
    return {"ok": True}


@app.get("/api/admin/videos")
def api_admin_videos(request: Request, admin=Depends(auth.require_admin)):
    return {"videos": db.q("SELECT * FROM videos ORDER BY sort, id")}


@app.post("/api/admin/videos")
def api_admin_video_create(request: Request, payload: dict = Body(...), admin=Depends(auth.require_admin), _csrf=Depends(auth.verify_csrf)):
    title = _s(payload, "title", 140)
    description = _s(payload, "description", 400, required=False)
    duration = _s(payload, "duration", 16, required=False)
    notes = _s(payload, "notes", 6000, required=False)
    url = _s(payload, "url", 500, required=False)
    sort = _num(payload, "sort", required=False, default=0, lo=0, hi=9999, integer=True)
    vid = db.ex("INSERT INTO videos(title, description, duration, notes, url, sort) VALUES(?,?,?,?,?,?)",
                (title, description, duration, notes, url, int(sort)))
    return {"ok": True, "id": vid, "videos": db.q("SELECT * FROM videos ORDER BY sort, id")}


@app.put("/api/admin/videos/{video_id}")
def api_admin_video_update(request: Request, video_id: int, payload: dict = Body(...), admin=Depends(auth.require_admin), _csrf=Depends(auth.verify_csrf)):
    row = db.q1("SELECT * FROM videos WHERE id=?", (video_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Lesson not found.")
    title = _s(payload, "title", 140)
    description = _s(payload, "description", 400, required=False)
    duration = _s(payload, "duration", 16, required=False)
    notes = _s(payload, "notes", 6000, required=False)
    url = _s(payload, "url", 500, required=False)
    sort = _num(payload, "sort", required=False, default=float(row["sort"] or 0), lo=0, hi=9999, integer=True)
    db.ex("UPDATE videos SET title=?, description=?, duration=?, notes=?, url=?, sort=? WHERE id=?",
          (title, description, duration, notes, url, int(sort), video_id))
    return {"ok": True, "videos": db.q("SELECT * FROM videos ORDER BY sort, id")}


@app.delete("/api/admin/videos/{video_id}")
def api_admin_video_delete(request: Request, video_id: int, admin=Depends(auth.require_admin), _csrf=Depends(auth.verify_csrf)):
    db.ex("DELETE FROM videos WHERE id=?", (video_id,))
    db.ex("DELETE FROM video_progress WHERE video_id=?", (video_id,))
    return {"ok": True}


@app.post("/api/admin/posts/{post_id}/hide")
def api_admin_post_hide(request: Request, post_id: int, payload: dict = Body(default={}), admin=Depends(auth.require_admin), _csrf=Depends(auth.verify_csrf)):
    row = db.q1("SELECT id, hidden FROM community_posts WHERE id=?", (post_id,))
    if not row:
        raise HTTPException(status_code=404, detail="Post not found.")
    hidden = 1 if payload.get("hidden") is None else (1 if payload.get("hidden") else 0)
    if payload.get("hidden") is None:
        hidden = 0 if row["hidden"] else 1
    db.ex("UPDATE community_posts SET hidden=? WHERE id=?", (hidden, post_id))
    return {"ok": True, "hidden": bool(hidden)}


@app.delete("/api/admin/posts/{post_id}")
def api_admin_post_delete(request: Request, post_id: int, admin=Depends(auth.require_admin), _csrf=Depends(auth.verify_csrf)):
    db.ex("DELETE FROM community_posts WHERE id=?", (post_id,))
    return {"ok": True}


@app.delete("/api/admin/comments/{comment_id}")
def api_admin_comment_delete(request: Request, comment_id: int, admin=Depends(auth.require_admin), _csrf=Depends(auth.verify_csrf)):
    db.ex("DELETE FROM community_comments WHERE id=?", (comment_id,))
    return {"ok": True}


@app.get("/api/admin/community")
def api_admin_community(request: Request, admin=Depends(auth.require_admin)):
    rows = db.q(
        "SELECT p.id, p.body, p.created_at, p.hidden, p.user_id, u.name AS author_name, "
        "(SELECT COUNT(*) FROM community_comments c WHERE c.post_id=p.id) AS comments, "
        "(SELECT COUNT(*) FROM community_likes l WHERE l.post_id=p.id) AS likes "
        "FROM community_posts p JOIN users u ON u.id=p.user_id ORDER BY p.created_at DESC, p.id DESC LIMIT 120"
    )
    for r in rows:
        r["ago"] = _ago(r["created_at"])
    return {"posts": rows}


# Catch-all for single-segment legal / info pages (must stay last).
@app.get("/{slug}")
def legal_page(request: Request, slug: str):
    doc = content.LEGAL_PAGES.get(slug)
    if doc is None:
        return render(request, "not_found.html", status_code=404, page="", what="page")
    active = "contact" if slug == "contact" else "legal"
    return render(request, "page.html", page=active, doc=doc)
