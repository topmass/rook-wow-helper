"""wowhelp-loot prices: TradeSkillMaster first from a local stand-in server, with its credit, and Auctionator after."""
import contextlib
from datetime import datetime
import io
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugin"))
from test_rwh_game import StandIn, local_only, make_game, tsm_game  # noqa: E402
import relay_commands  # noqa: E402

CREDIT = "Pricing data from TradeSkillMaster, updated "
# The fixtures stamp UTC as a machine 7 hours behind it sees it: pin that zone, with no daylight saving.
os.environ["TZ"] = "America/Phoenix"
time.tzset()


class Loot(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(tempfile.mkdtemp(prefix="rwh-loot-"))
        self.server = StandIn()
        game = tsm_game(self.scratch)
        self.env = mock.patch.dict(os.environ, {"ROOK_WOW_DIR": str(game), "ROOK_WOW_TSM_URL": self.server.pattern(),
                                                "XDG_CACHE_HOME": str(self.scratch / "cache")})
        self.env.start()
        for name in ("ROOK_WOW_TSM_REALM", "ROOK_WOW_TSM_REGION"):
            os.environ.pop(name, None)
        self.net = mock.patch("socket.create_connection", local_only)
        self.net.start()

    def tearDown(self):
        self.net.stop()
        self.env.stop()
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.scratch)

    def loot(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            relay_commands.COMMANDS["wowhelp-loot"](["100000000"])
        return out.getvalue()

    def test_tsm_first_with_credit_then_auctionator(self):
        out = self.loot()
        self.assertIn("3 x Linen Cloth; TradeSkillMaster market value 30c each, lowest buyout 25c each\n", out)
        self.assertIn("1 x Silk Cloth; Auctionator PvP Horde ", out)  # TSM has no price for it.
        self.assertIn(CREDIT, out)
        self.assertNotIn("TradeSkillMaster: ", out)
        self.assertTrue((self.scratch / "cache/rook-wow-helper/tsm-us-pvp-horde.csv").is_file())

    def test_price_by_name_id_and_suffix(self):
        self.server.body = (b"itemId,name,minBuyout,marketValue,updatedAt\n"
                            b"2589,Linen Cloth,25,30,2026-11-30T10:00:00Z\n2592,Wool Cloth,0,90,2026-11-30T10:00:00Z\n")

        def price(*words):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                try:
                    relay_commands.COMMANDS["wowhelp-price"](list(words))
                except SystemExit as stop:
                    return str(stop.code)
            return out.getvalue()
        out = price("linen", "cloth")
        # TSM's prices here are from Nov 30, over 3 hours old, so the player's own Auctionator scan shows too.
        self.assertIn("Linen Cloth [2589]: lowest buyout 25c each, TradeSkillMaster market value 30c; Auctionator "
                      "PvP Horde 23c each (scan Nov 26).", out)
        self.assertIn("Auctionator prices are from the player's own last scan.", out)
        self.assertIn(CREDIT, out)
        self.assertIn("OLD PRICE: TradeSkillMaster's prices are ", out)  # The stand-in's file is from 2026-11-30.
        self.assertEqual(price("2589"), out)
        self.assertIn("Wool Cloth [2592]: none listed now, TradeSkillMaster market value 90c; Auctionator", price("Wool Cloth"))
        self.assertIn("cheapest listing of any suffix, so of the Monkey is not confirmed listed",
                      price("Linen Cloth of the Monkey"))
        self.assertIn("Silk Cloth [4306]: Auctionator PvP Horde ", price("4306").replace("Item [4306]", "Silk Cloth [4306]"))
        self.assertIn("No item named Moonsteel", price("Moonsteel"))
        self.assertTrue(price().startswith("Usage: "))

    def test_auctionator_when_tsm_fails(self):
        self.server.status = 404
        out = self.loot()
        self.assertIn("3 x Linen Cloth; Auctionator PvP Horde 23c each (scan Nov 26)", out)
        self.assertIn("TradeSkillMaster: it has no price file for us/pvp-horde, so prices are from Auctionator.", out)
        self.assertNotIn(CREDIT, out)

    def test_auctionator_when_the_download_is_damaged(self):
        for body in (b"itemId,minBuyout,marketValue\n2589,25,3", b"", b"itemId,minBuyout,marketValue\n2589,25\n"):
            self.server.etag, self.server.body = f'"{len(self.server.requests)}"', body
            shutil.rmtree(self.scratch / "cache", ignore_errors=True)  # No copy on disk, and the check is due.
            out = self.loot()
            self.assertIn("3 x Linen Cloth; Auctionator PvP Horde 23c each (scan Nov 26)", out)
            self.assertIn("TradeSkillMaster: the check failed (", out)
            self.assertNotIn(CREDIT, out)
            self.assertFalse((self.scratch / "cache/rook-wow-helper/tsm-us-pvp-horde.csv").exists())


class CombatLogName(unittest.TestCase):
    """wowhelp-death and wowhelp-combat read the newest combat log, whatever its name; the log is off only when
    there is none."""

    def setUp(self):
        self.scratch = Path(tempfile.mkdtemp(prefix="rwh-names-"))
        self.logs = make_game(self.scratch) / "Logs"
        self.env = mock.patch.dict(os.environ, {"ROOK_WOW_DIR": str(self.logs.parent)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.scratch)

    def run_command(self, name):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                relay_commands.COMMANDS[name]([])
            except SystemExit as stop:
                return stop.code, out.getvalue()
        return 0, out.getvalue()

    def test_timestamped_only_then_none(self):
        log = self.logs / "WoWCombatLog-113026_173202.txt"
        (self.logs / "WoWCombatLog.txt").rename(log)
        # The log stamps in UTC, 7 hours ahead: its newest line says 13:00:05, written at 06:00:06 local time.
        written = datetime(datetime.now().year, 11, 26, 6, 0, 6).timestamp()
        os.utime(log, (written, written))
        code, out = self.run_command("wowhelp-death")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"^Echo Five died [^,]+, at 06:00:05\.\n")
        self.assertIn("Killing blow: Defias Thug, melee, 140 damage, 37 past zero.", out)
        os.utime(log, (written + 3 * 3600,) * 2)  # Written three hours after its lines: the clock is unknown.
        self.assertRegex(self.run_command("wowhelp-death")[1],
                         r"^Echo Five died at 13:00:05 by the game log's own clock, which may be UTC\.\n")
        os.utime(log, (written, written))
        self.assertIn("WoWCombatLog-113026_173202.txt: on, 1 KB, last written on Nov 26. The game writes it about every "
                      "5 minutes, so a death shows up within about 5 minutes.\n",
                      self.run_command("wowhelp-setup")[1])
        (self.logs / "WoWCombatLog-113026_173202.txt").unlink()
        self.assertEqual(self.run_command("wowhelp-death"),
                         ("The combat log is off. Type /combatlog in the game, and it records until the game closes. "
                          "The Rook WoW add-on turns it on at each login.", ""))
        self.assertIn("WoWCombatLog.txt: off: type /combatlog", self.run_command("wowhelp-setup")[1])
        self.assertEqual(self.run_command("wowhelp-combat"), (1, "Not in combat.\n"))


    def test_setup_says_each_logs_size_and_age(self):
        chat, combat = self.logs / "WoWChatLog.txt", self.logs / "WoWCombatLog.txt"
        chat.write_text("")  # Empty: the game holds the chat log in memory.
        combat.write_bytes(b"x" * 1_300_000)
        os.utime(combat, (time.time() - 40,) * 2)  # Fresh.
        out = self.run_command("wowhelp-setup")[1]
        self.assertIn("WoWChatLog.txt: on, but empty. The game writes it only at logout, or after about 48 KB of chat, "
                      "so loot, money, XP and quests come late.\n", out)
        self.assertIn("WoWCombatLog.txt: on, 1.2 MB, last written 40 seconds ago. The game writes it about every 5 "
                      "minutes, so a death shows up within about 5 minutes.\n", out)
        chat.write_bytes(b"x" * 49_000)
        os.utime(chat, (time.time() - 3 * 3600,) * 2)  # Stale: written three hours ago.
        out = self.run_command("wowhelp-setup")[1]
        self.assertIn("WoWChatLog.txt: on, 48 KB, last written 3 hours ago. The game writes it only at logout", out)
        self.assertNotIn("just", out)
        self.assertEqual([relay_commands.game_mod.age(ago) for ago in (1, 1.4, 2, 89)],
                         ["1 second ago", "1 second ago", "2 seconds ago", "89 seconds ago"])


class ProfessionPlan(unittest.TestCase):
    """wowhelp-data professions-plan reads Profession Planner's saved plan for the character played last."""

    def setUp(self):
        self.scratch = Path(tempfile.mkdtemp(prefix="rwh-plan-"))
        self.game = make_game(self.scratch)
        self.saved = self.game / "WTF/Account/ACCOUNT1/SavedVariables/ProfPlanner.lua"
        self.env = mock.patch.dict(os.environ, {"ROOK_WOW_DIR": str(self.game)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.scratch)

    def run_command(self, name, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                relay_commands.COMMANDS[name](argv)
            except SystemExit as stop:
                return stop.code, out.getvalue() + err.getvalue()
        return 0, out.getvalue()

    def test_plan(self):
        code, out = self.run_command("wowhelp-data", ["professions-plan"])
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[:5], [
            "Tailoring: 82, planned to 150.",
            "Next crafts: Soft Gloves 80 to 95; Soft Vest 95 to 110; Soft Cloak 110 to 125; Soft Robe 125 to 140.",
            "Still to buy: 45 x Soft Weave (you hold 15 of 60), "
            + ", ".join(f"{count} x item {item} (you hold 0 of {count})" for item, count in
                        zip(range(900010, 900017), range(20, 13, -1)))
            + ", 8 x Spool of Thread (you hold 0 of 8).",
            "Craft on the way: 6 x Bolt of Soft Weave.",
            "Cooking: 40, planned to 75."])
        self.assertIn("Next crafts: Spiced Stew 35 to 55.\nStill to buy: 10 x item 900009 (you hold 0 of 10).\n", out)
        self.assertRegex(out, r"\nProfession Planner: The game last saved this .+\. It saves at logout and at /reload\.\n$")
        self.assertNotIn("Wrong Realm", out)
        self.assertNotIn("Other Character", out)

    def test_missing_and_damaged_file(self):
        no_plan = ("Profession Planner has no saved plan for Echo Five. Open the profession window in the game so "
                   "it plans a route, then /reload.")
        self.saved.write_text("ProfPlannerDB = {\n[\"needs\"] = {\n")
        code, out = self.run_command("wowhelp-data", ["professions-plan"])
        self.assertEqual(code, no_plan)
        self.assertIn("Could not read ProfPlanner's saved data: ", out)
        self.saved.unlink()
        self.assertEqual(self.run_command("wowhelp-data", ["professions-plan"]), (no_plan, ""))

    def test_setup_lists_it(self):
        _, out = self.run_command("wowhelp-setup", [])
        self.assertIn("Missing: Profession Planner (profplanner), for the cheapest plan to level a profession: next "
                      "crafts and what to buy. download page https://www.curseforge.com/wow/addons/profplanner.\n", out)
        (self.game / "Interface/AddOns/ProfPlanner").mkdir()
        (self.game / "Interface/AddOns/ProfPlanner/ProfPlanner.toc").write_text("## Interface: 16001\n")
        _, out = self.run_command("wowhelp-setup", [])
        self.assertIn("Profession Planner.\n", out.split("Wired in: ")[1])
        self.assertNotIn("Missing: Profession Planner", out)


if __name__ == "__main__":
    unittest.main()


class SeenOnScreen(unittest.TestCase):
    """wowhelp-note keeps what Rook read on the game's screen, and wowhelp-data and wowhelp-quest show it."""
    run_command = ProfessionPlan.run_command

    def setUp(self):
        self.scratch = Path(tempfile.mkdtemp(prefix="rwh-seen-"))
        self.env = mock.patch.dict(os.environ, {"ROOK_WOW_DIR": str(make_game(self.scratch)),
                                                "XDG_STATE_HOME": str(self.scratch / "state")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.scratch)

    def test_note_then_show(self):
        self.assertEqual(self.run_command("wowhelp-data", ["seen"]), (0, "Nothing seen on screen yet.\n"))
        self.assertEqual(self.run_command("wowhelp-note", ["level", "23"]), (0, "Noted for Echo Five: level 23.\n"))
        code, out = self.run_command("wowhelp-note", ["Level", "24", "zone", " Stonetalon   Mountains "])
        self.assertEqual(out, "Noted for Echo Five: level 24, zone Stonetalon Mountains.\n")
        _, out = self.run_command("wowhelp-data", ["seen"])
        self.assertRegex(out, r"^Seen on screen for Echo Five: (level 24|zone Stonetalon Mountains) \(\d seconds? ago\); ")
        self.assertIn("Stonetalon Mountains", self.run_command("wowhelp-quest", [])[1])
        self.assertIn("Seen on screen for Echo Five", self.run_command("wowhelp-data", ["professions-plan"])[1])
        with mock.patch.dict(os.environ, {"ROOK_WOW_DIR": str(self.scratch / "nowhere")}):  # No game folder.
            self.assertIn("Seen on screen", self.run_command("wowhelp-data", ["seen"])[1])
        # Another character named on screen becomes the one shown, as the one noted last.
        self.run_command("wowhelp-note", ["name", "Delta Four", "level", "9"])
        self.assertIn("Seen on screen for Delta Four: level 9 ", self.run_command("wowhelp-data", ["seen"])[1])
        path = relay_commands.notes_mod.seen_path()
        self.assertTrue(path.is_relative_to(self.scratch / "state/rook/plugins/rook-wow-helper"))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        for bad in ([], ["level"], ["level", " "], ["name", "Delta Four"], ["name", " ", "level", "9"]):
            self.assertTrue(str(self.run_command("wowhelp-note", bad)[0]).startswith("Usage: "), bad)
        path.write_text('{"Echo Five": "damaged", "Delta Four": {"level": {"value": 9}, "zone": {"value": "X", '
                        '"seen": true}, "pet": {"value": "Y", "seen": 1e309}}}')  # Damaged: nothing to show.
        self.assertEqual(self.run_command("wowhelp-data", ["seen"]), (0, "Nothing seen on screen yet.\n"))
        self.run_command("wowhelp-note", ["level", "25"])
        self.assertIn("Seen on screen for Echo Five: level 25 ", self.run_command("wowhelp-data", ["seen"])[1])

    def test_character_notebook_is_separate_from_screen_notes(self):
        run = lambda *args: self.run_command("wowhelp-note", list(args))
        self.assertEqual(run("add", "Echo", "goal", "Find the inn")[0], 0)
        self.assertEqual(run("add", "Delta", "tip", "Visit the bank")[0], 0)
        self.assertEqual(run("recall", "echo"), (0, "Goal: Find the inn\n"))
        self.assertEqual(run("forget", "echo", "Find the inn")[0], 0)
        self.assertEqual(run("recall", "Echo"), (0, "No notes for Echo.\n"))
        self.assertEqual(run("recall", "Delta"), (0, "Tip: Visit the bank\n"))
        self.assertNotEqual(run("add", "Echo", "unknown", "text")[0], 0)

    def test_live_data_quests_loot_and_setup_entry_points(self):
        import time
        from test_rwh_foreverlink import frame, PLAYER

        game = Path(os.environ["ROOK_WOW_DIR"])
        log = game / "Logs/General.log"
        now = int(time.time())
        player = {**PLAYER, "name": "Echo", "realm": "Realm One"}
        log.write_bytes(frame(1, "player", now - 2, player) +
                        frame(2, "pos", now - 1, {"map": "Westfall", "x": 30, "y": 42}) +
                        frame(3, "stats", now - 1, {"armor": 500, "resistances": {"fire": 12}}) +
                        frame(4, "quests", now - 1, {"quests": [{"title": "Lost Pages", "level": 20, "objectives": [
                            {"objectiveText": "Gather pages", "have": 2, "need": 3}]}]}) +
                        frame(5, "bags", now, {"items": [[500, 3]]}) +
                        frame(6, "loot", now, {"id": 500, "name": "Rare Cloth", "count": 3, "vendor": 9}) +
                        frame(7, "moneyLoot", now, {"copper": 14}) +
                        frame(8, "player", now, {**player, "xp": player["xp"] + 7}))
        code, location = self.run_command("wowhelp-data", ["location"])
        self.assertEqual(code, 0, location)
        self.assertIn("Westfall at 30, 42", location)
        self.assertIn("Resistances fire: 12", self.run_command("wowhelp-data", ["stats"])[1])
        self.assertIn("3 x Rare Cloth", self.run_command("wowhelp-data", ["find", "rare cloth"])[1])
        quest = self.run_command("wowhelp-quest", [])[1]
        self.assertIn("Gather pages (2/3)", quest)
        self.assertIn("ForeverLink live", quest)
        with mock.patch.dict(os.environ, {"ROOK_WOW_TSM_URL": "off"}):
            loot = self.run_command("wowhelp-loot", [])[1]
        for text in ("3 x Rare Cloth", "vendor 9c each", "Money looted: 14c", "Experience: 7"):
            self.assertIn(text, loot)
        with mock.patch.object(relay_commands.flk, "install_or_update", return_value="Installed") as update:
            self.assertEqual(self.run_command("wowhelp-setup", ["update"]), (0, "Installed\n"))
            update.assert_called_once_with(game)
