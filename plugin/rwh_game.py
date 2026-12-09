"""Find WoW: Forever, see which add-ons it has, read their SavedVariables, and install an add-on on request.

Reads only files the game writes. The one write to the game is install(), which unpacks an add-on into the AddOns
folder after the player said yes. tsm_prices() keeps a copy of TradeSkillMaster's public price file in the cache.
"""
import csv
from datetime import datetime
import glob
import http.client
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

import rwh_foreverlink
import rwh_logs
import rwh_lua

HERE = Path(__file__).resolve().parent
USER_AGENT = "OpenAI File Downloader, XaiImageApiFetch/1.0"
# Under Wine, Proton, Lutris or Bottles, or on a Mac. Globs only: no folder walk.
INSTALL_GLOBS = (
    "~/Games/*/drive_c/Program Files*/World of Warcraft/_forever_",
    "~/Games/*/*/drive_c/Program Files*/World of Warcraft/_forever_",
    "~/.wine*/drive_c/Program Files*/World of Warcraft/_forever_",
    "~/.local/share/Steam/steamapps/compatdata/*/pfx/drive_c/Program Files*/World of Warcraft/_forever_",
    "~/.steam/steam/steamapps/compatdata/*/pfx/drive_c/Program Files*/World of Warcraft/_forever_",
    "~/.var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/compatdata/*/pfx/drive_c/Program Files*/World of Warcraft/_forever_",
    "~/.local/share/bottles/bottles/*/drive_c/Program Files*/World of Warcraft/_forever_",
    "~/.var/app/com.usebottles.bottles/data/bottles/bottles/*/drive_c/Program Files*/World of Warcraft/_forever_",
    "~/.local/share/lutris/prefixes/*/drive_c/Program Files*/World of Warcraft/_forever_",
    "/Applications/World of Warcraft/_forever_",
)
# The add-ons Rook reads. page is the official download page. github names an official repository whose latest
# release has a zip, which Rook can fetch itself; the others the player downloads from the page.
ADDONS = {
    "foreverlink": {"label": "ForeverLink", "folder": "ForeverLink", "gives": "live character data and local MCP tools",
                    "page": "https://github.com/hubeiqiao/foreverlink"},
    "flb": {"label": "Forever Leveling BiS", "folder": "ForeverLevelingBiS",
            "gives": "gear upgrades for each slot, with where to get them and auction house prices",
            "page": "https://www.curseforge.com/projects/1719370"},
    "auctionator": {"label": "Auctionator", "folder": "Auctionator", "gives": "auction house prices",
                    "page": "https://www.curseforge.com/wow/addons/auctionator"},
    "questie": {"label": "Questie", "folder": "Questie", "gives": "your quest history",
                "page": "https://www.curseforge.com/wow/addons/questie", "github": "Questie/Questie"},
    "tomtom": {"label": "TomTom", "folder": "TomTom", "gives": "your map waypoints",
               "page": "https://www.curseforge.com/wow/addons/tomtom"},
    "tsm": {"label": "TradeSkillMaster", "folder": "TradeSkillMaster",
            "gives": "item counts in the bags, bank and mail of every character",
            "page": "https://www.curseforge.com/wow/addons/tradeskill-master"},
    "profplanner": {"label": "Profession Planner", "folder": "ProfPlanner",
                    "gives": "the cheapest plan to level a profession: next crafts and what to buy",
                    "page": "https://www.curseforge.com/wow/addons/profplanner"},
    "bagnon": {"label": "Bagnon", "folder": "Bagnon", "gives": "a record of every character's bags",
               "page": "https://www.curseforge.com/wow/addons/bagnon"},
    "syndicator": {"label": "Syndicator", "folder": "Syndicator", "gives": "a record of every character's items",
                   "page": "https://www.curseforge.com/wow/addons/syndicator"},
    "rookwow": {"label": "Rook WoW", "folder": "RookWoW", "bundled": True,
                "gives": "gear, bags, bank, mail, professions, quests, Hearthstone and flight paths"},
}
RECOMMENDED = ("foreverlink", "flb", "auctionator", "questie", "tomtom", "tsm", "profplanner")
UNZIP_MAX = 400 * 1024 * 1024
# TradeSkillMaster's public price file. Its terms: credit "Pricing data from TradeSkillMaster", and at most one
# download per update. ROOK_WOW_TSM_URL replaces this pattern, or turns the file off with "off".
TSM_URL = "https://public-data.tradeskillmaster.com/forever/{region}/realm/{realm}/items.csv"
TSM_CHECK = 3600  # Seconds between checks. TSM updates the file every few hours; an unchanged file costs a 304.
TSM_STALE = 3 * 3600  # A copy whose prices are older than this is old: it is checked every TSM_STALE_CHECK instead.
TSM_STALE_CHECK = 900


