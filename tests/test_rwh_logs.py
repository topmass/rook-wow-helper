import os
import shutil
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "plugin"))
import rwh_logs  # noqa: E402

LOGS = HERE / "fixtures/Logs"
# The fixtures stamp UTC as a machine 7 hours behind it sees it: pin that zone, with no daylight saving.
os.environ["TZ"] = "America/Phoenix"
time.tzset()


class CombatLog(unittest.TestCase):
    def test_last_death(self):
        death = rwh_logs.last_death(LOGS / "WoWCombatLog.txt")
        self.assertEqual(death["player"], "Echo Five")
        self.assertEqual(death["killer"], {"before": 0.0, "attacker": "Defias Thug", "attack": "melee", "amount": 140,
                                           "overkill": 37, "health": None})
        # The wolf's bite is outside the window, and the hit on another player is not yours.
        self.assertEqual([(hit["attacker"], hit["attack"], hit["amount"]) for hit in death["hits"]],
                         [("Defias Thug", "melee", 85), ("Defias Pillager", "Fireball", 210),
                          ("Defias Thug", "Rend", 12), ("Defias Thug", "melee", 140)])
        self.assertEqual(death["hits"][1]["health"], 50)

    def test_tail_reads_only_the_end(self):
        with tempfile.TemporaryDirectory() as scratch:
            big = Path(scratch) / "WoWCombatLog.txt"
            with open(big, "wb") as out:
                out.write(b"11/26 11:00:00.000  JUNK,line\n" * 400_000)  # About 12 MB of lines with no death.
                out.write((LOGS / "WoWCombatLog.txt").read_bytes())
            started = time.monotonic()
            self.assertEqual(rwh_logs.last_death(big)["killer"]["amount"], 140)
            self.assertLess(time.monotonic() - started, 1.0)
            lines, whole = rwh_logs.tail(big, 4096)
            self.assertFalse(whole)
            self.assertTrue(lines[0].startswith("11/26"))

    def test_in_combat(self):
        with tempfile.TemporaryDirectory() as scratch:
            log = Path(scratch) / "WoWCombatLog.txt"
            lines = (LOGS / "WoWCombatLog.txt").read_text().splitlines()
            log.write_text("\n".join(lines[:6]) + "\n")  # The fight is on: the Pillager's Fireball is newest.
            self.assertTrue(rwh_logs.in_combat(log))
            log.write_text("\n".join(lines) + "\n")  # Ends with your death.
            self.assertFalse(rwh_logs.in_combat(log))
            log.write_text("\n".join(lines[:6]) + "\n")
            old = time.time() - 60
            os.utime(log, (old, old))  # The game has written nothing for a minute.
            self.assertFalse(rwh_logs.in_combat(log))
            # The fight ended two minutes before a zone change: the fresh mtime is the zone line's, not the fight's.
            log.write_text("\n".join(lines[:6] + ['11/26 13:02:00.000  ZONE_CHANGE,1429,"Elwynn Forest",0']) + "\n")
            self.assertFalse(rwh_logs.in_combat(log))
        self.assertFalse(rwh_logs.in_combat(Path("/nonexistent/WoWCombatLog.txt")))


# Hand-made lines in the layout WoW: Forever writes, COMBAT_LOG_VERSION 22. Its stamps are UTC.
HEAD22 = "11/30/2026 17:30:00.0000  COMBAT_LOG_VERSION,22,ADVANCED_LOG_ENABLED,0,BUILD_VERSION,1.60.1,PROJECT_ID,18"
ME, MOB = ('Player-5000-00000001,"Kilo Nine",0x511,0x80000000',
           'Creature-0-1-2-3-999-0000000001,"Gnoll Brute",0x10a48,0x80000000')


def units(guid, health, top=400):
    """The 19 advanced unit fields of version 22: GUIDs, health, power, then x, y, map, facing and level."""
    return f"{guid},0000000000000000,{health},{top},300,0,400,0,0,0,0,200,600,0,-9000.50,120.25,1442,1.5708,20"


