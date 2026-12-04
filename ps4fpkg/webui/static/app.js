/* PS4 FPKG Catalog — app window logic. Plain JS, no build step, no dependencies. */
'use strict';

(() => {
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  // ── access token (handed over in the URL fragment, never sent to a server) ──
  let token = sessionStorage.getItem('ps4fpkg.token') || '';
  const fromHash = location.hash.match(/t=([\w-]+)/);
  if (fromHash) {
    token = fromHash[1];
    sessionStorage.setItem('ps4fpkg.token', token);
    history.replaceState(null, '', location.pathname);
  }
  if (!token) {
    $('#locked').hidden = false;
    return;
  }

  // ── helpers ────────────────────────────────────────────────────────────────
  const PAGE = 60;
  const FORMATS = [['curl', 'curl'], ['aria2c', 'aria2'], ['wget', 'wget'], ['powershell', 'PowerShell']];
  const ICON = {
    check: '<svg class="i" viewBox="0 0 24 24"><path d="m5 12 5 5 9-10"/></svg>',
    copy: '<svg class="i" viewBox="0 0 24 24"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg>',
    down: '<svg class="i" viewBox="0 0 24 24"><path d="M12 3v12m0 0-4-4m4 4 4-4"/><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/></svg>',
    ext: '<svg class="i" viewBox="0 0 24 24"><path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>',
    err: '<svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/></svg>',
    search: '<svg class="i big-icon" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
    box: '<svg class="i big-icon" viewBox="0 0 24 24"><path d="M21 8 12 3 3 8l9 5 9-5z"/><path d="M3 8v8l9 5 9-5V8M12 13v8"/></svg>',
  };

  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function fmtSize(bytes) {
    bytes = Number(bytes) || 0;
    if (!bytes) return '?';
    const units = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
    let i = 0;
    while (bytes >= 1024 && i < units.length - 1) { bytes /= 1024; i++; }
    const digits = i >= 3 ? 2 : i === 2 ? 1 : i === 1 ? 2 : 0;
    return `${bytes.toFixed(digits)} ${units[i]}`;
  }

  function hashHue(text) {
    let h = 0;
    for (const ch of String(text)) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
    return h % 360;
  }

  function initials(title) {
    const words = String(title).replace(/[^\p{L}\p{N} ]/gu, ' ').split(/\s+/).filter(Boolean);
    const skip = new Set(['the', 'of', 'a', 'an', 'and']);
    const picked = words.filter((w) => !skip.has(w.toLowerCase())).slice(0, 2);
    return (picked.length ? picked : words.slice(0, 2)).map((w) => w[0].toUpperCase()).join('') || '?';
  }

  function placeholder(el, title) {
    const h = hashHue(title);
    el.style.background = `linear-gradient(135deg, hsl(${h} 62% 42%), hsl(${(h + 48) % 360} 58% 26%))`;
    el.textContent = initials(title);
  }

  const prefs = {
    get(key, fallback) { try { return JSON.parse(localStorage.getItem(`ps4fpkg.${key}`)) ?? fallback; } catch { return fallback; } },
    set(key, value) { localStorage.setItem(`ps4fpkg.${key}`, JSON.stringify(value)); },
  };

  async function api(path, { method = 'GET', body } = {}) {
    const init = { method, headers: { 'X-Token': token } };
    if (body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body);
    }
    let res;
    try {
      res = await fetch(path, init);
    } catch {
      throw new Error('The app has stopped. Start ps4fpkg again.');
    }
    let data = {};
    try { data = await res.json(); } catch { /* empty body */ }
    if (!res.ok || data.ok === false) {
      const error = new Error(data.error || `Request failed (HTTP ${res.status})`);
      error.status = res.status;
      throw error;
    }
    return data;
  }

  function toast(message, { error = false, ms = 3200 } = {}) {
    const el = document.createElement('div');
    el.className = `toast${error ? ' err' : ''}`;
    el.innerHTML = `${error ? ICON.err : ICON.check}<span>${esc(message)}</span>`;
    $('#toasts').append(el);
    setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 220); }, error ? ms + 2500 : ms);
  }

  function flash(button, text = 'Done') {
    if (!button) return;
    const original = button.innerHTML;
    button.classList.add('done');
    button.innerHTML = `${ICON.check}${esc(text)}`;
    setTimeout(() => { button.classList.remove('done'); button.innerHTML = original; }, 1300);
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      try { return (await api('/api/copy', { method: 'POST', body: { text } })).ok; } catch { return false; }
    }
  }

  // ── state ──────────────────────────────────────────────────────────────────
  const S = {
    app: null,              // /api/state
    q: '',
    region: '',
    letter: '',
    sort: prefs.get('sort', 'relevance'),
    view: prefs.get('view', 'grid'),
    fmt: prefs.get('fmt', 'curl'),
    enterAction: prefs.get('enterAction', 'copy'),
    rows: [],
    total: 0,
    loading: false,
    done: false,
    seq: 0,
    active: -1,
    detailId: null,
    game: null,
    selected: new Map(),
    anchor: -1,
  };

  const grid = $('#grid');
  const search = $('#q');

  // ── app state / chrome ─────────────────────────────────────────────────────
  async function refreshState() {
    try {
      S.app = await api('/api/state');
    } catch (e) {
      return;
    }
    const a = S.app;
    $('#brandStats').textContent = a.games
      ? `${a.games.toLocaleString()} games · ${a.size_h}`
      : 'Catalog not built yet';

    const cookie = $('#cookieChip');
    cookie.classList.toggle('ok', a.cookie.logged_in);
    cookie.classList.toggle('bad', !a.cookie.logged_in);
    cookie.title = a.cookie.logged_in ? 'archive.org cookie saved' : 'No archive.org cookie — click to add';
    $('#banner').hidden = a.cookie.logged_in || !a.games;

    const jd = $('#jdChip');
    jd.classList.toggle('ok', a.managers.jdownloader);
    jd.classList.toggle('bad', false);
    jd.title = a.managers.jdownloader ? 'JDownloader is running — links can be sent straight to it' : 'JDownloader is not running';

    $('#selJd').disabled = !a.managers.jdownloader;
    $('#selJd').title = a.managers.jdownloader ? '' : 'Start JDownloader 2 first';
    $('#selFdm').hidden = !a.managers.fdm;

    renderRegions();
    renderLetters();
    renderSettings();
    if (ob.open) renderOnboarding();
    if (S.game) renderDetailActions();
  }

  function renderRegions() {
    const seg = $('#regionSeg');
    const regions = ['', ...(S.app?.regions || [])];
    const key = regions.join(',');
    if (seg.dataset.key !== key) {
      seg.dataset.key = key;
      seg.innerHTML = regions.map((r) => `<button role="radio" data-region="${esc(r)}">${r ? esc(r) : 'All regions'}</button>`).join('');
    }
    $$('button', seg).forEach((b) => {
      const on = b.dataset.region === S.region;
      b.classList.toggle('on', on);
      b.setAttribute('aria-checked', on);
    });
  }

  function renderLetters() {
    const wrap = $('#letters');
    const have = new Set(S.app?.letters || []);
    if (!wrap.childElementCount) {
      wrap.innerHTML = 'abcdefghijklmnopqrstuvwxyz'.split('').map((l) => `<button data-letter="${l}" title="Only ${l.toUpperCase()}">${l}</button>`).join('');
    }
    $$('button', wrap).forEach((b) => {
      b.disabled = have.size > 0 && !have.has(b.dataset.letter);
      b.classList.toggle('on', b.dataset.letter === S.letter);
    });
  }

  // ── searching ──────────────────────────────────────────────────────────────
  function resultsTitle() {
    if (S.q) return `Results for “${S.q}”`;
    if (S.letter) return `Games starting with ${S.letter.toUpperCase()}`;
    return 'All games';
  }

  async function runSearch({ keepActive = false } = {}) {
    const seq = ++S.seq;
    S.rows = [];
    S.total = 0;
    S.done = false;
    S.loading = false;
    if (!keepActive) S.active = -1;
    grid.innerHTML = '';
    $('#empty').hidden = true;
    $('#resultsTitle').textContent = resultsTitle();
    $('#resultsCount').textContent = '';
    showSkeleton();
    await loadMore(seq);
    if (seq === S.seq && S.rows.length && S.active < 0) setActive(0, { scroll: false, open: false });
  }

  function showSkeleton() {
    if (S.view !== 'grid') return;
    grid.innerHTML = Array.from({ length: 12 }, () => '<div class="card skeleton"><div class="cover"></div><div class="card-title"></div></div>').join('');
  }

  async function loadMore(seq = S.seq) {
    if (S.loading || S.done) return;
    S.loading = true;
    const params = new URLSearchParams({ q: S.q, region: S.region, letter: S.letter, sort: S.sort, offset: S.rows.length, limit: PAGE });
    let data;
    try {
      data = await api(`/api/search?${params}`);
    } catch (e) {
      if (seq === S.seq) { S.loading = false; toast(e.message, { error: true }); }
      return;
    }
    if (seq !== S.seq) return;
    if (!S.rows.length) grid.innerHTML = '';
    const start = S.rows.length;
    S.rows.push(...data.rows);
    S.total = data.total;
    S.done = S.rows.length >= data.total || data.rows.length < PAGE;
    S.loading = false;
    const frag = document.createDocumentFragment();
    data.rows.forEach((row, k) => frag.append(cardEl(row, start + k)));
    grid.append(frag);
    $('#resultsCount').textContent = S.total ? `${S.total.toLocaleString()} game${S.total === 1 ? '' : 's'}` : '';
    renderEmpty();
    // Keep filling until the viewport is covered.
    requestAnimationFrame(() => { if (!S.done && isSentinelVisible()) loadMore(seq); });
  }

  function isSentinelVisible() {
    const r = $('#sentinel').getBoundingClientRect();
    return r.top < window.innerHeight + 600;
  }

  function renderEmpty() {
    const empty = $('#empty');
    if (S.rows.length) { empty.hidden = true; return; }
    empty.hidden = false;
    if (S.app && !S.app.games) {
      empty.innerHTML = `<div>${ICON.box}<h2>Build your catalog</h2>
        <p>The app reads archive.org's public file lists once (about a minute) and then searches offline, instantly.</p>
        <button class="btn btn-primary" id="emptyBuild">Build catalog now</button></div>`;
      $('#emptyBuild').onclick = () => { openSettings('catalog'); startBuild(false); };
    } else {
      const filters = S.region || S.letter;
      empty.innerHTML = `<div>${ICON.search}<h2>No games match${S.q ? ` “${esc(S.q)}”` : ''}</h2>
        <p>Try fewer words or a different spelling${filters ? ', or clear the region/letter filter' : ''}. Short names work best — “spider” finds Marvel’s Spider-Man.</p>
        ${filters ? '<button class="btn" id="emptyClear">Clear filters</button>' : ''}</div>`;
      const btn = $('#emptyClear');
      if (btn) btn.onclick = () => { S.region = ''; S.letter = ''; renderRegions(); renderLetters(); runSearch(); };
    }
  }

  function cardEl(row, index) {
    const el = document.createElement('div');
    el.className = 'card';
    el.setAttribute('role', 'option');
    el.tabIndex = -1;
    el.dataset.index = index;
    el.dataset.id = row.id;
    if (S.selected.has(row.id)) el.classList.add('selected');
    const jd = S.app?.managers?.jdownloader;
    const primary = jd
      ? `<button data-act="jdownloader" title="Send to JDownloader">${ICON.down}JDownloader</button><button class="alt" data-act="copy" title="Copy link">${ICON.copy}</button>`
      : `<button data-act="copy" title="Copy link">${ICON.copy}Copy link</button>`;
    el.innerHTML = `
      <div class="cover">
        <div class="ph"></div>
        ${row.region ? `<span class="badge">${esc(row.region)}</span>` : ''}
        <span class="check" data-act="select" title="Select (Space)">${ICON.check}</span>
        <div class="quick">${primary}</div>
      </div>
      <div class="card-title" title="${esc(row.title)}">${esc(row.title)}</div>
      <div class="card-meta"><span>${esc(row.size_h)}</span>${row.version ? `<span>·</span><span>v${esc(row.version)}</span>` : ''}${S.view === 'list' && row.region ? `<span class="pill">${esc(row.region)}</span>` : ''}</div>`;
    placeholder($('.ph', el), row.title);
    if (row.has_cover) {
      const img = new Image();
      img.alt = '';
      img.loading = 'lazy';
      img.decoding = 'async';
      img.onload = () => img.classList.add('loaded');
      img.onerror = () => img.remove();
      img.src = `/cover/${encodeURIComponent(row.title_id)}?size=thumb`;
      $('.cover', el).insertBefore(img, $('.badge', el) || $('.check', el));
    }
    if (index === S.active) el.classList.add('active');
    return el;
  }

  const cardAt = (i) => grid.querySelector(`.card[data-index="${i}"]`);

  function setActive(i, { scroll = true, open = true } = {}) {
    if (i < 0 || i >= S.rows.length) return;
    cardAt(S.active)?.classList.remove('active');
    S.active = i;
    const el = cardAt(i);
    el?.classList.add('active');
    if (scroll && el) el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    if (open && !$('#detail').hidden) openDetailSoon(S.rows[i]);
  }

  let detailTimer = 0;
  function openDetailSoon(row) {
    clearTimeout(detailTimer);
    detailTimer = setTimeout(() => openDetail(row), 120);
  }

  // ── selection ──────────────────────────────────────────────────────────────
  function toggleSelect(i, force) {
    const row = S.rows[i];
    if (!row) return;
    const on = force ?? !S.selected.has(row.id);
    if (on) S.selected.set(row.id, row); else S.selected.delete(row.id);
    cardAt(i)?.classList.toggle('selected', on);
    renderSelbar();
  }

  function selectRange(a, b) {
    const [lo, hi] = a < b ? [a, b] : [b, a];
    for (let i = lo; i <= hi; i++) toggleSelect(i, true);
  }

  function clearSelection() {
    S.selected.clear();
    $$('.card.selected', grid).forEach((c) => c.classList.remove('selected'));
    renderSelbar();
  }

  function renderSelbar() {
    const n = S.selected.size;
    $('#selbar').hidden = n === 0;
    grid.classList.toggle('selecting', n > 0);
    $('#selCount').textContent = n;
    const bytes = Array.from(S.selected.values()).reduce((t, r) => t + (Number(r.size) || 0), 0);
    $('#selSize').textContent = fmtSize(bytes);
  }

  // ── actions ────────────────────────────────────────────────────────────────
  async function act(kind, rows, button, { skipCookieCheck = false } = {}) {
    rows = rows.filter(Boolean);
    if (!rows.length) return;
    if (kind !== 'open' && !skipCookieCheck && S.app && !S.app.cookie.logged_in && !S.cookieWaived) {
      askForCookie(() => act(kind, rows, button, { skipCookieCheck: true }));
      return;
    }
    if (kind === 'copy') {
      const ok = await copyText(rows.map((r) => r.download_url).join('\n'));
      if (ok) {
        flash(button, 'Copied');
        toast(rows.length === 1 ? `Link copied — ${rows[0].title}` : `${rows.length} links copied`);
      } else {
        toast("Couldn't reach the clipboard", { error: true });
      }
      return;
    }
    if (kind === 'jdownloader' || kind === 'fdm') {
      try {
        const res = await api('/api/send', { method: 'POST', body: { ids: rows.map((r) => r.id), target: kind } });
        flash(button, 'Sent');
        toast(res.message);
      } catch (e) {
        toast(e.message, { error: true, ms: 5000 });
        refreshState();
      }
      return;
    }
    if (kind === 'open') {
      api('/api/open', { method: 'POST', body: { url: rows[0].page_url } }).catch((e) => toast(e.message, { error: true }));
    }
  }

  function enterAction(row, shift = false) {
    if (!row) return;
    if (shift) return act('jdownloader', [row]);
    let kind = S.enterAction;
    if (kind === 'jdownloader' && !S.app?.managers?.jdownloader) kind = 'copy';
    if (kind === 'fdm' && !S.app?.managers?.fdm) kind = 'copy';
    act(kind, [row]);
  }

  // ── detail panel ───────────────────────────────────────────────────────────
  async function openDetail(row) {
    if (!row) return;
    S.detailId = row.id;
    const panel = $('#detail');
    panel.hidden = false;
    $('#dTitle').textContent = row.title;
    let data;
    try {
      data = await api(`/api/game?id=${encodeURIComponent(row.id)}`);
    } catch (e) {
      toast(e.message, { error: true });
      return;
    }
    if (S.detailId !== row.id) return;
    S.game = data.game;
    renderDetail();
  }

  function renderDetail() {
    const g = S.game;
    if (!g) return;
    $('#dTitle').textContent = g.title;
    const cover = $('#dCover');
    cover.innerHTML = '<div class="ph"></div>';
    placeholder($('.ph', cover), g.title);
    const backdrop = $('#dBackdrop');
    backdrop.style.backgroundImage = '';
    if (g.has_cover) {
      const img = new Image();
      img.alt = '';
      img.onload = () => { cover.append(img); };
      img.src = `/cover/${encodeURIComponent(g.title_id)}?size=full`;
      backdrop.style.backgroundImage = `url("/cover/${encodeURIComponent(g.title_id)}?size=thumb")`;
    } else {
      backdrop.style.background = $('.ph', cover).style.background;
    }
    const tags = [];
    if (g.region) tags.push(`<span class="tag accent">${esc(g.region)}</span>`);
    if (g.language) tags.push(`<span class="tag">${esc(g.language)}</span>`);
    if (g.min_fw) tags.push(`<span class="tag" title="Minimum firmware">FW ${esc(g.min_fw)}+</span>`);
    tags.push(`<span class="tag" title="archive.org folder">Folder ${esc(String(g.letter).toUpperCase())}</span>`);
    $('#dTags').innerHTML = tags.join('');
    $('#dSize').textContent = g.size_h;
    $('#dVersion').textContent = g.version ? `v${g.version}` : '—';
    $('#dTid').textContent = g.title_id || '—';
    $('#dFile').textContent = g.filename;
    renderDetailActions();
    renderFormats();
    $('.detail-scroll').scrollTop = 0;
  }

  function renderDetailActions() {
    const g = S.game;
    if (!g) return;
    const jd = S.app?.managers?.jdownloader;
    const fdm = S.app?.managers?.fdm;
    const parts = [];
    if (jd) {
      parts.push(`<button class="btn btn-primary" data-dact="jdownloader">${ICON.down}Send to JDownloader</button>`);
      parts.push(`<button class="btn" data-dact="copy">${ICON.copy}Copy link</button>`);
    } else {
      parts.push(`<button class="btn btn-primary" data-dact="copy">${ICON.copy}Copy download link</button>`);
    }
    if (fdm) parts.push(`<button class="btn" data-dact="fdm">${ICON.down}Send to FDM</button>`);
    parts.push(`<button class="btn" data-dact="open">${ICON.ext}archive.org page</button>`);
    if (!jd) parts.push(`<button class="btn ghost" data-dact="jdhelp" title="Why is JDownloader missing?">JDownloader?</button>`);
    $('#dActions').innerHTML = parts.join('');
  }

  function renderFormats() {
    const seg = $('#fmtSeg');
    seg.innerHTML = FORMATS.map(([key, label]) => `<button role="radio" data-fmt="${key}" class="${key === S.fmt ? 'on' : ''}">${label}</button>`).join('');
    $('#dCmd').textContent = S.game?.commands?.[S.fmt] || '';
  }

  function closeDetail() {
    $('#detail').hidden = true;
    S.detailId = null;
    S.game = null;
  }

  // ── settings ───────────────────────────────────────────────────────────────
  const dialog = $('#settings');

  function openSettings(tab = 'account') {
    switchTab(tab);
    renderSettings();
    if (!dialog.open) dialog.showModal();
  }

  function switchTab(tab) {
    $$('.tabs button', dialog).forEach((b) => b.classList.toggle('on', b.dataset.tab === tab));
    $$('.tab-panel', dialog).forEach((p) => { p.hidden = p.dataset.panel !== tab; });
  }

  function renderSettings() {
    const a = S.app;
    if (!a) return;
    const c = a.cookie;
    const card = $('#cookieCard');
    card.className = `status-card${c.logged_in ? ' ok' : ''}`;
    card.innerHTML = c.logged_in
      ? `<span class="dot"></span><div><b>Signed in</b><small>${c.count} cookies saved · downloads are authorised</small></div>`
      : `<span class="dot"></span><div><b>No login cookie yet</b><small>${c.count ? `Saved cookies are missing ${esc(c.missing.join(', '))}` : 'Search works without one; downloading needs it.'}</small></div>`;
    $('#cookieTest').disabled = !c.logged_in;
    $('#cookieHeader').disabled = !c.count;
    $('#cookieClear').disabled = !c.count;

    const built = a.last_built ? new Date(a.last_built).toLocaleString() : 'never';
    $('#catalogStats').innerHTML = `
      <div class="stat"><b>${a.games.toLocaleString()}</b><span>games</span></div>
      <div class="stat"><b>${esc(a.size_h)}</b><span>total size</span></div>
      <div class="stat"><b>${a.with_covers.toLocaleString()}</b><span>with covers</span></div>
      <div class="stat"><b>${esc(built.split(',')[0])}</b><span>last updated</span></div>`;

    const jd = a.managers.jdownloader;
    $('#mgrJd').className = `mgr${jd ? ' ok' : ''}`;
    $('#mgrJd').innerHTML = `<span class="dot"></span><div><b>JDownloader 2</b><small>${jd
      ? 'Running — links go straight into its LinkGrabber tab.'
      : 'Not detected. Start JDownloader 2; Click&#39;n&#39;Load (port 9666) is on by default.'}</small></div>`;
    const fdm = a.managers.fdm;
    $('#mgrFdm').className = `mgr${fdm ? ' ok' : ''}`;
    $('#mgrFdm').innerHTML = `<span class="dot"></span><div><b>Free Download Manager</b><small>${fdm
      ? 'Installed — links open in its “new download” window.'
      : 'Not installed (optional).'}</small></div>`;
    $('#enterAction').value = S.enterAction;
    $('#aboutText').textContent = `ps4fpkg ${a.version} · ${a.platform} · data folder: ${a.data_dir}`;
  }

  let buildCursor = 0;
  let buildTimer = 0;

  async function startBuild(force) {
    try {
      await api('/api/build', { method: 'POST', body: { force } });
    } catch (e) {
      toast(e.message, { error: true });
      return;
    }
    buildCursor = 0;
    $('#buildLog').textContent = '';
    pollBuild();
  }

  async function pollBuild() {
    clearTimeout(buildTimer);
    let data;
    try {
      data = await api(`/api/build?since=${buildCursor}`);
    } catch {
      return;
    }
    const log = $('#buildLog');
    if (data.lines.length) {
      log.hidden = false;
      log.textContent += `${data.lines.join('\n')}\n`;
      log.scrollTop = log.scrollHeight;
    }
    buildCursor = data.next;
    $('#buildProgress').hidden = !data.running;
    $('#buildBtn').disabled = data.running;
    $('#rebuildBtn').disabled = data.running;
    $('#stopBtn').hidden = !data.running;
    if (data.running) {
      buildTimer = setTimeout(pollBuild, 700);
      return;
    }
    if (data.error) toast(`Catalog update failed: ${data.error}`, { error: true });
    else if (data.summary) toast(`Catalog updated — ${data.summary}`, { ms: 5000 });
    await refreshState();
    runSearch();
  }

  // ── events ─────────────────────────────────────────────────────────────────
  let typingTimer = 0;
  search.addEventListener('input', () => {
    $('.search').classList.toggle('has-text', !!search.value);
    $('#qClear').hidden = !search.value;
    clearTimeout(typingTimer);
    typingTimer = setTimeout(() => {
      const q = search.value.trim();
      if (q === S.q) return;
      S.q = q;
      if (q && S.sort !== 'relevance' && !prefs.get('sortPinned', false)) { /* keep user's sort */ }
      runSearch();
    }, 110);
  });

  $('#qClear').addEventListener('click', () => { clearSearch(); search.focus(); });

  function clearSearch() {
    search.value = '';
    search.dispatchEvent(new Event('input'));
  }

  $('#regionSeg').addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    S.region = b.dataset.region;
    renderRegions();
    runSearch();
  });

  $('#letters').addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b || b.disabled) return;
    S.letter = S.letter === b.dataset.letter ? '' : b.dataset.letter;
    renderLetters();
    runSearch();
  });

  const sortSel = $('#sort');
  sortSel.value = S.sort;
  sortSel.addEventListener('change', () => { S.sort = sortSel.value; prefs.set('sort', S.sort); runSearch(); });

  function applyView() {
    grid.classList.toggle('list', S.view === 'list');
    $$('[data-view]').forEach((b) => b.classList.toggle('on', b.dataset.view === S.view));
  }
  $$('[data-view]').forEach((b) => b.addEventListener('click', () => {
    if (S.view === b.dataset.view) return;
    S.view = b.dataset.view;
    prefs.set('view', S.view);
    applyView();
    // Re-render rows for the new layout without refetching.
    const rows = S.rows;
    grid.innerHTML = '';
    const frag = document.createDocumentFragment();
    rows.forEach((row, i) => frag.append(cardEl(row, i)));
    grid.append(frag);
  }));
  applyView();

  grid.addEventListener('click', (e) => {
    const card = e.target.closest('.card');
    if (!card || card.classList.contains('skeleton')) return;
    const i = Number(card.dataset.index);
    const row = S.rows[i];
    const actBtn = e.target.closest('[data-act]');
    if (actBtn) {
      e.stopPropagation();
      if (actBtn.dataset.act === 'select') { toggleSelect(i); S.anchor = i; return; }
      act(actBtn.dataset.act, [row], actBtn.tagName === 'BUTTON' ? null : null);
      setActive(i, { scroll: false, open: false });
      return;
    }
    if (e.shiftKey && S.anchor >= 0) { selectRange(S.anchor, i); return; }
    if (e.ctrlKey || e.metaKey) { toggleSelect(i); S.anchor = i; return; }
    S.anchor = i;
    setActive(i, { scroll: false, open: false });
    openDetail(row);
  });

  grid.addEventListener('dblclick', (e) => {
    const card = e.target.closest('.card');
    if (!card || e.target.closest('[data-act]')) return;
    enterAction(S.rows[Number(card.dataset.index)]);
  });

  $('#detailClose').addEventListener('click', closeDetail);

  $('#dActions').addEventListener('click', (e) => {
    const b = e.target.closest('[data-dact]');
    if (!b || !S.game) return;
    const kind = b.dataset.dact;
    if (kind === 'jdhelp') { openSettings('downloads'); return; }
    act(kind, [S.game], b);
  });

  $('#fmtSeg').addEventListener('click', (e) => {
    const b = e.target.closest('[data-fmt]');
    if (!b) return;
    S.fmt = b.dataset.fmt;
    prefs.set('fmt', S.fmt);
    renderFormats();
  });

  $('#copyCmd').addEventListener('click', async () => {
    const text = $('#dCmd').textContent;
    if (text && await copyText(text)) toast('Command copied');
  });

  // selection bar
  const selectedRows = () => Array.from(S.selected.values());
  $('#selJd').addEventListener('click', (e) => act('jdownloader', selectedRows(), e.currentTarget));
  $('#selFdm').addEventListener('click', (e) => act('fdm', selectedRows(), e.currentTarget));
  $('#selCopy').addEventListener('click', (e) => act('copy', selectedRows(), e.currentTarget));
  $('#selClear').addEventListener('click', clearSelection);

  // chips + settings
  $('#cookieChip').addEventListener('click', () => openSettings('account'));
  $('#jdChip').addEventListener('click', () => openSettings('downloads'));
  $('#openSettings').addEventListener('click', () => openSettings('account'));
  document.addEventListener('click', (e) => {
    const t = e.target.closest('[data-open-settings]');
    if (t) openSettings(t.dataset.openSettings);
    const link = e.target.closest('[data-archive]');
    if (link) {
      e.preventDefault();
      api('/api/open', { method: 'POST', body: { url: link.dataset.archive } }).catch(() => {});
    }
  });
  $$('[data-close]', dialog).forEach((b) => b.addEventListener('click', () => dialog.close()));
  dialog.addEventListener('click', (e) => { if (e.target === dialog) dialog.close(); });
  $$('.tabs button', dialog).forEach((b) => b.addEventListener('click', () => switchTab(b.dataset.tab)));

  $('#cookieFile').addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    $('#cookieText').value = await file.text();
    e.target.value = '';
  });
  $('#cookieSave').addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    try {
      const res = await api('/api/cookies', { method: 'POST', body: { text: $('#cookieText').value } });
      $('#cookieText').value = '';
      flash(btn, 'Saved');
      toast(res.cookie.logged_in ? 'Cookie saved — you’re signed in' : 'Saved, but the archive.org login cookies are missing', { error: !res.cookie.logged_in });
      await refreshState();
    } catch (err) {
      toast(err.message.charAt(0).toUpperCase() + err.message.slice(1), { error: true, ms: 6000 });
    }
  });
  $('#cookieTest').addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const res = await api('/api/cookies/test', { method: 'POST', body: {} });
      toast(res.message);
    } catch (err) {
      toast(err.message, { error: true, ms: 6000 });
    } finally {
      btn.disabled = false;
    }
  });
  $('#cookieHeader').addEventListener('click', async (e) => {
    try {
      const res = await api('/api/cookie-header');
      if (await copyText(res.header)) { flash(e.currentTarget, 'Copied'); toast('Cookie copied — paste it into your download manager’s cookie settings for archive.org'); }
    } catch (err) {
      toast(err.message, { error: true });
    }
  });
  $('#cookieClear').addEventListener('click', async () => {
    if (!confirm('Remove the saved archive.org cookie from this computer?')) return;
    try {
      await api('/api/cookies/clear', { method: 'POST', body: {} });
      toast('Cookie removed');
      refreshState();
    } catch (err) {
      toast(err.message, { error: true });
    }
  });
  $('#buildBtn').addEventListener('click', () => startBuild(false));
  $('#rebuildBtn').addEventListener('click', () => {
    if (confirm('Re-download every letter of the catalog? This takes about a minute.')) startBuild(true);
  });
  $('#stopBtn').addEventListener('click', () => api('/api/build/stop', { method: 'POST', body: {} }).catch(() => {}));
  $('#openData').addEventListener('click', () => api('/api/open', { method: 'POST', body: { url: 'data-dir' } }).catch(() => {}));
  $('#enterAction').addEventListener('change', (e) => { S.enterAction = e.target.value; prefs.set('enterAction', S.enterAction); });

  // infinite scroll
  new IntersectionObserver((entries) => {
    if (entries.some((en) => en.isIntersecting)) loadMore();
  }, { root: $('#results'), rootMargin: '600px' }).observe($('#sentinel'));

  // ── keyboard ───────────────────────────────────────────────────────────────
  function columns() {
    const cards = grid.querySelectorAll('.card');
    if (cards.length < 2 || S.view === 'list') return 1;
    const top = cards[0].offsetTop;
    let n = 0;
    for (const c of cards) { if (c.offsetTop !== top) break; n++; }
    return Math.max(1, n);
  }

  document.addEventListener('keydown', (e) => {
    if (dialog.open || ob.open || need.open) return; // dialogs handle their own keys
    const inSearch = document.activeElement === search;
    const inField = !inSearch && /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || '');
    if (inField) return;

    if ((e.key === 'k' && (e.ctrlKey || e.metaKey)) || (e.key === '/' && !inSearch)) {
      e.preventDefault();
      search.focus();
      search.select();
      return;
    }
    if (e.key === ',' && !inSearch) { e.preventDefault(); openSettings('account'); return; }

    if (e.key === 'Escape') {
      if (S.selected.size) { clearSelection(); return; }
      if (!$('#detail').hidden) { closeDetail(); return; }
      if (search.value) { clearSearch(); return; }
      search.blur();
      return;
    }

    const row = S.rows[S.active];
    if (e.key === 'Enter') {
      e.preventDefault();
      enterAction(row || S.rows[0], e.shiftKey);
      return;
    }

    const nav = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: columns(), ArrowUp: -columns() }[e.key];
    if (nav !== undefined) {
      if (inSearch && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) return;
      e.preventDefault();
      if (inSearch && e.key === 'ArrowUp') return;
      if (inSearch) search.blur();
      const next = Math.min(Math.max((S.active < 0 ? 0 : S.active + nav), 0), S.rows.length - 1);
      setActive(next);
      if (next >= S.rows.length - columns() * 2) loadMore();
      return;
    }
    if (inSearch) return;

    if (e.key === ' ') { e.preventDefault(); if (S.active >= 0) { toggleSelect(S.active); S.anchor = S.active; } return; }
    if (e.key === 'a' && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      S.rows.forEach((_, i) => toggleSelect(i, true));
      return;
    }
    if (e.key === 'i' || e.key === 'o') { if (row) openDetail(row); return; }
    if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey && /\S/.test(e.key)) {
      // Start typing anywhere to search.
      search.focus();
    }
  });

  // ── first-run setup ────────────────────────────────────────────────────────
  const ob = $('#onboard');
  const OB_STEPS = ['welcome', 'catalog', 'cookie', 'manager'];
  let obStep = 'welcome';
  let obBuildCursor = 0;

  function openOnboarding(step = 'welcome') {
    if (dialog.open) dialog.close();
    obGo(step);
    if (!ob.open) ob.showModal();
  }

  function obGo(step) {
    obStep = step;
    const idx = OB_STEPS.indexOf(step);
    $$('#obSteps li').forEach((li, i) => {
      li.classList.toggle('on', i === idx);
      li.classList.toggle('done', i < idx);
    });
    $$('.ob-panel', ob).forEach((p) => { p.hidden = p.dataset.panel !== step; p.scrollTop = 0; });
    $('#obCookieResult').hidden = true;
    renderOnboarding();
    const first = $(`.ob-panel[data-panel="${step}"] .btn-primary:not([disabled])`, ob);
    first?.focus({ preventScroll: true });
  }

  function renderOnboarding() {
    const a = S.app;
    if (!a) return;
    // catalog
    const built = a.games > 0;
    const card = $('#obCatalogCard');
    card.className = `status-card${built ? ' ok' : ''}`;
    card.innerHTML = built
      ? `<span class="dot"></span><div><b>Catalog ready: ${a.games.toLocaleString()} games</b><small>${a.with_covers.toLocaleString()} with covers · ${esc(a.size_h)} in total</small></div>`
      : '<span class="dot"></span><div><b>Not built yet</b><small>Click “Build catalog”. Takes about a minute.</small></div>';
    $('#obBuild').textContent = built ? 'Update now' : 'Build catalog';
    $('#obBuild').classList.toggle('btn-primary', !built);
    $('#obCatalogNext').hidden = !built;
    // cookie
    const signedIn = a.cookie.logged_in;
    $('#obCookieNext').disabled = !signedIn;
    $$('.ob-task[data-task]', ob).forEach((t) => t.classList.toggle('done', signedIn));
    const already = $('#obCookieAlready');
    already.hidden = !signedIn;
    already.innerHTML = `${ICON.check}<span>You’re already signed in (${a.cookie.count} cookies saved). Repeat the steps below only if downloads stop working.</span>`;
    // managers
    const jd = a.managers.jdownloader;
    $('#obJd').className = `mgr${jd ? ' ok' : ''}`;
    $('#obJd').innerHTML = `<span class="dot"></span><div><b>JDownloader 2 ${jd ? 'is running' : 'isn’t running'}</b><small>${jd
      ? 'Links you pick go straight into its LinkGrabber tab.'
      : 'Start JDownloader 2 and it will be detected automatically. Don’t have it? You can still copy links.'}</small></div>`;
    const fdm = a.managers.fdm;
    $('#obFdm').className = `mgr${fdm ? ' ok' : ''}`;
    $('#obFdm').innerHTML = `<span class="dot"></span><div><b>Free Download Manager ${fdm ? 'found' : 'not found'}</b><small>${fdm
      ? 'Links can open in FDM’s “new download” window, too.'
      : 'Optional.'}</small></div>`;
    $('#obCopyCookie').disabled = !a.cookie.count;
    const enter = $('#obEnterAction');
    enter.value = S.enterAction === 'copy' && jd && !prefs.get('enterChosen', false) ? 'jdownloader' : S.enterAction;
  }

  function obResult(kind, text) {
    const el = $('#obCookieResult');
    el.hidden = false;
    el.className = `ob-result ${kind}`;
    el.innerHTML = `${kind === 'ok' ? ICON.check : kind === 'bad' ? ICON.err : ''}<span>${esc(text)}</span>`;
  }

  async function obSaveCookie(text) {
    text = String(text || '').trim();
    if (!text) { obResult('bad', 'Nothing to save yet. Paste the exported cookies first.'); return; }
    obResult('wait', 'Saving and checking with archive.org…');
    let saved;
    try {
      saved = await api('/api/cookies', { method: 'POST', body: { text } });
    } catch (e) {
      const msg = e.message.charAt(0).toUpperCase() + e.message.slice(1);
      obResult('bad', /couldn't read/.test(msg)
        ? `${msg}. Copy the whole export: in Cookie-Editor use Export → JSON on an archive.org page.`
        : `${msg}.`);
      return;
    }
    $('#obCookieText').value = '';
    if (!saved.cookie.logged_in) {
      await refreshState();
      obResult('bad', 'Saved, but there’s no archive.org login in it. Sign in on archive.org first, then export again from an archive.org page.');
      return;
    }
    await refreshState();
    if (!S.app.games) {
      obResult('ok', 'Saved. You’re signed in. (Build the catalog to test a real download.)');
      return;
    }
    try {
      const test = await api('/api/cookies/test', { method: 'POST', body: {} });
      obResult('ok', `${test.message}. You’re all set.`);
    } catch (e) {
      obResult('bad', e.message);
    }
  }

  async function obPollBuild() {
    let data;
    try { data = await api(`/api/build?since=${obBuildCursor}`); } catch { return; }
    const log = $('#obBuildLog');
    if (data.lines.length) {
      log.hidden = false;
      log.textContent += `${data.lines.join('\n')}\n`;
      log.scrollTop = log.scrollHeight;
    }
    obBuildCursor = data.next;
    $('#obBuildProgress').hidden = !data.running;
    $('#obBuild').disabled = data.running;
    if (data.running) { setTimeout(obPollBuild, 700); return; }
    await refreshState();
    runSearch();
    if (data.error) toast(`Catalog build failed: ${data.error}`, { error: true });
    else if (S.app.games && obStep === 'catalog') obGo('cookie');
  }

  function finishOnboarding() {
    prefs.set('onboarded', true);
    ob.close();
    search.focus();
    if (S.app?.cookie?.logged_in) toast('All set. Type a game name to start.');
  }

  ob.addEventListener('click', (e) => {
    if (e.target.closest('[data-ob-next]')) {
      const next = OB_STEPS[OB_STEPS.indexOf(obStep) + 1];
      // Skip the catalog step's "next" gate only when it's actually built.
      if (next) obGo(next);
    } else if (e.target.closest('[data-ob-back]')) {
      const prev = OB_STEPS[OB_STEPS.indexOf(obStep) - 1];
      if (prev) obGo(prev);
    }
    const open = e.target.closest('[data-open]');
    if (open) api('/api/open', { method: 'POST', body: { url: open.dataset.open } }).catch((err) => toast(err.message, { error: true }));
  });
  ob.addEventListener('cancel', (e) => { e.preventDefault(); finishOnboarding(); });
  $('#obClose').addEventListener('click', finishOnboarding);
  $('#obFinish').addEventListener('click', finishOnboarding);
  $('#obSkipCookie').addEventListener('click', () => obGo('manager'));
  $('#obBuild').addEventListener('click', async () => {
    try {
      await api('/api/build', { method: 'POST', body: { force: false } });
    } catch (e) { toast(e.message, { error: true }); return; }
    obBuildCursor = 0;
    $('#obBuildLog').textContent = '';
    obPollBuild();
  });
  $('#obPaste').addEventListener('click', async () => {
    let text = '';
    try { text = await navigator.clipboard.readText(); } catch { /* blocked: ask the app instead */ }
    if (!text) {
      try { text = (await api('/api/clipboard', { method: 'POST', body: {} })).text; } catch (e) {
        obResult('bad', 'Couldn’t read the clipboard. Click in the box and press Ctrl+V instead.');
        $('#obCookieText').focus();
        return;
      }
    }
    if (!text.trim()) { obResult('bad', 'The clipboard is empty. Do step 3 (Export → JSON) first.'); return; }
    obSaveCookie(text);
  });
  $('#obCookieText').addEventListener('paste', (e) => {
    const text = e.clipboardData?.getData('text');
    if (text) { e.preventDefault(); obSaveCookie(text); }
  });
  $('#obSaveCookie').addEventListener('click', () => obSaveCookie($('#obCookieText').value));
  $('#obCookieFile').addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (file) obSaveCookie(await file.text());
    e.target.value = '';
  });
  $('#obCopyCookie').addEventListener('click', async (e) => {
    try {
      const res = await api('/api/cookie-header');
      if (await copyText(res.header)) { flash(e.currentTarget, 'Copied'); toast('Cookie copied. Paste it into JDownloader’s archive.org account.'); }
    } catch (err) { toast(err.message, { error: true }); }
  });
  $('#obEnterAction').addEventListener('change', (e) => {
    S.enterAction = e.target.value;
    prefs.set('enterAction', S.enterAction);
    prefs.set('enterChosen', true);
  });
  $('#rerunSetup').addEventListener('click', (e) => { e.preventDefault(); openOnboarding('cookie'); });

  // "you need a cookie" prompt, shown the first time a download is attempted without one
  const need = $('#needCookie');
  let needThen = null;
  function askForCookie(then) {
    needThen = then;
    need.showModal();
  }
  $('#ncSetup').addEventListener('click', () => { need.close(); openOnboarding('cookie'); });
  $('#ncAnyway').addEventListener('click', () => {
    need.close();
    S.cookieWaived = true;
    const fn = needThen; needThen = null;
    if (fn) fn();
  });

  // ── lifecycle: heartbeat so the app quits when the window closes ──────────
  setInterval(() => { api('/api/ping', { method: 'POST', body: {} }).catch(() => {}); }, 5000);
  setInterval(refreshState, 20000);
  window.addEventListener('focus', refreshState);
  window.addEventListener('pagehide', () => {
    navigator.sendBeacon('/api/bye', new Blob([JSON.stringify({ token })], { type: 'text/plain' }));
  });

  // ── boot ───────────────────────────────────────────────────────────────────
  (async () => {
    await refreshState();
    await runSearch();
    try {
      const b = await api('/api/build');
      if (b.running) { openSettings('catalog'); pollBuild(); }
    } catch { /* ignore */ }
    if (S.app && !prefs.get('onboarded', false)) {
      openOnboarding(S.app.cookie.logged_in && S.app.games ? 'manager' : 'welcome');
    } else if (S.app && !S.app.cookie.logged_in) {
      // Set up before, but no cookie (skipped, removed or never saved): ask again.
      openOnboarding(S.app.games ? 'cookie' : 'catalog');
    } else {
      search.focus();
    }
  })();
})();