def tsm_old(updated):
    """Whether TSM's prices, updated at that unix time, are past TSM_STALE."""
    return bool(updated) and time.time() - updated > TSM_STALE
TSM_TIMEOUT = 5


def cache_dir():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "rook-wow-helper"


def find_game():
    """The _forever_ folder: ROOK_WOW_DIR when set, else the install whose WTF folder changed last. None if none."""
    if override := os.environ.get("ROOK_WOW_DIR"):
        return Path(override) if Path(override, "Interface").is_dir() or Path(override, "WTF").is_dir() else None
    found = [Path(path) for pattern in INSTALL_GLOBS for path in glob.glob(os.path.expanduser(pattern))]
    found = [path for path in found if (path / "Interface").is_dir() or (path / "WTF").is_dir()]
    return max(found, key=lambda path: _mtime(path / "WTF"), default=None)


def _mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def age(seconds_ago):
    """'40 seconds ago', '5 minutes ago', '3 hours ago' or 'on Nov 24'."""
    if seconds_ago < 90:
        seconds = max(0, round(seconds_ago))
        return f"{seconds} second{'' if seconds == 1 else 's'} ago"
    if seconds_ago < 5400:
        return f"{round(seconds_ago / 60)} minutes ago"
    if seconds_ago < 36 * 3600:
        return f"{round(seconds_ago / 3600)} hours ago"
    return "on " + datetime.fromtimestamp(time.time() - seconds_ago).strftime("%b %-d")


def scan(game):
    """{key: True or False} for each add-on in ADDONS: whether its folder with a .toc is in AddOns."""
    addons = game / "Interface/AddOns"
    return {key: any((addons / spec["folder"]).glob("*.toc")) for key, spec in ADDONS.items()}


def characters(game):
    """[(name, realm, folder)] for every character folder in WTF, newest first. folder holds its SavedVariables."""
    rows = []
    for folder in glob.glob(str(game / "WTF/Account/*/*/*/SavedVariables")):
        folder = Path(folder)
        rows.append((folder.parent.name.replace("-", " "), folder.parent.parent.name, folder))
    return sorted(rows, key=lambda row: _mtime(row[2]), reverse=True)


def account_file(game, addon):
    """The newest account-wide SavedVariables file of an add-on, or None."""
    files = [Path(path) for path in glob.glob(str(game / f"WTF/Account/*/SavedVariables/{addon}.lua"))]
    return max(files, key=_mtime, default=None)


def read(game, addon, names):
    """(values by name, seconds since the game saved the file) from an add-on's account file, or ({}, None)."""
    path = account_file(game, addon)
    if not path:
        return {}, None
    try:
        return rwh_lua.load(path, names), time.time() - _mtime(path)
    except (OSError, rwh_lua.LuaError) as error:  # One bad file costs its own answer only.
        reason = error.strerror.lower() if isinstance(error, OSError) and error.strerror else error
        print(f"Could not read {addon}'s saved data: {reason}.", file=sys.stderr)
        return {}, None


# Readers, one per add-on ---------------------------------------------------------------------------------------

def rookwow(game):
    """(the Rook WoW add-on's saved data, its age in seconds), or (None, None)."""
    values, ago = read(game, "RookWoW", ["RookWoWDB"])
    data = values.get("RookWoWDB")
    return (data, ago) if isinstance(data, dict) else (None, None)


def current_character(game):
    """The name of the character played last, from ForeverLink, Rook WoW or the newest character folder."""
    if (live := rwh_foreverlink.live_character(game)) and live["name"]:
        return live["name"]
    data, _ = rookwow(game)
    if data and isinstance(data.get("current"), str):
        return data["current"].split("-")[0]
    rows = characters(game)
    return rows[0][0] if rows else None


