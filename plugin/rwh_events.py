"""Game events for Rook: entering a capital city and the player's death from the combat log, and a level-up from the Rook WoW
add-on's saved data.

relay.py wowhelp-events prints one JSON line for each, {"text": ..., "shot": true or false, "seen": unix time}, and
Rook speaks it as a turn. The game writes the combat log in batches about every 5 minutes, so an event can be minutes
old when it is read. The text says how old, from the line's stamp. seen is when this helper read it, so Rook's own
rule for stale turns measures only Rook's own wait, such as a call. An event older than BACKLOG when read is old news,
such as from before the helper started: it sets the state and is never told. Only the lines that
rwh_logs.zone_change and rwh_logs.my_death allow pass, so nothing a player says reaches Rook. Fights get no events
of their own.

The tip notebook keeps the zone tips Rook gave each character, so a tip never repeats. The seen file keeps what Rook
read on the game's screen, such as the level, between saves. Both live in the plugin's own folder under Rook's state
folder.
"""
import json
import math
import os
from pathlib import Path
import signal
import sys
import time

import rwh_game as game
import rwh_logs as logs

POLL = 1  # Seconds between looks at the logs, as Rook's own game watcher.
# The capitals, where a short check-in helps: mail, the auction house, trainers, the bank. Any other zone change is
# tracked but never told, so questing is never interrupted.
CITIES = frozenset(("Orgrimmar", "Undercity", "Thunder Bluff", "Stormwind City", "Ironforge", "Darnassus"))
ZONE_REPEAT = 600  # Seconds after leaving a zone before it is told again: a road along a border crosses it.
# Seconds past which an event is old news. The game writes the combat log about every 5 minutes, so a batch's oldest
# line is about 5 minutes old; 10 minutes leaves room for one late batch. Older lines come from before the helper
# started, a new log read from its start, or a gap such as a sleep.
BACKLOG = 600


def notebook_path():
    state = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(state) / "rook/plugins/rook-wow-helper/tips.json"


def seen_path():
    return notebook_path().with_name("seen.json")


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


def _notebook():
    return _read(notebook_path())


def prefs_path():
    return notebook_path().with_name("characters.json")


def prefs(character):
    """What the player told Rook about a character, such as its spec: {field: value}. Never from the game's files."""
    got = _read(prefs_path()).get(character)
    return {field: value for field, value in got.items() if isinstance(value, str)} if isinstance(got, dict) else {}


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


def tips(character, zone):
    """The tips already given to this character for this zone, oldest first."""
    given = _notebook().get(character)
    given = given.get(zone) if isinstance(given, dict) else None
    return [tip for tip in given if isinstance(tip, str)] if isinstance(given, list) else []


def save_tip(character, zone, tip):
    """Add a tip to the character's notebook for the zone, once."""
    data = _notebook()
    if not isinstance(data.get(character), dict):  # A damaged entry starts over.
        data[character] = {}
    given = data[character].get(zone)
    given = data[character][zone] = [old for old in given if isinstance(old, str)] if isinstance(given, list) else []
    if tip in given:
        return
    given.append(tip)
    _write(notebook_path(), data)


