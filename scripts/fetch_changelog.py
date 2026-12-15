#!/usr/bin/env python3
"""Discover and fetch the latest BF6 game-update patch notes from ea.com.

The version is fluid: starting from the newest version we know about (hub page
links plus the previously saved changelog), we probe upward until no newer
article exists. EA skips numbers (1.4.3.0 was followed by 2.1.1.0), so each
step tries a small grid of nearby versions, not just the next one. EA returns a
real 404 for updates that don't exist, so probing is reliable.

Each weapon note is tagged with the ids of the guns it names, using the names
in data/weapons.json, so the gun pages can show the notes for that gun.

Security notes (same posture as refresh_data.py):
- Only https://www.ea.com is fetched; redirects off-host are rejected.
- Extracted text is length-capped and tag-stripped; output is plain JSON.
"""

from __future__ import annotations

import html as html_mod
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG_PATH = ROOT / "data" / "changelog.json"
WEAPONS_PATH = ROOT / "data" / "weapons.json"

ALLOWED_HOST = "www.ea.com"
NEWS_BASE = f"https://{ALLOWED_HOST}/games/battlefield/battlefield-6/news"
SLUG_PREFIX = "battlefield-6-game-update-"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/128.0 Safari/537.36"
)
MAX_HTML_BYTES = 4 * 1024 * 1024
MAX_PROBES = 80
MAX_BULLETS = 60
MAX_BULLET_CHARS = 280
# Section header that marks weapon notes inside the CHANGELOG block
# ("WEAPONS" in older notes, "WEAPONS:" since 2.x).
WEAPON_HEADER = re.compile(r"<strong[^>]*>\s*WEAPONS\s*:?\s*</strong>", re.I)
# Top-level categories that end the WEAPONS section. Gun names are also bold
# capitals (BROD3, PSR), so only these words (or a header with "&") count.
CATEGORY_WORDS = {
    "PLAYER", "SOLDIER", "VEHICLES", "GADGETS", "PROGRESSION", "SETTINGS", "PORTAL",
    "AUDIO", "COMPETITIVE", "GAMEPLAY", "GENERAL", "MAPS", "MODES", "REDSEC",
    "NETWORKING", "STABILITY", "PERFORMANCE", "CONSOLE", "PC", "ACCESSIBILITY", "SQUADS",
}


class HostLimitedRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        host = urlparse(newurl).hostname
        if host != ALLOWED_HOST:
            raise urllib.error.HTTPError(
                newurl, code, f"redirect blocked to unexpected host: {host}", headers, fp
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(HostLimitedRedirectHandler)


def fetch(url: str) -> str | None:
    """Return page HTML, or None on 404 (article doesn't exist)."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != ALLOWED_HOST:
        raise ValueError(f"refusing to fetch non-allowlisted URL: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with OPENER.open(req, timeout=60) as resp:
            raw = resp.read(MAX_HTML_BYTES + 1)
            if len(raw) > MAX_HTML_BYTES:
                raise ValueError("response exceeds size limit")
            return raw.decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return None
        raise


def version_to_slug(version: tuple[int, ...]) -> str:
    return SLUG_PREFIX + "-".join(str(p) for p in version)


def slug_to_url(slug: str) -> str:
    return f"{NEWS_BASE}/{slug}"


def parse_version(text: str) -> tuple[int, ...] | None:
    m = re.fullmatch(r"(\d+)[.-](\d+)[.-](\d+)[.-](\d+)", text.strip())
    if not m:
        return None
    parts = tuple(int(g) for g in m.groups())
    if any(p > 999 for p in parts):
        return None
    return parts


def hub_versions() -> list[tuple[int, ...]]:
    """Versions of game-update articles linked from the news hub."""
    try:
        page = fetch(NEWS_BASE)
    except Exception as err:  # noqa: BLE001
        print(f"changelog: hub fetch failed ({err}); continuing with known version", file=sys.stderr)
        return []
    if not page:
        return []
    found = set()
    for m in re.finditer(re.escape(SLUG_PREFIX) + r"(\d+(?:-\d+){3})", page):
        v = parse_version(m.group(1))
        if v:
            found.add(v)
    return sorted(found)


def next_candidates(v: tuple[int, ...]) -> list[tuple[int, ...]]:
    """Nearby newer versions, smallest first. Covers skipped numbers such as
    1.4.3.0 -> 2.1.1.0 (no 1.5.x or 2.0.x was ever published)."""
    a, b, c, d = v
    cands = {(a, b, c, d + 1), (a, b, c, d + 2), (a, b, c, d + 5)}
    cands |= {(a, b, c + i, 0) for i in range(1, 4)}
    cands |= {(a, b + i, j, 0) for i in range(1, 3) for j in range(0, 4)}
    cands |= {(a + 1, i, j, 0) for i in range(0, 3) for j in range(0, 4)}
    return sorted(x for x in cands if x > v)


def article_exists(version: tuple[int, ...]) -> str | None:
    """Return the article HTML if this version's page exists, else None."""
    page = fetch(slug_to_url(version_to_slug(version)))
    if page is None:
        return None
    dotted = ".".join(str(p) for p in version)
    if f"GAME UPDATE {dotted}" not in page.upper():
        # Soft page without matching content — treat as missing.
        return None
    return page


def discover_latest(start: tuple[int, ...]) -> tuple[tuple[int, ...], str] | None:
    """Walk upward from `start` until no newer game-update article exists."""
    best = start
    best_page = article_exists(best)
    probes = 0
    moved = True
    while moved and probes < MAX_PROBES:
        moved = False
        for cand in next_candidates(best):
            probes += 1
            time.sleep(0.3)  # be polite
            try:
                page = article_exists(cand)
            except Exception as err:  # noqa: BLE001
                print(f"changelog: probe {cand} failed ({err})", file=sys.stderr)
                continue
            if page is not None:
                best, best_page = cand, page
                moved = True
                break
            if probes >= MAX_PROBES:
                break
    if best_page is None:
        return None
    return best, best_page


def strip_tags(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", " ", fragment)
    text = html_mod.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


class _WeaponSection(HTMLParser):
    """Collect weapon notes from the HTML that follows the WEAPONS header.

    Notes come as leaf <li> items. A gun can head a group of notes in three
    ways, all seen in EA's notes: <p><em>NSW4</em></p> or <p><strong>BROD3</strong></p>
    before a <ul>, or <li><strong>Z84M</strong><ul>...</ul></li>. Those headings are
    kept as a prefix ("NSW4: ...") so each note says which gun it is about.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.notes: list[str] = []
        self.done = False
        self._p_text: list[str] | None = None
        self._p_only_emph = True
        self._emph = 0
        self._heading = ""  # from <p><em>X</em></p>, applies to the next <ul>
        self._li_stack: list[dict] = []
        self._ul_heading: list[str] = []

    def handle_starttag(self, tag, attrs):  # noqa: ANN001
        if self.done:
            return
        if tag == "p":
            self._p_text, self._p_only_emph = [], True
        elif tag in ("em", "strong", "b", "i"):
            self._emph += 1
        elif tag == "ul":
            parent = self._li_stack[-1] if self._li_stack else None
            if parent is not None:
                parent["has_ul"] = True
                raw = "".join(parent["text"])
                head = _clean_heading(raw) if _looks_like_gun(raw) else ""
            else:
                head = self._heading
            self._ul_heading.append(head)
        elif tag == "li":
            self._li_stack.append({"text": [], "has_ul": False})

    def handle_endtag(self, tag):  # noqa: ANN001
        if self.done:
            return
        if tag in ("em", "strong", "b", "i"):
            self._emph = max(0, self._emph - 1)
        elif tag == "p" and self._p_text is not None:
            text = _squash("".join(self._p_text))
            self._p_text = None
            if not text:
                return
            if _is_category(text):
                self.done = True
            elif self._p_only_emph and _looks_like_gun(text):
                self._heading = _clean_heading(text)
        elif tag == "ul":
            if self._ul_heading:
                self._ul_heading.pop()
            if not self._li_stack:
                self._heading = ""
        elif tag == "li" and self._li_stack:
            item = self._li_stack.pop()
            if item["has_ul"]:
                return
            text = _squash("".join(item["text"]))
            if len(text) < 10 or text.lower().startswith("developer comment"):
                return
            head = next((h for h in reversed(self._ul_heading) if h), "")
            if head and head.lower() not in text.lower()[: len(head) + 2]:
                text = f"{head}: {text}"
            self.notes.append(text[:MAX_BULLET_CHARS])

    def handle_data(self, data):  # noqa: ANN001
        if self.done:
            return
        if self._li_stack:
            self._li_stack[-1]["text"].append(data)
        if self._p_text is not None:
            self._p_text.append(data)
            if data.strip() and not self._emph:
                self._p_only_emph = False


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _clean_heading(text: str) -> str:
    """'Interdictor Balance Updates:' -> 'Interdictor'."""
    t = _squash(text).rstrip(":").strip()
    t = re.sub(r"\s+(balance\s+)?(updates?|changes)$", "", t, flags=re.I)
    return t[:40]


def _looks_like_gun(text: str) -> bool:
    """A group heading that names a gun ("NSW4", "Mini Scout:"), not a
    sentence or a section title such as "Weapon & Attachment Balance Updates"."""
    t = _clean_heading(text)
    return 2 <= len(t) <= 20 and len(t.split()) <= 3


def _is_category(text: str) -> bool:
    t = text.rstrip(":").strip()
    if not t or t != t.upper() or not re.fullmatch(r"[A-Z &]{2,30}", t):
        return False
    return "&" in t or t in CATEGORY_WORDS


def extract_bullets(page: str) -> list[str]:
    """Weapon notes from the CHANGELOG block's WEAPONS section."""
    pos = page.find('id="changelog"')
    tail = page[pos:] if pos >= 0 else page
    m = WEAPON_HEADER.search(tail)
    if not m:
        return []
    parser = _WeaponSection()
    # Start inside the header's <p>; feed a bounded slice of the page.
    parser.feed(tail[m.end(): m.end() + 400_000])
    parser.close()
    return parser.notes[:MAX_BULLETS]


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def load_weapon_names() -> dict[str, str]:
    """Normalised gun name/id -> weapon id, from data/weapons.json."""
    try:
        weapons = json.loads(WEAPONS_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    names: dict[str, str] = {}
    for w in weapons if isinstance(weapons, list) else []:
        if not isinstance(w, dict) or not isinstance(w.get("id"), str):
            continue
        wid = w["id"]
        for key in (_norm(str(w.get("name", ""))), _norm(wid)):
            if len(key) >= 3:
                names.setdefault(key, wid)
    return names


def weapons_named(text: str, names: dict[str, str]) -> list[str] | None:
    """Ids of the guns a note names. Matches runs of 1-3 words, so "MK1 MOD 0",
    "Mk 24", "M/60" and "SV-98" all find their gun."""
    tokens = [_norm(t) for t in re.findall(r"[A-Za-z0-9]+(?:[-/.][A-Za-z0-9]+)*", text)]
    found: list[str] = []
    for i in range(len(tokens)):
        for n in (1, 2, 3):
            key = "".join(tokens[i : i + n])
            wid = names.get(key)
            if wid and wid not in found:
                found.append(wid)
    return found or None


def extract_title_and_date(page: str, version: tuple[int, ...]) -> tuple[str, str]:
    dotted = ".".join(str(p) for p in version)
    title = f"Update {dotted}"
    m = re.search(r'"title":"(BATTLEFIELD 6 GAME UPDATE [^"]{1,40})"', page)
    title_pos = m.start() if m else -1
    if m:
        title = m.group(1).title().replace("Battlefield 6 ", "")

    date_label = ""
    dates = [(mm.start(), mm.group(1)) for mm in re.finditer(r'"publishingDate":"([^"]+)"', page)]
    if dates:
        # The article's own date sits nearest its title in the embedded JSON.
        anchor = title_pos if title_pos >= 0 else 0
        _, iso = min(dates, key=lambda item: abs(item[0] - anchor))
        try:
            dt = datetime.fromisoformat(iso)
            date_label = f"{dt.day} {dt:%b %Y}"
        except ValueError:
            date_label = ""
    return title, date_label


def build_changelog(known_version_id: str | None) -> dict | None:
    """Return the latest changelog dict, or None if nothing could be found."""
    known = parse_version(known_version_id or "") or (1, 0, 0, 0)
    candidates = hub_versions() + [known]
    start = max(candidates)
    found = discover_latest(start)
    if found is None:
        return None
    version, page = found
    dotted = ".".join(str(p) for p in version)
    title, date_label = extract_title_and_date(page, version)
    bullets = extract_bullets(page)
    if not bullets:
        print(f"changelog: no weapon notes found in {dotted}", file=sys.stderr)
        bullets = ["Weapon-facing notes not detected — read the full patch notes."]
    names = load_weapon_names()
    return {
        "id": dotted,
        "title": title,
        "dateLabel": date_label,
        "url": slug_to_url(version_to_slug(version)),
        "bullets": [{"text": b, "weapons": weapons_named(b, names)} for b in bullets],
    }


def main() -> int:
    prev = None
    if CHANGELOG_PATH.exists():
        try:
            prev = json.loads(CHANGELOG_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            prev = None
    log = build_changelog((prev or {}).get("id"))
    if log is None:
        print("changelog: no update article found")
        return 1
    CHANGELOG_PATH.write_text(json.dumps(log, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"changelog: {log['title']} ({log['dateLabel']}) — {len(log['bullets'])} bullets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
