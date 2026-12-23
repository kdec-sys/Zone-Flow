/* Stock sheet chart: lightweight-charts candlesticks + VWAP + a synced canvas
   overlay that paints order-block zones, setup levels and liquidity pools. */
(function () {
  const OB = (window.OB = window.OB || {});

  function cssVar(name, fallback) {
    const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return v || fallback;
  }
  function rgba(hex, a) {
    const h = (hex || '').replace('#', '');
    if (h.length === 3) {
      const r = parseInt(h[0] + h[0], 16), g = parseInt(h[1] + h[1], 16), b = parseInt(h[2] + h[2], 16);
      return `rgba(${r},${g},${b},${a})`;
    }
    if (h.length >= 6) {
      const r = parseInt(h.slice(0, 2), 16), g = parseInt(h.slice(2, 4), 16), b = parseInt(h.slice(4, 6), 16);
      return `rgba(${r},${g},${b},${a})`;
    }
    return hex;
  }
  function pad(n) { return String(n).padStart(2, '0'); }
  // Timestamps encode IST wall-clock time as UTC epoch seconds.
  function fmtTime(t) {
    const d = new Date((typeof t === 'number' ? t : (t && t.timestamp) || 0) * 1000);
    return pad(d.getUTCHours()) + ':' + pad(d.getUTCMinutes());
  }
  function fmtPrice(p) {
    return Number(p).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function paint(wrap, canvas, chart, series, detail) {
    const ctx = canvas.getContext('2d');
    const rect = wrap.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const W = Math.max(1, Math.round(rect.width)), H = Math.max(1, Math.round(rect.height));
    if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
      canvas.width = Math.round(W * dpr);
      canvas.height = Math.round(H * dpr);
    }
    canvas.style.width = W + 'px';
    canvas.style.height = H + 'px';
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);

    const ts = chart.timeScale();
    const plotW = ts.width() || W - 70;
    const up = cssVar('--up', '#16c784'), down = cssVar('--down', '#f05252'), accent = cssVar('--accent', '#38bdf8');
    const warn = cssVar('--warn', '#fb7185'), panel = cssVar('--panel', '#0e1722'), text = cssVar('--text', '#e8eef5');
    const H0 = H;

    // ---- order-block zones ------------------------------------------------
    const zones = detail.zones || [];
    const curIdx = detail.setup ? detail.setup.zone_index : null;
    zones.forEach((z, zi) => {
      const yHi = series.priceToCoordinate(z.hi);
      const yLo = series.priceToCoordinate(z.lo);
      if (yHi == null || yLo == null) return;
      let x1 = ts.timeToCoordinate(z.ob_time_ct);
      const xFormed = ts.timeToCoordinate(z.formed_at_ct);
      if (x1 == null && xFormed == null) return;
      if (x1 == null) x1 = xFormed - 26;
      if (x1 < -40 || x1 > plotW + 40) return;
      const isCur = z.current || zi === curIdx;
      const active = z.status === 'active';
      let x2;
      if (active) x2 = plotW - 1;
      else {
        const xb = z.broken_at_ct != null ? ts.timeToCoordinate(z.broken_at_ct) : null;
        x2 = xb != null ? xb : (xFormed != null ? xFormed : x1 + 24);
      }
      if (x2 == null) x2 = plotW - 1;
      if (x2 <= x1 + 1) return;
      const sideColor = z.side === 'bull' ? up : down;
      // Zones are candle bodies and can be only a few ticks tall; keep them
      // visible with a floor on the painted pixel height, centred on the body.
      const bodyTop = Math.min(yHi, yLo), bodyH = Math.abs(yLo - yHi);
      const hgt = Math.max(isCur && active ? 14 : 9, bodyH);
      const top = bodyTop + bodyH / 2 - hgt / 2;
      const left = Math.max(-10, x1), width = Math.min(plotW, x2) - left;
      if (width <= 0) return;

      ctx.save();
      // wick of the order-block candle (high-low) behind the body box
      if (z.wick_hi != null && z.wick_lo != null) {
        const ywHi = series.priceToCoordinate(z.wick_hi), ywLo = series.priceToCoordinate(z.wick_lo);
        if (ywHi != null && ywLo != null) {
          ctx.strokeStyle = rgba(sideColor, active ? 0.6 : 0.3);
          ctx.lineWidth = 1.2;
          ctx.setLineDash([]);
          ctx.beginPath();
          ctx.moveTo(x1 + 0.5, Math.min(ywHi, ywLo));
          ctx.lineTo(x1 + 0.5, Math.max(ywHi, ywLo));
          ctx.stroke();
        }
      }
      // body fill
      if (isCur && active) ctx.fillStyle = rgba(accent, 0.22);
      else if (active) ctx.fillStyle = rgba(sideColor, 0.15);
      else ctx.fillStyle = rgba(sideColor, 0.06);
      ctx.fillRect(left, top, width, hgt);
      // border
      if (isCur && active) {
        ctx.strokeStyle = accent;
        ctx.lineWidth = 1.5;
        ctx.setLineDash([]);
        ctx.shadowColor = rgba(accent, 0.55);
        ctx.shadowBlur = 8;
      } else if (active) {
        ctx.strokeStyle = rgba(sideColor, 0.7);
        ctx.lineWidth = 1;
        ctx.setLineDash([]);
      } else {
        ctx.strokeStyle = rgba(sideColor, 0.28);
        ctx.lineWidth = 1;
        ctx.setLineDash([3, 3]);
      }
      ctx.strokeRect(left + 0.5, top + 0.5, width - 1, hgt - 1);
      ctx.restore();

      // zone tag
      const tag = (isCur && active) ? 'ACTIVE OB' : (active ? (z.side === 'bull' ? 'BULL OB' : 'BEAR OB') : (z.side === 'bull' ? 'BULL OB · broken' : 'BEAR OB · broken'));
      if (isCur || hgt >= 14) {
        ctx.save();
        ctx.font = '700 9.5px Manrope, system-ui, sans-serif';
        const tw = ctx.measureText(tag).width;
        if (width > tw + 60 || isCur) {
          const inside = hgt >= 14;
          const lx = left + 5, ly = inside ? top + 1 : top - 15;
          ctx.fillStyle = rgba(panel, 0.9);
          ctx.strokeStyle = rgba(isCur && active ? accent : sideColor, 0.45);
          ctx.lineWidth = 1;
          roundRect(ctx, lx - 3, ly - 1, tw + 8, 14, 3);
          ctx.fill(); ctx.stroke();
          ctx.fillStyle = (isCur && active) ? accent : rgba(sideColor, active ? 0.95 : 0.65);
          ctx.textBaseline = 'top';
          ctx.textAlign = 'left';
          ctx.fillText(tag, lx + 1, ly + 1.5);
        }
        ctx.restore();
      }

      // touch markers on the zone (small dots on right edge)
      if (active && isCur && z.touches > 0) {
        ctx.save();
        ctx.fillStyle = rgba(text, 0.7);
        for (let i = 0; i < Math.min(z.touches, 6); i++) {
          ctx.beginPath();
          ctx.arc(Math.min(plotW - 4, Math.max(left + 6, x1 + 8 + i * 7)), top + hgt + 6, 1.6, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      }
    });

    // ---- setup levels ------------------------------------------------------
    const st = detail.setup;
    if (st && detail.show_levels) {
      const levels = [];
      levels.push({ price: st.z, label: 'Z', color: accent, width: 1.8, dash: [], solid: true, below: false });
      levels.push({ price: st.stop, label: st.stop_label, color: down, width: 1.3, dash: [5, 4], below: true });
      levels.push({ price: st.t2, label: st.t2_label, color: up, width: 1.2, dash: [5, 4], alpha: 0.75, below: false });
      levels.push({ price: st.t1, label: st.t1_label, color: up, width: 1.3, dash: [5, 4], below: false });
      (st.liquidity || []).forEach((a) => levels.push({ price: a.price, label: a.label, color: warn, width: 1, dash: [2, 4], alpha: 0.8, below: true }));

      const placed = [];
      levels.forEach((lv) => {
        const y = series.priceToCoordinate(lv.price);
        if (y == null) return;
        ctx.save();
        ctx.globalAlpha = lv.alpha == null ? 1 : lv.alpha;
        ctx.strokeStyle = lv.color;
        ctx.lineWidth = lv.width;
        ctx.setLineDash(lv.dash || []);
        ctx.beginPath();
        ctx.moveTo(0, Math.round(y) + 0.5);
        ctx.lineTo(plotW, Math.round(y) + 0.5);
        ctx.stroke();
        ctx.restore();
        placed.push(Object.assign({ y }, lv));
      });

      // Label chips on the right edge, stacked to avoid overlaps.
      placed.sort((a, b) => a.y - b.y);
      let prevBottom = -999;
      const font = '700 10px Manrope, system-ui, sans-serif';
      placed.forEach((lv) => {
        const label = lv.label + ' · ' + fmtPrice(lv.price);
        ctx.font = font;
        const tw = ctx.measureText(label).width;
        const bw = tw + 12, bh = 16;
        let by = lv.below ? lv.y + 4 : lv.y - bh - 4;
        if (by < prevBottom + 2) by = prevBottom + 2;
        if (by + bh > H0 - 2) by = H0 - 2 - bh;
        if (by < 2) by = 2;
        prevBottom = by + bh;
        const bx = Math.max(4, plotW - bw - 6);
        ctx.save();
        ctx.fillStyle = rgba(panel, 0.94);
        ctx.strokeStyle = rgba(lv.color, 0.75);
        ctx.lineWidth = 1;
        roundRect(ctx, bx, by, bw, bh, 4);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = lv.color;
        ctx.textBaseline = 'middle';
        ctx.textAlign = 'left';
        ctx.fillText(label, bx + 6, by + bh / 2 + 0.5);
        // connector from label to line
        if (Math.abs((by + bh / 2) - lv.y) > 3) {
          ctx.strokeStyle = rgba(lv.color, 0.5);
          ctx.beginPath();
          ctx.moveTo(bx, by + bh / 2);
          ctx.lineTo(bx - 8, lv.y);
          ctx.stroke();
          ctx.beginPath();
          ctx.arc(plotW - 2, lv.y, 2, 0, Math.PI * 2);
          ctx.fillStyle = lv.color;
          ctx.fill();
        }
        ctx.restore();
      });
    }

    // ---- small status badge (top-left) when levels are suppressed ----------
    let badge = '';
    if (detail.event_risk) badge = 'EVENT RISK · no levels';
    else if (detail.side && !detail.in_board && detail.minute_idx >= 5) badge = 'NOT ON TOP-20 BOARD · levels hidden';
    if (badge) {
      ctx.save();
      ctx.font = '700 10px Manrope, system-ui, sans-serif';
      const tw = ctx.measureText(badge).width;
      ctx.fillStyle = rgba(detail.event_risk ? warn : cssVar('--muted', '#8ea1b5'), 0.16);
      ctx.strokeStyle = rgba(detail.event_risk ? warn : cssVar('--muted', '#8ea1b5'), 0.4);
      roundRect(ctx, 8, 8, tw + 14, 20, 6);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = detail.event_risk ? warn : cssVar('--muted', '#8ea1b5');
      ctx.textBaseline = 'middle';
      ctx.fillText(badge, 15, 18.5);
      ctx.restore();
    }
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r);
    ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.closePath();
  }

  OB.Chart = {
    render(wrap, detail) {
      if (!wrap) return null;
      if (wrap.__handle) {
        try { wrap.__handle.dispose(); } catch (e) { /* ignore */ }
        wrap.__handle = null;
      }
      wrap.innerHTML = '';
      const candles = detail.candles5 || [];
      if (!candles.length) {
        const d = document.createElement('div');
        d.className = 'chart-empty';
        d.textContent = 'No finished 5-minute candles yet — the first one closes at 09:20 IST.';
        wrap.appendChild(d);
        return null;
      }
      if (!window.LightweightCharts) {
        const d = document.createElement('div');
        d.className = 'chart-empty';
        d.textContent = 'Chart library did not load.';
        wrap.appendChild(d);
        return null;
      }
      const lwEl = document.createElement('div');
      lwEl.className = 'lw-chart';
      wrap.appendChild(lwEl);
      const canvas = document.createElement('canvas');
      canvas.className = 'zone-layer';
      wrap.appendChild(canvas);

      const up = cssVar('--up', '#16c784'), down = cssVar('--down', '#f05252');
      const line = cssVar('--line', '#1d2b3a'), lineSoft = cssVar('--line-soft', '#152130');
      const muted = cssVar('--muted', '#8ea1b5'), blue = cssVar('--blue', '#5b9dff');
      const accent = cssVar('--accent', '#38bdf8');

      const chart = LightweightCharts.createChart(lwEl, {
        autoSize: true,
        layout: {
          background: { type: 'solid', color: 'transparent' },
          attributionLogo: false,
          textColor: muted,
          fontFamily: "Manrope, system-ui, -apple-system, 'Segoe UI', sans-serif",
          fontSize: 11,
        },
        grid: { vertLines: { color: lineSoft }, horzLines: { color: lineSoft } },
        rightPriceScale: { borderColor: line, minimumWidth: 68, scaleMargins: { top: 0.1, bottom: 0.08 } },
        timeScale: {
          borderColor: line, timeVisible: true, secondsVisible: false, rightOffset: 3, barSpacing: 8,
          minBarSpacing: 2, tickMarkFormatter: (t) => fmtTime(t),
        },
        crosshair: {
          mode: LightweightCharts.CrosshairMode.Normal,
          vertLine: { color: rgba(muted, 0.45), width: 1, style: LightweightCharts.LineStyle.Dashed, labelBackgroundColor: cssVar('--panel-3', '#172434') },
          horzLine: { color: rgba(muted, 0.45), width: 1, style: LightweightCharts.LineStyle.Dashed, labelBackgroundColor: cssVar('--panel-3', '#172434') },
        },
        localization: { timeFormatter: (t) => fmtTime(t), priceFormatter: (p) => fmtPrice(p) },
        handleScroll: { mouseWheel: true, pressedMouseMove: true },
        handleScale: { mouseWheel: true, pinch: true, axisPressedMouseMove: true },
      });

      const series = chart.addCandlestickSeries({
        upColor: up, downColor: down, borderVisible: false, wickUpColor: up, wickDownColor: down,
        priceLineVisible: true, priceLineColor: rgba(muted, 0.5), priceLineStyle: LightweightCharts.LineStyle.Dotted,
        lastValueVisible: true,
        priceFormat: { type: 'price', precision: 2, minMove: 0.05 },
      });
      series.setData(candles.map((c) => ({ time: c.time, open: c.open, high: c.high, low: c.low, close: c.close })));

      const vwap = detail.vwap_line || [];
      if (vwap.length) {
        const lineSeries = chart.addLineSeries({
          color: blue, lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
          lineStyle: LightweightCharts.LineStyle.Solid, priceFormat: { type: 'price', precision: 2, minMove: 0.05 },
        });
        lineSeries.setData(vwap.map((v) => ({ time: v.time, value: v.value })));
      }

      chart.timeScale().fitContent();

      let raf = 0;
      const draw = () => {
        raf = 0;
        if (!wrap.isConnected) return;
        try { paint(wrap, canvas, chart, series, detail); } catch (e) { /* chart may be mid-teardown */ }
      };
      const schedule = () => { if (!raf) raf = requestAnimationFrame(draw); };

      const onRange = () => schedule();
      chart.timeScale().subscribeVisibleLogicalRangeChange(onRange);
      const ro = new ResizeObserver(() => schedule());
      ro.observe(wrap);
      window.addEventListener('resize', schedule);
      // initial paints (one after layout, one safety)
      schedule();
      setTimeout(schedule, 60);

      const handle = {
        detail,
        redraw: schedule,
        dispose() {
          try { ro.disconnect(); } catch (e) { /* ignore */ }
          window.removeEventListener('resize', schedule);
          try { chart.timeScale().unsubscribeVisibleLogicalRangeChange(onRange); } catch (e) { /* ignore */ }
          try { chart.remove(); } catch (e) { /* ignore */ }
          if (raf) cancelAnimationFrame(raf);
        },
      };
      wrap.__handle = handle;
      return handle;
    },
  };
})();
