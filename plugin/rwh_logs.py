"""Read the end of the two logs the game writes itself, the combat log and the chat log in Logs. The game names
each one WoWCombatLog.txt or with a timestamp, such as WoWCombatLog-113026_173202.txt; newest() picks the current one.

The game writes them only after the player types /combatlog or /chatlog. Each read seeks to the end and reads a
bounded tail, so a log of any size costs the same.

The chat log holds what the player's chat frames hold, including other players' chatter. Only lines that match
one of the game-event patterns in CHAT_EVENTS pass. Everything else is dropped, so a new or unknown channel
can never reach Rook.
"""
import csv
from datetime import datetime
import os
import re
import stat

TAIL_STEPS = (256 * 1024, 2 * 1024 * 1024, 8 * 1024 * 1024)  # Bytes read from the end, widened only when needed.
MINE, PLAYER = 0x1, 0x400  # Combat log unit flags: affiliation mine, type player.
COMBAT_QUIET = 8  # Seconds with no hostile line about the player that end a fight.
DEATH_WINDOW = 15  # Seconds of hits before a death that the recap keeps.
# COMBAT_LOG_VERSION -> (advanced unit fields, place of overkill in the damage suffix). 9 is the older layout. 22 is
# what WoW: Forever writes, checked on a real log: 19 unit fields, then amount, unmitigated amount, overkill.
LAYOUTS = {9: (17, 1), 22: (19, 2)}
_VERSION = re.compile(r"COMBAT_LOG_VERSION,(\d+),")
_GUID = re.compile(r"(Player|Creature|Pet|Vehicle|GameObject)-|0000000000000000\Z")
_FLOAT = re.compile(r"-?\d+\.\d+\Z")
_STAMP = re.compile(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))? (\d{1,2}):(\d{2}):(\d{2})\.(\d{1,4})(?:[-+]\d{1,2})?  (.*)")


def tail(path, size):
    """The complete lines in the last size bytes of path, as text. The first, partial line is dropped."""
    with open(path, "rb") as handle:
        end = handle.seek(0, os.SEEK_END)
        start = max(0, end - size)
        handle.seek(start)
        data = handle.read(end - start)
    if start:
        data = data.partition(b"\n")[2]
    return data.decode("utf-8", "replace").splitlines(), start == 0


def newest(logs_dir, stem):
    """The newest by mtime of stem.txt and the timestamped stem-*.txt in logs_dir, or None when there is none."""
    found = []
    for path in (logs_dir / f"{stem}.txt", *logs_dir.glob(f"{stem}-*.txt")):
        try:
            info = path.stat()
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode):
            found.append((info.st_mtime, path.name, path))
    return max(found)[2] if found else None


def stamp(line, year=None):
    """(datetime, text after the stamp), or None. A stamp without a year takes the given or the current year."""
    found = _STAMP.match(line.rstrip("\r"))
    if not found:
        return None
    month, day, yr, hour, minute, second, frac, text = found.groups()
    yr = int(yr) if yr else (year or datetime.now().year)
    yr += 2000 if yr < 100 else 0
    try:
        when = datetime(yr, int(month), int(day), int(hour), int(minute), int(second), int(frac.ljust(6, "0")[:6]))
    except ValueError:
        return None
    return when, text


# Combat log ------------------------------------------------------------------------------------------------------

def _row(line):
    found = stamp(line)
    if not found:
        return None
    when, text = found
    try:
        fields = next(csv.reader([text]))
    except (csv.Error, StopIteration):
        return None
    if len(fields) < 9:
        return None
    try:
        src_flags, dst_flags = int(fields[3], 16), int(fields[7], 16)
    except ValueError:
        return None
    return {"when": when, "event": fields[0], "src": fields[2], "src_flags": src_flags, "dst": fields[6],
            "dst_flags": dst_flags, "fields": fields}


def _me(flags):
    return flags & MINE and flags & PLAYER


def _number(word):
    try:
        return int(word)
    except ValueError:
        return None


def _unit_fields(rest):
    """For a log of unknown version: the advanced unit field count, found by its x and y floats and its facing,
    which come 5, 4 and 2 fields before its end. 17, the older count, when they are not found."""
    return next((n for n in range(12, 26) if len(rest) > n and all(_FLOAT.match(rest[n - back]) for back in (5, 4, 2))),
                17)