def character_keys(keys, name, realm=""):
    """Match saved character keys by name and prefer the supplied realm."""
    who = name.casefold()
    realm = realm.casefold()
    matches = []
    for key in keys:
        saved_name, _, saved_realm = str(key).casefold().partition("-")
        if (saved_name == who or saved_name.startswith(who + " ")) and (not realm or saved_realm in (realm, "")):
            matches.append((saved_name != who, saved_realm != realm, str(key), key))
    return [key for *_, key in sorted(matches, key=lambda match: match[:3])]


def questie_journey(game, name, count=8, realm=""):
    """The character's last Questie journey entries, newest last, and how many quests it has completed."""
    values, ago = read(game, "Questie", ["QuestieConfig"])
    chars = (values.get("QuestieConfig") or {}).get("char") or {}
    keys = character_keys(chars, name, realm)
    char = (chars[keys[0]] or {}) if keys else {}
    journey = [entry for entry in rwh_lua.as_list(char.get("journey")) if isinstance(entry, dict)]
    return journey[-count:], len(char.get("complete") or {}), ago


def tomtom_waypoints(game, name, realm=""):
    """[(map id, x percent, y percent, title)] from TomTom's saved waypoints for the character."""
    values, _ = read(game, "TomTom", ["TomTomWaypointsM"])
    profiles = (values.get("TomTomWaypointsM") or {}).get("profiles") or {}
    keys = character_keys(profiles, name, realm)
    profile = (profiles[keys[0]] or {}) if keys else {}
    out = []
    for map_id, pins in profile.items():
        for key, pin in (pins or {}).items() if isinstance(pins, dict) else ():
            if isinstance(pin, dict) and isinstance(pin.get(2), (int, float)):
                title = pin.get("title") or (key.split(":", 3)[3] if key.count(":") >= 3 else "")
                out.append((map_id, round(pin[2] * 100, 1), round(pin[3] * 100, 1), title))
    return out


def profession_plans(game, name, realm=None):
    """(the character's Profession Planner plans, the file's age in seconds). Each plan is {"profession", "skill",
    "target", "steps": [(recipe, from, to)], "buy": [(item, to buy, needed)], "craft": [(item, to craft)]}, the
    profession opened last first. Reads only what the add-on saved: its route data stays in the add-on."""
    values, ago = read(game, "ProfPlanner", ["ProfPlannerDB"])
    table = lambda value: value if isinstance(value, dict) else {}  # A damaged part reads as empty.
    whole = lambda value: value if isinstance(value, int) and not isinstance(value, bool) else None
    text = lambda value: value if isinstance(value, str) and value.strip() else None
    db = table(values.get("ProfPlannerDB"))
    # The add-on keys a character as Name-Realm; a name has no dash, so the first one splits them.
    keys = sorted((key for key in table(db.get("needs")) if name and str(key).split("-", 1)[0].lower() == name.lower()),
                  key=lambda key: not (realm and str(key).lower() == f"{name}-{realm}".lower()))
    if not keys:
        return [], ago
    key, names = keys[0], table(db.get("itemNames"))
    plans = []
    for profession, need in table(db["needs"][key]).items():
        need = table(need)
        if whole(need.get("target")) is None:
            continue
        saved = table(table(db.get("professions")).get(profession))
        frozen, kept = table(table(saved.get("frozen")).get(key)), table(table(saved.get("keptStep")).get(key))
        skill = whole(need.get("skill")) or 0
        if frozen:  # A frozen route keeps its recipes, so its next steps are the plan.
            steps = [(row["recipe"], whole(row.get("from")), row["to"])
                     for row in map(table, rwh_lua.as_list(frozen.get("segments")))
                     if text(row.get("recipe")) and (whole(row.get("to")) or 0) > skill]
        elif text(kept.get("recipe")):
            steps = [(kept["recipe"], whole(kept.get("from")), whole(kept.get("to")))]
        else:
            steps = [(need["step"], None, None)] if text(need.get("step")) else []
        buy, craft = [], []
        for item, row in table(need.get("items")).items():
            row, label = table(row), text(names.get(item)) or f"item {item}"
            if (whole(row.get("craft")) or 0) > 0:
                craft.append((label, row["craft"]))
            elif (whole(row.get("buy")) or 0) > 0:
                buy.append((label, row["buy"], max(whole(row.get("need")) or 0, row["buy"])))
        plans.append({"profession": profession, "skill": skill, "target": need["target"], "steps": steps,
                      "buy": sorted(buy, key=lambda row: -row[1]), "craft": craft})
    plans.sort(key=lambda plan: plan["profession"] != db.get("lastProfession"))
    return plans, ago