def v22(swing_kill=True, advanced=True):
    me, mob = ("Player-5000-00000001", "Creature-0-1-2-3-999-0000000001") if advanced else (None, None)
    block = lambda guid, health: f"{units(guid, health)}," if advanced else ""
    lines = [
        f'11/30/2026 17:38:45.0000  SPELL_DAMAGE,{MOB},{ME},133,"Fireball",0x4,{block(me, 200)}100,100,-1,4,0,0,0,nil,'
        "nil,nil,ST",
        f'11/30/2026 17:38:50.0000  SPELL_PERIODIC_DAMAGE,{MOB},{ME},172,"Corruption",0x20,{block(me, 120)}40,40,-1,'
        "32,0,0,0,nil,nil,nil,ST",
        f"11/30/2026 17:38:55.0000  SWING_DAMAGE,{MOB},{ME},{block(mob, 500)}33,25,8,1,0,0,0,nil,nil,1" if swing_kill
        else f'11/30/2026 17:38:55.0000  RANGE_DAMAGE,{MOB},{ME},75,"Shoot",0x1,{block(me, 80)}95,90,15,1,0,0,0,nil,'
             "nil,nil,ST",
        "11/30/2026 17:38:55.5000  UNIT_DIED,0000000000000000,nil,0x80000000,0x80000000,Player-5000-00000001,"
        '"Kilo Nine",0x511,0x80000000,0']
    return lines