def _hit(row):
    """(attacker, attack, amount, overkill, health percent or None) for damage done to a unit, or None. row's
    "version" is its log's COMBAT_LOG_VERSION, or None."""
    event, fields = row["event"], row["fields"]
    if not event.endswith("_DAMAGE") or event.endswith("DURABILITY_DAMAGE"):
        return None
    rest, layout = fields[9:], LAYOUTS.get(row.get("version"))
    attack = None
    if event.startswith("SWING"):
        attack = "melee"
    elif event.startswith("ENVIRONMENTAL"):
        if rest and not _GUID.match(rest[0]):  # The type comes before the unit fields, or after them.
            attack, rest = rest[0].lower(), rest[1:]
    else:
        attack, rest = (rest[1] if len(rest) > 1 else "a spell"), rest[3:]
    health = None
    # With advanced logging, the unit fields come first: a GUID, an owner GUID, then current and max health.
    # Their health is the target's only when the first GUID is the target's.
    if rest and _GUID.match(rest[0]):
        if rest[0] == fields[5] and len(rest) > 3 and (current := _number(rest[2])) is not None and _number(rest[3]):
            health = round(100 * current / _number(rest[3]))
        rest = rest[layout[0] if layout else _unit_fields(rest):]
    if attack is None:
        attack, rest = (rest[0].lower(), rest[1:]) if rest and _number(rest[0]) is None else ("the world", rest)
    if not rest or (amount := _number(rest[0])) is None:
        return None
    # The damage suffix is amount, then overkill or the unmitigated amount and overkill, as LAYOUTS says. For an
    # unknown version, a suffix of 11 fields puts the unmitigated amount second.
    spot = layout[1] if layout else 2 if len(rest) >= 11 else 1
    overkill = _number(rest[spot]) if len(rest) > spot else None
    attacker = row["src"] if row["src"] not in ("", "nil") else "the world"
    return attacker, attack, amount, overkill if overkill and overkill > 0 else None, health


def _head_version(path):
    """The COMBAT_LOG_VERSION in the log's first line, which the game writes when it starts the log, or None."""
    with open(path, "rb") as handle:
        found = _VERSION.search(handle.read(512).partition(b"\n")[0].decode("utf-8", "replace"))
    return int(found[1]) if found else None


def clock_offset(path, newest):
    """Seconds to add to a log stamp for real time, as a client may stamp in UTC: the log's mtime less its newest
    stamp, to the nearest 15 minutes. 0 when that is past any time zone, such as for a copied log."""
    zone = round((os.stat(path).st_mtime - newest.timestamp()) / 900) * 900
    return zone if abs(zone) <= 14 * 3600 else 0


def last_death(path):
    """The player's last death in the combat log: {"when", "at", "player", "killer", "hits": [...]} with the hits
    in the DEATH_WINDOW seconds before it, oldest first. when is the log's stamp, at its real unix time. None when
    the tail holds no death of the player."""
    for size in TAIL_STEPS:
        lines, whole = tail(path, size)
        # ponytail: a header before the tail's start comes from the file's first line, so a legacy log that a newer
        # client appended to reads as the older version until its new header is in the tail.
        version, rows, latest = _head_version(path), [], None
        for line in lines:
            found = stamp(line)
            latest = found[0] if found else latest  # Any stamped line, such as ZONE_CHANGE, which _row drops.
            if found and (header := _VERSION.match(found[1])):
                version = int(header[1])
            elif row := _row(line):
                row["version"] = version
                rows.append(row)
        deaths = [at for at, row in enumerate(rows) if row["event"] == "UNIT_DIED" and _me(row["dst_flags"])]
        if deaths:
            at = deaths[-1]
            death = rows[at]
            hits = []
            for row in rows[:at]:
                gap = (death["when"] - row["when"]).total_seconds()
                if gap <= DEATH_WINDOW and _me(row["dst_flags"]) and row["dst"] == death["dst"] and (hit := _hit(row)):
                    attacker, attack, amount, overkill, health = hit
                    hits.append({"before": round(gap, 1), "attacker": attacker, "attack": attack, "amount": amount,
                                 "overkill": overkill, "health": health})
            killer = next((hit for hit in reversed(hits) if hit["overkill"]), hits[-1] if hits else None)
            real = death["when"].timestamp() + clock_offset(path, latest)
            return {"when": death["when"], "at": real, "player": death["dst"], "killer": killer, "hits": hits}
        if whole:
            return None
    return None


def in_combat(path, now=None):
    """Whether the player looks to be in a fight: the log changed in the last COMBAT_QUIET seconds and its newest
    hostile line about the player is that recent too. The game writes the log in bursts, so this lags a few
    seconds. Never raises: an unreadable log counts as no fight."""
    try:
        now = now if now is not None else datetime.now().timestamp()
        if now - os.stat(path).st_mtime > COMBAT_QUIET:
            return False
        lines = tail(path, 64 * 1024)[0]
    except OSError:
        return False
    rows = [row for row in map(_row, lines) if row]
    if not rows:
        return False
    newest = next(found[0] for line in reversed(lines) if (found := stamp(line)))  # Of any line, as in last_death.
    for row in reversed(rows):
        if (newest - row["when"]).total_seconds() > COMBAT_QUIET:
            return False
        if row["event"] == "UNIT_DIED" and _me(row["dst_flags"]):
            return False
        if row["event"].endswith(("_DAMAGE", "_MISSED")) and (_me(row["src_flags"]) or _me(row["dst_flags"])):
            return True
    return False