def tsm_inventory(game):
    """{character: {"bags"|"bank"|"mail": {item id: count}, "money": copper}} from TradeSkillMaster."""
    values, ago = read(game, "TradeSkillMaster", ["TradeSkillMasterDB"])
    out = {}
    for key, value in (values.get("TradeSkillMasterDB") or {}).items():
        found = re.fullmatch(r"s@([^@]+)@internalData@(bagQuantity|bankQuantity|mailQuantity|money)", str(key))
        if not found:
            continue
        who = found.group(1).split(" - ")[0]
        part = {"bagQuantity": "bags", "bankQuantity": "bank", "mailQuantity": "mail"}.get(found.group(2), "money")
        if part == "money":
            out.setdefault(who, {})["money"] = value
        elif isinstance(value, dict):
            out.setdefault(who, {})[part] = {int(item[2:]): count for item, count in value.items()
                                             if str(item).startswith("i:") and str(item)[2:].isdigit()}
    return out, ago


AUCTIONATOR_DAY0 = datetime(2020, 1, 1).timestamp()  # Auctionator counts scan days from here.


def auction_prices(game, item_ids):
    """{item id: [(auction house, lowest buyout in copper, scan date)]} and vendor prices, from Auctionator."""
    values, ago = read(game, "Auctionator", ["AUCTIONATOR_PRICE_DATABASE", "AUCTIONATOR_VENDOR_PRICE_CACHE"])
    prices = {item: [] for item in item_ids}
    for house, blob in (values.get("AUCTIONATOR_PRICE_DATABASE") or {}).items():
        if house == "__dbversion" or not isinstance(blob, (str, bytes)):
            continue
        try:
            table = rwh_lua.cbor(blob)
        except (rwh_lua.LuaError, ValueError):
            continue
        for item in item_ids:
            entry = table.get(str(item)) if isinstance(table, dict) else None
            if isinstance(entry, dict) and isinstance(entry.get("m"), (int, float)):
                days = [int(day) for day in (entry.get("h") or {}) if str(day).isdigit()]
                seen = datetime.fromtimestamp(AUCTIONATOR_DAY0 + max(days) * 86400).strftime("%b %-d") if days else None
                prices[item].append((house, int(entry["m"]), seen))
    vendor = {int(key): value for key, value in (values.get("AUCTIONATOR_VENDOR_PRICE_CACHE") or {}).items()
              if str(key).isdigit() and isinstance(value, (int, float))}
    houses = [house for house in (values.get("AUCTIONATOR_PRICE_DATABASE") or {}) if house != "__dbversion"]
    return prices, {item: vendor.get(item) for item in item_ids}, ago, houses


def current_realm(game):
    """The realm from ForeverLink, Rook WoW, the combat log or the newest character folder."""
    if (live := rwh_foreverlink.live_character(game)) and live["realm"]:
        return live["realm"]
    data, _ = rookwow(game)
    if data and isinstance(data.get("current"), str) and "-" in data["current"]:
        if realm := data["current"].split("-", 1)[1]:
            return realm
    try:  # The record has no realm when the game gave the add-on none.
        if (path := rwh_logs.newest(game / "Logs", "WoWCombatLog")) and (realm := rwh_logs.my_realm(path)):
            return realm
    except OSError:
        pass
    rows = characters(game)
    return rows[0][1] if rows else None


def tsm_place(game, houses=()):
    """(region, realm) slugs for TSM's file. ROOK_WOW_TSM_REGION and ROOK_WOW_TSM_REALM win when set. Else the
    portal in Config.wtf, or us, and the character's realm with the faction that Auctionator adds to its house
    name: the realm PvP with the house "PvP Horde" gives pvp-horde."""
    realm = os.environ.get("ROOK_WOW_TSM_REALM")
    if not realm:
        realm = current_realm(game) or ""
        mine = [house for house in houses if house == realm or house.startswith(realm + " ")]
        realm = mine[0] if realm and len(mine) == 1 else realm
    region = os.environ.get("ROOK_WOW_TSM_REGION")
    if not region:
        try:
            found = re.search(r'(?m)^SET portal "(\w+)"', (game / "WTF/Config.wtf").read_text(errors="replace"))
        except OSError:
            found = None
        region = found.group(1) if found else "us"
    slug = lambda text: re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug(region), slug(realm)


