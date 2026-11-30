import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "plugin"))
import rwh_logs  # noqa: E402

LOGS = HERE / "fixtures/Logs"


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
        self.assertFalse(rwh_logs.in_combat(Path("/nonexistent/WoWCombatLog.txt")))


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