# Chat log --------------------------------------------------------------------------------------------------------

_ITEM = r"(?:\|c[0-9a-fA-F]{8})?(?:\|Hitem:(?P<id>\d+)[^|]*\|h)?\[(?P<name>[^\]|]{1,80})\](?:\|h)?(?:\|r)?"
_MONEY = r"(?P<money>\d+ (?:Gold|Silver|Copper)(?:, \d+ (?:Silver|Copper))*)"
# The allowlist. Each pattern must match the whole line after its stamp. A player's line starts with a name or a
# channel, so only an emote, "Name text", can look like the kill and quest lines.
_QUEST_MONEY = re.compile(rf"Received {_MONEY}\.?")
_QUEST_XP = re.compile(r"(?:You gain|Experience gained:) (?P<xp>\d+)(?: experience)?\.?(?: \([^()]{0,60}\))?")
_REPUTATION = re.compile(r"(?:Your )?[Rr]eputation with (?P<faction>[A-Za-z' -]{1,40}) (?:has )?"
                         r"(?:slightly |greatly )?increased(?: by)? (?P<amount>\d+)\.?")
CHAT_EVENTS = (
    ("loot", re.compile(rf"You receive (?:loot|item): {_ITEM}(?:x(?P<count>\d+))?\.?")),
    ("money", re.compile(rf"(?:You loot|Your share of the loot is) {_MONEY}\.?")),
    ("money", _QUEST_MONEY),
    ("xp", re.compile(r"[^:\[\]|]{1,60} dies, you gain (?P<xp>\d+) experience\.?(?: \([^()]{0,60}\))?")),
    ("xp", _QUEST_XP),
    ("reputation", _REPUTATION),
    ("skill", re.compile(r"Your skill in (?P<skill>[A-Za-z' -]{1,40}) has increased to (?P<rank>\d+)\.?")),
    ("quest", re.compile(r"(?P<quest>[A-Za-z0-9' ,!?.-]{2,60}) completed\.")),
)
QUEST_REWARDS = (_QUEST_MONEY, _QUEST_XP, _REPUTATION)  # Lines an emote cannot write: none starts with a name.
QUEST_PAIR = 2  # Seconds from a quest line to its reward line.


def _copper(text):
    total = 0
    for amount, coin in re.findall(r"(\d+) (Gold|Silver|Copper)", text):
        total += int(amount) * {"Gold": 10000, "Silver": 100, "Copper": 1}[coin]
    return total


def chat_events(path, since=None):
    """The allowed game events in the chat log's tail, oldest first, each a dict with "kind" and "when". The tail
    widens until it reaches since, up to the last of TAIL_STEPS. Only the fields below are kept; no other text of
    a line ever leaves this function."""
    for size in TAIL_STEPS:
        lines, whole = tail(path, size)
        first = next((found[0] for line in lines if (found := stamp(line))), None)
        if whole or not since or (first and first <= since):
            break
    rows = []  # Each stamped line in the window: (its event or None, whether it is a quest reward).
    for line in lines:
        found = stamp(line)
        if not found or (since and found[0] < since):
            continue
        when, body = found
        event, reward = None, False
        for kind, pattern in CHAT_EVENTS:
            if match := pattern.fullmatch(body.strip()):
                fields = match.groupdict()
                event, reward = {"kind": kind, "when": when}, pattern in QUEST_REWARDS
                if kind == "loot":
                    event.update(name=fields["name"], id=int(fields["id"]) if fields["id"] else None,
                                 count=int(fields["count"] or 1))
                elif kind == "money":
                    event["copper"] = _copper(fields["money"])
                elif kind == "xp":
                    event["xp"] = int(fields["xp"])
                elif kind == "reputation":
                    event.update(faction=fields["faction"].strip(), amount=int(fields["amount"]))
                elif kind == "skill":
                    event.update(skill=fields["skill"].strip(), rank=int(fields["rank"]))
                else:
                    event["quest"] = fields["quest"].strip()
                break
        rows.append((event, reward))
    return [event for at, (event, _) in enumerate(rows)
            if event and (event["kind"] != "quest" or _rewarded(rows[at + 1:], event["when"]))]


