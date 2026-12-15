#!/usr/bin/env python3
"""Download BF6 weapon/attachment data and rebuild js/embedded-data.js.

Uses local files + ETag cache so unchanged upstream data is not re-downloaded
or re-embedded. Run this after every game patch (new guns / attachments / stat
changes), not only on the daily timer — the browser always reads the local
embedded copy.

Security notes:
- Upstream host/path is fixed; redirects off that host are rejected.
- JSON is schema-checked before write/embed.
- Writes are atomic (temp + replace) and confined under data/ and js/.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
JS_DIR = ROOT / "js"
OUT_PATH = JS_DIR / "embedded-data.js"
META_PATH = DATA_DIR / "last-refresh.json"
ETAG_PATH = DATA_DIR / ".etag-cache.json"

ALLOWED_HOST = "raw.githubusercontent.com"
BASE = f"https://{ALLOWED_HOST}/raymdl/BF6-Weapon-Analyzer/main/data/"
FILES = (
    "weapons.json",
    "attachments.json",
    "balance_tables.json",
    "ammo.json",
    "ballistics.json",
    "recoil_decay.json",
)
EMBED_FILES = (
    "weapons.json",
    "attachments.json",
    "balance_tables.json",
    "ammo.json",
    "unlocks.json",
)
UNLOCKS_PATH = DATA_DIR / "unlocks.json"
CHANGELOG_PATH = DATA_DIR / "changelog.json"
SAFE_ID = __import__("re").compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_JSON_BYTES = 8 * 1024 * 1024


class HostLimitedRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        host = urlparse(newurl).hostname
        if host != ALLOWED_HOST:
            raise urllib.error.HTTPError(
                newurl,
                code,
                f"redirect blocked to unexpected host: {host}",
                headers,
                fp,
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(HostLimitedRedirectHandler)


def load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def safe_under(base: Path, name: str) -> Path:
    if name not in FILES:
        raise ValueError(f"disallowed filename: {name}")
    if "/" in name or "\\" in name or name.startswith("."):
        raise ValueError(f"unsafe filename: {name}")
    path = (base / name).resolve()
    if not path.is_relative_to(base.resolve()):
        raise ValueError(f"path escapes base: {path}")
    return path


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    ) as tmp:
        tmp.write(text)
        tmp_path = Path(tmp.name)
    tmp_path.replace(path)


def require_mapping(value: Any, label: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    return value


def require_list(value: Any, label: str) -> list:
    if not isinstance(value, list):
        raise ValueError(f"{label} must be an array")
    return value


def require_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not SAFE_ID.match(value):
        raise ValueError(f"{label} has invalid id: {value!r}")
    return value


def require_number(value: Any, label: str) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} pts must be numeric, got {type(value).__name__}")
    if not (-1e6 < float(value) < 1e6):
        raise ValueError(f"{label} pts out of range")


def validate_attachment_list(items: Any, label: str) -> None:
    for item in require_list(items, label):
        obj = require_mapping(item, label)
        require_id(obj.get("id"), label)
        name = obj.get("name")
        if name is not None and (not isinstance(name, str) or len(name) > 120):
            raise ValueError(f"{label} has invalid name")
        require_number(obj.get("pts"), f"{label}:{obj.get('id')}")


def validate_weapons(data: Any) -> list:
    weapons = require_list(data, "weapons.json")
    if not weapons:
        raise ValueError("weapons.json is empty")
    if len(weapons) > 500:
        raise ValueError("weapons.json unexpectedly large")
    for weapon in weapons:
        obj = require_mapping(weapon, "weapon")
        require_id(obj.get("id"), "weapon")
        if not isinstance(obj.get("name"), str) or not obj["name"] or len(obj["name"]) > 80:
            raise ValueError(f"weapon {obj.get('id')} has invalid name")
        if not isinstance(obj.get("cls"), str) or not obj["cls"] or len(obj["cls"]) > 40:
            raise ValueError(f"weapon {obj.get('id')} has invalid class")
    return weapons


def validate_attachments(data: Any) -> dict:
    att = require_mapping(data, "attachments.json")
    for key in (
        "MUZZLES",
        "BARRELS",
        "GRIPS",
        "LASERS",
        "LIGHTS",
        "SIGHTS",
        "ERGOS",
        "WEAPON_ATTS",
        "WEAPON_MAG",
    ):
        if key not in att:
            raise ValueError(f"attachments.json missing {key}")
    for key in ("MUZZLES", "BARRELS", "GRIPS", "LASERS", "LIGHTS", "SIGHTS", "ERGOS"):
        validate_attachment_list(att[key], key)
    weapon_atts = require_mapping(att["WEAPON_ATTS"], "WEAPON_ATTS")
    if not weapon_atts:
        raise ValueError("WEAPON_ATTS is empty")
    for wid, slots in weapon_atts.items():
        require_id(wid, "WEAPON_ATTS")
        require_mapping(slots, f"WEAPON_ATTS.{wid}")
    return att


def validate_balance(data: Any) -> dict:
    return require_mapping(data, "balance_tables.json")


def validate_ammo(data: Any) -> dict:
    ammo = require_mapping(data, "ammo.json")
    if "AMMO" in ammo:
        validate_attachment_list(ammo["AMMO"], "AMMO")
    if "WEAPON_AMMO" in ammo:
        require_mapping(ammo["WEAPON_AMMO"], "WEAPON_AMMO")
    return ammo


def validate_recoil_decay(data: Any):
    if not isinstance(data, (dict, list)):
        raise ValueError("recoil_decay.json must be object or array")
    return data


def validate_changelog(data: Any) -> dict:
    log = require_mapping(data, "changelog.json")
    for key in ("id", "title", "url"):
        if not isinstance(log.get(key), str) or not log[key] or len(log[key]) > 200:
            raise ValueError(f"changelog.{key} invalid")
    if not log["url"].startswith("https://www.ea.com/"):
        raise ValueError("changelog.url must be an ea.com link")
    if not isinstance(log.get("dateLabel", ""), str):
        raise ValueError("changelog.dateLabel invalid")
    bullets = require_list(log.get("bullets"), "changelog.bullets")
    if not bullets or len(bullets) > 60:
        raise ValueError("changelog.bullets out of range")
    for b in bullets:
        obj = require_mapping(b, "changelog bullet")
        if not isinstance(obj.get("text"), str) or not obj["text"] or len(obj["text"]) > 300:
            raise ValueError("changelog bullet text invalid")
        weapons = obj.get("weapons")
        if weapons is not None:
            for wid in require_list(weapons, "changelog bullet weapons")[:20]:
                require_id(wid, "changelog bullet weapons")
    return log


def validate_unlocks(data: Any) -> dict:
    unlocks = require_mapping(data, "unlocks.json")
    weapons = require_mapping(unlocks.get("weapons"), "unlocks.weapons")
    if not weapons:
        raise ValueError("unlocks.json has no weapons")
    if len(weapons) > 500:
        raise ValueError("unlocks.json unexpectedly large")
    for wid, entry in weapons.items():
        require_id(wid, "unlocks.weapons")
        obj = require_mapping(entry, f"unlocks.weapons.{wid}")
        level = obj.get("unlockAtPlayerLevel")
        if level is None or isinstance(level, bool) or not isinstance(level, (int, float)):
            raise ValueError(f"unlocks.weapons.{wid} missing unlockAtPlayerLevel")
        if not (0 <= float(level) <= 100):
            raise ValueError(f"unlocks.weapons.{wid} unlockAtPlayerLevel out of range")
        atts = require_mapping(obj.get("attachments"), f"unlocks.weapons.{wid}.attachments")
        for slot, levels in atts.items():
            if not isinstance(slot, str) or not slot or len(slot) > 32:
                raise ValueError(f"unlocks.weapons.{wid} has invalid slot")
            slot_map = require_mapping(levels, f"unlocks.weapons.{wid}.attachments.{slot}")
            for att_id, att_level in slot_map.items():
                require_id(att_id, f"unlocks.{wid}.{slot}")
                if isinstance(att_level, bool) or not isinstance(att_level, (int, float)):
                    raise ValueError(f"unlocks.{wid}.{slot}.{att_id} level must be numeric")
                if not (0 <= float(att_level) <= 100):
                    raise ValueError(f"unlocks.{wid}.{slot}.{att_id} level out of range")
        challenge = obj.get("challengeAttachments")
        if challenge is not None:
            challenge_map = require_mapping(challenge, f"unlocks.weapons.{wid}.challengeAttachments")
            for slot, ids in challenge_map.items():
                if not isinstance(slot, str) or not slot or len(slot) > 32:
                    raise ValueError(f"unlocks.weapons.{wid} has invalid challenge slot")
                for att_id in require_list(ids, f"unlocks.weapons.{wid}.challengeAttachments.{slot}"):
                    require_id(att_id, f"unlocks.{wid}.challenge.{slot}")
    return unlocks


VALIDATORS = {
    "weapons.json": validate_weapons,
    "attachments.json": validate_attachments,
    "balance_tables.json": validate_balance,
    "ammo.json": validate_ammo,
    "ballistics.json": lambda data: require_mapping(data, "ballistics.json"),
    "recoil_decay.json": validate_recoil_decay,
    "unlocks.json": validate_unlocks,
}


def parse_and_validate(name: str, body: str) -> Any:
    if len(body.encode("utf-8")) > MAX_JSON_BYTES:
        raise ValueError(f"{name} exceeds size limit")
    try:
        data = json.loads(body)
    except json.JSONDecodeError as err:
        raise ValueError(f"{name} is not valid JSON: {err}") from err
    validator = VALIDATORS.get(name)
    if validator:
        validator(data)
    return data


def fetch_conditional(url: str, etag: str | None, last_modified: str | None) -> tuple[str | None, dict]:
    """Return (body_or_None_if_unchanged, response_headers_of_interest)."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != ALLOWED_HOST:
        raise ValueError(f"refusing to fetch non-allowlisted URL: {url}")

    headers = {"User-Agent": "bf6-best-loadouts-refresh/1.1"}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified

    req = urllib.request.Request(url, headers=headers)
    try:
        with OPENER.open(req, timeout=60) as resp:
            final_host = urlparse(resp.geturl()).hostname
            if final_host != ALLOWED_HOST:
                raise ValueError(f"unexpected final host: {final_host}")
            raw = resp.read()
            if len(raw) > MAX_JSON_BYTES:
                raise ValueError("response exceeds size limit")
            body = raw.decode("utf-8")
            return body, {
                "etag": resp.headers.get("ETag"),
                "lastModified": resp.headers.get("Last-Modified"),
                "status": getattr(resp, "status", 200),
            }
    except urllib.error.HTTPError as err:
        if err.code == 304:
            return None, {
                "etag": etag,
                "lastModified": last_modified,
                "status": 304,
            }
        raise


