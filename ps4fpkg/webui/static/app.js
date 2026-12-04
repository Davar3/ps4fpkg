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

  // ── app state, settings, connect ───────────────────────────────────────────
  async function refresh() {
    const wasBuilding = state.app?.building;
    try {
      state.app = await api('/api/state');
    } catch {
      return;
    }
    renderRegions();
    renderSettings();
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

  function renderSettings() {
    const a = state.app;
    $('#connState').textContent = a.connected ? 'Connected' : 'Not connected';
    $('#openConnect').textContent = a.connected ? 'Reconnect' : 'Connect';
    for (const b of $('#via').children) {
      b.className = b.dataset.via === via() ? 'on' : '';
      b.disabled = b.dataset.via === 'fdm' && !a.managers.fdm;
    }
    $('#catalogState').textContent = a.building ? 'Updating' : `${a.games.toLocaleString()} games`;
    $('#update').disabled = a.building;
  }

  function openConnect() {
    $('#settings').close();
    $('#connectError').hidden = true;
    $('#connect').showModal();
  }

  async function connect(text) {
    const error = $('#connectError');
    error.hidden = true;
    $('#paste').disabled = true;
    try {
      await api('/api/cookies', { text });
      $('#connect').close();
      toast('Connected');
      refresh();
    } catch (e) {
      error.textContent = e.message;
      error.hidden = false;
    } finally {
      $('#paste').disabled = false;
    }
  }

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

  $('#openSettings').addEventListener('click', () => $('#settings').showModal());
  $('#openConnect').addEventListener('click', openConnect);
  $('#via').addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b || b.disabled) return;
    localStorage.via = b.dataset.via;
    renderSettings();
    renderDetail();
  });
  $('#update').addEventListener('click', async () => {
    await api('/api/build', {}).catch((e) => toast(e.message, true));
    refresh();
  });

  for (const dialog of document.querySelectorAll('dialog')) {
    dialog.addEventListener('click', (e) => { if (e.target === dialog) dialog.close(); });
  }
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-link]');
    if (b) api('/api/open', { link: b.dataset.link }).catch((err) => toast(err.message, true));
  });
  $('#paste').addEventListener('click', async () => {
    try {
      connect((await api('/api/clipboard')).text);
    } catch (e) {
      $('#connectError').textContent = e.message;
      $('#connectError').hidden = false;
    }
  });
  document.addEventListener('paste', (e) => {
    const text = e.clipboardData?.getData('text');
    if ($('#connect').open && text) {
      e.preventDefault();
      connect(text);
    }
  });
  $('#later').addEventListener('click', () => {
    sessionStorage.later = '1';
    $('#connect').close();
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
      $('#settings').showModal();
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
    if (state.app && !state.app.games && !state.app.building) {
      await api('/api/build', {}).catch(() => {});
      await refresh();
    }
    await search();
    if (state.app && !state.app.connected && !sessionStorage.later) openConnect();
    else q.focus();
  })();
})();
