"""Read lookup data from the player's own QuestieDB or Questie installation."""
import base64
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import zlib

import rwh_game
import rwh_lua

KINDS = ("npc", "quest", "item", "object")
DUMP = Path(__file__).with_name("rwh_questie_dump.lua")
BAKED_KEY = re.compile(r"X-(Quest|Npc|Item|Object)-(?:IDS|\d+-(?:S|\d+))\Z")
LEGACY_FILE = re.compile(r"(classic|forever)(Npc|Quest|Item|Object)DB\.lua\Z", re.I)


class QuestieError(ValueError):
    pass


def _inputs(game):
    addons = game / "Interface/AddOns"
    for name, toc_names in (
        ("QuestieDB", ("QuestieDB_Forever.toc", "QuestieDB.toc", "QuestieDB_Vanilla.toc")),
        ("Questie", ("Questie_Forever.toc", "Questie_Vanilla.toc", "Questie-Classic.toc", "Questie_Classic.toc",
                     "Questie.toc")),
    ):
        folder = (addons / name).resolve()
        for toc_name in toc_names:
            toc = folder / toc_name
            if not toc.is_file():
                continue
            if toc.resolve().parent != folder:
                raise QuestieError("The Questie manifest points outside its add-on folder.")
            metadata, files = {}, []
            for line in toc.read_text(encoding="utf-8-sig").splitlines():
                line = line.strip()
                if line.startswith("##") and ":" in line:
                    key, value = line[2:].split(":", 1)
                    metadata[key.strip()] = value.strip()
                elif line and not line.startswith("#"):
                    path_text, _, condition = line.partition(" [")
                    entry = Path(path_text.replace("\\", "/"))
                    path = (folder / entry).resolve()
                    if entry.is_absolute() or ":" in path_text or ".." in entry.parts or not path.is_relative_to(folder):
                        raise QuestieError(f"The Questie manifest names a file outside the add-on: {line}.")
                    flags = condition.lower()
                    if flags.startswith("allowloadgametype") and "forever" not in flags:
                        continue
                    if flags.startswith("excludeloadgametype") and "forever" in flags:
                        continue
                    if entry.suffix.lower() == ".lua":
                        files.append(path)
            if name == "Questie":
                files = [path for path in files if LEGACY_FILE.fullmatch(path.name) or path.name == "zoneTables.lua"]
                files.sort(key=lambda path: path.name.lower().startswith("forever"))
            if files:
                return name, toc, metadata, files
    raise QuestieError("Install the Forever version of QuestieDB, or a Questie release with the Classic database.")


def _decoded(metadata):
    for key, value in metadata.items():
        if not BAKED_KEY.fullmatch(key):
            continue
        if match := re.fullmatch(r"~(\d+)~", value):
            count = int(match[1])
            if count > len(metadata):
                raise ValueError("invalid QuestieDB metadata chunk count")
            value = "".join(metadata[f"{key}-{part}"] for part in range(1, count + 1))
        raw = base64.b64decode(value, validate=True)
        if key.endswith("-IDS"):
            raw = zlib.decompress(raw)
        yield key, rwh_lua.cbor(raw)


def database(game, faction=None):
    try:
        name, toc, metadata, files = _inputs(game)
        signature = hashlib.sha256(repr([(str(file), file.stat().st_size, file.stat().st_mtime_ns)
                                         for file in (DUMP, toc, *files)] + [faction]).encode()).hexdigest()
    except OSError as error:
        raise QuestieError(f"Could not read the Questie database. {error}") from None
    cache = rwh_game.cache_dir() / f"questiedb-{signature}.json"
    try:
        saved = json.loads(cache.read_text())
        if isinstance(saved, dict):
            return saved
    except (OSError, ValueError, RecursionError):
        pass
    lua = shutil.which("luajit") or shutil.which("lua5.1")
    if not lua:
        raise QuestieError("Questie lookup needs LuaJIT or Lua 5.1.")
    header = {key: value for key, value in metadata.items() if not key.startswith("X-") or
              key in ("X-Flavor", "X-Mode", "X-Contract-Version")}
    try:
        with tempfile.TemporaryFile() as source:
            def emit(value):
                source.write(("return " + rwh_game.lua_literal(value) + "\n").encode())

            emit({"name": name, "files": list(map(str, files)), "metadata": header, "faction": faction})
            for key, data in _decoded(metadata):
                emit((key, data))
            source.seek(0)
            result = subprocess.run([lua, str(DUMP)], stdin=source, capture_output=True, timeout=45)
        if result.returncode:
            reason = result.stderr.decode(errors="replace").splitlines()
            raise QuestieError(f"Questie could not load outside the game. {reason[0] if reason else 'Check the add-on version.'}")
        data = json.loads(result.stdout)
        if not any(data.get(kind) for kind in KINDS):
            raise QuestieError("This Questie install has no supported database. Install QuestieDB for WoW: Forever.")
    except subprocess.TimeoutExpired:
        raise QuestieError("Questie took too long to build its lookup cache.") from None
    except (KeyError, TypeError, struct.error, zlib.error, rwh_lua.LuaError) as error:
        raise QuestieError(f"QuestieDB metadata could not be read. {error}") from None
    except ValueError as error:
        if isinstance(error, QuestieError):
            raise
        raise QuestieError("QuestieDB returned unreadable lookup data.") from None
    cache.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=cache.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(result.stdout.decode())
            out.close()
            temp.replace(cache)
        finally:
            temp.unlink(missing_ok=True)
    return data