def refresh_unlocks() -> bool:
    """Fetch unlock levels from battlefieldmeta. Return True if file changed."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from fetch_unlocks import build_unlocks  # noqa: WPS433
    except Exception as err:  # noqa: BLE001
        raise RuntimeError(f"unable to import fetch_unlocks: {err}") from err

    before = UNLOCKS_PATH.read_text(encoding="utf-8") if UNLOCKS_PATH.exists() else ""
    payload = build_unlocks()
    validate_unlocks(payload)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if text == before:
        print("unchanged data/unlocks.json")
        return False
    atomic_write_text(UNLOCKS_PATH, text)
    print(f"updated data/unlocks.json ({len(payload['weapons'])} weapons)")
    return True


def refresh_changelog() -> bool:
    """Discover the latest EA game-update patch notes. Return True if changed.

    Failures are non-fatal: the previous changelog.json (if any) is kept and
    the site falls back to its built-in notes.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from fetch_changelog import build_changelog  # noqa: WPS433
    except Exception as err:  # noqa: BLE001
        print(f"changelog: import failed ({err}) — keeping existing", file=sys.stderr)
        return False

    prev_raw = CHANGELOG_PATH.read_text(encoding="utf-8") if CHANGELOG_PATH.exists() else ""
    prev = load_json(CHANGELOG_PATH, {})
    try:
        log = build_changelog(prev.get("id"))
        if log is None:
            print("changelog: no update article found — keeping existing")
            return False
        validate_changelog(log)
    except Exception as err:  # noqa: BLE001
        print(f"changelog: refresh failed ({err}) — keeping existing", file=sys.stderr)
        return False

    text = json.dumps(log, indent=2, ensure_ascii=False) + "\n"
    if text == prev_raw:
        print(f"unchanged data/changelog.json ({log['id']})")
        return False
    atomic_write_text(CHANGELOG_PATH, text)
    print(f"updated data/changelog.json ({log['id']}, {len(log['bullets'])} bullets)")
    return True


