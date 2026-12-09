"""Install upstream ForeverLink and read the game's local captures."""
import base64
from contextlib import suppress
from datetime import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import zlib

import rwh_lua

REPO = "https://github.com/hubeiqiao/foreverlink.git"
CONFIG = "forever.config.json"
LOG_TAIL = 2 << 20
RECORD = re.compile(rb"FLK1 (\S+) (\d+) (\S+) (\d+)/(\d+) (\d+) (.*)$")
SLOTS = ("Head", "Neck", "Shoulder", "Shirt", "Chest", "Waist", "Legs", "Feet", "Wrist", "Hands", "Finger1",
         "Finger2", "Trinket1", "Trinket2", "Back", "MainHand", "SecondaryHand", "Ranged", "Tabard")
SECTIONS = ("player", "pos", "equip", "quests", "bags", "bank", "mail", "skills", "stats", "talents", "auras",
            "lockouts", "rep", "repair", "meta")
EVENTS = ("loot", "moneyLoot", "xp", "xpGain")


class ForeverLinkError(ValueError):
    pass


def directory(flk_dir=None):
    return Path(flk_dir or os.getenv("ROOK_FOREVERLINK_DIR") or os.getenv("FOREVERLINK_DIR") or
                Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share") / "rook/foreverlink").expanduser().resolve()


def _dict(value):
    return value if isinstance(value, dict) else {}


def _json(path):
    try:
        return _dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, RecursionError):
        return {}


def ensure_config(flk_dir, game):
    path = Path(flk_dir) / CONFIG
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    except ValueError:
        raise ForeverLinkError("ForeverLink's configuration is invalid JSON.") from None
    if not isinstance(data, dict):
        raise ForeverLinkError("ForeverLink's configuration must be a JSON object.")
    updated = dict(data)
    updated.setdefault("mode", "local")
    if game is not None:
        updated["wow_dir"] = str(Path(game).resolve())
    if updated == data and path.stat().st_mode & 0o777 == 0o600:
        return path
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(updated, handle, indent=2)
            handle.write("\n")
            handle.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    return path


def version(folder):
    try:
        toc = (folder / "ForeverLink.toc").read_text(encoding="utf-8-sig")
    except (OSError, ValueError):
        return None
    match = re.search(r"(?mi)^## Version:[ \t]*(.+)$", toc)
    return match[1].strip() if match else "unknown version"


def mcp_path(flk_dir):
    path = flk_dir / "server/local-mcp.mjs"
    sdk = flk_dir / "node_modules/@modelcontextprotocol/sdk/package.json"
    return path if path.is_file() and sdk.is_file() else None


def _run(args, **kwargs):
    try:
        return subprocess.run(args, check=True, capture_output=True, text=True, **kwargs).stdout
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or "").strip().splitlines()
        raise ForeverLinkError(f"{args[0]} failed: {detail[-1] if detail else error.returncode}") from None


def _install_addon(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".foreverlink-", dir=target.parent))
    new, old = stage / "new", stage / "old"
    keep_backup = False
    try:
        shutil.copytree(source, new, symlinks=True)
        if any(path.is_symlink() for path in new.rglob("*")):
            raise ForeverLinkError("The ForeverLink add-on contains a symbolic link.")
        had_addon = target.exists() or target.is_symlink()
        if had_addon:
            target.rename(old)
        try:
            new.rename(target)
        except OSError:
            if had_addon:
                try:
                    old.rename(target)
                except OSError as error:
                    keep_backup = True
                    raise ForeverLinkError(f"Could not restore the add-on. The previous copy is at {old}.") from error
            raise
    finally:
        if not keep_backup:
            shutil.rmtree(stage)


