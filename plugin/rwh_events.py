"""Game events for Rook: a zone change and the player's death from the combat log, and a level-up from the Rook WoW
add-on's saved data.

relay.py wowhelp-events prints one JSON line for each, {"text": ..., "shot": true or false, "seen": unix time}, and
Rook speaks it as a turn. The game writes the combat log in batches about every 5 minutes, so an event can be minutes
old when it is read. The text says how old, from the line's stamp. seen is when this helper read it, so Rook's own
rule for stale turns measures only Rook's own wait, such as a call. An event older than BACKLOG when read is old news,
such as from before the helper started: it sets the state and is never told. Only the lines that
rwh_logs.zone_change and rwh_logs.my_death allow pass, so nothing a player says reaches Rook. Fights get no events
of their own.

The tip notebook keeps the zone tips Rook gave each character, so a tip never repeats. It lives in the plugin's own
folder under Rook's state folder.
"""
import json
import os
from pathlib import Path
import signal
import sys
import time

import rwh_game as game
import rwh_logs as logs

POLL = 1  # Seconds between looks at the logs, as Rook's own game watcher.
ZONE_REPEAT = 600  # Seconds after leaving a zone before it is told again: a road along a border crosses it.
# Seconds past which an event is old news. The game writes the combat log about every 5 minutes, so a batch's oldest
# line is about 5 minutes old; 10 minutes leaves room for one late batch. Older lines come from before the helper
# started, a new log read from its start, or a gap such as a sleep.
BACKLOG = 600


def notebook_path():
    state = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(state) / "rook/plugins/rook-wow-helper/tips.json"


def _notebook():
    try:
        data = json.loads(notebook_path().read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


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
    path = notebook_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = path.with_name(f".{path.name}.{os.getpid()}.{os.urandom(4).hex()}.tmp")
    with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "w") as out:
        out.write(json.dumps(data, indent=1) + "\n")
    os.replace(temp, path)


class Watcher:
    """The combat log, read from its end, and the Rook WoW add-on's saved file. who() names the character played
    now."""

    def __init__(self, logs_dir, who):
        self.combat, self.game = logs.Follow(logs_dir, "WoWCombatLog"), logs_dir.parent
        self.who, self.zone, self.left = who, None, {}  # left: zone -> when the player left it.
        self.saved, self.levels = None, {}  # The saved file's mtime at the last look, and each character's level.

    def poll(self, now=None):
        """The events in the lines written since the last look, and a level-up in a new save."""
        now = time.time() if now is None else now
        zones, died, newest, start = [], False, None, False
        for line in self.combat.lines():
            found = logs.stamp(line)
            newest = found[0] if found else newest
            if logs.my_death(line):
                died = True
            elif change := logs.zone_change(line):
                zones.append((*change, start))
            start = "COMBAT_LOG_VERSION," in line  # The log's start writes the header, then the zone it starts in.
        events = []
        if zones:
            try:
                offset = logs.clock_offset(self.combat.path, newest)
            except OSError:
                offset = 0
            told = None
            for when, zone, at_start in zones:
                at = min(now, when.timestamp() + offset)
                if zone == self.zone:
                    continue
                if self.zone:
                    self.left[self.zone] = at
                self.zone = zone
                if not at_start and now - at <= BACKLOG and at - self.left.get(zone, -ZONE_REPEAT) >= ZONE_REPEAT:
                    told = (zone, at)
            if told and told[0] == self.zone:  # Only the zone a batch ends in is told: one turn at most.
                events.append(self.zone_event(*told, now))
        if died and (death := self.death_event(now)):  # One death is one turn.
            events.append(death)
        if level := self.level_event(now):
            events.append(level)
        return events

    def zone_event(self, zone, at, now):
        given = tips(self.who(), zone)
        before = f", and not one you gave before: {' '.join(given)}" if given else ""
        return self.event(f"The player entered {zone} {game.age(now - at)}. Give one short gold-making tip that "
                          f"fits {zone}{before}. "
                          f'Run relay.py wowhelp-quest --tip "{zone}" "<your tip>" once: it saves the tip and lists '
                          "their quests. Then add one line on a quest here, if one fits.", True, now)

    def death_event(self, now):
        try:
            death = logs.last_death(self.combat.path)
        except OSError:
            death = None
        killer = death and death["killer"]
        how = (f" Killing blow: {killer['attacker']}, {killer['attack']}, {killer['amount']} damage." if killer
               else " The combat log shows no hit before it.")
        at = min(now, death["at"]) if death else now
        if now - at > BACKLOG:
            return None
        return self.event(f"The player died {game.age(now - at)}.{how} Say what killed them in one sentence.",
                          False, now)

    def level_event(self, now):
        """A level-up between two saves of the Rook WoW add-on, which saves at /reload and logout. The first look
        only notes each level, and so does a save older than BACKLOG. The text gives the newer save's age."""
        path = game.account_file(self.game, "RookWoW")
        mtime = game._mtime(path) if path else None
        if mtime == self.saved:
            return None
        self.saved = mtime
        data, _ = game.rookwow(self.game) if path else (None, None)
        char = ((data or {}).get("chars") or {}).get((data or {}).get("current"))
        if not isinstance(char, dict) or not isinstance(char.get("level"), int):
            return None
        key, level = data["current"], char["level"]
        old, self.levels[key] = self.levels.get(key), level
        saved = char["saved"] if isinstance(char.get("saved"), (int, float)) else now
        at = min(now, saved)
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