def refresh_first_seen() -> None:
    """Record the first-seen date of any new gun (drives the "New" badge).

    Non-fatal: a failure here must never block the data refresh.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from first_seen import update  # noqa: WPS433

        added = update()
    except Exception as err:  # noqa: BLE001
        print(f"first-seen: update failed ({err}) — keeping existing", file=sys.stderr)
        return
    if added:
        print(f"first-seen: new guns {', '.join(added)}")
    else:
        print("first-seen: no new guns")


def check_images() -> None:
    """Log guns whose picture is missing on the image hosts.

    Report only, never fatal: pictures are loaded by the pages from outside
    sites, so a missing one must not block the data refresh.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from check_images import check  # noqa: WPS433

        check()
    except Exception as err:  # noqa: BLE001
        print(f"images: check failed ({err})", file=sys.stderr)


def embed(refreshed_at: str) -> dict:
    weapons = validate_weapons(json.loads(safe_under(DATA_DIR, "weapons.json").read_text(encoding="utf-8")))
    attachments = validate_attachments(
        json.loads(safe_under(DATA_DIR, "attachments.json").read_text(encoding="utf-8"))
    )
    balance = validate_balance(
        json.loads(safe_under(DATA_DIR, "balance_tables.json").read_text(encoding="utf-8"))
    )
    ammo = validate_ammo(json.loads(safe_under(DATA_DIR, "ammo.json").read_text(encoding="utf-8")))
    if not UNLOCKS_PATH.exists():
        raise ValueError("unlocks.json missing — run scripts/fetch_unlocks.py")
    unlocks = validate_unlocks(json.loads(UNLOCKS_PATH.read_text(encoding="utf-8")))
    changelog = None
    if CHANGELOG_PATH.exists():
        try:
            changelog = validate_changelog(json.loads(CHANGELOG_PATH.read_text(encoding="utf-8")))
        except (ValueError, json.JSONDecodeError) as err:
            print(f"changelog: not embedding invalid file ({err})", file=sys.stderr)

    payload = {
        "weapons": weapons,
        "attachments": attachments,
        "balance": balance,
        "ammo": ammo,
        "unlocks": unlocks,
        "changelog": changelog,
        "refreshedAt": refreshed_at,
    }
    body = (
        "/* Auto-generated by scripts/refresh_data.py — do not edit by hand */\n"
        f"window.BF6_DATA = {json.dumps(payload, separators=(',', ':'), ensure_ascii=False)};\n"
    )
    if "</script" in body.lower():
        raise ValueError("refusing to embed payload containing script breaker")
    atomic_write_text(OUT_PATH, body)
    return {
        "weaponCount": len(weapons),
        "bytes": len(body.encode("utf-8")),
    }


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    etags = load_json(ETAG_PATH, {})
    refreshed_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    changed = False
    checked = 0

    print(f"refresh start {refreshed_at}")
    for name in FILES:
        checked += 1
        url = BASE + name
        cached = etags.get(name, {})
        path = safe_under(DATA_DIR, name)

        try:
            body, meta = fetch_conditional(
                url,
                cached.get("etag"),
                cached.get("lastModified"),
            )
        except urllib.error.HTTPError as err:
            print(f"FAILED {name}: HTTP {err.code}", file=sys.stderr)
            return 1
        except Exception as err:  # noqa: BLE001
            print(f"FAILED {name}: {err}", file=sys.stderr)
            return 1

        if body is None:
            if not path.exists():
                print(f"FAILED {name}: 304 but local file missing", file=sys.stderr)
                return 1
            print(f"unchanged data/{name} (304 / etag)")
            continue

        try:
            parse_and_validate(name, body)
        except ValueError as err:
            print(f"FAILED {name}: validation: {err}", file=sys.stderr)
            return 1

        digest = sha256_text(body)
        if path.exists() and cached.get("sha256") == digest:
            print(f"unchanged data/{name} (same hash)")
            etags[name] = {
                "etag": meta.get("etag") or cached.get("etag"),
                "lastModified": meta.get("lastModified") or cached.get("lastModified"),
                "sha256": digest,
            }
            continue

        atomic_write_text(path, body)
        etags[name] = {
            "etag": meta.get("etag"),
            "lastModified": meta.get("lastModified"),
            "sha256": digest,
        }
        changed = True
        print(f"updated data/{name} ({len(body)} bytes)")

    atomic_write_text(ETAG_PATH, json.dumps(etags, indent=2) + "\n")

    try:
        unlocks_changed = refresh_unlocks()
    except Exception as err:  # noqa: BLE001
        print(f"FAILED unlocks: {err}", file=sys.stderr)
        return 1
    changed = changed or unlocks_changed
    # Call first, then combine: "changed or refresh_changelog()" skipped the
    # changelog whenever anything else had changed (nearly every run).
    changelog_changed = refresh_changelog()
    changed = changed or changelog_changed
    refresh_first_seen()
    check_images()

    if not changed and OUT_PATH.exists() and META_PATH.exists():
        prev = load_json(META_PATH, {})
        prev["lastCheckedAt"] = refreshed_at
        prev["changed"] = False
        atomic_write_text(META_PATH, json.dumps(prev, indent=2) + "\n")
        print(f"no upstream changes ({checked} files checked) — kept existing embedded data")
        print("refresh ok (noop)")
        return 0

    try:
        info = embed(refreshed_at)
    except Exception as err:  # noqa: BLE001
        print(f"FAILED embed: {err}", file=sys.stderr)
        return 1

    meta = {
        "refreshedAt": refreshed_at,
        "lastCheckedAt": refreshed_at,
        "changed": True,
        "source": BASE,
        "files": list(FILES),
        "embeddedFiles": list(EMBED_FILES),
        "weaponCount": info["weaponCount"],
        "embeddedBytes": info["bytes"],
    }
    atomic_write_text(META_PATH, json.dumps(meta, indent=2) + "\n")
    print(f"wrote js/embedded-data.js ({info['bytes']} bytes, {info['weaponCount']} weapons)")
    print("refresh ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
