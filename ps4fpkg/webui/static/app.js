// App window. Talks to the ROUTES in ../server.py. Plain JS: no build step, no dependencies.
'use strict';

(() => {
  const $ = (selector) => document.querySelector(selector);
  const grid = $('#grid');
  const q = $('#q');

  // The per-launch token arrives in the URL fragment, which never leaves this machine.
  const fromUrl = location.hash.match(/t=([\w-]+)/);
  if (fromUrl) {
    sessionStorage.token = fromUrl[1];
    history.replaceState(null, '', '/');
  }
  const token = sessionStorage.token;
  if (!token) {
    document.body.textContent = 'Open the app again.';
    return;
  }

  async function api(path, body) {
    const init = { headers: { 'X-Token': token } };
    if (body !== undefined) {
      init.method = 'POST';
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body);
    }
    const res = await fetch(path, init).catch(() => { throw new Error('The app has closed. Open it again.'); });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `Error ${res.status}`);
    return data;
  }

  const state = {
    app: null,          // GET /api/state
    q: '',
    region: '',
    games: [],          // loaded search results
    total: 0,
    seq: 0,             // drops responses from superseded searches
    loading: false,
    active: -1,
    selected: new Map(), // id -> game, kept across searches
    anchor: -1,
  };

  // "jdownloader" | "fdm" | "copy": chosen in settings, otherwise whatever is installed.
  const via = () => localStorage.via
    || (state.app?.managers.jdownloader ? 'jdownloader' : state.app?.managers.fdm ? 'fdm' : 'copy');

  // ── formatting ─────────────────────────────────────────────────────────────
  function size(bytes) {
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let i = 0;
    while (bytes >= 1024 && i < units.length - 1) { bytes /= 1024; i++; }
    return `${bytes.toFixed(i >= 3 ? 2 : i === 2 ? 1 : 0)} ${units[i]}`;
  }

  const meta = (game, withVersion = true) =>
    [game.region, withVersion && game.version && `v${game.version}`, size(game.size)].filter(Boolean).join(' · ');

  function initials(title) {
    const words = title.split(/[^\p{L}\p{N}]+/u).filter((w) => w && !/^(the|of|a|an|and)$/i.test(w));
    return words.slice(0, 2).map((w) => w[0].toUpperCase()).join('');
  }

  function toast(text, error = false) {
    const el = document.createElement('div');
    el.className = error ? 'toast error' : 'toast';
    el.textContent = text;
    $('#toasts').append(el);
    setTimeout(() => el.remove(), error ? 5000 : 2200);
  }

  // ── cover art (initials until the image loads) ─────────────────────────────
  function art(game, full = false) {
    const el = document.createElement('div');
    el.className = 'art';
    const hue = [...game.title].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7) % 360;
    el.style.background = `linear-gradient(135deg, hsl(${hue} 40% 36%), hsl(${(hue + 40) % 360} 40% 22%))`;
    el.textContent = initials(game.title);
    if (game.cover) {
      const img = new Image();
      img.alt = '';
      img.loading = 'lazy';
      img.onerror = () => img.remove();
      img.src = `/cover/${game.cover}${full ? '?full' : ''}`;
      el.append(img);
    }
    return el;
  }

  function stack(games) {
    const el = document.createElement('div');
    el.className = 'art stack';
    el.append(...games.slice(0, 4).map((g) => art(g)));
    return el;
  }

  // ── results ────────────────────────────────────────────────────────────────
  function card(game, index) {
    const el = document.createElement('div');
    el.className = state.selected.has(game.id) ? 'card selected' : 'card';
    el.setAttribute('role', 'option');
    el.dataset.i = index;
    const title = document.createElement('h3');
    title.textContent = title.title = game.title;
    const info = document.createElement('p');
    info.textContent = meta(game, false);
    el.append(art(game), title, info);
    return el;
  }

  async function search() {
    const seq = ++state.seq;
    Object.assign(state, { games: [], total: 0, active: -1, loading: false });
    grid.replaceChildren();
    await more(seq);
    if (seq === state.seq) setActive(0);
  }

  async function more(seq = state.seq) {
    if (state.loading || (state.games.length && state.games.length >= state.total)) return;
    state.loading = true;
    const params = new URLSearchParams({ q: state.q, region: state.region, offset: state.games.length });
    let data;
    try {
      data = await api(`/api/search?${params}`);
    } catch (e) {
      state.loading = false;
      toast(e.message, true);
      return;
    }
    if (seq !== state.seq) return;
    state.loading = false;
    const start = state.games.length;
    state.games.push(...data.games);
    state.total = data.total;
    grid.append(...data.games.map((g, k) => card(g, start + k)));
    renderNote();
    const results = $('#results');
    if ($('#more').offsetTop < results.scrollTop + results.clientHeight + 600) more(seq);
  }

  function renderNote() {
    const note = $('#note');
    note.hidden = state.games.length > 0;
    if (!note.hidden) {
      const building = state.app?.building;
      note.textContent = building ? 'Building catalog' : state.q ? 'No results' : 'No games';
      if (building) note.append(Object.assign(document.createElement('div'), { className: 'track' }));
    }
  }

  // ── detail: the active game, or the selection ──────────────────────────────
  const targets = () => (state.selected.size ? [...state.selected.values()]
    : state.games[state.active] ? [state.games[state.active]] : []);

  let shown = '';
  function renderDetail() {
    const games = targets();
    $('#detail').hidden = !games.length;
    if (!games.length) return;
    const one = games.length === 1 ? games[0] : null;
    const key = games.map((g) => g.id).join();
    if (key !== shown) {
      shown = key;
      const el = one ? art(one, true) : stack(games);
      el.id = 'art';
      $('#art').replaceWith(el);
    }
    $('#title').textContent = one ? one.title : `${games.length} games`;
    $('#meta').textContent = one ? meta(one) : size(games.reduce((t, g) => t + g.size, 0));
    const links = one ? 'Copy link' : `Copy ${games.length} links`;
    const v = via();
    const primary = $('#primary');
    primary.textContent = v === 'copy' ? links : one ? 'Download' : `Download ${games.length}`;
    primary.title = { jdownloader: 'Send to JDownloader', fdm: 'Send to Free Download Manager' }[v] || '';
    $('#secondary').textContent = links;
    $('#secondary').hidden = v === 'copy';
  }

  function setActive(index) {
    grid.children[state.active]?.classList.remove('active');
    state.active = state.games[index] ? index : -1;
    const el = grid.children[state.active];
    el?.classList.add('active');
    el?.scrollIntoView({ block: 'nearest' });
    renderDetail();
  }

  function toggle(index, on) {
    const game = state.games[index];
    if (!game) return;
    on = on ?? !state.selected.has(game.id);
    if (on) state.selected.set(game.id, game); else state.selected.delete(game.id);
    grid.children[index]?.classList.toggle('selected', on);
    renderDetail();
  }

  function clearSelection() {
    state.selected.clear();
    for (const el of grid.querySelectorAll('.selected')) el.classList.remove('selected');
    renderDetail();
  }

  // ── actions ────────────────────────────────────────────────────────────────
  async function copy(games) {
    try {
      await navigator.clipboard.writeText(games.map((g) => g.url).join('\n'));
      toast(games.length === 1 ? 'Link copied' : `${games.length} links copied`);
    } catch {
      toast('Couldn’t copy', true);
    }
  }

  async function download(games) {
    const v = via();
    if (v === 'copy') return copy(games);
    try {
      await api('/api/download', { ids: games.map((g) => g.id), via: v });
      toast(v === 'fdm' ? 'Sent to FDM' : 'Sent to JDownloader');
    } catch (e) {
      toast(e.message, true);
    }
  }

  // ── app state ──────────────────────────────────────────────────────────────
  async function refresh() {
    const wasBuilding = state.app?.building;
    try {
      state.app = await api('/api/state');
    } catch {
      return;
    }
    renderRegions();
    renderSettings();
    if (onboard.open) renderOnboarding();
    renderDetail();
    if (state.app.building) setTimeout(refresh, 1500);
    if (wasBuilding && !state.app.building) search();
    else renderNote();
  }

  function renderRegions() {
    const nav = $('#regions');
    const regions = ['', ...state.app.regions];
    nav.hidden = regions.length < 3;
    nav.replaceChildren(...regions.map((region) => {
      const b = document.createElement('button');
      b.textContent = region || 'All';
      b.dataset.region = region;
      b.className = region === state.region ? 'on' : '';
      return b;
    }));
  }

  // ── settings ───────────────────────────────────────────────────────────────
  const settings = $('#settings');
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function flash(button, text) {
    const original = button.textContent;
    button.classList.add('done');
    button.textContent = text;
    setTimeout(() => { button.classList.remove('done'); button.textContent = original; }, 1300);
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      return false;
    }
  }

  function openSettings(tab = 'account') {
    switchTab(tab);
    renderSettings();
    if (!settings.open) settings.showModal();
  }

  function switchTab(tab) {
    for (const b of settings.querySelectorAll('.tabs button')) b.classList.toggle('on', b.dataset.tab === tab);
    for (const p of settings.querySelectorAll('.tab-panel')) p.hidden = p.dataset.panel !== tab;
  }

  function managerCards(a, jdEl, fdmEl, long) {
    const jd = a.managers.jdownloader;
    jdEl.className = `mgr${jd ? ' ok' : ''}`;
    jdEl.innerHTML = `<span class="dot"></span><div><b>JDownloader 2 ${jd ? 'is running' : 'isn’t running'}</b><small>${jd
      ? 'Links you send go straight into its LinkGrabber tab.'
      : long ? 'Start JDownloader 2 and it will be detected automatically. Don’t have it? You can still copy links.'
        : 'Start JDownloader 2. Click&#39;n&#39;Load (port 9666) is on by default.'}</small></div>`;
    const fdm = a.managers.fdm;
    fdmEl.className = `mgr${fdm ? ' ok' : ''}`;
    fdmEl.innerHTML = `<span class="dot"></span><div><b>Free Download Manager ${fdm ? 'found' : 'not found'}</b><small>${fdm
      ? 'Links can open in its “new download” window.' : 'Optional.'}</small></div>`;
  }

  function renderSettings() {
    const a = state.app;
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

    const built = a.updated ? new Date(a.updated).toLocaleDateString() : 'never';
    $('#catalogStats').innerHTML = `
      <div class="stat"><b>${a.games.toLocaleString()}</b><span>games</span></div>
      <div class="stat"><b>${size(a.size)}</b><span>total size</span></div>
      <div class="stat"><b>${a.with_covers.toLocaleString()}</b><span>with covers</span></div>
      <div class="stat"><b>${esc(built)}</b><span>last updated</span></div>`;

    managerCards(a, $('#mgrJd'), $('#mgrFdm'), false);
    for (const select of [$('#viaSelect'), $('#obVia')]) {
      select.value = via();
      select.querySelector('[value="fdm"]').disabled = !a.managers.fdm;
    }
    $('#aboutText').textContent = `ps4fpkg ${a.version} · ${a.platform} · data folder: ${a.data_dir}`;
  }

  // Catalog builds: one poller feeds both the Settings tab and the setup guide.
  let buildCursor = 0;
  let buildTimer = 0;

  async function startBuild(force) {
    try {
      await api('/api/build', { force });
    } catch (e) {
      toast(e.message, true);
      return;
    }
    buildCursor = 0;
    $('#buildLog').textContent = '';
    $('#obBuildLog').textContent = '';
    refresh();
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
    for (const log of [$('#buildLog'), $('#obBuildLog')]) {
      if (!data.lines.length) continue;
      log.hidden = false;
      log.textContent += `${data.lines.join('\n')}\n`;
      log.scrollTop = log.scrollHeight;
    }
    buildCursor = data.next;
    $('#buildProgress').hidden = !data.running;
    $('#obBuildProgress').hidden = !data.running;
    $('#buildBtn').disabled = data.running;
    $('#rebuildBtn').disabled = data.running;
    $('#obBuild').disabled = data.running;
    $('#stopBtn').hidden = !data.running;
    if (data.running) {
      buildTimer = setTimeout(pollBuild, 700);
      return;
    }
    if (data.error) toast(`Catalog update failed: ${data.error}`, true);
    else if (data.summary) toast(`Catalog updated: ${data.summary}`);
    await refresh();
    search();
    if (onboard.open && obStep === 'catalog' && state.app.games) obGo('cookie');
  }

  async function saveCookie(text, button) {
    try {
      const res = await api('/api/cookies', { text });
      if (button) flash(button, 'Saved');
      toast(res.verified ? 'Cookie saved. Downloads are authorised.' : 'Cookie saved.');
      await refresh();
      return res;
    } catch (e) {
      toast(e.message, true);
      return null;
    }
  }

  // ── setup guide ────────────────────────────────────────────────────────────
  const onboard = $('#onboard');
  const OB_STEPS = ['welcome', 'catalog', 'cookie', 'manager'];
  let obStep = 'welcome';

  function openOnboarding(step = 'welcome') {
    if (settings.open) settings.close();
    obGo(step);
    if (!onboard.open) onboard.showModal();
  }

  function obGo(step) {
    obStep = step;
    const index = OB_STEPS.indexOf(step);
    onboard.querySelectorAll('#obSteps li').forEach((li, i) => {
      li.classList.toggle('on', i === index);
      li.classList.toggle('done', i < index);
    });
    for (const p of onboard.querySelectorAll('.ob-panel')) {
      p.hidden = p.dataset.panel !== step;
      p.scrollTop = 0;
    }
    $('#obCookieResult').hidden = true;
    renderOnboarding();
    onboard.querySelector(`.ob-panel[data-panel="${step}"] .btn-primary:not([disabled])`)?.focus({ preventScroll: true });
  }

  function renderOnboarding() {
    const a = state.app;
    if (!a) return;
    const built = a.games > 0;
    const card = $('#obCatalogCard');
    card.className = `status-card${built ? ' ok' : ''}`;
    card.innerHTML = built
      ? `<span class="dot"></span><div><b>Catalog ready: ${a.games.toLocaleString()} games</b><small>${a.with_covers.toLocaleString()} with covers · ${size(a.size)} in total</small></div>`
      : `<span class="dot"></span><div><b>${a.building ? 'Building…' : 'Not built yet'}</b><small>${a.building ? 'This takes about a minute.' : 'Click “Build catalog”. Takes about a minute.'}</small></div>`;
    $('#obBuild').textContent = built ? 'Update now' : 'Build catalog';
    $('#obBuild').classList.toggle('btn-primary', !built);
    $('#obCatalogNext').hidden = !built;

    const signedIn = a.cookie.logged_in;
    $('#obCookieNext').disabled = !signedIn;
    for (const t of onboard.querySelectorAll('.ob-task[data-task]')) t.classList.toggle('done', signedIn);
    const already = $('#obCookieAlready');
    already.hidden = !signedIn;
    already.textContent = `✓ You’re already signed in (${a.cookie.count} cookies saved). Repeat the steps below only if downloads stop working.`;

    managerCards(a, $('#obJd'), $('#obFdm'), true);
    $('#obCopyCookie').disabled = !a.cookie.count;
  }

  function obResult(kind, text) {
    const el = $('#obCookieResult');
    el.hidden = false;
    el.className = `ob-result ${kind}`;
    el.textContent = kind === 'ok' ? `✓ ${text}` : text;
  }

  async function obSaveCookie(text) {
    if (!String(text || '').trim()) {
      obResult('bad', 'Nothing to save yet. Paste the exported cookies first.');
      return;
    }
    obResult('wait', 'Saving and checking with archive.org…');
    try {
      const res = await api('/api/cookies', { text });
      $('#obCookieText').value = '';
      await refresh();
      obResult('ok', res.verified
        ? 'Cookie works. Downloads are authorised. You’re all set.'
        : 'Saved. You’re signed in. (Build the catalog to test a real download.)');
    } catch (e) {
      obResult('bad', e.message);
    }
  }

  function finishOnboarding() {
    localStorage.onboarded = '1';
    onboard.close();
    q.focus();
    if (state.app?.cookie.logged_in) toast('All set. Type a game name to start.');
  }

  onboard.addEventListener('click', (e) => {
    if (e.target.closest('[data-ob-next]')) {
      const next = OB_STEPS[OB_STEPS.indexOf(obStep) + 1];
      if (next) obGo(next);
    } else if (e.target.closest('[data-ob-back]')) {
      const prev = OB_STEPS[OB_STEPS.indexOf(obStep) - 1];
      if (prev) obGo(prev);
    }
  });
  onboard.addEventListener('cancel', (e) => { e.preventDefault(); finishOnboarding(); });
  $('#obClose').addEventListener('click', finishOnboarding);
  $('#obFinish').addEventListener('click', finishOnboarding);
  $('#obSkipCookie').addEventListener('click', () => obGo('manager'));
  $('#obBuild').addEventListener('click', () => startBuild(false));
  $('#obPaste').addEventListener('click', async () => {
    try {
      obSaveCookie((await api('/api/clipboard')).text);
    } catch (e) {
      obResult('bad', 'Couldn’t read the clipboard. Click in the box and press Ctrl+V instead.');
      $('#obCookieText').focus();
    }
  });
  $('#obCookieText').addEventListener('paste', (e) => {
    const text = e.clipboardData?.getData('text');
    if (text) {
      e.preventDefault();
      obSaveCookie(text);
    }
  });
  $('#obSaveCookie').addEventListener('click', () => obSaveCookie($('#obCookieText').value));
  $('#obCookieFile').addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (file) obSaveCookie(await file.text());
    e.target.value = '';
  });
  $('#obCopyCookie').addEventListener('click', async (e) => {
    const button = e.currentTarget;
    try {
      const res = await api('/api/cookie-header');
      if (await copyText(res.header)) {
        flash(button, 'Copied');
        toast('Cookie copied. Paste it into JDownloader’s archive.org account.');
      }
    } catch (err) {
      toast(err.message, true);
    }
  });

  // ── events ─────────────────────────────────────────────────────────────────
  let typing = 0;
  q.addEventListener('input', () => {
    clearTimeout(typing);
    typing = setTimeout(() => {
      if (q.value.trim() === state.q) return;
      state.q = q.value.trim();
      search();
    }, 100);
  });

  $('#regions').addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    state.region = b.dataset.region;
    renderRegions();
    search();
  });

  grid.addEventListener('click', (e) => {
    const el = e.target.closest('.card');
    if (!el) return;
    const i = Number(el.dataset.i);
    if (e.shiftKey && state.anchor >= 0) {
      const [from, to] = [Math.min(state.anchor, i), Math.max(state.anchor, i)];
      for (let k = from; k <= to; k++) toggle(k, true);
    } else if (e.ctrlKey || e.metaKey) {
      toggle(i);
      state.anchor = i;
    } else {
      if (state.selected.size) clearSelection();
      state.anchor = i;
      setActive(i);
    }
  });

  grid.addEventListener('dblclick', (e) => {
    const el = e.target.closest('.card');
    if (el) download([state.games[Number(el.dataset.i)]]);
  });

  $('#primary').addEventListener('click', () => download(targets()));
  $('#secondary').addEventListener('click', () => copy(targets()));

  $('#openSettings').addEventListener('click', () => openSettings('account'));
  for (const b of settings.querySelectorAll('.tabs button')) b.addEventListener('click', () => switchTab(b.dataset.tab));
  for (const b of settings.querySelectorAll('[data-close]')) b.addEventListener('click', () => settings.close());
  settings.addEventListener('click', (e) => { if (e.target === settings) settings.close(); });

  for (const select of [$('#viaSelect'), $('#obVia')]) {
    select.addEventListener('change', () => {
      localStorage.via = select.value;
      renderSettings();
      renderDetail();
    });
  }

  $('#cookieFile').addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (file) $('#cookieText').value = await file.text();
    e.target.value = '';
  });
  $('#cookieSave').addEventListener('click', async (e) => {
    if (await saveCookie($('#cookieText').value, e.currentTarget)) $('#cookieText').value = '';
  });
  $('#cookieTest').addEventListener('click', async (e) => {
    const button = e.currentTarget;
    button.disabled = true;
    try {
      await api('/api/cookies/test', {});
      toast('Cookie works. Downloads are authorised.');
    } catch (err) {
      toast(err.message, true);
    } finally {
      button.disabled = false;
    }
  });
  $('#cookieHeader').addEventListener('click', async (e) => {
    const button = e.currentTarget;
    try {
      const res = await api('/api/cookie-header');
      if (await copyText(res.header)) {
        flash(button, 'Copied');
        toast('Cookie copied. Paste it into your download manager’s archive.org settings.');
      }
    } catch (err) {
      toast(err.message, true);
    }
  });
  $('#cookieClear').addEventListener('click', async () => {
    if (!confirm('Remove the saved archive.org cookie from this computer?')) return;
    await api('/api/cookies/clear', {}).catch((err) => toast(err.message, true));
    toast('Cookie removed');
    refresh();
  });
  $('#rerunSetup').addEventListener('click', (e) => { e.preventDefault(); openOnboarding('cookie'); });
  $('#buildBtn').addEventListener('click', () => startBuild(false));
  $('#rebuildBtn').addEventListener('click', () => {
    if (confirm('Re-read every letter of the catalog? This takes about a minute.')) startBuild(true);
  });
  $('#stopBtn').addEventListener('click', () => api('/api/build/stop', {}).catch(() => {}));
  $('#openData').addEventListener('click', () => api('/api/open', { link: 'data-dir' }).catch(() => {}));

  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-open]');
    if (!b) return;
    e.preventDefault();
    api('/api/open', { link: b.dataset.open }).catch((err) => toast(err.message, true));
  });

  function columns() {
    const top = grid.children[0]?.offsetTop;
    let n = 0;
    while (grid.children[n] && grid.children[n].offsetTop === top) n++;
    return Math.max(1, n);
  }

  document.addEventListener('keydown', (e) => {
    if (document.querySelector('dialog[open]')) return;
    const inSearch = document.activeElement === q;
    const mod = e.ctrlKey || e.metaKey;
    if ((e.key === '/' && !inSearch) || (e.key === 'k' && mod)) {
      e.preventDefault();
      q.focus();
      q.select();
    } else if (e.key === 'Escape') {
      if (state.selected.size) clearSelection();
      else if (q.value) { q.value = ''; q.dispatchEvent(new Event('input')); }
      else q.blur();
    } else if (e.key === 'Enter') {
      const games = targets();
      if (games.length) { e.preventDefault(); download(games); }
    } else if (e.key.startsWith('Arrow')) {
      if (inSearch && e.key !== 'ArrowDown') return;
      e.preventDefault();
      q.blur();
      const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: columns(), ArrowUp: -columns() }[e.key];
      setActive(Math.min(Math.max(state.active + step, 0), state.games.length - 1));
      if (state.active > state.games.length - 3 * columns()) more();
    } else if (inSearch) {
      // typing goes to the search box
    } else if (e.key === ' ') {
      e.preventDefault();
      toggle(state.active);
      state.anchor = state.active;
    } else if (e.key === 'a' && mod) {
      e.preventDefault();
      state.games.forEach((_, i) => toggle(i, true));
    } else if (e.key === ',') {
      openSettings('account');
    } else if (e.key.length === 1 && !mod && !e.altKey) {
      q.focus(); // start typing anywhere to search
    }
  });

  new IntersectionObserver((entries) => {
    if (entries[0].isIntersecting) more();
  }, { root: $('#results'), rootMargin: '600px' }).observe($('#more'));

  // ── lifecycle: the server quits once this window is gone ───────────────────
  setInterval(() => api('/api/ping', {}).catch(() => {}), 5000);
  setInterval(refresh, 20000);
  addEventListener('focus', refresh);
  addEventListener('pagehide', () => {
    navigator.sendBeacon('/api/bye', new Blob([JSON.stringify({ token })], { type: 'text/plain' }));
  });

  (async () => {
    await refresh();
    if (!state.app) return;
    if (!state.app.games && !state.app.building) await startBuild(false);
    else if (state.app.building) pollBuild();
    await search();
    const a = state.app;
    if (!localStorage.onboarded) openOnboarding(a.cookie.logged_in && a.games ? 'manager' : 'welcome');
    else if (!a.cookie.logged_in) openOnboarding(a.games ? 'cookie' : 'catalog');
    else q.focus();
  })();
})();
