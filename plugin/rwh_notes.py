"""What Rook keeps about the player's characters, in the plugin's own folder under Rook's state folder. The seen file
holds what Rook read on the game's screen, such as the level, between saves. The characters file holds what the player
told Rook, such as their spec. The helper never writes into the game's files.
"""
import fcntl
import json
import math
import os
from pathlib import Path
import time


def _folder():
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "rook/plugins/rook-wow-helper"


def seen_path():
    return _folder().joinpath("seen.json")


def _read(path):
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = path.with_name(f".{path.name}.{os.getpid()}.{os.urandom(4).hex()}.tmp")
    with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "w") as out:
        out.write(json.dumps(data, indent=1) + "\n")
    os.replace(temp, path)


def prefs_path():
    return _folder().joinpath("characters.json")


def prefs(character):
    """What the player told Rook about a character, such as its spec: {field: value}. Never from the game's files."""
    got = _read(prefs_path()).get(character)
    return {field: value for field, value in got.items() if isinstance(value, str)} if isinstance(got, dict) else {}


def prefs_names():
    """Every character the player told Rook about."""
    return [name for name, got in _read(prefs_path()).items() if isinstance(got, dict)]


def save_prefs(character, fields):
    """Keep each field the player told Rook. A value of "-" clears it."""
    data = _read(prefs_path())
    entry = data.get(character) if isinstance(data.get(character), dict) else {}  # A damaged entry starts over.
    for field, value in fields.items():
        if value == "-":
            entry.pop(field, None)
        else:
            entry[field] = value
    data[character] = entry
    _write(prefs_path(), data)


def latest_seen():
    """The character Rook noted last, and what it saw on screen for them: {field: (value, unix time)}."""
    rows = {}
    for name, fields in _read(seen_path()).items():
        if isinstance(fields, dict):
            rows[name] = {field: (got["value"], got["seen"]) for field, got in fields.items() if isinstance(got, dict)
                          and isinstance(got.get("value"), str) and type(got.get("seen")) in (int, float)
                          and math.isfinite(got["seen"])}
    rows = {name: fields for name, fields in rows.items() if fields}
    if not rows:
        return None, {}
    name = max(rows, key=lambda who: max(when for _, when in rows[who].values()))
    return name, rows[name]


def save_seen(character, fields, now=None):
    """Keep each field's newest value for the character, as Rook read it on screen."""
    data = _read(seen_path())
    entry = data.get(character) if isinstance(data.get(character), dict) else {}  # A damaged entry starts over.
    for field, value in fields.items():
        entry[field] = {"value": value, "seen": time.time() if now is None else now}
    data[character] = entry
    _write(seen_path(), data)


KINDS = ("goal", "reminder", "tip", "note")


def notebook(character, add=None, forget=None):
    """Read one character's notebook or atomically apply one edit."""
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    path = state / "rook/rook-wow-helper/notes/characters.json"
    key = character.strip().casefold()
    if add is None and forget is None:
        return _read(path).get(key, [])
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (path.parent / "notes.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = _read(path)
        rows = data.get(key, [])
        if add is not None:
            data[key] = rows + [{"kind": add[0], "text": add[1]}]
        else:
            data[key] = [row for row in rows if row["text"].casefold() != forget.casefold()]
        _write(path, data)
        return len(rows) - len(data[key])
