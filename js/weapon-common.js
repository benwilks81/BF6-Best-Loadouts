/* global BF6_FIRST_SEEN */
// Shared by the gun grid (home.js) and the gun page (app.js):
// weapon art URLs, the "New" badge rule, and small helpers.
(function () {
  const SAFE_ID = /^[A-Za-z0-9_-]{1,64}$/;
  // A gun shows "New" for this many days after the refresh first saw it.
  // Dates come from js/first-seen.js, written by scripts/first_seen.py.
  const NEW_WINDOW_DAYS = 60;
  const FAV_KEY = 'bf6-best-loadouts-favorites-v1';
  const LEVEL_KEY = 'bf6-best-loadouts-levels-v1';

  const IMG_BASE = 'https://media.battlefield6.gg/cdn-cgi/image/format=auto,quality=80,width=1200/media/';
  const META_IMG = 'https://img.battlefieldmeta.gg';
  // Weapon art: battlefield6.gg media filenames, or full https URLs from battlefieldmeta.gg.
  const IMAGE_FILES = {
    m433: 'AssaultRifle-M433.png',
    b36a4: 'AssaultRifle-B36A4.png',
    sor556: 'AssaultRifle-SOR-556-Mk2.png',
    ak4d: 'AssaultRifle-AK4D.png',
    tr7: 'AssaultRifle-TR7.png',
    kord6p67: 'AssaultRifle-KORD-6P67.png',
    nvo228e: 'AssaultRifle-NVO-228E.png',
    l85a3: 'AssaultRifle-L85A3.png',
    ef88: `${META_IMG}/ef88/gunFullDisplay`,
    vcr2: `${META_IMG}/vcr-2/gunFullDisplay`,
    m16a4: `${META_IMG}/m16a4/gunFullDisplay`,
    mk24: `${META_IMG}/mk-24/gunFullDisplay`,
    m4a1: 'Carbine-M4A1.png',
    m277: 'Carbine-M277.png',
    ak205: 'Carbine-AK-205.png',
    m417a2: 'Carbine-M417-A2.png',
    grtbc: 'Carbine-GRT-BC.png',
    qbz192: 'Carbine-QBZ-192.png',
    sg553r: 'Carbine-SG-553R.png',
    sor300sc: 'Carbine-SOR-300SC.png',
    brod3: `${META_IMG}/brod-3/gunFullDisplay`,
    sgx: 'SMG-SGX.png',
    pw5a3: 'SMG-PW5A3.png',
    pw7a2: 'SMG-PW7A2.png',
    umg40: 'SMG-UMG-40.png',
    usg90: 'SMG-USG-90.png',
    kv9: 'SMG-KV9.png',
    scw10: 'SMG-SCW-10.png',
    sl9: 'SMG-SL9.png',
    cz3a1: `${META_IMG}/cz3a1/gunFullDisplay`,
    pp19: `${META_IMG}/pp-19/gunFullDisplay`,
    rspr: `${META_IMG}/rspr/gunFullDisplay`,
    l110: 'LMG-L110.png',
    drsiar: 'LMG-DRS-IAR.png',
    m60: 'LMG-M60.png',
    rpkm: 'LMG-RPKM.png',
    m123k: 'LMG-M123K.png',
    m250: 'LMG-M250.png',
    kts100: 'LMG-KTS100-MK8.png',
    m240l: 'LMG-M240L.png',
    m121a2: `${META_IMG}/m121-a2/gunFullDisplay`,
    rpk74m: `${META_IMG}/rpk-74m/gunFullDisplay`,
    z84m: `${META_IMG}/z84m/gunFullDisplay`,
    m39emr: 'DMR-M39-EMR.png',
    lmr27: 'DMR-LMR27.png',
    svk86: 'DMR-SVK-86.png',
    svdm: 'DMR-SVDM.png',
    grtcps: `${META_IMG}/grt-cps/gunFullDisplay`,
    vssm: `${META_IMG}/vssm/gunFullDisplay`,
    m2010esr: 'Sniper%20Rifle-M2010-ESR.png',
    sv98: 'Sniper%20Rifle-SV-98.png',
    psr: 'Sniper%20Rifle-PSR.png',
    miniscout: 'SniperRifle-Mini-Scout.png',
    l115: `${META_IMG}/l115/gunFullDisplay`,
    interdictor: `${META_IMG}/interdictor/gunFullDisplay`,
    elr40: `${META_IMG}/elr-40/gunFullDisplay`,
    m87a1: 'Shotgun-M87A1.png',
    m1014: 'Shotgun-M1014.png',
    ks18k: 'Shotgun-185KS-K.png',
    db12: `${META_IMG}/db-12/gunFullDisplay`,
  };

  function resolveImageUrl(file) {
    if (!file) return null;
    if (/^https?:\/\//i.test(file) || file.startsWith('data:')) return file;
    return IMG_BASE + file;
  }

  function weaponImageUrl(weapon, unlocks) {
    if (!weapon) return null;
    if (IMAGE_FILES[weapon.id]) return resolveImageUrl(IMAGE_FILES[weapon.id]);
    // New guns: battlefieldmeta names its art by weapon slug ("Mk 24" -> mk-24).
    const metaId = unlocks?.weapons?.[weapon.id]?.metaId;
    const slug =
      metaId ||
      String(weapon.name || '')
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-+|-+$/g, '');
    return /^[a-z0-9-]{1,64}$/.test(slug) ? `${META_IMG}/${slug}/gunFullDisplay` : null;
  }

  function firstSeen(weaponId) {
    const map = typeof BF6_FIRST_SEEN === 'object' && BF6_FIRST_SEEN ? BF6_FIRST_SEEN : {};
    const raw = map[weaponId];
    if (typeof raw !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(raw)) return null;
    const when = new Date(`${raw}T00:00:00Z`);
    return Number.isNaN(when.getTime()) ? null : when;
  }

  function isNewWeapon(weaponId, now = Date.now()) {
    const when = firstSeen(weaponId);
    if (!when) return false;
    const age = (now - when.getTime()) / 86400000;
    return age >= 0 && age <= NEW_WINDOW_DAYS;
  }

  function formatAdded(weaponId) {
    const when = firstSeen(weaponId);
    if (!when) return '';
    return when.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
  }

  function gunPageUrl(weaponId) {
    return `./gun.html?gun=${encodeURIComponent(weaponId)}`;
  }

  function usableWeapons(weapons) {
    return (weapons ?? [])
      .filter((w) => w && typeof w === 'object' && SAFE_ID.test(w.id) && w.cls !== 'Sidearm')
      .map((w) => ({
        ...w,
        id: String(w.id),
        name: String(w.name ?? w.id).slice(0, 80),
        cls: String(w.cls ?? 'Unknown').slice(0, 40),
        cal: w.cal == null ? '' : String(w.cal).slice(0, 32),
      }));
  }

  function escapeHtml(str) {
    return String(str ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#39;');
  }

  window.BF6_COMMON = Object.freeze({
    SAFE_ID,
    NEW_WINDOW_DAYS,
    FAV_KEY,
    LEVEL_KEY,
    weaponImageUrl,
    firstSeen,
    isNewWeapon,
    formatAdded,
    gunPageUrl,
    usableWeapons,
    escapeHtml,
  });
})();