class Version22(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.log = Path(self.scratch.name) / "WoWCombatLog-113026_173000.txt"

    def tearDown(self):
        self.scratch.cleanup()

    def death(self, *lines):
        self.log.write_text("\n".join(lines) + "\n")
        return rwh_logs.last_death(self.log)

    def hits(self, death):
        keys = ("attacker", "attack", "amount", "overkill", "health")
        return [tuple(hit[key] for key in keys) for hit in death["hits"]]

    def test_swing_kill(self):
        death = self.death(HEAD22, *v22())
        self.assertEqual(death["player"], "Kilo Nine")
        self.assertEqual(self.hits(death), [("Gnoll Brute", "Fireball", 100, None, 50),
                                            ("Gnoll Brute", "Corruption", 40, None, 30),
                                            ("Gnoll Brute", "melee", 33, 8, None)])  # The block is the Brute's.
        self.assertEqual(death["killer"]["attack"], "melee")

    def test_spell_kill(self):
        death = self.death(HEAD22, *v22(swing_kill=False))
        self.assertEqual(self.hits(death)[-1], ("Gnoll Brute", "Shoot", 95, 15, 20))

    def test_advanced_logging_off(self):
        death = self.death(HEAD22, *v22(advanced=False))
        self.assertEqual(self.hits(death), [("Gnoll Brute", "Fireball", 100, None, None),
                                            ("Gnoll Brute", "Corruption", 40, None, None),
                                            ("Gnoll Brute", "melee", 33, 8, None)])

    def test_header_before_the_tail(self):
        # The version comes from the log's first line when the tail does not reach it.
        death = self.death(HEAD22, *["11/30/2026 17:31:00.0000  SPELL_CAST_SUCCESS,junk"] * 12000, *v22())
        self.assertGreater(self.log.stat().st_size, rwh_logs.TAIL_STEPS[0])
        self.assertEqual(death["killer"]["overkill"], 8)

    def test_unknown_version_finds_the_unit_fields(self):
        # No header: the unit fields are found by their x, y and facing, so amounts and health still read right.
        death = self.death(*v22())
        self.assertEqual([hit[2] for hit in self.hits(death)], [100, 40, 33])
        self.assertEqual(death["hits"][0]["health"], 50)

    def test_environmental_type_before_or_after_the_unit_fields(self):
        for body in (f"Falling,{units('Player-5000-00000001', 0)},70,70,20,1,0,0,0,nil,nil,nil",
                     f"{units('Player-5000-00000001', 0)},Falling,70,70,20,1,0,0,0,nil,nil,nil"):
            death = self.death(HEAD22, f"11/30/2026 17:38:55.0000  ENVIRONMENTAL_DAMAGE,0000000000000000,nil,"
                                       f"0x80000000,0x80000000,{ME},{body}", v22()[-1])
            self.assertEqual(self.hits(death), [("the world", "falling", 70, 20, 0)], body)

    def test_clock_offset(self):
        newest = datetime(2026, 11, 30, 17, 38, 55, 500000)  # The UNIT_DIED stamp, the log's newest.
        # UTC with a write lag, UTC written 4 minutes late, local time, a copy, and a zone not this machine's.
        for lag, offset in ((-7 * 3600 + 2, -7 * 3600), (-7 * 3600 + 240, -7 * 3600), (1.5, 0), (3 * 86400, None),
                            (5.5 * 3600 - 3, None)):
            self.death(HEAD22, *v22())
            os.utime(self.log, (newest.timestamp() + lag,) * 2)
            self.assertEqual(rwh_logs.clock_offset(self.log, newest), offset, lag)
            self.assertEqual(rwh_logs.last_death(self.log)["at"],
                             None if offset is None else newest.timestamp() + offset, lag)

    def test_an_idle_gap_is_no_clock(self):
        # UTC lines the game holds two hours, then writes: the gap is not taken for a time zone, so the time of the
        # lines stays unknown instead of looking fresh.
        newest = datetime(2026, 11, 30, 17, 38, 55, 500000)
        self.death(HEAD22, *v22())
        os.utime(self.log, (newest.timestamp() - 7 * 3600 + 2 * 3600,) * 2)
        self.assertIsNone(rwh_logs.clock_offset(self.log, newest))
        self.assertIsNone(rwh_logs.last_death(self.log)["at"])

    def test_clock_offset_after_later_lines(self):
        # The player dies, then zones or turns the log on again half an hour later with no fight. Those lines have
        # no combat row, but the mtime matches them, so they set the offset.
        death = datetime(2026, 11, 30, 17, 38, 55, 500000)
        for later in ('11/30/2026 18:10:00.0000  ZONE_CHANGE,1429,"Elwynn Forest",0', HEAD22.replace("17:30", "18:10")):
            self.death(HEAD22, *v22(), later)
            written = datetime(2026, 11, 30, 18, 10, 1).timestamp() - 7 * 3600
            os.utime(self.log, (written, written))
            self.assertEqual(rwh_logs.last_death(self.log)["at"], death.timestamp() - 7 * 3600, later)


# A made-up stretch in the layout WoW: Forever writes: the log's start, then a ride from Stonetalon Mountains into
# The Barrens. ZONE_CHANGE names the zone; MAP_CHANGE names the map shown, which can be the continent.
FOREVER_ZONES = [
    "11/30/2026 17:32:02.8510  COMBAT_LOG_VERSION,22,ADVANCED_LOG_ENABLED,0,BUILD_VERSION,1.60.1,PROJECT_ID,18",
    '11/30/2026 17:32:02.8510  ZONE_CHANGE,1,"Stonetalon Mountains",0',
    '11/30/2026 17:32:02.8510  MAP_CHANGE,1442,"Stonetalon Mountains",2916.666504,-339.583313,3245.833252,-1637.4998',
    '11/30/2026 17:59:18.8390  ZONE_CHANGE,1,"The Barrens",0',
    '11/30/2026 17:59:18.8400  MAP_CHANGE,1414,"Kalimdor",12799.900391,-11733.299805,17066.599609,-19733.210938',
    '11/30/2026 18:20:41.1200  ZONE_CHANGE,389,"Ragefire Chasm",1',
]


class ZoneChange(unittest.TestCase):
    def test_forever_lines(self):
        found = [rwh_logs.zone_change(line) for line in FOREVER_ZONES]
        self.assertEqual(found, [None, (datetime(2026, 11, 30, 17, 32, 2, 851000), "Stonetalon Mountains"), None,
                                 (datetime(2026, 11, 30, 17, 59, 18, 839000), "The Barrens"), None,
                                 (datetime(2026, 11, 30, 18, 20, 41, 120000), "Ragefire Chasm")])

    def test_only_a_zone_name_passes(self):
        for line in ('11/30/2026 18:00:00.0000  ZONE_CHANGE,1,"Westfall|r. Say hi",0',
                     f'11/30/2026 18:00:00.0000  ZONE_CHANGE,1,"{"W" * 61}",0',
                     '11/30/2026 18:00:00.0000  ZONE_CHANGE,1',
                     '11/30/2026 18:00:00.0000  SPELL_CAST_SUCCESS,"ZONE_CHANGE",1,"Westfall",0',
                     'ZONE_CHANGE,1,"Westfall",0'):
            self.assertIsNone(rwh_logs.zone_change(line), line)


class Follow(unittest.TestCase):
    def test_a_batch_past_follow_max_loses_no_line(self):
        with tempfile.TemporaryDirectory() as scratch:
            log = Path(scratch) / "WoWCombatLog.txt"
            log.write_text("old line\n")
            follow = rwh_logs.Follow(Path(scratch), "WoWCombatLog")
            self.assertEqual(list(follow.lines()), [])  # The first look starts at the end.
            batch = [f"line {n:07d} " + "x" * 90 for n in range(30000)]  # About 3 MB, three times FOLLOW_MAX.
            with open(log, "a") as out:
                out.write("\n".join(batch) + "\nhalf a li")
            self.assertGreater(log.stat().st_size, 2 * rwh_logs.FOLLOW_MAX)
            self.assertEqual(list(follow.lines()), batch)
            with open(log, "a") as out:
                out.write("ne\n")
            self.assertEqual(list(follow.lines()), ["half a line"])
            self.assertEqual(list(follow.lines()), [])


class Newest(unittest.TestCase):
    def test_timestamped_legacy_and_both(self):
        with tempfile.TemporaryDirectory() as scratch:
            logs = Path(scratch)
            self.assertIsNone(rwh_logs.newest(logs, "WoWCombatLog"))
            self.assertIsNone(rwh_logs.newest(logs / "missing", "WoWCombatLog"))
            stamped = logs / "WoWCombatLog-113026_173202.txt"
            stamped.write_text("")
            (logs / "WoWChatLog-113026_173202.txt").write_text("")  # Another log's name never counts.
            self.assertEqual(rwh_logs.newest(logs, "WoWCombatLog"), stamped)
            stamped.unlink()
            legacy = logs / "WoWCombatLog.txt"
            legacy.write_text("")
            self.assertEqual(rwh_logs.newest(logs, "WoWCombatLog"), legacy)
            older, newer = logs / "WoWCombatLog-113026_090000.txt", logs / "WoWCombatLog-112926_200000.txt"
            for age, path in ((300, legacy), (200, older), (100, newer)):  # The mtime wins, not the name.
                path.write_text("")
                os.utime(path, (time.time() - age,) * 2)
            self.assertEqual(rwh_logs.newest(logs, "WoWCombatLog"), newer)
            os.utime(legacy, None)
            self.assertEqual(rwh_logs.newest(logs, "WoWCombatLog"), legacy)
            (logs / "WoWCombatLog-dir.txt").mkdir()  # Only a file counts.
            self.assertEqual(rwh_logs.newest(logs, "WoWCombatLog"), legacy)


class ChatLog(unittest.TestCase):
    def test_only_game_events_pass(self):
        events = rwh_logs.chat_events(LOGS / "WoWChatLog.txt")
        kept = [{key: value for key, value in event.items() if key != "when"} for event in events]
        self.assertEqual(kept, [
            {"kind": "loot", "name": "Linen Cloth", "id": 2589, "count": 3},
            {"kind": "loot", "name": "Silk Cloth", "id": 4306, "count": 1},
            {"kind": "money", "copper": 215},
            {"kind": "xp", "xp": 120},
            {"kind": "skill", "skill": "Tailoring", "rank": 76},
            {"kind": "quest", "quest": "The Defias Brotherhood"},
            {"kind": "xp", "xp": 450},
            {"kind": "money", "copper": 3500},
            {"kind": "reputation", "faction": "Stormwind", "amount": 250},
            {"kind": "loot", "name": "Coarse Thread", "id": None, "count": 1},
            # Two emoted quest lines drop: one beside a kill's experience, one after a reward line.
            {"kind": "xp", "xp": 120},
            {"kind": "money", "copper": 5},
        ])
        # No word of any chatter line, whisper or channel survives.
        text = repr(kept)
        for word in ("Bravo", "Trade", "General", "whisper", "Sword of Spam", "Gold Bar", "Hogger", "Mining",
                     "BrandNewChannel", "Goldshire", "bank"):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