class Watcher:
    """The combat log, read from its end, and the Rook WoW add-on's saved file. who() names the character played
    now."""

    def __init__(self, logs_dir, who):
        self.combat, self.game = logs.Follow(logs_dir, "WoWCombatLog"), logs_dir.parent
        self.who, self.zone, self.left = who, None, {}  # left: zone -> when the player left it.
        self.saved, self.levels = None, {}  # The saved file's mtime at the last look, and each character's level.
        self.pinned = None  # (log key, clock offset): found once per log while the game writes it, then kept.

    def poll(self, now=None):
        """The events in the lines written since the last look, and a level-up in a new save."""
        now = time.time() if now is None else now
        zones, died, newest, start = [], None, None, False
        for line in self.combat.lines():
            found = logs.stamp(line)
            newest = found[0] if found else newest
            if logs.my_death(line):
                died = found[0]  # The stamp of the batch's last death.
            elif change := logs.zone_change(line):
                zones.append((*change, start))
            start = "COMBAT_LOG_VERSION," in line  # The log's start writes the header, then the zone it starts in.
        events = []
        offset = self.offset(newest)
        if zones:
            told = None
            for when, zone, at_start in zones:
                # With no known clock, a line's time is unknown: it sets the state and is never told.
                at = min(now, when.timestamp() + offset) if offset is not None else now - BACKLOG - 1
                if zone == self.zone:
                    continue
                if self.zone:
                    self.left[self.zone] = at
                self.zone = zone
                if not at_start and now - at <= BACKLOG and at - self.left.get(zone, -ZONE_REPEAT) >= ZONE_REPEAT:
                    told = (zone, at)
            # Only the zone a batch ends in is told, and only a city: one turn at most.
            if told and told[0] == self.zone and told[0] in CITIES:
                events.append(self.zone_event(*told, now))
        died_at = min(now, died.timestamp() + offset) if died and offset is not None else None
        if died_at is not None and now - died_at <= BACKLOG:  # One death per batch is one turn.
            events.append(self.death_event(died, died_at, now))
        if level := self.level_event(now):
            events.append(level)
        return events

    def offset(self, newest):
        """The log's clock offset, found once per log from a batch the game wrote while the player played, then
        kept, so a later batch written long after its lines cannot change it. None until it is found."""
        if self.pinned and self.pinned[0] == self.combat.key:
            return self.pinned[1]
        try:
            found = logs.clock_offset(self.combat.path, newest) if newest else None
        except OSError:
            found = None
        if found is not None:
            self.pinned = (self.combat.key, found)
        return found

    def zone_event(self, zone, at, now):
        given = tips(self.who(), zone)
        before = f", and not one you gave before: {' '.join(given)}" if given else ""
        return self.event(f"The player entered {zone} {game.age(now - at)}. Give one short tip for this city visit, "
                          f"such as mail, the auction house, a trainer, the bank or a profession{before}. "
                          f'Run relay.py wowhelp-quest --tip "{zone}" "<your tip>" once: it saves the tip and lists '
                          "their quests. Then add one line on a quest to hand in here, if one fits.", True, now)

    def death_event(self, when, at, now):
        """The death stamped when, at its real time at. The killing blow comes from last_death, only when that finds
        this same death in the log's tail."""
        try:
            death = logs.last_death(self.combat.path)
        except OSError:
            death = None
        killer = death and death["when"] == when and death["killer"]
        how = (f" Killing blow: {killer['attacker']}, {killer['attack']}, {killer['amount']} damage." if killer
               else " The combat log shows no hit before it.")
        return self.event(f"The player died {game.age(now - at)}.{how} Say what killed them in one sentence.",
                          False, now)

    def level_event(self, now):
        """A level-up between two saves of the Rook WoW add-on, which saves at /reload and logout. The first look
        only notes each level, and so does a save older than BACKLOG. The save time is the file's mtime. A damaged
        file gives nothing."""
        path = game.account_file(self.game, "RookWoW")
        mtime = game._mtime(path) if path else None
        if mtime == self.saved:
            return None
        self.saved = mtime
        data, _ = game.rookwow(self.game) if path else (None, None)
        key, chars = (data.get("current"), data.get("chars")) if isinstance(data, dict) else (None, None)
        char = chars.get(key) if isinstance(chars, dict) and isinstance(key, str) else None
        level = char.get("level") if isinstance(char, dict) else None
        if type(level) is not int:  # Not a bool, a string or a table.
            return None
        old, self.levels[key] = self.levels.get(key), level
        at = min(now, mtime)
        if not isinstance(old, int) or level <= old or now - at > BACKLOG:
            return None
        return self.event(f"The game's save {game.age(now - at)} shows the player at level {level}, up from {old} at "
                          "the save before. Say one short line about it.", False, now)

    @staticmethod
    def event(text, shot, seen):  # seen: when the helper read the event.
        return {"text": text, "shot": shot, "seen": round(seen)}


def run(logs_dir, who, out=sys.stdout):
    """Print each event as one JSON line until SIGTERM. With ROOK_GAME_EVENTS=1, Rook's own game watcher reports
    this game, so this one stays idle. Without the game it stays idle too."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    if os.environ.get("ROOK_GAME_EVENTS") == "1" or logs_dir is None:
        while True:
            signal.pause()
    watcher = Watcher(logs_dir, who)
    while True:
        for event in watcher.poll():
            print(json.dumps(event), file=out, flush=True)
        time.sleep(POLL)
