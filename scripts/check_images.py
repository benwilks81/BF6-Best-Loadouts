#!/usr/bin/env python3
"""Check that every gun on the site has a picture, and list the ones that don't.

The pages load gun pictures straight from battlefield6.gg and
battlefieldmeta.gg (see weaponImageUrl in js/weapon-common.js). Nothing on
this server stores them, so a gun whose picture is missing upstream just
shows its name panel. This check works out the same address the page would
use for each gun, asks the image host for it, and prints the guns that fail,
so they show up in data/refresh.log.

It only reports: it changes no files, and a failure never stops the refresh.
Run on its own with:  python3 scripts/check_images.py
"""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
COMMON_JS = ROOT / "js" / "weapon-common.js"
WEAPONS_PATH = ROOT / "data" / "weapons.json"
UNLOCKS_PATH = ROOT / "data" / "unlocks.json"

IMG_BASE = "https://media.battlefield6.gg/cdn-cgi/image/format=auto,quality=80,width=1200/media/"
META_IMG = "https://img.battlefieldmeta.gg"
ALLOWED_HOSTS = {"media.battlefield6.gg", "img.battlefieldmeta.gg"}
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
SAFE_SLUG = re.compile(r"^[a-z0-9-]{1,64}$")
USER_AGENT = "bf6-best-loadouts-refresh/1.1"
TIMEOUT = 20
WORKERS = 6


def image_files() -> dict[str, str]:
    """Read the IMAGE_FILES table from js/weapon-common.js."""
    text = COMMON_JS.read_text(encoding="utf-8")
    block = re.search(r"const IMAGE_FILES = \{(.*?)\n\s*\};", text, re.S)
    if not block:
        raise ValueError("IMAGE_FILES table not found in js/weapon-common.js")
    files: dict[str, str] = {}
    for key, value in re.findall(r"^\s*([A-Za-z0-9_]+):\s*([`'][^`'\n]+[`']),", block.group(1), re.M):
        files[key] = value[1:-1].replace("${META_IMG}", META_IMG)
    if not files:
        raise ValueError("IMAGE_FILES table in js/weapon-common.js is empty")
    return files


def image_url(weapon: dict, files: dict[str, str], unlocks: dict) -> str | None:
    """Same rules as weaponImageUrl() in js/weapon-common.js."""
    file = files.get(weapon["id"])
    if file:
        return file if file.startswith("http") else IMG_BASE + file
    meta_id = (unlocks.get(weapon["id"]) or {}).get("metaId")
    slug = meta_id or re.sub(r"^-+|-+$", "", re.sub(r"[^a-z0-9]+", "-", str(weapon.get("name") or "").lower()))
    return f"{META_IMG}/{slug}/gunFullDisplay" if SAFE_SLUG.match(slug or "") else None


def probe(url: str) -> str | None:
    """Return None if the picture loads, else a short reason."""
    if urlparse(url).hostname not in ALLOWED_HOSTS:
        return "not an allowed image host"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            if urlparse(resp.geturl()).hostname not in ALLOWED_HOSTS:
                return "redirected off the image host"
            kind = resp.headers.get("Content-Type", "")
            if not kind.startswith("image/"):
                return f"not an image ({kind or 'no type'})"
            resp.read(1024)
            return None
    except urllib.error.HTTPError as err:
        return f"HTTP {err.code}"
    except Exception as err:  # noqa: BLE001
        return f"no answer ({type(err).__name__})"


def check() -> list[tuple[str, str, str]]:
    """Return (id, name, reason) for every shown gun whose picture fails."""
    weapons = json.loads(WEAPONS_PATH.read_text(encoding="utf-8"))
    weapons = weapons.get("weapons", weapons) if isinstance(weapons, dict) else weapons
    unlocks = {}
    if UNLOCKS_PATH.exists():
        unlocks = json.loads(UNLOCKS_PATH.read_text(encoding="utf-8")).get("weapons") or {}
    files = image_files()
    # The site leaves out sidearms (usableWeapons in js/weapon-common.js).
    shown = [w for w in weapons if isinstance(w, dict) and SAFE_ID.match(str(w.get("id", ""))) and w.get("cls") != "Sidearm"]

    jobs = {}
    missing = []
    for w in shown:
        url = image_url(w, files, unlocks)
        if url:
            jobs[w["id"]] = url
        else:
            missing.append((w["id"], str(w.get("name") or w["id"]), "no picture address"))
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for (wid, url), reason in zip(jobs.items(), pool.map(probe, jobs.values())):
            if reason:
                name = next(str(w.get("name") or wid) for w in shown if w["id"] == wid)
                missing.append((wid, name, f"{reason} at {url}"))
    missing.sort()
    print(f"images: {len(shown) - len(missing)} of {len(shown)} guns have a picture")
    for wid, name, reason in missing:
        print(f"images: missing for {name} ({wid}): {reason}")
    return missing


if __name__ == "__main__":
    try:
        check()
    except Exception as err:  # noqa: BLE001
        print(f"images: check failed ({err})", file=sys.stderr)
        raise SystemExit(1)