def _map(value):
    if isinstance(value, list):
        return {str(i): row for i, row in enumerate(value, 1)}
    return value or {}


def _zone(data, zone):
    return _map(data.get("zones")).get(str(zone), f"Zone {zone}").replace("_", " ").title()


def _locations(data, row, zone):
    spawns = _map(row.get("spawns"))
    locations = []
    for area, spots in spawns.items():
        label = _zone(data, area)
        if not zone or zone.casefold() in (label.casefold(), area):
            spot = next((point for point in spots if isinstance(point, list) and len(point) >= 2 and
                         all(isinstance(v, (int, float)) and 0 <= v <= 100 for v in point[:2])), None)
            locations.append(f"{label} at {spot[0]:g}, {spot[1]:g}" if spot else label)
    if not locations and row.get("zoneID") and not spawns:
        label = _zone(data, row["zoneID"])
        if not zone or zone.casefold() in (label.casefold(), str(row["zoneID"])):
            locations.append(label)
    return locations


def _faction_matches(data, kind, row, faction):
    if not faction:
        return True
    if kind == "npc":
        return faction in (row.get("friendlyToFaction") or "")
    if kind == "quest":
        races = row.get("requiredRaces")
        mask = _map(data.get("masks")).get(faction)
        return not races or races < 0 or not mask or bool(races & mask)
    return True


def lookup(data, kind, query, faction=None, zone=None):
    key = query.casefold().strip()
    matches = [(id, row) for id, row in _map(data.get(kind)).items()
               if (id == key if key.isdecimal() else key in row["name"].casefold())
               and _faction_matches(data, kind, row, faction)]
    matches.sort(key=lambda entry: (entry[1]["name"].casefold() != key, entry[1]["name"], int(entry[0])))

    def reference(category, id):
        row = _map(data.get(category)).get(str(id), {})
        if not row:
            return f"{category} {id}" if not zone else None
        locations = _locations(data, row, zone)
        if zone and category in ("npc", "object") and not locations:
            return None
        return row["name"] + (" in " + ", ".join(locations) if locations else "")

    for id, row in matches:
        lines = []
        if kind in ("npc", "object"):
            locations = _locations(data, row, zone)
            if zone and not locations:
                continue
            lines.append(", ".join(locations) or "No known location")
        elif kind == "quest":
            for label, field in (("Starts at", "startedBy"), ("Ends at", "finishedBy")):
                groups = _map(row.get(field))
                named = [ref for i, category in enumerate(("npc", "object", "item"), 1)
                         for target in groups.get(str(i)) or [] if (ref := reference(category, target))]
                if named:
                    lines.append(f"{label} {', '.join(named)}.")
            if zone and not lines and zone.casefold() != _zone(data, row.get("zoneOrSort")).casefold():
                continue
            if row.get("requiredLevel"):
                lines.append(f"Requires level {row['requiredLevel']}.")
            lines.extend(text for text in row.get("objectivesText") or [] if text)
        elif kind == "item":
            rates = _map(row.get("drops"))
            droppers = set(map(str, row.get("npcDrops") or [])) | rates.keys()
            for label, category, ids in (("Dropped by", "npc", sorted(droppers,
                                          key=lambda npc: (-rates.get(npc, 0), int(npc)))),
                                         ("Sold by", "npc", row.get("vendors")),
                                         ("Found in", "object", row.get("objectDrops")),
                                         ("Quest reward from", "quest", row.get("questRewards"))):
                named = [ref + (f" ({rates[npc]:g}%)" if label == "Dropped by" and npc in rates else "")
                         for npc in ids or [] if (ref := reference(category, npc))]
                if named:
                    lines.append(f"{label} {', '.join(named)}.")
            if zone and not lines:
                continue
        yield f"{row['name']} [{id}]. " + " ".join(lines or ["No known source."])
