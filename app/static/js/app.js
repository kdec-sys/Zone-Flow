/* Member app: terminal, stock sheet, replay, journal, learn, community, settings, admin. */
(function () {
  const OB = window.OB;
  const $ = OB.$, $$ = OB.$$, esc = OB.esc, fmt = OB.fmt;
  const page = document.body.dataset.page;
  const pad2 = (n) => String(n).padStart(2, '0');
  const cssVar = (n, f) => getComputedStyle(document.documentElement).getPropertyValue(n).trim() || f;
  const state = {
    board: null, status: null, liveIdx: 375, replayMinute: null, liveVersion: null, busy: false, queued: false,
    boardTok: 0, sheet: null, sheetTok: 0, playing: null, pendingLive: false, es: null, lastStreamAt: 0,
  };

  // ======================================================================
  // Shared: topbar market status
  // ======================================================================
  function setStatusText(st) {
    if (!st) return;
    state.status = st;
    const el = $('#mktStatus');
    if (!el) return;
    const text = el.querySelector('.ms-text'), dot = el.querySelector('.dot');
    if (!text) return;
    const live = !!st.market_open;
    text.innerHTML = (live ? '<b>LIVE</b>' : '<b>CLOSED</b>') + ' · ' + esc(st.as_of || '') +
      ' · ' + (st.provider === 'mock' ? 'Simulated' : 'Upstox');
    el.title = (st.label || '') + ' · session ' + (st.session_date || '') + (st.version != null ? ' · v' + st.version : '');
    if (dot) dot.className = 'dot ' + (live ? 'up live-dot' : 'accent');
    el.dataset.mode = live ? 'live' : 'closed';
  }
  function loadStatus() {
    return OB.api('/api/market/status').then((st) => {
      if (state.liveVersion == null) state.liveVersion = st.version;
      setStatusText(st);
      return st;
    }).catch(() => null);
  }

  // ======================================================================
  // Terminal
  // ======================================================================
  const minuteLabel = (k) => {
    const total = 9 * 60 + 15 + k; return pad2(Math.floor(total / 60) % 24) + ':' + pad2(total % 60);
  };
  function hash01(str, seed) {
    let h = (2166136261 ^ seed) >>> 0;
    for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    h ^= h >>> 15; h = Math.imul(h, 2246822507); h ^= h >>> 13;
    return ((h >>> 0) % 10000) / 10000;
  }
  function sparkSvg(vals, side) {
    if (!vals || vals.length < 2) return '';
    const w = 66, h = 24, p = 2.5, col = side === 'bull' ? cssVar('--up', '#16c784') : cssVar('--down', '#f05252');
    let mn = Math.min.apply(null, vals), mx = Math.max.apply(null, vals);
    if (mx === mn) mx = mn + 1;
    const pts = vals.map((v, i) => [p + (i / (vals.length - 1)) * (w - 2 * p), h - p - ((v - mn) / (mx - mn)) * (h - 2 * p)]);
    const d = pts.map((q) => q[0].toFixed(1) + ',' + q[1].toFixed(1)).join(' ');
    const last = pts[pts.length - 1];
    return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><polyline points="${d}" fill="none" stroke="${col}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke" opacity=".9"/><circle cx="${last[0].toFixed(1)}" cy="${last[1].toFixed(1)}" r="1.8" fill="${col}"/></svg>`;
  }
  function rowHtml(r) {
    const sym = esc(r.symbol);
    let tags = '';
    if (r.is_pick) tags += `<span class="pick-tag">PICK #${r.pick_rank}</span>`;
    if (r.event_risk) tags += `<span class="risk-tag">EVENT RISK</span>`;
    let sub = esc(r.sector);
    if (r.is_pick) sub += ` · ${r.side === 'bull' ? 'Bullish' : 'Bearish'} pick #${r.pick_rank}`;
    else if (r.rule) sub += ` · ${esc(r.rule)}`;
    const dl = r.rank_delta > 0 ? `<span class="up">▲${r.rank_delta}</span>` : (r.rank_delta < 0 ? `<span class="down">▼${Math.abs(r.rank_delta)}</span>` : '—');
    const cls = ['brow', r.is_pick ? 'is-pick' : '', r.event_risk ? 'is-event' : ''].filter(Boolean).join(' ');
    const title = `${r.symbol} · ${r.rule}${r.rr ? ' · R:R ' + r.rr : ''} · click for the chart`;
    return `<button type="button" class="${cls}" data-symbol="${sym}" title="${esc(title)}">
      <span class="r">${r.rank}</span>
      <span class="sym"><b>${sym}</b><small>${tags}${sub}</small></span>
      <span class="spark">${sparkSvg(r.spark, r.side)}</span>
      <span class="px"><b>${fmt.price(r.ltp)}</b><small class="${r.pct >= 0 ? 'up' : 'down'}">${fmt.pct(r.pct)}</small></span>
      <span class="st">${Number(r.strength).toFixed(2)}<small>p${Number(r.percentile).toFixed(1)}</small></span>
      <span class="dl">${dl}</span>
    </button>`;
  }
  function renderSide(side, board) {
    const rows = board.boards[side] || [];
    const el = $(side === 'bull' ? '#bullBoard' : '#bearBoard');
    const meta = $(side === 'bull' ? '#bullMeta' : '#bearMeta');
    const picks = $(side === 'bull' ? '#bullPicks' : '#bearPicks');
    const foot = $(side === 'bull' ? '#bullFoot' : '#bearFoot');
    if (!el) return;
    if (!rows.length) {
      el.innerHTML = `<div class="empty"><strong>No clean ${side === 'bull' ? 'bullish' : 'bearish'} moves on the board</strong>${board.phase === 'opening' ? 'The board restarts at 09:20 IST — opening moves do not count.' : 'Nothing passes the one-directional strength filter right now. Check back after the next refresh.'}</div>`;
    } else {
      el.innerHTML = rows.map(rowHtml).join('');
    }
    const sideCount = rows.length ? rows[0].side_count : 0;
    if (meta) meta.textContent = `${rows.length} of ${sideCount} · ${board.as_of}`;
    if (picks) {
      picks.innerHTML = rows.filter((r) => r.is_pick).map((r) => `<button type="button" data-symbol="${esc(r.symbol)}" title="Open ${esc(r.symbol)} chart">#${r.pick_rank} ${esc(r.symbol)}</button>`).join('') || '<span class="dim" style="font-size:11px">No picks yet</span>';
    }
    if (foot) {
      const withSetup = rows.filter((r) => r.has_setup).length;
      const risks = rows.filter((r) => r.event_risk).length;
      foot.innerHTML = `<b>${rows.length}</b> names on the board · <b>${withSetup}</b> with a live order block${risks ? ` · <b>${risks}</b> flagged event risk` : ''} · top 3 picks, max 2 per sector. Click any row for the 5-minute chart with zones and levels.`;
    }
  }
  function renderSectors(board) {
    const el = $('#sectorList'); if (!el) return;
    const secs = board.sectors || [];
    if (!secs.length) { el.innerHTML = '<div class="empty">No sector data yet.</div>'; return; }
    el.innerHTML = secs.map((s) => {
      const cls = s.avg_move > 0.02 ? 'up' : (s.avg_move < -0.02 ? 'down' : '');
      const cells = s.stocks.map((x) => `<i class="${x.pct > 0.05 ? 'u' : (x.pct < -0.05 ? 'd' : 'n')}" title="${esc(x.symbol)} ${fmt.pct(x.pct)}"></i>`).join('');
      return `<div class="sector-row" title="${esc(s.name)}: ${s.up}/${s.total} advancing">
        <div class="top"><b>${esc(s.name)}</b><span class="mv ${cls}">${fmt.pct(s.avg_move)}<small>s${Number(s.avg_strength) >= 0 ? '+' : ''}${Number(s.avg_strength).toFixed(2)}</small></span></div>
        <div class="cells">${cells}</div>
      </div>`;
    }).join('');
  }
  function renderPicture(board) {
    const b = board.breadth || { bullish: 0, bearish: 0, neutral: 0 };
    const total = b.bullish + b.bearish + b.neutral || 1;
    const set = (id, v) => { const e = $(id); if (e) e.textContent = v; };
    set('#pcBull', b.bullish); set('#pcBear', b.bearish); set('#pcScored', `${board.scored} / ${board.universe}`);
    const barB = $('#pcBarBull'), barD = $('#pcBarBear');
    if (barB) barB.style.width = (b.bullish / total * 100).toFixed(1) + '%';
    if (barD) barD.style.width = (b.bearish / total * 100).toFixed(1) + '%';
    set('#bbUp', b.bullish); set('#bbDown', b.bearish); set('#bbFlat', b.neutral);
    const bu = $('#bbBarUp'), bf = $('#bbBarFlat'), bd = $('#bbBarDown');
    if (bu) bu.style.width = (b.bullish / total * 100).toFixed(1) + '%';
    if (bf) bf.style.width = (b.neutral / total * 100).toFixed(1) + '%';
    if (bd) bd.style.width = (b.bearish / total * 100).toFixed(1) + '%';
    const lead = board.leaders && board.leaders.leading, lag = board.leaders && board.leaders.lagging;
    const leadEl = $('#pcLead'), lagEl = $('#pcLag');
    if (leadEl) leadEl.innerHTML = lead ? `${esc(lead.name)} <em class="${lead.avg_move >= 0 ? 'up' : 'down'}">${fmt.pct(lead.avg_move)}</em>` : '—';
    if (lagEl) lagEl.innerHTML = lag ? `${esc(lag.name)} <em class="${lag.avg_move >= 0 ? 'up' : 'down'}">${fmt.pct(lag.avg_move)}</em>` : '—';
    drawPicture();
  }
  function drawPicture() {
    const wrap = $('#pictureWrap'), canvas = $('#pictureCanvas');
    if (!wrap || !canvas || !state.board) return;
    const rect = wrap.getBoundingClientRect();
    const W = Math.round(rect.width), H = Math.round(rect.height);
    if (W < 20 || H < 20) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const pic = state.board.picture || [];
    if (!pic.length) return;
    const up = cssVar('--up', '#16c784'), down = cssVar('--down', '#f05252'), accent = cssVar('--accent', '#38bdf8');
    const warn = cssVar('--warn', '#fb7185'), dim = cssVar('--dim', '#5e7287'), line = cssVar('--line', '#1d2b3a');
    const lineSoft = cssVar('--line-soft', '#152130'), muted = cssVar('--muted', '#8ea1b5');
    const vals = pic.map((p) => p.pct);
    let maxAbs = 1.2;
    vals.forEach((v) => { if (Math.abs(v) > maxAbs) maxAbs = Math.abs(v); });
    const lim = Math.ceil(maxAbs * 1.06 * 2) / 2;
    const padX = 16, top = 10, bottom = 20;
    const plotW = W - padX * 2, plotH = H - top - bottom;
    const xOf = (v) => padX + ((v + lim) / (2 * lim)) * plotW;
    const step = lim > 8 ? 4 : lim > 4 ? 2 : lim > 2 ? 1 : 0.5;
    ctx.font = '600 10px Manrope, system-ui, sans-serif';
    ctx.textBaseline = 'middle';
    for (let v = -Math.floor(lim / step) * step; v <= lim + 1e-9; v += step) {
      const x = Math.round(xOf(v)) + 0.5, zero = Math.abs(v) < 1e-9;
      ctx.strokeStyle = zero ? line : lineSoft; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(x, top); ctx.lineTo(x, top + plotH); ctx.stroke();
      ctx.fillStyle = zero ? muted : dim; ctx.textAlign = 'center';
      const label = zero ? '0' : (v > 0 ? '+' : '') + (Math.round(v * 10) / 10) + '%';
      ctx.fillText(label, Math.min(W - 18, Math.max(18, x)), H - 9);
    }
    ctx.fillStyle = dim; ctx.font = '700 9.5px Manrope, system-ui, sans-serif';
    ctx.textAlign = 'left'; ctx.fillText('BEARISH', 8, 9);
    ctx.textAlign = 'right'; ctx.fillText('BULLISH', W - 8, 9);
    const r = 2.4;
    // pass 1: non-picks, pass 2: picks on top
    const drawDot = (p) => {
      const x = xOf(p.pct);
      const y = top + 6 + hash01(p.symbol, 7) * (plotH - 12);
      const col = p.pct > 0.05 ? up : (p.pct < -0.05 ? down : dim);
      ctx.save();
      if (p.is_pick) {
        ctx.beginPath(); ctx.arc(x, y, 8.5, 0, Math.PI * 2); ctx.fillStyle = 'rgba(56,189,248,.24)'; ctx.fill();
        ctx.beginPath(); ctx.arc(x, y, 4.4, 0, Math.PI * 2); ctx.fillStyle = accent; ctx.fill();
        ctx.strokeStyle = cssVar('--bg', '#070b11'); ctx.lineWidth = 1.3; ctx.stroke();
      } else {
        ctx.globalAlpha = p.side ? (p.in_board ? 0.95 : 0.72) : 0.42;
        ctx.beginPath(); ctx.arc(x, y, p.in_board ? 3 : r, 0, Math.PI * 2);
        if (p.event_risk) { ctx.fillStyle = warn; ctx.fill(); }
        else { ctx.fillStyle = col; ctx.fill(); }
        if (p.event_risk) { ctx.globalAlpha = 1; ctx.strokeStyle = warn; ctx.lineWidth = 1; ctx.beginPath(); ctx.arc(x, y, 5, 0, Math.PI * 2); ctx.stroke(); }
      }
      ctx.restore();
    };
    pic.forEach((p) => { if (!p.is_pick) drawDot(p); });
    pic.forEach((p) => { if (p.is_pick) drawDot(p); });
  }
  function updateReplayUI() {
    const range = $('#replayRange'), label = $('#replayTime'), banner = $('#replayBanner'), box = $('#replayBox');
    const replay = state.replayMinute != null;
    if (box) box.classList.toggle('hidden', !(state.board && state.board.supports_replay));
    if (range) {
      range.max = String(Math.max(5, state.liveIdx));
      range.value = String(replay ? state.replayMinute : Math.max(5, state.liveIdx));
    }
    if (label) label.textContent = replay ? minuteLabel(state.replayMinute) : minuteLabel(state.liveIdx);
    if (banner) {
      banner.classList.toggle('show', replay);
      const txt = $('#replayBannerText');
      if (txt && replay) {
        txt.textContent = `Replay mode · showing ${minuteLabel(state.replayMinute)} IST as if the day stopped there · live is ${minuteLabel(state.liveIdx)}` +
          (state.pendingLive ? ' · live has moved since — press Back to live' : '');
      }
    }
    const playBtn = $('#replayPlay');
    if (playBtn) playBtn.textContent = state.playing ? '❚❚' : '▶';
  }
  function applyBoard(board) {
    state.board = board;
    if (board.live_idx != null) state.liveIdx = Math.min(375, board.live_idx);
    state.replayMinute = board.replay ? board.minute_idx : null;
    if (!board.replay) state.pendingLive = false;
    if (board.version != null) state.liveVersion = board.version;
    const replay = state.replayMinute != null;
    const asOf = $('#asOf'); if (asOf) asOf.textContent = board.as_of;
    const sd = $('#sessionDate'); if (sd) sd.textContent = board.session_date;
    const pill = $('#phasePill');
    if (pill) {
      pill.textContent = replay ? 'Replay' : (board.market_open ? 'Live' : 'Closed');
      pill.className = 'pill ' + (replay ? 'accent' : (board.market_open ? 'up' : ''));
    }
    renderSide('bull', board);
    renderSide('bear', board);
    renderSectors(board);
    renderPicture(board);
    updateReplayUI();
  }
  async function fetchBoard(minute) {
    const tok = ++state.boardTok;
    const url = minute == null ? '/api/board' : '/api/board?minute=' + encodeURIComponent(minute);
    const data = await OB.api(url);
    if (tok !== state.boardTok) return null; // a newer request superseded this one
    applyBoard(data);
    if (state.sheet && state.sheet.open) reloadSheet();
    return data;
  }
  async function refreshLive() {
    if (state.busy) { state.queued = true; return; }
    state.busy = true;
    try { await fetchBoard(null); }
    catch (err) { if (err.status === 401 || err.status === 402) { OB.toast(err.message, 'err'); } }
    finally {
      state.busy = false;
      if (state.queued) { state.queued = false; refreshLive(); }
    }
  }
  async function goMinute(k) {
    const live = Math.max(0, state.liveIdx);
    k = Math.max(5, Math.min(live, k));
    if (k >= live) { await fetchBoard(null); return; }
    if (k === state.replayMinute) return;
    if (state.busy) { state.queued = false; }
    state.busy = true;
    try { await fetchBoard(k); }
    catch (err) { OB.toast(err.message, 'err'); }
    finally { state.busy = false; }
  }
  function stopPlay() { if (state.playing) { clearInterval(state.playing); state.playing = null; } updateReplayUI(); }
  function togglePlay() {
    if (state.playing) { stopPlay(); return; }
    if (!state.board || !state.board.supports_replay) return;
    if (state.replayMinute == null) goMinute(5);
    state.playing = setInterval(() => {
      const cur = state.replayMinute == null ? 4 : state.replayMinute;
      const next = cur + 1;
      if (next >= state.liveIdx) { stopPlay(); goMinute(state.liveIdx); return; }
      if (!state.busy) goMinute(next);
    }, 650);
    updateReplayUI();
  }
  function connectStream() {
    if (!('EventSource' in window)) return;
    try {
      const es = new EventSource('/api/stream');
      state.es = es;
      es.onmessage = (ev) => {
        let m; try { m = JSON.parse(ev.data); } catch (e) { return; }
        if (m.type !== 'update') return;
        state.lastStreamAt = Date.now();
        if (m.minute != null) state.liveIdx = Math.min(375, m.minute);
        if (state.replayMinute != null) {
          state.pendingLive = true;
          updateReplayUI();
          loadStatus();
        } else {
          refreshLive();
          loadStatus();
        }
      };
    } catch (e) { /* polling fallback covers it */ }
  }
  function startPolling() {
    setInterval(() => {
      if (document.hidden) return;
      if (Date.now() - state.lastStreamAt < 25000) return; // SSE is alive
      OB.api('/api/market/status').then((st) => {
        setStatusText(st);
        if (st.version !== state.liveVersion) {
          state.liveVersion = st.version;
          if (st.minute_idx != null) state.liveIdx = Math.min(375, st.minute_idx);
          if (state.replayMinute == null) refreshLive();
          else { state.pendingLive = true; updateReplayUI(); }
        }
      }).catch(() => {});
    }, 25000);
  }

  // ---------------------------------------------------------------- sheet
  function ensureSheetEl() {
    let ov = $('#sheetOverlay');
    if (ov) return ov;
    ov = document.createElement('div');
    ov.className = 'sheet-overlay hidden';
    ov.id = 'sheetOverlay';
    ov.innerHTML = `<div class="sheet" role="dialog" aria-modal="true" aria-label="Stock chart and levels">
      <div class="sheet-head" id="sheetHead"></div>
      <div class="sheet-body">
        <div class="sheet-chart-col">
          <div class="chart-meta">
            <span class="tf">5-minute candles · IST</span>
            <div class="zones-legend">
              <span><i style="background:var(--up)"></i> Bull zone</span>
              <span><i style="background:var(--down)"></i> Bear zone</span>
              <span><i style="background:var(--accent)"></i> Active zone</span>
              <span><i style="background:var(--blue)"></i> VWAP</span>
              <span><i style="background:var(--warn)"></i> Liquidity levels</span>
            </div>
            <span class="dim" style="font-size:10px">Charts: TradingView Lightweight Charts™</span>
          </div>
          <div class="chart-wrap" id="chartWrap"></div>
        </div>
        <div class="sheet-stats" id="sheetStats"></div>
      </div>
    </div>`;
    document.body.appendChild(ov);
    ov.addEventListener('click', (e) => {
      if (e.target === ov) closeSheet();
      const btn = e.target.closest('[data-close-sheet]');
      if (btn) closeSheet();
    });
    window.addEventListener('keydown', (e) => { if (e.key === 'Escape' && state.sheet && state.sheet.open) closeSheet(); });
    return ov;
  }
  function openSheet(symbol) {
    const ov = ensureSheetEl();
    state.sheet = { open: true, symbol, data: null };
    ov.classList.remove('hidden');
    document.body.style.overflow = 'hidden';
    const head = $('#sheetHead'), stats = $('#sheetStats'), wrap = $('#chartWrap');
    head.innerHTML = `<div class="sh-id"><div class="symbox"><h2>${esc(symbol)}</h2><div class="sh-sub">Loading chart and levels…</div></div></div>
      <div class="sh-actions"><button type="button" data-close-sheet aria-label="Close">✕</button></div>`;
    stats.innerHTML = `<div class="skel" style="height:44px"></div><div class="skel" style="height:120px"></div><div class="skel" style="height:110px"></div><div class="skel" style="height:90px"></div>`;
    if (wrap.__handle) { try { wrap.__handle.dispose(); } catch (e) { /* ignore */ } wrap.__handle = null; }
    wrap.innerHTML = '<div class="chart-empty">Loading candles…</div>';
    loadSheet(symbol);
  }
  function closeSheet() {
    if (!state.sheet) return;
    state.sheet.open = false;
    state.sheetTok++;
    const ov = $('#sheetOverlay');
    if (ov) ov.classList.add('hidden');
    document.body.style.overflow = '';
    const wrap = $('#chartWrap');
    if (wrap && wrap.__handle) { try { wrap.__handle.dispose(); } catch (e) { /* ignore */ } wrap.__handle = null; }
  }
  function reloadSheet() { if (state.sheet && state.sheet.open) loadSheet(state.sheet.symbol); }
  function loadSheet(symbol) {
    const tok = ++state.sheetTok;
    const minute = state.replayMinute;
    const url = '/api/stock/' + encodeURIComponent(symbol) + (minute != null ? '?minute=' + encodeURIComponent(minute) : '');
    OB.api(url).then((d) => {
      if (tok !== state.sheetTok || !state.sheet || !state.sheet.open) return;
      state.sheet.data = d;
      renderSheet(d);
    }).catch((err) => {
      if (tok !== state.sheetTok) return;
      OB.toast(err.message, 'err');
      closeSheet();
    });
  }
  function statTile(k, v) { return `<div class="stat"><div class="k">${k}</div><div class="v">${v}</div></div>`; }
  function renderSheet(d) {
    const wrap = $('#chartWrap'), head = $('#sheetHead'), stats = $('#sheetStats');
    if (!wrap || !head || !stats) return;
    const side = d.side;
    const sideWord = side === 'bull' ? 'Bullish' : (side === 'bear' ? 'Bearish' : 'Neutral');
    let pills = '';
    if (d.is_pick) pills += `<span class="pick-tag" style="font-size:10px;line-height:18px;padding:0 6px">PICK #${d.pick_rank}</span>`;
    if (d.event_risk) pills += `<span class="risk-tag" style="font-size:10px;line-height:18px;padding:0 6px">EVENT RISK</span>`;
    if (d.replay) pills += `<span class="pill accent">Replay ${esc((d.as_of || '').replace(' IST', ''))}</span>`;
    if (d.show_levels && !d.setup) pills += `<span class="pill warn">No active zone</span>`;
    const rankTxt = d.rank ? `Rank #${d.rank} of ${d.side_count} ${side === 'bull' ? 'bullish' : 'bearish'}${d.percentile != null ? ' · percentile ' + Number(d.percentile).toFixed(1) : ''}` : '';
    const jSide = side === 'bear' ? 'short' : 'long';
    let entry = d.ltp;
    if (d.setup && side === 'bull') entry = d.setup.z;
    if (d.setup && side === 'bear') entry = d.setup.z;
    const jq = new URLSearchParams({
      add: '1', symbol: d.symbol, side: jSide, entry: String(entry), setup: 'Order block', session: d.session_date || '',
    });
    head.innerHTML = `<div class="sh-id">
        <div class="symbox">
          <h2>${esc(d.symbol)} ${pills}
            ${side ? `<span class="pill ${side === 'bull' ? 'up' : 'down'}">${side === 'bull' ? '▲' : '▼'} ${sideWord}</span>` : ''}
          </h2>
          <div class="sh-sub">${esc(d.sector)} · ${esc(d.rule || sideWord)}${rankTxt ? ' · ' + esc(rankTxt) : ''} · as of ${esc(d.as_of)}</div>
        </div>
        <div class="sh-price"><b>${fmt.price(d.ltp)}</b><span class="${d.pct >= 0 ? 'up' : 'down'}">${d.change >= 0 ? '+' : ''}${fmt.price(d.change)} (${fmt.pct(d.pct)})</span></div>
      </div>
      <div class="sh-actions">
        <a class="btn ghost sm" href="/app/journal?${jq.toString()}" title="Pre-fill a journal entry for this name">Log to journal</a>
        <button type="button" data-close-sheet aria-label="Close chart">✕</button>
      </div>`;

    // ---- stats panel ----
    const ruleCls = d.is_pick ? 'pick' : (d.event_risk ? 'event' : '');
    const ruleRight = `${d.rank ? '#' + d.rank + ' / ' + d.side_count : ''}${d.setup ? (d.rank ? ' · ' : '') + 'R:R ' + Number(d.setup.rr).toFixed(2) : ''}`;
    let html = `<div class="rule-box ${ruleCls}"><span class="rl">${esc(d.rule || sideWord)}</span><span class="mono" style="font-size:12px">${ruleRight}</span></div>`;
    html += `<div class="stat-grid">
      ${statTile('Open', fmt.price(d.open))}
      ${statTile('Prev close', fmt.price(d.prev_close))}
      ${statTile('Day high', fmt.price(d.day_high))}
      ${statTile('Day low', fmt.price(d.day_low))}
      ${statTile('VWAP', `${fmt.price(d.vwap)} <small class="${d.ltp >= d.vwap ? 'up' : 'down'}">${d.ltp >= d.vwap ? 'above' : 'below'}</small>`)}
      ${statTile('Gap', `<span class="${d.gap_pct >= 0 ? 'up' : 'down'}">${fmt.pct(d.gap_pct)}</span>`)}
      ${statTile('ADR %', `${Number(d.adr_pct).toFixed(2)}%`)}
      ${statTile('Strength', `${Number(d.strength).toFixed(2)} <small>${side === 'bull' ? 'bullish' : side === 'bear' ? 'bearish' : ''}</small>`)}
      ${statTile('Percentile', d.percentile != null ? Number(d.percentile).toFixed(1) : '—')}
      ${statTile('Session', `${esc(d.session_date)} <small>${d.minute_idx}/375m</small>`)}
    </div>`;

    if (d.setup) {
      const s = d.setup;
      const liqRows = (s.liquidity || []).map((a) => `<span class="tag liq">${esc(a.label)}</span><span class="nm">${esc(a.kind)} · liquidity beyond invalidation</span><span class="pr">${fmt.price(a.price)}</span>`).join('');
      const stopName = side === 'bull' ? 'Invalidation · buffer below zone' : 'Invalidation · buffer above zone';
      const zoneEdge = s.zone_lo === s.zone_hi ? `${fmt.price(s.zone_lo)}` : `${fmt.price(s.zone_lo)} – ${fmt.price(s.zone_hi)}`;
      html += `<div class="setup-box">
        <h4>Active setup · ${sideWord} <span>R:R ${Number(s.rr).toFixed(2)}</span></h4>
        <div class="lv-table">
          <span class="tag z">Z</span><span class="nm">Entry · zone ${side === 'bull' ? 'high' : 'low'} (candle body)</span><span class="pr">${fmt.price(s.z)}</span>
          <span class="tag stop">${esc(s.stop_label)}</span><span class="nm">${stopName}</span><span class="pr">${fmt.price(s.stop)}</span>
          <span class="tag t1">${esc(s.t1_label)}</span><span class="nm">Target 1 · next liquidity pool</span><span class="pr">${fmt.price(s.t1)}</span>
          <span class="tag t2">${esc(s.t2_label)}</span><span class="nm">Target 2 · liquidity pool</span><span class="pr">${fmt.price(s.t2)}</span>
          ${liqRows}
        </div>
        <div class="lv-note">Risk <b>₹${fmt.price(s.risk)}</b> (${Number(s.risk_pct).toFixed(2)}% of Z) per share · Reward to ${esc(s.t2_label)} <b>₹${fmt.price(s.reward)}</b> · Zone body <b>${zoneEdge}</b> · ${s.touches} touch${s.touches === 1 ? '' : 'es'} logged${s.zone_status !== 'active' ? ' · zone since broken' : ''}.</div>
      </div>`;
    } else {
      html += `<div class="no-setup"><b>No levels drawn</b>${esc(d.reason || 'No setup available right now.')}</div>`;
    }
    html += `<div class="no-setup" style="border-style:solid; padding:9px 11px; font-size:11.5px">
      <b style="display:inline; font-size:11.5px">How to read it</b>
      Zones are candle bodies on finished 5-minute candles. A 5-minute close beyond the invalidation level kills the setup. R1/R2 (bullish) or S1/S2 (bearish) are resting liquidity pools; liquidity rows mark pools on the other side of invalidation, not extra targets.
    </div>`;
    stats.innerHTML = html;

    // ---- chart ----
    OB.Chart.render(wrap, d);
  }

  function initTerminal() {
    const bootEl = $('#bootBoard');
    if (!bootEl) return;
    let bootStatus = null, bootBoard = null;
    try { bootStatus = JSON.parse($('#bootStatus').textContent); } catch (e) { /* ignore */ }
    try { bootBoard = JSON.parse(bootEl.textContent); } catch (e) { /* ignore */ }
    if (bootStatus) { setStatusText(bootStatus); if (bootStatus.version != null) state.liveVersion = bootStatus.version; }
    if (bootBoard) applyBoard(bootBoard);
    loadStatus();
    connectStream();
    startPolling();

    ['#bullBoard', '#bearBoard'].forEach((sel) => {
      const el = $(sel);
      if (el) el.addEventListener('click', (e) => { const row = e.target.closest('.brow'); if (row) openSheet(row.dataset.symbol); });
    });
    ['#bullPicks', '#bearPicks'].forEach((sel) => {
      const el = $(sel);
      if (el) el.addEventListener('click', (e) => { const b = e.target.closest('button[data-symbol]'); if (b) openSheet(b.dataset.symbol); });
    });
    const tabs = $('#mobTabs');
    if (tabs) {
      tabs.addEventListener('click', (e) => {
        const btn = e.target.closest('button[data-pane]'); if (!btn) return;
        $$('button', tabs).forEach((b) => b.classList.toggle('active', b === btn));
        $$('.mob-pane').forEach((p) => p.classList.toggle('active', p.id === btn.dataset.pane));
      });
    }
    const range = $('#replayRange');
    if (range) {
      range.addEventListener('input', () => {
        const lbl = $('#replayTime'); if (lbl) lbl.textContent = minuteLabel(parseInt(range.value, 10));
      });
      // Read the value first: stopPlay() refreshes the replay UI and would
      // otherwise snap the slider back to the live minute before we read it.
      range.addEventListener('change', () => { const k = parseInt(range.value, 10); stopPlay(); goMinute(k); });
    }
    const playBtn = $('#replayPlay'); if (playBtn) playBtn.addEventListener('click', togglePlay);
    const liveBtn = $('#replayLive'); if (liveBtn) liveBtn.addEventListener('click', () => { stopPlay(); goMinute(9999); });
    const exitBtn = $('#exitReplay'); if (exitBtn) exitBtn.addEventListener('click', () => { stopPlay(); goMinute(9999); });
    const stepBack = $('#replayStepBack'); if (stepBack) stepBack.addEventListener('click', () => { stopPlay(); goMinute((state.replayMinute == null ? state.liveIdx : state.replayMinute) - 1); });
    const stepFwd = $('#replayStepFwd'); if (stepFwd) stepFwd.addEventListener('click', () => { stopPlay(); goMinute((state.replayMinute == null ? state.liveIdx : state.replayMinute) + 1); });
    const picWrap = $('#pictureWrap');
    if (picWrap && window.ResizeObserver) new ResizeObserver(() => drawPicture()).observe(picWrap);
    window.addEventListener('resize', drawPicture);
    window.addEventListener('ob:theme', () => {
      drawPicture();
      if (state.sheet && state.sheet.open && state.sheet.data) renderSheet(state.sheet.data);
    });
    document.addEventListener('visibilitychange', () => { if (!document.hidden && state.replayMinute == null) refreshLive(); });
  }

  // ======================================================================
  // Journal
  // ======================================================================
  const JSETUPS = ['Order block', 'Liquidity sweep', 'Breakout retest', 'Pullback', 'Reversal', 'Other'];
  const JHABITS = ['Followed plan', 'Entered early', 'Chased the move', 'Moved stop', 'Oversized', 'Revenge trade', 'Hesitated', 'Other'];
  const jState = { trades: [], summary: null };

  function renderJournal() {
    const s = jState.summary || {}, trades = jState.trades || [];
    const setText = (id, v) => { const e = $(id); if (e) e.textContent = v; };
    const net = Number(s.net_pnl || 0);
    const kNet = $('#kpiNet'); if (kNet) { kNet.textContent = fmt.inr(net); kNet.className = 'v ' + (net > 0 ? 'up' : net < 0 ? 'down' : ''); }
    setText('#kpiNetSub', trades.length ? `best ${fmt.inr(s.best)} · worst ${fmt.inr(s.worst)}` : 'No trades logged yet');
    setText('#kpiWin', `${Number(s.win_rate || 0).toFixed(1)}%`);
    setText('#kpiWinSub', `${s.wins || 0} win${s.wins === 1 ? '' : 's'} · ${s.losses || 0} loss${s.losses === 1 ? '' : 'es'}`);
    const pf = s.profit_factor;
    setText('#kpiPf', pf == null ? '—' : (pf >= 99 ? '∞' : Number(pf).toFixed(2)));
    setText('#kpiPfSub', trades.length ? `avg win ${fmt.inr(s.avg_win)} · avg loss ${fmt.inr(s.avg_loss)}` : 'gross win ÷ gross loss');
    setText('#kpiCount', String(s.count || 0));
    setText('#kpiCountSub', trades.length ? `avg move ${Number(s.avg_r || 0) >= 0 ? '+' : ''}${Number(s.avg_r || 0).toFixed(2)}%` : 'closed trades');
    setText('#tradesCount', `${trades.length} trade${trades.length === 1 ? '' : 's'}`);

    // heatmap
    const hm = $('#heatmap');
    if (hm) {
      const daily = {}; (s.daily || []).forEach((d) => { daily[d.date] = d.pnl; });
      const keys = Object.keys(daily);
      const maxAbs = Math.max(1, ...keys.map((k) => Math.abs(daily[k])));
      const today = new Date(); today.setHours(0, 0, 0, 0);
      const todayKey = `${today.getFullYear()}-${pad2(today.getMonth() + 1)}-${pad2(today.getDate())}`;
      const dow = (today.getDay() + 6) % 7; // Monday = 0
      const thisMonday = new Date(today); thisMonday.setDate(today.getDate() - dow);
      const WEEKS = 12;
      const start = new Date(thisMonday); start.setDate(thisMonday.getDate() - (WEEKS - 1) * 7);
      const fmtDay = (d) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
      const rng = $('#heatmapRange');
      if (rng) rng.textContent = `${start.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })} – ${today.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}`;
      let out = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => `<div class="hm-dow">${d}</div>`).join('');
      for (let w = 0; w < WEEKS; w++) {
        for (let dd = 0; dd < 7; dd++) {
          const dt = new Date(start); dt.setDate(start.getDate() + w * 7 + dd);
          const key = fmtDay(dt);
          const future = dt > today;
          let cls = 'hm-cell', style = '';
          let tip = dt.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });
          if (future) cls += ' empty';
          else if (key in daily) {
            const pnl = daily[key];
            const a = Math.min(0.55, 0.12 + 0.43 * Math.abs(pnl) / maxAbs);
            cls += ' has ' + (pnl > 0 ? 'pos' : pnl < 0 ? 'neg' : '');
            style = pnl !== 0 ? ` style="background:${pnl > 0 ? 'rgba(22,199,132,' : 'rgba(240,82,82,'}${a.toFixed(2)})"` : '';
            tip += ' · ' + fmt.inr(pnl);
          }
          if (key === todayKey) cls += ' today';
          out += `<div class="${cls}"${style} title="${esc(tip)}">${future ? '' : dt.getDate() + (key in daily ? `<span>${fmt.compact(daily[key])}</span>` : '')}</div>`;
        }
      }
      hm.innerHTML = out;
    }

    // by setup
    const bs = $('#setupBreakdown');
    if (bs) {
      const list = s.by_setup || [];
      if (!list.length) bs.innerHTML = '<div class="empty" style="padding:18px 8px">Log a trade to see which setups pay you.</div>';
      else {
        const maxAbs = Math.max(1, ...list.map((x) => Math.abs(x.pnl)));
        bs.innerHTML = list.map((x) => {
          const w = Math.max(3, Math.abs(x.pnl) / maxAbs * 100);
          const col = x.pnl >= 0 ? 'var(--up)' : 'var(--down)';
          return `<div class="bs-row">
            <span class="nm">${esc(x.setup)}</span>
            <span class="pnl ${x.pnl > 0 ? 'up' : x.pnl < 0 ? 'down' : ''}">${fmt.inr(x.pnl)}</span>
            <span class="cnt">${x.wins}/${x.count} win</span>
            <div class="bs-track"><i style="width:${w.toFixed(1)}%; background:${col}; margin-left:${x.pnl >= 0 ? 'auto' : '0'}"></i></div>
          </div>`;
        }).join('');
      }
    }
    // by habit
    const hl = $('#habitList');
    if (hl) {
      const list = s.by_habit || [];
      if (!list.length) hl.innerHTML = '<span class="dim">Habit tags from your trades will show up here.</span>';
      else hl.innerHTML = list.map((x) => `<div style="display:flex;justify-content:space-between;gap:10px;padding:6px 0;border-top:1px solid var(--line-soft);font-size:12.5px">
        <span>${esc(x.habit)} <span class="dim">· ${x.count}</span></span>
        <b class="mono ${x.pnl > 0 ? 'up' : x.pnl < 0 ? 'down' : ''}">${fmt.inr(x.pnl)}</b></div>`).join('');
    }

    // table
    const body = $('#tradesBody'), emptyEl = $('#tradesEmpty'), wrapEl = $('#tradesTableWrap');
    if (body) {
      if (!trades.length) {
        body.innerHTML = '';
        if (emptyEl) emptyEl.classList.remove('hidden');
        if (wrapEl) wrapEl.classList.add('hidden');
      } else {
        if (emptyEl) emptyEl.classList.add('hidden');
        if (wrapEl) wrapEl.classList.remove('hidden');
        body.innerHTML = trades.map((t) => {
          const cls = t.pnl > 0 ? 'up' : t.pnl < 0 ? 'down' : '';
          return `<tr>
            <td class="mono" style="font-size:12px;white-space:nowrap">${esc(t.to_date)}${t.from_date !== t.to_date ? `<br><span class="dim">from ${esc(t.from_date)}</span>` : ''}</td>
            <td><b>${esc(t.symbol)}</b></td>
            <td><span class="pill ${t.side === 'long' ? 'up' : 'down'}">${t.side}</span></td>
            <td class="mono" style="text-align:right">${Number(t.qty)}</td>
            <td class="mono" style="text-align:right">${fmt.price(t.entry)}</td>
            <td class="mono" style="text-align:right">${fmt.price(t.exit)}</td>
            <td class="mono" style="text-align:right"><b class="${cls}">${fmt.inr(t.pnl)}</b><br><small class="${cls}">${t.pct >= 0 ? '+' : ''}${Number(t.pct).toFixed(2)}%</small></td>
            <td>${t.setup ? `<span class="pill">${esc(t.setup)}</span>` : '<span class="dim">—</span>'}${t.habit ? `<div class="dim" style="font-size:11.5px;margin-top:3px">${esc(t.habit)}</div>` : ''}</td>
            <td style="max-width:230px"><div class="muted" style="font-size:12.5px;white-space:pre-wrap">${esc(t.note || '')}</div></td>
            <td><button type="button" class="btn ghost xs" data-del-trade="${t.id}" title="Delete trade">✕</button></td>
          </tr>`;
        }).join('');
      }
    }
  }
  function initJournal() {
    const form = $('#tradeForm');
    if (!form) return;
    // populate selects
    const setupSel = $('#jSetup'), habitSel = $('#jHabit');
    if (setupSel && !setupSel.options.length) {
      setupSel.innerHTML = '<option value="">Select setup</option>' + JSETUPS.map((s) => `<option>${s}</option>`).join('');
    }
    if (habitSel && !habitSel.options.length) {
      habitSel.innerHTML = '<option value="">Select habit</option>' + JHABITS.map((s) => `<option>${s}</option>`).join('');
    }
    const today = new Date();
    const tk = `${today.getFullYear()}-${pad2(today.getMonth() + 1)}-${pad2(today.getDate())}`;
    const fromEl = $('#jFrom'), toEl = $('#jTo');
    // prefill from query (?add=1&symbol=...)
    const q = new URLSearchParams(location.search);
    const session = /^\d{4}-\d{2}-\d{2}$/.test(q.get('session') || '') ? q.get('session') : tk;
    if (fromEl && !fromEl.value) fromEl.value = session;
    if (toEl && !toEl.value) toEl.value = session;
    if (q.get('symbol')) {
      const set = (id, v) => { const e = $(id); if (e && v != null && v !== '') e.value = v; };
      set('#jSymbol', (q.get('symbol') || '').toUpperCase());
      set('#jSide', q.get('side') || 'long');
      set('#jEntry', q.get('entry') || '');
      set('#jExit', q.get('exit') || '');
      set('#jSetup', q.get('setup') || 'Order block');
      if (fromEl) fromEl.value = session;
      if (toEl) toEl.value = tk;
      const symEl = $('#jSymbol'); if (symEl) symEl.focus();
    }
    function load() {
      OB.api('/api/journal').then((d) => { jState.trades = d.trades; jState.summary = d.summary; renderJournal(); })
        .catch((err) => OB.toast(err.message, 'err'));
    }
    load();
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const btn = $('#jSubmit');
      const payload = {
        symbol: ($('#jSymbol').value || '').trim().toUpperCase(), side: $('#jSide').value,
        qty: $('#jQty').value, entry: $('#jEntry').value, exit: $('#jExit').value,
        from_date: $('#jFrom').value, to_date: $('#jTo').value,
        setup: $('#jSetup').value, habit: $('#jHabit').value, note: ($('#jNote').value || '').trim(),
      };
      if (!payload.symbol) { OB.toast('Enter a symbol.', 'err'); $('#jSymbol').focus(); return; }
      if (btn) { btn.disabled = true; btn.dataset.lbl = btn.textContent; btn.textContent = 'Saving…'; }
      OB.api('/api/journal', { method: 'POST', body: payload }).then((d) => {
        jState.trades = d.trades; jState.summary = d.summary; renderJournal();
        OB.toast('Trade logged.', 'ok');
        ['#jSymbol', '#jQty', '#jEntry', '#jExit', '#jNote'].forEach((id) => { const el = $(id); if (el) el.value = ''; });
        if (toEl) toEl.value = tk;
        if (fromEl) fromEl.value = tk;
        const symEl = $('#jSymbol'); if (symEl) symEl.focus();
        if (q.get('add')) { history.replaceState(null, '', '/app/journal'); }
      }).catch((err) => OB.toast(err.message, 'err'))
        .finally(() => { if (btn) { btn.disabled = false; btn.textContent = btn.dataset.lbl || 'Save trade'; } });
    });
    const tbody = $('#tradesBody');
    if (tbody) {
      tbody.addEventListener('click', (e) => {
        const btn = e.target.closest('[data-del-trade]'); if (!btn) return;
        if (!confirm('Delete this trade from your journal?')) return;
        OB.api('/api/journal/' + btn.dataset.delTrade, { method: 'DELETE' })
          .then((d) => { jState.trades = d.trades; jState.summary = d.summary; renderJournal(); OB.toast('Trade deleted.', 'ok'); })
          .catch((err) => OB.toast(err.message, 'err'));
      });
    }
  }

  // ======================================================================
  // Learn
  // ======================================================================
  function embedUrl(url) {
    if (!url) return '';
    const yt = url.match(/(?:youtube\.com\/(?:watch\?v=|embed\/|shorts\/)|youtu\.be\/)([\w-]{6,})/);
    if (yt) return `https://www.youtube.com/embed/${yt[1]}`;
    return url;
  }
  function initLearn() {
    const list = $('#lessonList');
    if (!list) return;
    let videos = [];
    const openSet = new Set();
    function render() {
      const done = videos.filter((v) => v.completed).length;
      const pct = videos.length ? Math.round(done / videos.length * 100) : 0;
      const bar = $('#learnProgress'); if (bar) bar.style.width = pct + '%';
      const txt = $('#learnProgressText'); if (txt) txt.textContent = `${done} of ${videos.length} lessons complete · ${pct}%`;
      if (!videos.length) { list.innerHTML = '<div class="empty card"><strong>No lessons yet</strong>An admin can add lessons from the console.</div>'; return; }
      list.innerHTML = videos.map((v, i) => {
        const open = openSet.has(v.id);
        const isVid = !!v.url;
        let media = '';
        if (isVid) {
          const u = embedUrl(v.url);
          if (/\.(mp4|webm|ogg)(\?|$)/i.test(u)) media = `<video controls preload="metadata" src="${esc(u)}"></video>`;
          else media = `<iframe src="${esc(u)}" title="${esc(v.title)}" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen loading="lazy"></iframe>`;
        }
        return `<div class="lesson ${v.completed ? 'done' : ''} ${open ? 'open' : ''}" data-id="${v.id}">
          <div class="l-head" role="button" tabindex="0">
            <div class="l-num">${v.completed ? '✓' : pad2(i + 1)}</div>
            <div class="l-title"><b>${esc(v.title)}</b><span>${esc(v.description || '')}</span></div>
            <div class="l-meta">${esc(v.duration || '')}${v.completed ? ' · <span class="up" style="font-weight:700">Done</span>' : ''}</div>
          </div>
          <div class="l-body">
            ${media}
            ${v.notes ? `<div class="notes">${esc(v.notes).replace(/\n/g, '<br>')}</div>` : ''}
            ${!isVid ? '<div class="l-meta dim" style="margin-bottom:10px;font-size:12px">Notes-only lesson — attach a video URL from the admin console to add a player.</div>' : ''}
            <button type="button" class="btn ${v.completed ? '' : 'primary'} sm" data-toggle="${v.id}">${v.completed ? 'Mark as not done' : 'Mark as complete'}</button>
          </div>
        </div>`;
      }).join('');
    }
    function load() {
      OB.api('/api/videos').then((d) => { videos = d.videos || []; render(); }).catch((err) => OB.toast(err.message, 'err'));
    }
    list.addEventListener('click', (e) => {
      const tog = e.target.closest('[data-toggle]');
      if (tog) {
        e.stopPropagation();
        const id = parseInt(tog.dataset.toggle, 10);
        const v = videos.find((x) => x.id === id); if (!v) return;
        tog.disabled = true;
        OB.api(`/api/videos/${id}/progress`, { method: 'POST', body: { completed: !v.completed } })
          .then((d) => { videos = d.videos || []; render(); OB.toast(!v.completed ? 'Lesson marked complete.' : 'Lesson reopened.', 'ok'); })
          .catch((err) => { tog.disabled = false; OB.toast(err.message, 'err'); });
        return;
      }
      const head = e.target.closest('.l-head'); if (!head) return;
      const id = parseInt(head.parentElement.dataset.id, 10);
      if (openSet.has(id)) openSet.delete(id); else openSet.add(id);
      const lesson = head.parentElement;
      lesson.classList.toggle('open');
    });
    list.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      const head = e.target.closest('.l-head'); if (!head) return;
      e.preventDefault(); head.click();
    });
    load();
  }

  // ======================================================================
  // Community
  // ======================================================================
  const cState = { posts: [], open: new Set() };
  function commentHtml(c) {
    return `<div class="comment" data-comment="${c.id}">
      <span><b>${esc(c.author)}</b> ${esc(c.body)}</span>
      <span class="ct">${esc(c.ago)}</span>
      ${c.can_delete ? `<button type="button" class="btn ghost xs" data-del-comment="${c.id}" style="margin-left:auto;padding:1px 6px" title="Delete comment">✕</button>` : ''}
    </div>`;
  }
  function renderCommunity() {
    const listEl = $('#postsList');
    if (!listEl) return;
    const cnt = $('#feedCount'); if (cnt) cnt.textContent = `${cState.posts.length} post${cState.posts.length === 1 ? '' : 's'}`;
    if (!cState.posts.length) {
      listEl.innerHTML = '<div class="empty card"><strong>No posts yet</strong>Be the first to share a chart, a setup or a question.</div>';
      return;
    }
    listEl.innerHTML = cState.posts.map((p) => {
      const open = cState.open.has(p.id) || p.comments.length > 0;
      return `<article class="post ${p.hidden ? 'hidden-post' : ''}" data-post="${p.id}">
        <div class="p-head">
          <span class="av">${esc(p.initials)}</span>
          <b>${esc(p.author)}</b>
          ${p.mine ? '<span class="pill">you</span>' : ''}
          ${p.author_role === 'admin' && !p.mine ? '<span class="pill accent">staff</span>' : ''}
          <span class="time" title="${esc(fmt.date(p.created_at))}">${esc(p.ago)}</span>
        </div>
        <div class="p-body">${esc(p.body)}</div>
        <div class="p-actions">
          <button type="button" class="${p.liked ? 'on' : ''}" data-like="${p.id}">♥ ${p.likes}</button>
          <button type="button" class="${open ? 'on' : ''}" data-comments="${p.id}">Comments ${p.comments.length}</button>
          ${p.can_delete ? `<button type="button" data-del-post="${p.id}" style="margin-left:auto">Delete</button>` : ''}
        </div>
        <div class="comments ${open ? '' : 'hidden'}">
          ${p.comments.map(commentHtml).join('')}
          <form class="comment-form" data-comment-form="${p.id}">
            <input class="input" type="text" maxlength="800" placeholder="Write a comment…" autocomplete="off" aria-label="Comment">
            <button class="btn sm" type="submit">Reply</button>
          </form>
        </div>
      </article>`;
    }).join('');
  }
  function initCommunity() {
    const listEl = $('#postsList'), form = $('#composerForm');
    if (!listEl) return;
    function load() {
      OB.api('/api/community/posts').then((d) => { cState.posts = d.posts || []; renderCommunity(); }).catch((err) => OB.toast(err.message, 'err'));
    }
    load();
    if (form) {
      const ta = $('#postBody'), cnt = $('#postCount');
      ta && ta.addEventListener('input', () => { if (cnt) cnt.textContent = ta.value.length + ' / 2000'; });
      form.addEventListener('submit', (e) => {
        e.preventDefault();
        const body = (ta.value || '').trim();
        if (body.length < 2) { OB.toast('Write a little more before posting.', 'err'); ta.focus(); return; }
        const btn = $('#postSubmit'); btn.disabled = true; btn.textContent = 'Posting…';
        OB.api('/api/community/posts', { method: 'POST', body: { body } }).then((d) => {
          cState.posts = d.posts || []; ta.value = ''; if (cnt) cnt.textContent = '0 / 2000'; renderCommunity(); OB.toast('Posted.', 'ok');
        }).catch((err) => OB.toast(err.message, 'err')).finally(() => { btn.disabled = false; btn.textContent = 'Post'; });
      });
    }
    listEl.addEventListener('click', (e) => {
      const like = e.target.closest('[data-like]');
      if (like) {
        OB.api(`/api/community/posts/${like.dataset.like}/like`, { method: 'POST' })
          .then((d) => { cState.posts = d.posts || []; renderCommunity(); })
          .catch((err) => OB.toast(err.message, 'err'));
        return;
      }
      const cm = e.target.closest('[data-comments]');
      if (cm) {
        const id = parseInt(cm.dataset.comments, 10);
        const art = cm.closest('.post');
        const box = art.querySelector('.comments');
        if (cState.open.has(id)) { cState.open.delete(id); box.classList.add('hidden'); cm.classList.remove('on'); }
        else { cState.open.add(id); box.classList.remove('hidden'); cm.classList.add('on'); const inp = box.querySelector('input'); if (inp) inp.focus(); }
        return;
      }
      const del = e.target.closest('[data-del-post]');
      if (del) {
        if (!confirm('Delete this post and its comments?')) return;
        OB.api(`/api/community/posts/${del.dataset.delPost}`, { method: 'DELETE' })
          .then((d) => { cState.posts = d.posts || []; renderCommunity(); OB.toast('Post deleted.', 'ok'); })
          .catch((err) => OB.toast(err.message, 'err'));
        return;
      }
      const dc = e.target.closest('[data-del-comment]');
      if (dc) {
        if (!confirm('Delete this comment?')) return;
        OB.api(`/api/community/comments/${dc.dataset.delComment}`, { method: 'DELETE' })
          .then((d) => { cState.posts = d.posts || []; renderCommunity(); OB.toast('Comment deleted.', 'ok'); })
          .catch((err) => OB.toast(err.message, 'err'));
      }
    });
    listEl.addEventListener('submit', (e) => {
      const f = e.target.closest('[data-comment-form]'); if (!f) return;
      e.preventDefault();
      const inp = f.querySelector('input'); const body = (inp.value || '').trim();
      if (!body) { inp.focus(); return; }
      const btn = f.querySelector('button'); btn.disabled = true;
      OB.api(`/api/community/posts/${f.dataset.commentForm}/comments`, { method: 'POST', body: { body } })
        .then((d) => { cState.posts = d.posts || []; renderCommunity(); })
        .catch((err) => { btn.disabled = false; OB.toast(err.message, 'err'); });
    });
  }

  // ======================================================================
  // Settings
  // ======================================================================
  function initSettings() {
    const form = $('#profileForm');
    if (form) {
      form.addEventListener('submit', (e) => {
        e.preventDefault();
        const name = ($('#profileName').value || '').trim();
        if (name.length < 2) { OB.toast('Name must be at least 2 characters.', 'err'); return; }
        const btn = $('#profileSave'); btn.disabled = true; btn.textContent = 'Saving…';
        OB.api('/api/settings/profile', { method: 'POST', body: { name } }).then(() => {
          OB.toast('Profile updated.', 'ok');
          const chip = $('.user-chip .uname'); if (chip) chip.textContent = name;
          const av = $('.user-chip .av'); if (av) av.textContent = name.split(/\s+/).slice(0, 2).map((w) => w[0]).join('').toUpperCase() || 'T';
        }).catch((err) => OB.toast(err.message, 'err')).finally(() => { btn.disabled = false; btn.textContent = 'Save changes'; });
      });
    }
  }

  // ======================================================================
  // Admin console
  // ======================================================================
  const admin = { loaded: {} };
  const aApi = (path, opts) => OB.api('/api/admin' + path, opts);

  function initAdmin() {
    const tabs = $('.admin-tabs');
    if (!tabs) return;
    const rootEl = $('#adminRoot');
    const CURRENT_UID = rootEl ? parseInt(rootEl.dataset.uid, 10) : 0;
    const panes = $$('.admin-pane');
    function showTab(tab) {
      $$('button', tabs).forEach((b) => b.classList.toggle('active', b.dataset.tab === tab));
      panes.forEach((p) => p.classList.toggle('active', p.dataset.pane === tab));
      if (!admin.loaded[tab]) { admin.loaded[tab] = true; loaders[tab] && loaders[tab](); }
    }
    tabs.addEventListener('click', (e) => { const b = e.target.closest('button[data-tab]'); if (b) showTab(b.dataset.tab); });

    // ---------------- overview
    function loadOverview() {
      aApi('/overview').then((d) => {
        const e = d.engine || {};
        const k = $('#ovKpis');
        if (k) k.innerHTML = `
          <div class="kpi"><div class="k">Community posts</div><div class="v">${d.posts}</div><div class="s">${d.hidden_posts} hidden by moderation</div></div>
          <div class="kpi"><div class="k">Page views</div><div class="v">${d.pageviews}</div><div class="s">${d.pageviews_7d} in the last 7 days</div></div>
          <div class="kpi"><div class="k">Engine</div><div class="v" style="font-size:20px">${esc(e.provider || '—')}</div><div class="s">v${e.version} · ${e.universe} symbols</div></div>
          <div class="kpi"><div class="k">Live news desk</div><div class="v">${esc(e.news_count == null ? '—' : e.news_count)}</div><div class="s">${e.news_simulated ? 'simulated headlines' : 'engine-generated headlines'}</div></div>`;
        const eng = $('#ovEngine');
        if (eng) eng.innerHTML = `
          <div class="summary-line"><span>Data provider</span><b class="mono">${esc(e.provider || '—')}</b></div>
          <div class="summary-line"><span>Session</span><b class="mono">${esc(e.session_date || '—')} · ${esc(e.mode || '')}</b></div>
          <div class="summary-line"><span>Universe</span><b class="mono">${e.universe} symbols</b></div>
          <div class="summary-line"><span>Engine version</span><b class="mono">v${e.version} · idx ${e.snapshot_idx}</b></div>
          <div class="summary-line"><span>Board size</span><b class="mono">top ${e.targets ? e.targets.board_size : '—'} per side</b></div>
          <div class="summary-line"><span>Picks</span><b class="mono">${e.targets ? e.targets.pick_count : '—'} per side · max ${e.targets ? e.targets.sector_pick_cap : '—'} / sector</b></div>
          <div class="summary-line"><span>Event-risk rule</span><b class="mono">gap ±${e.targets ? e.targets.event_gap_pct : '—'}% or strength ≥ ${e.targets ? e.targets.event_strength : '—'}</b></div>
          <div class="summary-line"><span>Zone lookback / scan</span><b class="mono">${e.targets ? e.targets.lookback : '—'} candles / ${e.targets ? e.targets.ob_max_scan : '—'} bars</b></div>
          ${e.warning ? `<div class="rule-box event" style="margin-top:10px">${esc(e.warning)}</div>` : ''}`;
        const tp = $('#ovTopPaths');
        if (tp) tp.innerHTML = (d.top_paths || []).map((p) => `<div class="summary-line"><span class="mono" style="font-size:12.5px">${esc(p.path)}</span><b class="mono">${p.c}</b></div>`).join('') || '<span class="dim">No traffic recorded yet.</span>';
        const re = $('#ovRecentEvents');
        if (re) re.innerHTML = (d.recent_events || []).map((ev) => `<div style="display:flex;justify-content:space-between;gap:10px;padding:6px 0;border-top:1px solid var(--line-soft);font-size:12.5px">
          <span><span class="pill">${esc(ev.kind)}</span> <span class="mono">${esc(ev.path)}</span></span>
          <span class="dim" style="white-space:nowrap">${esc(fmt.ago(ev.created_at))}</span></div>`).join('');
      }).catch((err) => OB.toast(err.message, 'err'));
    }

    // ---------------- blog
    function resetBlogForm() {
      const f = $('#blogForm'); if (!f) return;
      f.reset(); $('#bId').value = '';
      const title = $('#blogFormTitle'); if (title) title.textContent = 'New article';
      const cancel = $('#blogCancel'); if (cancel) cancel.classList.add('hidden');
      const save = $('#blogSave'); if (save) save.textContent = 'Publish article';
    }
    function loadBlog() {
      aApi('/blog').then((d) => {
        const posts = d.posts || [];
        const box = $('#blogList'); if (!box) return;
        box.innerHTML = `<div class="table-wrap"><table class="tbl"><thead><tr><th>Title</th><th>Status</th><th>Published</th><th>Tags</th><th></th></tr></thead><tbody>` +
          (posts.map((p) => `<tr>
            <td><b>${esc(p.title)}</b><div class="dim mono" style="font-size:11.5px">/blog/${esc(p.slug)}</div></td>
            <td><span class="pill ${p.status === 'published' ? 'up' : 'warn'}">${esc(p.status)}</span></td>
            <td class="mono" style="font-size:12px">${esc(p.published_at)}</td>
            <td class="dim" style="font-size:12px">${esc(p.tags || '')}</td>
            <td style="white-space:nowrap">
              <a class="btn ghost xs" href="/blog/${esc(p.slug)}" target="_blank" rel="noopener">View</a>
              <button type="button" class="btn ghost xs" data-edit-blog="${p.id}">Edit</button>
              <button type="button" class="btn ghost xs" data-del-blog="${p.id}" style="color:var(--down)">Delete</button>
            </td></tr>`).join('') || '<tr><td colspan="5" class="empty">No articles yet — write the first one on the left.</td></tr>') +
          '</tbody></table></div>';
      }).catch((err) => OB.toast(err.message, 'err'));
    }
    const blogForm = $('#blogForm');
    if (blogForm) {
      blogForm.addEventListener('submit', (e) => {
        e.preventDefault();
        const id = ($('#bId').value || '').trim();
        const payload = {
          title: $('#bTitle').value, slug: $('#bSlug').value, excerpt: $('#bExcerpt').value, tags: $('#bTags').value,
          published_at: $('#bDate').value, status: $('#bStatus').value, body: $('#bBody').value,
        };
        if (!payload.title.trim()) { OB.toast('Title is required.', 'err'); return; }
        if (!payload.body.trim()) { OB.toast('Article body is required.', 'err'); return; }
        const btn = $('#blogSave'); btn.disabled = true; btn.textContent = 'Saving…';
        const req = id ? aApi('/blog/' + id, { method: 'PUT', body: payload }) : aApi('/blog', { method: 'POST', body: payload });
        req.then((r) => { OB.toast(id ? 'Article updated.' : 'Article published.', 'ok'); resetBlogForm(); loadBlog(); })
          .catch((err) => OB.toast(err.message, 'err')).finally(() => { btn.disabled = false; btn.textContent = id ? 'Save changes' : 'Publish article'; });
      });
      $('#blogCancel') && $('#blogCancel').addEventListener('click', resetBlogForm);
      const box = $('#blogList');
      box && box.addEventListener('click', (e) => {
        const ed = e.target.closest('[data-edit-blog]');
        if (ed) {
          aApi('/blog/' + ed.dataset.editBlog).then((r) => {
            const p = r.post;
            $('#bId').value = p.id; $('#bTitle').value = p.title; $('#bSlug').value = p.slug; $('#bExcerpt').value = p.excerpt;
            $('#bTags').value = p.tags || ''; $('#bDate').value = p.published_at; $('#bStatus').value = p.status; $('#bBody').value = p.body || '';
            const title = $('#blogFormTitle'); if (title) title.textContent = 'Edit article #' + p.id;
            const cancel = $('#blogCancel'); if (cancel) cancel.classList.remove('hidden');
            const save = $('#blogSave'); if (save) save.textContent = 'Save changes';
            blogForm.scrollIntoView({ behavior: 'smooth', block: 'start' });
          }).catch((err) => OB.toast(err.message, 'err'));
          return;
        }
        const del = e.target.closest('[data-del-blog]');
        if (del) {
          if (!confirm('Delete this article permanently?')) return;
          aApi('/blog/' + del.dataset.delBlog, { method: 'DELETE' }).then(() => { OB.toast('Article deleted.', 'ok'); if ($('#bId').value === del.dataset.delBlog) resetBlogForm(); loadBlog(); })
            .catch((err) => OB.toast(err.message, 'err'));
        }
      });
    }

    // ---------------- lessons
    function resetLessonForm() {
      const f = $('#vForm'); if (!f) return;
      f.reset(); $('#vId').value = '';
      const title = $('#vFormTitle'); if (title) title.textContent = 'New lesson';
      const cancel = $('#vCancel'); if (cancel) cancel.classList.add('hidden');
      const save = $('#vSave'); if (save) save.textContent = 'Add lesson';
    }
    function renderLessons(list) {
      const box = $('#vList'); if (!box) return;
      box.innerHTML = `<div class="table-wrap"><table class="tbl"><thead><tr><th>#</th><th>Title</th><th>Duration</th><th>Media</th><th></th></tr></thead><tbody>` +
        (list.map((v, i) => `<tr>
          <td class="mono dim">${pad2(i + 1)}</td>
          <td><b>${esc(v.title)}</b><div class="muted" style="font-size:12.5px">${esc(v.description || '')}</div></td>
          <td class="mono" style="font-size:12px">${esc(v.duration || '—')}</td>
          <td style="font-size:12px">${v.url ? `<span class="pill up">video</span> <span class="dim mono" style="font-size:11px;word-break:break-all">${esc(v.url.slice(0, 44))}${v.url.length > 44 ? '…' : ''}</span>` : '<span class="pill">notes only</span>'}</td>
          <td style="white-space:nowrap"><button type="button" class="btn ghost xs" data-edit-v="${v.id}">Edit</button><button type="button" class="btn ghost xs" data-del-v="${v.id}" style="color:var(--down)">Delete</button></td>
        </tr>`).join('') || '<tr><td colspan="5" class="empty">No lessons yet.</td></tr>') + '</tbody></table></div>';
    }
    function loadLessons() { aApi('/videos').then((d) => renderLessons(d.videos || [])).catch((err) => OB.toast(err.message, 'err')); }
    const vForm = $('#vForm');
    if (vForm) {
      vForm.addEventListener('submit', (e) => {
        e.preventDefault();
        const id = ($('#vId').value || '').trim();
        const payload = { title: $('#vTitle').value, description: $('#vDesc').value, duration: $('#vDuration').value, sort: $('#vSort').value || 0, url: $('#vUrl').value, notes: $('#vNotes').value };
        if (!payload.title.trim()) { OB.toast('Title is required.', 'err'); return; }
        const btn = $('#vSave'); btn.disabled = true;
        const req = id ? aApi('/videos/' + id, { method: 'PUT', body: payload }) : aApi('/videos', { method: 'POST', body: payload });
        req.then((r) => { renderLessons(r.videos || []); OB.toast(id ? 'Lesson updated.' : 'Lesson added.', 'ok'); resetLessonForm(); })
          .catch((err) => OB.toast(err.message, 'err')).finally(() => { btn.disabled = false; btn.textContent = id ? 'Save changes' : 'Add lesson'; });
      });
      $('#vCancel') && $('#vCancel').addEventListener('click', resetLessonForm);
      const box = $('#vList');
      box && box.addEventListener('click', (e) => {
        const ed = e.target.closest('[data-edit-v]');
        if (ed) {
          aApi('/videos').then((d) => {
            const v = (d.videos || []).find((x) => String(x.id) === ed.dataset.editV); if (!v) return;
            $('#vId').value = v.id; $('#vTitle').value = v.title; $('#vDesc').value = v.description || ''; $('#vDuration').value = v.duration || '';
            $('#vSort').value = v.sort; $('#vUrl').value = v.url || ''; $('#vNotes').value = v.notes || '';
            const title = $('#vFormTitle'); if (title) title.textContent = 'Edit lesson #' + v.id;
            const cancel = $('#vCancel'); if (cancel) cancel.classList.remove('hidden');
            const save = $('#vSave'); if (save) save.textContent = 'Save changes';
            vForm.scrollIntoView({ behavior: 'smooth', block: 'start' });
          }).catch((err) => OB.toast(err.message, 'err'));
          return;
        }
        const del = e.target.closest('[data-del-v]');
        if (del) {
          if (!confirm('Delete this lesson? Learner progress for it is removed too.')) return;
          aApi('/videos/' + del.dataset.delV, { method: 'DELETE' }).then(() => { OB.toast('Lesson deleted.', 'ok'); if ($('#vId').value === del.dataset.delV) resetLessonForm(); loadLessons(); })
            .catch((err) => OB.toast(err.message, 'err'));
        }
      });
    }

    // ---------------- community moderation
    function loadAdminCommunity() {
      aApi('/community').then((d) => {
        const posts = d.posts || [];
        const box = $('#adminPosts'); if (!box) return;
        box.innerHTML = posts.map((p) => `<div class="post ${p.hidden ? 'hidden-post' : ''}">
          <div class="p-head"><span class="av">${esc((p.author_name || 'T').split(/\s+/).slice(0, 2).map((w) => w[0]).join('').toUpperCase())}</span><b>${esc(p.author_name)}</b>
            ${p.hidden ? '<span class="pill warn">hidden</span>' : '<span class="pill up">visible</span>'}
            <span class="dim" style="font-size:12px">♥ ${p.likes} · 💬 ${p.comments}</span>
            <span class="time">${esc(p.ago)}</span></div>
          <div class="p-body">${esc(p.body)}</div>
          <div class="p-actions">
            <button type="button" data-hide-post="${p.id}" data-hidden="${p.hidden ? '1' : '0'}">${p.hidden ? 'Unhide' : 'Hide'}</button>
            <button type="button" data-admin-del-post="${p.id}" style="color:var(--down)">Delete</button>
          </div></div>`).join('') || '<div class="empty card">No community posts yet.</div>';
      }).catch((err) => OB.toast(err.message, 'err'));
    }
    const adminPosts = $('#adminPosts');
    if (adminPosts) {
      adminPosts.addEventListener('click', (e) => {
        const h = e.target.closest('[data-hide-post]');
        if (h) {
          h.disabled = true;
          aApi(`/posts/${h.dataset.hidePost}/hide`, { method: 'POST', body: { hidden: h.dataset.hidden !== '1' } })
            .then(() => { OB.toast('Post visibility updated.', 'ok'); loadAdminCommunity(); })
            .catch((err) => { h.disabled = false; OB.toast(err.message, 'err'); });
          return;
        }
        const d = e.target.closest('[data-admin-del-post]');
        if (d) {
          if (!confirm('Delete this community post permanently?')) return;
          aApi('/posts/' + d.dataset.adminDelPost, { method: 'DELETE' }).then(() => { OB.toast('Post deleted.', 'ok'); loadAdminCommunity(); }).catch((err) => OB.toast(err.message, 'err'));
        }
      });
    }

    const loaders = {
      overview: loadOverview, blog: loadBlog, lessons: loadLessons, community: loadAdminCommunity,
    };
    const first = (tabs.querySelector('button.active') || tabs.querySelector('button')).dataset.tab;
    showTab(first);
  }

  // ======================================================================
  if (page === 'home') initTerminal();
  if (page === 'journal') initJournal();
  if (page === 'learn') initLearn();
  if (page === 'community') initCommunity();
  if (page === 'settings') initSettings();
  if (page === 'admin') initAdmin();
  if (['home', 'journal', 'learn', 'community', 'settings', 'admin'].includes(page)) loadStatus();
})();