def _rewarded(after, when):
    """Whether a quest reward follows a quest line at once: within QUEST_PAIR seconds, with only other game lines
    between. An emote can write a quest line, but not the game's reward line right after it."""
    for event, reward in after:
        if not event or event["kind"] == "quest" or (event["when"] - when).total_seconds() > QUEST_PAIR:
            return False
        if reward:
            return True
    return False


# Live events -----------------------------------------------------------------------------------------------------

_OPEN, _CLOSE = r"(?:\|c[0-9a-fA-F]{8})?(?:\|H[^|]{0,60}\|h)?", r"(?:\|h)?(?:\|r)?"  # A link's codes, if kept.
# The game's own notices. A player's emote starts with a one-word name, so it cannot write the comma after
# "Congratulations". A player named Changed could emote a channel line, but only a zone name of ZONES passes.
_CHANNEL = re.compile(rf"(?P<verb>Changed|Joined) Channel: {_OPEN}\[\d+\. (?:General|LocalDefense) - "
                      rf"(?P<zone>[A-Za-z' -]{{1,40}})\]{_CLOSE}")
_LEVEL = re.compile(rf"Congratulations, you have reached (?:level (?P<level>\d{{1,3}})|"
                    rf"{_OPEN}\[Level (?P<linked>\d{{1,3}})\]{_CLOSE})!")
# The zones with a General channel. Only these names pass, so no other text of a channel line reaches Rook.
ZONES = frozenset((
    "Alterac Mountains", "Arathi Highlands", "Badlands", "Blasted Lands", "Burning Steppes", "Deadwind Pass",
    "Dun Morogh", "Duskwood", "Eastern Plaguelands", "Elwynn Forest", "Hillsbrad Foothills", "Ironforge", "Loch Modan",
    "Redridge Mountains", "Searing Gorge", "Silverpine Forest", "Stormwind City", "Stranglethorn Vale",
    "Swamp of Sorrows", "The Hinterlands", "Tirisfal Glades", "Undercity", "Western Plaguelands", "Westfall",
    "Wetlands", "Ashenvale", "Azshara", "Darkshore", "Darnassus", "Desolace", "Durotar", "Dustwallow Marsh", "Felwood", "Feralas",
    "Moonglade", "Mulgore", "Orgrimmar", "Silithus", "Stonetalon Mountains", "Tanaris", "Teldrassil", "The Barrens",
    "Thousand Needles", "Thunder Bluff", "Un'Goro Crater", "Winterspring"))
FOLLOW_MAX = 1024 * 1024  # Bytes one look reads. More than that waiting means old lines, such as after a sleep.


def chat_notice(line):
    """("zone", name, changed) for a General or LocalDefense channel notice in a zone of ZONES, ("level", n) for a
    level-up, or None. changed is False for a join, which the game writes at login."""
    found = stamp(line)
    body = found[1].strip() if found else ""
    if (match := _CHANNEL.fullmatch(body)) and match["zone"] in ZONES:
        return "zone", match["zone"], match["verb"] == "Changed"
    if match := _LEVEL.fullmatch(body):
        return "level", int(match["level"] or match["linked"])
    return None


def my_death(line):
    """The player's name when a combat log line is the player's own death, else None."""
    row = "UNIT_DIED" in line and _row(line)
    return row["dst"] if row and row["event"] == "UNIT_DIED" and _me(row["dst_flags"]) else None


class Follow:
    """The new complete lines of the newest stem log in logs_dir, from its end at the first look. A missing log
    waits. A log that comes back, or is new or shorter, such as after the player deleted it or the game started a
    new timestamped one, is read from its start. path is the log read last."""

    def __init__(self, logs_dir, stem):
        self.logs_dir, self.stem, self.path, self.key, self.offset, self.rest = logs_dir, stem, None, None, None, b""

    def lines(self):
        self.path = newest(self.logs_dir, self.stem)
        try:
            info = os.stat(self.path) if self.path else None
        except OSError:
            info = None
        if info is None:
            self.key, self.offset, self.rest = None, 0, b""
            return []
        key = (info.st_dev, info.st_ino)
        if self.offset is None:
            self.key, self.offset = key, info.st_size
        elif key != self.key or info.st_size < self.offset:
            self.key, self.offset, self.rest = key, 0, b""
        if info.st_size == self.offset:
            return []
        start = max(self.offset, info.st_size - FOLLOW_MAX)
        try:
            with open(self.path, "rb") as handle:
                handle.seek(start)
                data = handle.read(info.st_size - start)
        except OSError:
            return []
        skipped, self.offset = start > self.offset, start + len(data)
        if skipped:  # Its first line is partial.
            self.rest, data = b"", data.partition(b"\n")[2]
        *whole, self.rest = (self.rest + data).split(b"\n")
        return [line.decode("utf-8", "replace").rstrip("\r") for line in whole]