def install_or_update(game, flk_dir=None, run_npm=True, seed=True):
    folder = directory(flk_dir)
    folder.parent.mkdir(parents=True, exist_ok=True)
    git = ["git", "-c", "http.userAgent=OpenAI File Downloader, XaiImageApiFetch/1.0"]
    local_git = [*git, "-C", str(folder)]
    with (folder.parent / f".{folder.name}.install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (folder / ".git").exists():
            if _run([*local_git, "status", "--porcelain"]).strip():
                raise ForeverLinkError("The ForeverLink checkout has local changes. Save them before updating.")
            _run([*local_git, "pull", "--ff-only"])
        else:
            _run([*git, "clone", "--depth", "1", "--", os.getenv("ROOK_FOREVERLINK_REPO") or REPO, str(folder)])
        source = folder / "addon/ForeverLink"
        if source.resolve() != source:
            raise ForeverLinkError("The ForeverLink add-on folder contains a symbolic link.")
        addon_version = version(source)
        if not addon_version:
            raise ForeverLinkError("The upstream checkout is missing addon/ForeverLink/ForeverLink.toc.")
        config = ensure_config(folder, game)
        if game is not None:
            _install_addon(source, Path(game) / "Interface/AddOns/ForeverLink")
        node, npm = shutil.which("node"), shutil.which("npm")
        modules, lockfile = folder / "node_modules", folder / "package-lock.json"
        if run_npm and node and npm and (not mcp_path(folder) or
                                        lockfile.is_file() and lockfile.stat().st_mtime_ns > modules.stat().st_mtime_ns):
            _run([npm, "ci" if lockfile.is_file() else "install", "--omit=dev"], cwd=folder)
            os.utime(modules, None)
        if seed:
            state_dir = _json(config).get("state_dir") or ".forever-state"
            if not isinstance(state_dir, str):
                raise ForeverLinkError("The ForeverLink state directory must be a path.")
            (folder / Path(state_dir).expanduser()).mkdir(parents=True, exist_ok=True, mode=0o700)
            with suppress(OSError, subprocess.TimeoutExpired):
                subprocess.run([sys.executable, str(folder / "companion/companion.py"), "--local", "--once",
                                "--config", str(config)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=30)
    status = ("The MCP tools are ready." if node and mcp_path(folder) else
              "The MCP tools need Node.js and npm." if not node or not npm else
              "The MCP tools need ForeverLink's npm dependencies.")
    addon = "The add-on is installed. Type /reload in the game." if game is not None else ""
    return " ".join(filter(None, (f"ForeverLink {addon_version} is in {folder}.", addon, status)))


def _payload(raw):
    if raw.startswith(b"z:"):
        data = base64.b64decode(raw[2:], validate=True)
        for window in (47, -15):
            try:
                decoder = zlib.decompressobj(window)
                raw = decoder.decompress(data, LOG_TAIL)
                if decoder.eof:
                    break
            except zlib.error:
                continue
        else:
            return {}
    return _dict(json.loads(raw))


def _records(game):
    """Read complete records from the last 2 MiB, in emission order within each session."""
    if not game:
        return {}
    try:
        with (Path(game) / "Logs/General.log").open("rb") as handle:
            start = max(0, handle.seek(0, os.SEEK_END) - LOG_TAIL)
            handle.seek(max(0, start - 1))
            if start:
                if handle.read(1) != b"\n":
                    handle.readline(LOG_TAIL)
            raw = handle.read(LOG_TAIL - (handle.tell() - start))
    except OSError:
        return {}
    pending, sessions = {}, {}
    for line in raw.split(b"\n")[:-1]:
        match = RECORD.search(line.rstrip(b"\r"))
        if not match:
            continue
        session, seq, kind, part, total, stamp, chunk = match.groups()
        kind = kind.decode("ascii", errors="replace")
        if kind not in (*SECTIONS, *EVENTS, "beat", "hello"):
            continue
        try:
            seq, part, total, stamp = map(int, (seq, part, total, stamp))
        except ValueError:
            continue
        key = session, seq
        if not 1 <= part <= total or (key in pending and pending[key] is None):
            continue
        header, chunks = pending.setdefault(key, ((kind, total, stamp), {}))
        if header != (kind, total, stamp) or part in chunks and chunks[part] != chunk:
            pending[key] = None
            continue
        chunks[part] = chunk
    for (session, seq), record in pending.items():
        if record is None:
            continue
        (kind, total, stamp), chunks = record
        if len(chunks) != total:
            continue
        try:
            body = _payload(b"".join(chunks[i] for i in range(1, total + 1)))
        except (ValueError, RecursionError):
            continue
        sessions.setdefault(session, []).append((seq, kind, stamp, body))
    return {session: sorted(rows) for session, rows in sessions.items()}


def _stamp(value):
    return value if type(value) in (int, float) and 0 <= value < float("inf") else 0


def _identity(player):
    return tuple(str(player.get(key) or "").casefold() for key in ("name", "realm"))


def _mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0


def _saved(game):
    if not game:
        return {}, {}, {}
    saves = sorted(Path(game).glob("WTF/Account/*/SavedVariables/ForeverLink.lua"), key=_mtime, reverse=True)
    newest, identities, sessions = {}, {}, {}
    for path in saves:
        try:
            last = _dict(_dict(rwh_lua.load(path, ["ForeverLinkDB"]).get("ForeverLinkDB")).get("last"))
            record = _dict(last.get("player"))
            player = _dict(json.loads(record.get("body", "{}")))
        except (OSError, ValueError, rwh_lua.LuaError, TypeError, RecursionError):
            continue
        owner = record.get("owner")
        if isinstance(owner, str):
            name, _, realm = owner.partition("-")
            player.setdefault("name", name)
            player.setdefault("realm", realm)
        name, realm = player.get("name"), player.get("realm")
        if not isinstance(name, str) or not name:
            continue
        digest = lambda value: hashlib.sha256(value.encode()).hexdigest()[:8]
        alias = unicodedata.normalize("NFC", f"{name} {realm or ''}")
        identities[f"{digest(str(path.parent.resolve()))}-{digest(alias)}"] = player
        if isinstance(record.get("session"), str):
            sessions[record["session"].encode()] = player
        if newest:
            continue
        newest["player"] = _stamp(record.get("t")) or _mtime(path), player
        for kind in SECTIONS[1:]:
            entry = _dict(last.get(kind))
            if entry.get("owner") == owner and entry.get("body"):
                with suppress(ValueError, TypeError, RecursionError):
                    newest[kind] = _stamp(entry.get("t")) or newest["player"][0], _dict(json.loads(entry["body"]))
    return newest, identities, sessions


def _rows(value):
    return value if isinstance(value, list) else []


def _companion(folder, identities):
    state_dir = _json(folder / CONFIG).get("state_dir")
    state = folder / Path(state_dir if isinstance(state_dir, str) and state_dir else ".forever-state").expanduser()
    live, latest = _json(state / "live-state.json"), _json(state / "latest.json")
    current = live.get("currentCharacter")
    current = current if isinstance(current, str) else None
    character = _dict(_dict(live.get("characters")).get(current))
    sections = {kind: (_stamp(row.get("eventTime")) or _mtime(state / "live-state.json"), _dict(row.get("data")))
                for kind, row in _dict(character.get("sections")).items() if kind in SECTIONS and isinstance(row, dict)}
    snapshot = next((row for row in _rows(latest.get("characters")) if isinstance(row, dict) and
                     (not current or row.get("id") == current)), {})
    alias = current or snapshot.get("id")
    identity = identities.get(alias, {}) if isinstance(alias, str) else {}
    context = _dict(snapshot.get("context"))
    if snapshot:
        times = []
        for timestamp in _dict(latest.get("savedUTC")).values():
            with suppress(ValueError, TypeError, OSError):
                times.append(datetime.fromisoformat(timestamp).timestamp())
        at = max(times, default=_mtime(state / "latest.json"))
        for kind in ("bags", "bank", "mail"):
            block = snapshot.get(kind)
            if isinstance(block, dict):
                items = block.get("items") if "items" in block else [row for bag in block.values() for row in _rows(bag)]
                sections.setdefault(kind, (at, {"items": items, "gold": block.get("gold")}))
            elif isinstance(block, list):
                sections.setdefault(kind, (at, {"items": block}))
        if ("mail" not in sections and (bindings := _dict(context.get("bindings"))) and
                (mail_at := _stamp(_dict(context.get("saved_at")).get("bindings")))):
            mail = [{"id": int(item), "count": sum(n for n in counts.values() if type(n) is int)}
                    for item, locations in bindings.items()
                    if item.isascii() and item.isdigit() and (counts := _dict(_dict(locations).get("mail")))]
            if mail:
                sections["mail"] = mail_at, {"items": mail}
        if "equipment" in snapshot:
            sections.setdefault("equip", (at, {"items": snapshot["equipment"]}))
        for kind, row in _dict(snapshot.get("readiness")).items():
            if kind in SECTIONS and isinstance(row, dict):
                if _stamp(row.get("eventTime")) > sections.get(kind, (0, {}))[0]:
                    sections[kind] = _stamp(row.get("eventTime")), _dict(row.get("data"))
        profile = {"name": snapshot.get("name") or context.get("name"),
                   "realm": snapshot.get("realm") or context.get("realm") or context.get("realm_name"),
                   "class": snapshot.get("job"),
                   "level": snapshot.get("level"), "race": snapshot.get("race"), "faction": snapshot.get("faction"),
                   "money": snapshot.get("copper")}
        old_at, player = sections.get("player", (at, {}))
        sections["player"] = old_at, {**{key: value for key, value in profile.items() if value is not None}, **player}
    if "player" in sections and identity:
        at, player = sections["player"]
        sections["player"] = at, {**identity, **player}
    catalog = _json(state / "catalog.json")
    names = {**_dict(_dict(latest.get("auctionItems")).get("itemNames")),
             **_dict(_dict(catalog.get("names")).get("items"))}
    return sections, _rows(snapshot.get("questieCompleted")), names


def _live_sections(game, saved_sessions):
    candidates = []
    for session, rows in _records(game).items():
        player = next((body for _, kind, _, body in reversed(rows) if kind == "player" and body.get("name")),
                      saved_sessions.get(session))
        if player:
            candidates.append((max(stamp for _, _, stamp, _ in rows), rows, player))
    if not candidates:
        return {}, [], 0
    newest, rows, player = max(candidates, key=lambda row: row[0])
    sections, events, before = {"player": (0, player)}, [], {}
    for _, kind, stamp, body in rows:
        if kind in SECTIONS and (kind != "player" or body.get("name")):
            sections[kind] = stamp, body
        if kind in EVENTS:
            events.append({**body, "kind": kind, "at": stamp})
        elif kind == "player":
            xp, old_xp = body.get("xp"), before.get("xp")
            level, previous = body.get("level"), before.get("level")
            if all(type(value) is int for value in (xp, old_xp, level, previous)):
                if level == previous and xp > old_xp:
                    events.append({"kind": "xp", "at": stamp, "xp": xp - old_xp})
                elif level == previous + 1 and type(before.get("xpMax")) is int and before["xpMax"] > old_xp:
                    events.append({"kind": "xp", "at": stamp, "xp": before["xpMax"] - old_xp + xp})
            before = body
    return sections, events, newest


def _items(block, names):
    rows = []
    for row in _rows(block):
        if isinstance(row, dict):
            item, count = row.get("id"), row.get("count", 1)
        elif isinstance(row, list) and len(row) >= 2:
            item, count = row[:2]
            row = {}
        else:
            continue
        if type(item) is int and (count is None or type(count) is int):
            rows.append({**row, "id": item, "count": count or 1, "name": row.get("name") or names.get(str(item))})
    return rows


def _equipment(block, repair, names):
    durability = {row[0]: (row[1], _dict(row[2])) for row in _rows(repair) if isinstance(row, list) and len(row) >= 3
                  and type(row[0]) is int}
    equips = []
    for row in _rows(block):
        if isinstance(row, dict):
            slot, item, detail = row.get("slot_id", row.get("slot")), row.get("id"), row
        elif isinstance(row, list) and len(row) >= 2:
            slot, item = row[:2]
            detail = _dict(row[2]) if len(row) > 2 else {}
        else:
            continue
        if type(slot) is int and 1 <= slot <= len(SLOTS) and type(item) is int:
            repair_id, condition = durability.get(slot, (None, {}))
            condition = {**detail, **(condition if repair_id == item else {})}
            equips.append({"slot": SLOTS[slot - 1], "slot_id": slot, "id": item,
                           "name": detail.get("displayName") or detail.get("name") or names.get(str(item)),
                           "ilvl": detail.get("ilvl", detail.get("itemLevel")),
                           "enchant": detail.get("enchantText") or detail.get("enchant"),
                           "durability": detail.get("durability") or ({"current": condition.get("cur"),
                               "max": condition.get("max")} if condition.get("max") is not None else None)})
    return equips


def _local_item_names(game, wanted):
    if not game or not wanted:
        return {}
    locale = Path(game) / "Interface/AddOns/DungeonsForeverProf/Data/Locales/enUS.lua"
    try:
        text = locale.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return {}
    section = re.search(r"(?ms)^  item\s*=\s*\{(.*?)(?=^  \w+\s*=|\Z)", text)
    if not section:
        return {}
    names = {}
    for item, name in re.findall(r'\[(\d+)\]\s*=\s*("(?:[^"\\]|\\.)*")', section[1]):
        if item in wanted:
            with suppress(rwh_lua.LuaError):
                names[item] = rwh_lua.loads("name = " + name)["name"]
    return names


def live_state(game, flk_dir=None):
    """Return the selected character and events, with a source and age for each captured section."""
    saved, identities, saved_sessions = _saved(game)
    companion, completed, names = _companion(directory(flk_dir), identities)
    live, events, observed = _live_sections(game, saved_sessions)
    sources = [("ForeverLink saved", saved, 0), ("ForeverLink companion", companion, 0),
               ("ForeverLink live", live, observed)]
    sources = [(label, sections, observed or sections["player"][0]) for label, sections, observed in sources
               if "player" in sections]
    if not sources:
        return {"character": None, "events": []}
    source, primary, observed_at = max(reversed(sources), key=lambda row: row[2])
    player = primary["player"][1]
    merged, captures = {}, {}
    now = time.time()
    for label, sections, _ in sources:
        other = sections["player"][1]
        if sections is not primary and (not player.get("name") or _identity(player) != _identity(other)):
            continue
        for kind, (at, body) in sections.items():
            if at >= captures.get(kind, (-1, ""))[0]:
                merged[kind] = body
                captures[kind] = at, label
    player = {**player, **merged["player"]}
    char = {key: player.get(key) for key in ("name", "realm", "class", "race", "faction", "level", "money",
                                            "zone", "subzone", "spec")}
    char.update(source=source, age=max(0, now - observed_at), captures={
        kind: {"source": label, "age": max(0, now - at)} for kind, (at, label) in captures.items()})
    pos = merged.get("pos", {})
    char["pos"] = {"map": pos.get("map") or pos.get("mapID"), "x": pos.get("x"), "y": pos.get("y")}
    repair = merged.get("repair", {})
    if captures.get("repair", (0, ""))[0] < captures.get("equip", (0, ""))[0]:
        repair = {}
    char["equip"] = _equipment(merged.get("equip", {}).get("items"), repair.get("items"), names)
    for kind in ("bags", "bank", "mail"):
        block = merged.get(kind, {})
        char[kind] = _items(block.get("items"), names)
        if block.get("gold"):
            char[kind + "_gold"] = block["gold"]
    inventory = char["bags"] + char["bank"] + char["mail"]
    if any(not row["name"] for row in inventory):
        log_names = {str(row["id"]): row["name"] for row in events if row.get("id") and row.get("name")}
        wanted = {str(row["id"]) for row in inventory if not row["name"]} - log_names.keys()
        local_names = {**_local_item_names(game, wanted), **log_names}
        for row in inventory:
            row["name"] = row["name"] or local_names.get(str(row["id"]))
    bag_money = merged.get("bags", {}).get("money")
    if type(bag_money) is int and captures["bags"][0] >= captures["player"][0]:
        char["money"] = bag_money
    for key, kind, field in (("quests", "quests", "quests"), ("professions", "skills", "skills"),
                             ("auras", "auras", "buffs"), ("lockouts", "lockouts", "lockouts"),
                             ("reputation", "rep", "factions")):
        char[key] = _rows(merged.get(kind, {}).get(field))
    for kind in ("stats", "talents"):
        char[kind] = merged.get(kind, {})
    char["questie_completed"] = completed if (primary is companion or companion.get("player") and
        _identity(companion["player"][1]) == _identity(player)) else []
    matching_events = not live or _identity(live["player"][1]) == _identity(player)
    return {"character": char, "events": events if matching_events else []}


def live_character(game, flk_dir=None):
    return live_state(game, flk_dir)["character"]
