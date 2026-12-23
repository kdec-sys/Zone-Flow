/* Site-wide behaviour: live news desk refresh (home + /news pages).
 *
 * News headlines come from /api/news and are generated mechanically by the
 * ZONEFLOW engine. When the configured feed is the built-in simulator the
 * payload is flagged `simulated` and each card is labelled accordingly.
 */
(function () {
  const OB = window.OB;
  const esc = OB.esc;

  function pillClass(sev) {
    return sev === 'up' ? 'up' : (sev === 'down' ? 'down' : (sev === 'warn' ? 'warn' : 'accent'));
  }

  function renderItem(n) {
    const syms = (n.symbols || []).map((s) => `<a class="sym-chip" href="/app" title="Open in the terminal">${esc(s)}</a>`).join('');
    const meta = [];
    meta.push(`<span class="pill ${pillClass(n.severity)}">${esc(n.category)}</span>`);
    meta.push(`<span class="n-time mono">${esc(n.time_label || '')}</span>`);
    if (syms) meta.push(`<span class="n-syms">${syms}</span>`);
    if (n.simulated) meta.push('<span class="n-sim" title="Generated mechanically from the built-in simulator, not real-world news">simulated</span>');
    const foot = esc(n.source || '') + (n.sector ? ' · ' + esc(n.sector) + ' sector' : '') + (n.as_of ? ' · ' + esc(n.as_of) : '');
    return `<article class="news-item sev-${esc(n.severity || 'info')}" data-news-id="${esc(n.id)}">
      <div class="n-meta">${meta.join('')}</div>
      <h3>${esc(n.headline || '')}</h3>
      <p>${esc(n.body || '')}</p>
      <div class="n-foot">${foot}</div>
    </article>`;
  }

  function initNews() {
    const lists = [document.getElementById('newsList'), document.getElementById('homeNewsList')].filter(Boolean);
    if (!lists.length) return;
    let lastTop = null;
    let es = null;

    function apply(data) {
      const items = (data && data.items) || [];
      const metaText = (data.provider === 'mock' || data.simulated ? 'Simulated feed' : 'Live feed') +
        ' · ' + (data.count != null ? data.count : items.length) + ' headlines' +
        (data.updated_label ? ' · updated ' + data.updated_label : '');
      OB.$$('[data-news-meta]').forEach((el) => { el.textContent = metaText; });
      if (data.disclaimer) OB.$$('[data-news-disclaimer]').forEach((el) => { el.textContent = data.disclaimer; });
      const top = items.length ? String(items[0].id) + '|' + (data.updated_at || '') : '';
      if (top === lastTop) return;
      lastTop = top;
      lists.forEach((list) => {
        const limit = Math.max(1, parseInt(list.dataset.limit, 10) || items.length);
        const slice = items.slice(0, limit);
        list.innerHTML = slice.length
          ? slice.map(renderItem).join('')
          : '<div class="empty"><strong>The desk is warming up</strong>Fresh headlines appear as soon as the engine completes its next pass.</div>';
      });
    }

    function refresh() {
      if (document.hidden) return;
      if (!window.fetch) return;
      OB.api('/api/news').then(apply).catch(() => {});
    }

    refresh();
    setInterval(refresh, 20000);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });

    // React to scheduler news broadcasts straight away when SSE is available.
    if (window.EventSource) {
      try {
        es = new EventSource('/api/stream');
        es.onmessage = (ev) => {
          let msg = null;
          try { msg = JSON.parse(ev.data); } catch (e) { return; }
          if (msg && msg.type === 'news') refresh();
        };
        es.onerror = () => { /* polling keeps the page fresh if SSE drops */ };
      } catch (e) { /* ignore */ }
    }
  }

  if (document.body.dataset.page === 'home' || document.body.dataset.page === 'news') initNews();
})();