def _tsm_parse(body):
    """({item id: (market value, lowest buyout)}, TSM's update time or None) from the CSV, or raise ValueError."""
    if not body.endswith(b"\n"):
        raise ValueError("the file is empty or stops mid-line")
    reader = csv.DictReader(io.StringIO(body.decode("utf-8")))
    try:
        columns, rows, items = reader.fieldnames or (), list(reader), {}
    except csv.Error as error:
        raise ValueError(f"the file is damaged ({error})") from None
    for column in ("itemId", "marketValue", "minBuyout"):
        if column not in columns:
            raise ValueError(f"the file has no {column} column")
    for row in rows:
        if not (row.get("itemId") or "").isdigit():
            continue
        if row["marketValue"] is None or row["minBuyout"] is None:
            raise ValueError("a row is cut short")
        items[int(row["itemId"])] = (int(row["marketValue"] or 0), int(row["minBuyout"] or 0))
    if not items:
        raise ValueError("the file has no prices")
    try:
        updated = datetime.fromisoformat(rows[0].get("updatedAt") or "").timestamp()
    except ValueError:
        updated = None
    return items, updated


def tsm_prices(game, houses=(), cache=None):
    """({item id: (market value, lowest buyout)}, TSM's update time, why TSM did not answer, or None).
    Checks TSM at most once an hour with a conditional request, and keeps the copy on disk when a check fails."""
    pattern = os.environ.get("ROOK_WOW_TSM_URL") or TSM_URL
    if pattern == "off":
        return {}, None, "it is turned off"
    region, realm = tsm_place(game, houses)
    if not region or not realm:
        return {}, None, "no realm or region found to ask for"
    copy, meta_path = _tsm_paths(region, realm, cache)
    try:
        meta = json.loads(meta_path.read_text())
    except (OSError, ValueError):
        meta = {}
    meta = meta if isinstance(meta, dict) else {}  # A damaged record starts over.
    checked = meta.get("checked")
    checked = checked if isinstance(checked, (int, float)) and not isinstance(checked, bool) else 0
    updated = meta.get("updated")
    if updated is None and copy.is_file():  # A record from before "updated" was kept: read it from the copy.
        try:
            updated = meta["updated"] = _tsm_parse(copy.read_bytes())[1]
        except (OSError, ValueError):
            pass
    old = isinstance(updated, (int, float)) and not isinstance(updated, bool) and time.time() - updated > TSM_STALE
    # ponytail: no lock, so two answers in the same second may both ask; add an flock if that ever matters.
    if time.time() - checked >= (TSM_STALE_CHECK if old else TSM_CHECK):
        headers = {"User-Agent": USER_AGENT}
        if copy.is_file():  # Without a copy, a 304 would leave nothing to read.
            headers |= {name: meta[key] for name, key in (("If-None-Match", "etag"), ("If-Modified-Since", "modified"))
                        if meta.get(key) and isinstance(meta[key], str)}
        meta.update(checked=time.time(), note=None)
        try:
            request = urllib.request.Request(pattern.format(region=region, realm=realm), headers=headers)
            with urllib.request.urlopen(request, timeout=TSM_TIMEOUT) as answer:
                body = answer.read()
                etag, modified = answer.headers.get("ETag"), answer.headers.get("Last-Modified")
            _, fresh = _tsm_parse(body)  # A broken file never replaces the copy on disk.
            _write(copy, body)
            meta.update(etag=etag, modified=modified, updated=fresh)
        except urllib.error.HTTPError as error:
            error.close()
            if error.code == 404:
                meta["note"] = f"it has no price file for {region}/{realm}"
            elif error.code != 304:
                meta["note"] = f"the check failed (HTTP {error.code})"
        except (OSError, ValueError, LookupError, http.client.HTTPException) as error:  # LookupError: a bad pattern.
            meta["note"] = f"the check failed ({getattr(error, 'reason', None) or error or 'no answer'})"
        try:
            _write(meta_path, json.dumps(meta).encode())
        except OSError:
            pass
    note = meta.get("note") if isinstance(meta.get("note"), str) else None
    try:
        items, updated = _tsm_parse(copy.read_bytes())
    except (OSError, ValueError):
        return {}, None, note or "no copy of its file is on disk"
    return items, updated or copy.stat().st_mtime, note


