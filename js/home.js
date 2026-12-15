/* global BF6_DATA, BF6_COMMON */
// Home page: every gun as a picture card, grouped by class. Each card links to gun.html?gun=<id>.
(function () {
  const C = BF6_COMMON;
  const esc = C.escapeHtml;
  const DEFAULT_PLAYER_LEVEL = 50;
  const CLASS_ORDER = ['Assault Rifle', 'Carbine', 'SMG', 'LMG', 'DMR', 'Sniper Rifle', 'Shotgun'];

  const els = {
    groups: document.getElementById('gunGroups'),
    nav: document.getElementById('classNav'),
    filter: document.getElementById('gunFilter'),
    playerLevel: document.getElementById('playerLevel'),
    dataAge: document.getElementById('dataAge'),
    changelog: document.getElementById('changelog'),
    changelogPatch: document.getElementById('changelogPatch'),
    changelogList: document.getElementById('changelogList'),
    changelogLink: document.getElementById('changelogLink'),
    changelogMore: document.getElementById('changelogMore'),
    changelogMoreLabel: document.getElementById('changelogMoreLabel'),
    changelogMoreList: document.getElementById('changelogMoreList'),
  };
  // Notes shown before "Show all": fewer on phones so the guns stay near the top.
  const PATCH_PREVIEW = window.matchMedia('(max-width: 640px)').matches ? 2 : 4;

  // Old links used index.html?gun=<id>; send them to the gun page.
  const legacyGun = new URLSearchParams(location.search).get('gun');
  if (legacyGun && C.SAFE_ID.test(legacyGun)) {
    const params = new URLSearchParams(location.search);
    location.replace(`./gun.html?${params.toString()}`);
    return;
  }

  if (!window.BF6_DATA) {
    els.groups.innerHTML = '<p class="status is-error">Gun data is missing. Run the data refresh script.</p>';
    return;
  }

  const weapons = C.usableWeapons(BF6_DATA.weapons);
  const unlocks = BF6_DATA.unlocks && typeof BF6_DATA.unlocks === 'object' ? BF6_DATA.unlocks : null;
  const state = {
    filter: '',
    playerLevel: loadLevels().playerLevel,
    favorites: loadFavoriteIds(),
  };

  els.playerLevel.value = String(state.playerLevel);
  renderAll();
  renderChangelog();
  renderDataAge(BF6_DATA.refreshedAt);

  els.filter.addEventListener('input', () => {
    state.filter = els.filter.value;
    renderAll();
  });
  els.playerLevel.addEventListener('change', onLevelChange);
  els.playerLevel.addEventListener('input', onLevelChange);
  // Favourites can change on the gun page; refresh when coming back via Back.
  window.addEventListener('pageshow', (event) => {
    if (!event.persisted) return;
    state.favorites = loadFavoriteIds();
    state.playerLevel = loadLevels().playerLevel;
    els.playerLevel.value = String(state.playerLevel);
    renderAll();
  });

  function onLevelChange() {
    const n = Math.floor(Number(els.playerLevel.value));
    if (!Number.isFinite(n) || n < 1) return;
    state.playerLevel = Math.min(n, 9999);
    saveLevels();
    renderAll();
  }

  function loadLevels() {
    try {
      const parsed = JSON.parse(localStorage.getItem(C.LEVEL_KEY) || '{}');
      const n = Math.floor(Number(parsed.playerLevel));
      return { ...parsed, playerLevel: Number.isFinite(n) && n >= 1 ? n : DEFAULT_PLAYER_LEVEL };
    } catch {
      return { playerLevel: DEFAULT_PLAYER_LEVEL };
    }
  }

  function saveLevels() {
    try {
      const prev = JSON.parse(localStorage.getItem(C.LEVEL_KEY) || '{}');
      localStorage.setItem(C.LEVEL_KEY, JSON.stringify({ ...prev, playerLevel: state.playerLevel }));
    } catch {
      /* ignore quota / private mode */
    }
  }

  function loadFavoriteIds() {
    try {
      const parsed = JSON.parse(localStorage.getItem(C.FAV_KEY) || '[]');
      if (!Array.isArray(parsed)) return [];
      return parsed.map((f) => f?.weaponId).filter((id) => typeof id === 'string' && C.SAFE_ID.test(id));
    } catch {
      return [];
    }
  }

  function unlockLevel(id) {
    const n = Number(unlocks?.weapons?.[id]?.unlockAtPlayerLevel);
    return Number.isFinite(n) ? n : null;
  }

  function classRank(cls) {
    const i = CLASS_ORDER.indexOf(cls);
    return i === -1 ? CLASS_ORDER.length : i;
  }

  function slug(text) {
    return String(text).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  }

  function matches(w, q) {
    return !q || `${w.name} ${w.cls} ${w.cal} ${w.id}`.toLowerCase().includes(q);
  }

  function renderAll() {
    const q = state.filter.trim().toLowerCase();
    const shown = weapons.filter((w) => matches(w, q));
    const byName = (a, b) => a.name.localeCompare(b.name);

    const groups = [];
    const favs = state.favorites
      .map((id) => shown.find((w) => w.id === id))
      .filter(Boolean);
    if (favs.length) groups.push({ id: 'favourites', title: 'Favourites', guns: favs });

    const fresh = shown
      .filter((w) => C.isNewWeapon(w.id))
      .sort((a, b) => (C.firstSeen(b.id) - C.firstSeen(a.id)) || byName(a, b));
    if (fresh.length) {
      groups.push({
        id: 'new',
        title: 'New guns',
        note: `Added in the last ${C.NEW_WINDOW_DAYS} days`,
        guns: fresh,
      });
    }

    const byClass = new Map();
    for (const w of shown) {
      if (!byClass.has(w.cls)) byClass.set(w.cls, []);
      byClass.get(w.cls).push(w);
    }
    [...byClass.keys()]
      .sort((a, b) => classRank(a) - classRank(b) || a.localeCompare(b))
      .forEach((cls) => groups.push({ id: slug(cls), title: cls, guns: byClass.get(cls).sort(byName) }));

    els.nav.innerHTML = groups
      .map((g) => `<a href="#group-${esc(g.id)}">${esc(g.title)} <span>${g.guns.length}</span></a>`)
      .join('');

    if (!groups.length) {
      els.groups.innerHTML = `<p class="empty">No guns match “${esc(state.filter.trim())}”.</p>`;
      return;
    }

    els.groups.innerHTML = groups
      .map(
        (g) => `
          <section class="gun-group" id="group-${esc(g.id)}" aria-labelledby="group-${esc(g.id)}-title">
            <div class="gun-group-head">
              <h2 id="group-${esc(g.id)}-title">${esc(g.title)}</h2>
              ${g.note ? `<p>${esc(g.note)}</p>` : ''}
            </div>
            <ul class="gun-grid">${g.guns.map(gunCard).join('')}</ul>
          </section>
        `
      )
      .join('');

    els.groups.querySelectorAll('img[data-fallback]').forEach((img) => {
      img.addEventListener('error', () => img.closest('.gun-card-art')?.classList.add('is-missing'), { once: true });
    });
  }

  function gunCard(w) {
    const url = C.weaponImageUrl(w, unlocks);
    const unlockAt = unlockLevel(w.id);
    const locked = unlockAt != null && state.playerLevel < unlockAt;
    const isNew = C.isNewWeapon(w.id);
    const fav = state.favorites.includes(w.id);
    const added = isNew ? C.formatAdded(w.id) : '';
    const badges = [
      isNew ? `<span class="badge-new">New</span><span class="visually-hidden">, added ${esc(added)}</span>` : '',
      fav ? '<span class="badge-fav" aria-label="Favourite">★</span>' : '',
    ].join('');
    const unlock =
      unlockAt == null
        ? ''
        : `<span class="gun-card-unlock${locked ? ' is-locked' : ''}">${locked ? 'Locked · ' : ''}Player lvl ${esc(unlockAt)}</span>`;

    return `
      <li>
        <a class="gun-card${locked ? ' is-locked' : ''}" href="${esc(C.gunPageUrl(w.id))}">
          <span class="gun-card-art">
            ${
              url
                ? `<img src="${esc(url)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" data-fallback />`
                : ''
            }
            <span class="gun-card-noart" aria-hidden="true">${esc(w.name)}</span>
          </span>
          <span class="gun-card-body">
            <span class="gun-card-title">
              <span class="gun-card-name">${esc(w.name)}</span>
              ${badges}
            </span>
            <span class="gun-card-meta">${esc(w.cls)}${w.cal ? ` · ${esc(w.cal)}` : ''}</span>
            ${unlock}
          </span>
        </a>
      </li>
    `;
  }

  function renderChangelog() {
    const log = BF6_DATA.changelog;
    const ok =
      log &&
      typeof log.title === 'string' &&
      typeof log.url === 'string' &&
      log.url.startsWith('https://www.ea.com/') &&
      Array.isArray(log.bullets) &&
      log.bullets.length;
    if (!ok) {
      els.changelog.hidden = true;
      return;
    }
    const notes = log.bullets.map((b) => String(b?.text ?? '').slice(0, 300)).filter(Boolean);
    const item = (text) => `<li>${esc(text)}</li>`;
    els.changelog.hidden = false;
    els.changelogPatch.textContent = `${log.title}${log.dateLabel ? ` · ${log.dateLabel}` : ''}`;
    els.changelogLink.href = log.url;
    els.changelogList.innerHTML = notes.slice(0, PATCH_PREVIEW).map(item).join('');
    const rest = notes.slice(PATCH_PREVIEW);
    els.changelogMore.hidden = rest.length === 0;
    els.changelogMoreLabel.textContent = `Show all ${notes.length} weapon notes`;
    els.changelogMoreList.innerHTML = rest.map(item).join('');
  }

  function renderDataAge(iso) {
    const when = new Date(iso);
    if (!iso || Number.isNaN(when.getTime())) {
      els.dataAge.textContent = 'data age unknown';
      return;
    }
    const days = Math.max(0, Math.floor((Date.now() - when.getTime()) / 86400000));
    const stamp = when.toLocaleString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
    const age = days === 0 ? 'today' : days === 1 ? '1 day ago' : `${days} days ago`;
    els.dataAge.textContent = `data refreshed ${stamp} (${age})`;
    if (days >= 10) els.dataAge.classList.add('is-stale');
  }
})();
