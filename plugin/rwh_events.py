"""Live game events for Rook from the game's own two logs: a zone change, a level-up, and the player's death.

relay.py wowhelp-events prints one JSON line for each, {"text": ..., "shot": true or false, "seen": unix time}, and
Rook speaks it as a turn. Only the notices that rwh_logs.chat_notice and rwh_logs.my_death allow pass, so nothing a
player says reaches Rook. Fights get no events of their own.

The tip notebook keeps the zone tips Rook gave each character, so a tip never repeats. It lives in the plugin's own
folder under Rook's state folder.
"""
import json
import os
from pathlib import Path
import signal
import sys
import time

import rwh_logs as logs

POLL = 1  # Seconds between looks at the logs, as Rook's own game watcher.
ZONE_REPEAT = 600  # Seconds after leaving a zone before it is told again: a road along a border crosses it.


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
    """The two logs, read from their ends. who() names the character played now."""

    def __init__(self, logs_dir, who):
        self.chat, self.combat = logs.Follow(logs_dir, "WoWChatLog"), logs.Follow(logs_dir, "WoWCombatLog")
        self.who, self.zone, self.level, self.left = who, None, None, {}  # left: zone -> when the player left it.

    def poll(self, now=None):
        """The events in the lines written since the last look."""
        now = time.time() if now is None else now
        events = []
        for line in self.chat.lines():
            notice = logs.chat_notice(line)
            if not notice:
                continue
            if notice[0] == "level":
                if notice[1] != self.level:
                    self.level = notice[1]
                    events.append(self.event(f"The player just reached level {notice[1]}. Say one short line "
                                             "about it.", False, now))
                continue
            _, zone, changed = notice
            if zone == self.zone:  # A rejoin, or the LocalDefense line of the same change.
                continue
            if self.zone:
                self.left[self.zone] = now
            self.zone = zone
            if changed and now - self.left.get(zone, -ZONE_REPEAT) >= ZONE_REPEAT:
                events.append(self.zone_event(zone, now))
        if [line for line in self.combat.lines() if logs.my_death(line)]:  # One death is one turn.
            events.append(self.death_event(now))
        return events

    def zone_event(self, zone, now):
        given = tips(self.who(), zone)
        before = f", and not one you gave before: {' '.join(given)}" if given else ""
        return self.event(f"The player just entered {zone}. Give one short gold-making tip that fits {zone}{before}. "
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
        # seen is when the player died, so Rook drops a death that was old when it was read.
        seen = min(now, death["at"]) if death else now
        return self.event(f"The player just died.{how} Say what killed them in one sentence.", False, seen)

    @staticmethod
    def event(text, shot, now):
        return {"text": text, "shot": shot, "seen": round(now)}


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