def _tsm_paths(region, realm, cache=None):
    cache = Path(cache or cache_dir())
    return cache / f"tsm-{region}-{realm}.csv", cache / f"tsm-{region}-{realm}.json"


def tsm_names(game, houses=(), cache=None):
    """{item id: name} from the copy of TSM's file on disk, or {}. Call tsm_prices first, which keeps it fresh."""
    region, realm = tsm_place(game, houses)
    if (os.environ.get("ROOK_WOW_TSM_URL") or TSM_URL) == "off" or not region or not realm:
        return {}
    copy, _ = _tsm_paths(region, realm, cache)
    try:
        rows = csv.DictReader(io.StringIO(copy.read_text(encoding="utf-8")))
        return {int(row["itemId"]): row.get("name") or "" for row in rows if (row.get("itemId") or "").isdigit()}
    except (OSError, ValueError, csv.Error, KeyError):
        return {}


def _write(path, data):
    """Write a cache file whole, through a temp file of this process only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.{os.urandom(4).hex()}.tmp")
    try:
        temp.write_bytes(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


FLB_TIMEOUT = 30  # Seconds. Its ranking takes well under one.


class FlbError(Exception):
    """Forever Leveling BiS could not answer. The message is one plain sentence for the player."""


def lua_literal(value):
    """A value as read by rwh_lua, as Lua source, for a request to rwh_flb.lua."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int) or isinstance(value, float) and math.isfinite(value):
        return repr(value)
    if isinstance(value, (str, bytes)):
        raw = value.encode() if isinstance(value, str) else value
        return '"' + "".join(chr(b) if 32 <= b < 127 and b not in (34, 92) else f"\\{b:03d}" for b in raw) + '"'
    if isinstance(value, dict):
        return "{" + "".join(f"[{lua_literal(k)}]={lua_literal(v)}," for k, v in value.items()) + "}"
    if isinstance(value, (list, tuple)):
        return "{" + "".join(f"{lua_literal(v)}," for v in value) + "}"
    return "nil"


