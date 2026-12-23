/* Shared browser helpers: JSON fetch with CSRF, toasts, theme, formatting. */
(function () {
  const OB = (window.OB = window.OB || {});
  OB.$ = (sel, root) => (root || document).querySelector(sel);
  OB.$$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  OB.esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  OB.cookie = (name) => {
    const m = document.cookie.match(new RegExp('(?:^|; )' + name.replace(/[.$?*|{}()[\]\\/+^]/g, '\\$&') + '=([^;]*)'));
    return m ? decodeURIComponent(m[1]) : '';
  };

  OB.api = async (url, opts = {}) => {
    const o = Object.assign({ credentials: 'same-origin' }, opts);
    o.headers = Object.assign({ Accept: 'application/json' }, o.headers || {});
    if (o.body && typeof o.body !== 'string') {
      o.headers['Content-Type'] = 'application/json';
      o.body = JSON.stringify(o.body);
    }
    if (o.method && o.method.toUpperCase() !== 'GET') {
      o.headers['X-CSRF-Token'] = OB.cookie('ob_csrf');
    }
    const res = await fetch(url, o);
    let data = null;
    try { data = await res.json(); } catch (e) { /* non-JSON */ }
    if (!res.ok) {
      const err = new Error((data && (data.detail || data.message)) || 'Request failed (' + res.status + ')');
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  };

  OB.toast = (msg, kind = '') => {
    const box = document.getElementById('toasts');
    if (!box) return;
    const el = document.createElement('div');
    el.className = 'toast ' + kind;
    el.textContent = msg;
    box.appendChild(el);
    setTimeout(() => {
      el.style.opacity = '0';
      el.style.transform = 'translateY(6px)';
      el.style.transition = '.25s';
      setTimeout(() => el.remove(), 260);
    }, 3200);
  };

  OB.theme = () => document.documentElement.getAttribute('data-theme') || 'dark';
  OB.setTheme = (t) => {
    const next = t === 'light' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    try { localStorage.setItem('ob-theme', next); } catch (e) { /* ignore */ }
    document.cookie = 'ob_theme=' + encodeURIComponent(next) + '; path=/; max-age=31536000; samesite=lax';
    try { window.dispatchEvent(new CustomEvent('ob:theme', { detail: next })); } catch (e) { /* ignore */ }
  };
  OB.toggleTheme = () => OB.setTheme(OB.theme() === 'dark' ? 'light' : 'dark');

  OB.fmt = {
    price: (n) => (n == null || isNaN(n) ? '—' : Number(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })),
    num: (n, d = 2) => (n == null || isNaN(n) ? '—' : Number(n).toFixed(d)),
    pct: (n) => (n == null || isNaN(n) ? '—' : (Number(n) > 0 ? '+' : '') + Number(n).toFixed(2) + '%'),
    inr: (n) => (Number(n) < 0 ? '-₹' : '₹') + Math.abs(Math.round(Number(n) || 0)).toLocaleString('en-IN'),
    compact: (n) => {
      const a = Math.abs(Number(n) || 0);
      if (a >= 1e7) return (n / 1e7).toFixed(2) + ' Cr';
      if (a >= 1e5) return (n / 1e5).toFixed(2) + ' L';
      if (a >= 1e3) return (n / 1e3).toFixed(1) + 'k';
      return String(Math.round(n));
    },
    ago: (iso) => {
      if (!iso) return '';
      const d = new Date(iso);
      const s = Math.max(0, (Date.now() - d.getTime()) / 1000);
      if (s < 60) return 'just now';
      if (s < 3600) return Math.floor(s / 60) + 'm ago';
      if (s < 86400) return Math.floor(s / 3600) + 'h ago';
      if (s < 86400 * 30) return Math.floor(s / 86400) + 'd ago';
      return d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
    },
    date: (iso) => {
      if (!iso) return '';
      const d = new Date(iso);
      return d.toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false });
    },
  };

  document.addEventListener('click', (e) => {
    const t = e.target.closest('[data-theme-toggle]');
    if (t) { e.preventDefault(); OB.toggleTheme(); }
  });
})();