def flb_rank(game, request):
    """Rank gear upgrades with the player's own Forever Leveling BiS install, run by rwh_flb.lua under LuaJIT or Lua
    5.1. Nothing of the add-on ships with this plugin. Returns the harness's answer, or raises FlbError."""
    spec = ADDONS["flb"]
    folder = game / "Interface/AddOns" / spec["folder"]
    if not any(folder.glob("*.toc")):
        raise FlbError(f"Forever Leveling BiS is not installed, so I have no upgrade data: get it from {spec['page']}.")
    lua = shutil.which("luajit") or shutil.which("lua5.1")
    if not lua:
        raise FlbError("I need LuaJIT or Lua 5.1 to run Forever Leveling BiS: install the luajit package.")
    try:
        done = subprocess.run([lua, str(HERE / "rwh_flb.lua"), str(folder)], input=b"return " + lua_literal(request)
                              .encode(), capture_output=True, timeout=FLB_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise FlbError(f"Forever Leveling BiS took over {FLB_TIMEOUT} seconds, so I stopped it.") from None
    if done.returncode:
        why = (done.stderr.decode(errors="replace").strip().splitlines() or ["no reason given"])[0]
        why = why.removeprefix(f"{lua}: ")  # (the first line is the error, after the interpreter's name)
        raise FlbError(f"Forever Leveling BiS could not run outside the game ({why}). "
                       "A new version of it may need a helper update.")
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise FlbError("Forever Leveling BiS gave an answer I could not read. A new version of it may need a "
                       "helper update.") from None


def money(copper):
    copper = int(copper)
    gold, silver, rest = copper // 10000, copper // 100 % 100, copper % 100
    return " ".join(part for part in (f"{gold}g" if gold else "", f"{silver}s" if silver else "",
                                      f"{rest}c" if rest or not copper else "") if part)


def peek(game, addon, path):
    """The keys, or the value, at a path inside an add-on's account SavedVariables, for add-ons with no reader."""
    file = account_file(game, addon)
    if not file:
        return None
    text = file.read_bytes()
    names = re.findall(rb"(?m)^([A-Za-z_][A-Za-z0-9_]*)\s*=", text)
    if not path:
        return [name.decode() for name in names]
    value = rwh_lua.loads(text, [path[0]]).get(path[0])
    for key in path[1:]:
        if not isinstance(value, dict):
            return None
        value = value.get(int(key) if key.isdigit() else key)
    return sorted(map(str, value))[:200] if isinstance(value, dict) else value


# Install, only after the player said yes -----------------------------------------------------------------------

def _folders(names):
    """The top-level add-on folders in a zip's names, each with its own .toc, or raise ValueError."""
    tops, tocs = set(), set()
    for name in names:
        parts = Path(name).parts
        if not parts or name.startswith(("/", "\\")) or ".." in parts or ":" in parts[0]:
            raise ValueError(f"the zip holds a path outside its folders: {name}")
        tops.add(parts[0])
        if len(parts) == 2 and parts[1].lower().endswith(".toc"):
            tocs.add(parts[0])
    if not tops or tops != tocs:
        raise ValueError("the zip is not an add-on: each top folder needs its own .toc file")
    return sorted(tops)


def unpack(zip_path, addons_dir, backup_dir):
    """Unpack an add-on zip into AddOns. A folder it replaces moves to backup_dir first. Returns the folders."""
    with zipfile.ZipFile(zip_path) as archive:
        infos = archive.infolist()
        if any((info.external_attr >> 16) & 0o170000 == 0o120000 for info in infos):
            raise ValueError("the zip holds a link")
        if sum(info.file_size for info in infos) > UNZIP_MAX:
            raise ValueError("the zip is too large")
        folders = _folders([info.filename for info in infos if not info.is_dir()])
        stage = Path(tempfile.mkdtemp(prefix=".rook-wow-helper-", dir=addons_dir))
        try:
            archive.extractall(stage)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            for folder in folders:
                target = addons_dir / folder
                if target.exists():
                    backup_dir.mkdir(parents=True, exist_ok=True)
                    shutil.move(target, backup_dir / f"{folder}-{stamp}")
                (stage / folder).rename(target)
        finally:
            shutil.rmtree(stage, ignore_errors=True)
    return folders


def _latest_zip(repo):
    request = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest",
                                     headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=20) as answer:
        release = json.load(answer)
    assets = [asset for asset in release.get("assets", []) if asset.get("name", "").endswith(".zip")]
    if not assets:
        raise ValueError(f"the latest {repo} release has no zip")
    url = assets[0]["browser_download_url"]
    if not url.startswith(f"https://github.com/{repo}/releases/download/"):
        raise ValueError("the release zip is not on the add-on's own GitHub page")
    return url, release.get("tag_name", "")


def install(game, key, zip_path=None, cache=None):
    """Install one add-on from ADDONS. The bundled Rook WoW add-on copies from this plugin. Another comes from
    zip_path, a zip the player downloaded from the official page, or from its official GitHub release. Returns
    a line to say."""
    if key == "foreverlink":
        if zip_path is not None:
            raise ValueError("ForeverLink uses its upstream checkout. Run wowhelp-setup get foreverlink.")
        return rwh_foreverlink.install_or_update(game)
    spec = ADDONS[key]
    addons_dir = game / "Interface/AddOns"
    cache = Path(cache or cache_dir())
    if spec.get("bundled"):
        source = HERE / "addon" / spec["folder"]
        target = addons_dir / spec["folder"]
        if target.exists():
            (cache / "replaced").mkdir(parents=True, exist_ok=True)
            shutil.move(target, cache / "replaced" / f"{spec['folder']}-{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copytree(source, target)
        return f"Installed {spec['label']}. Restart the game, or type /reload if it is already running."
    if zip_path is None:
        if not spec.get("github"):
            return (f"{spec['label']} has no download I can fetch myself. Get it from {spec['page']}, "
                    "then tell me where the zip is.")
        url, tag = _latest_zip(spec["github"])
        cache.mkdir(parents=True, exist_ok=True)
        zip_path = cache / f"{key}.zip"
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=120) as answer, open(zip_path, "wb") as out:
            shutil.copyfileobj(answer, out)
    folders = unpack(Path(zip_path), addons_dir, cache / "replaced")
    return (f"Installed {spec['label']} ({', '.join(folders)}). Restart the game, or type /reload if it is "
            "already running.")
