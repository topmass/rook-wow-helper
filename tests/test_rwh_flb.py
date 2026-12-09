"""wowhelp-upgrades runs the player's own Forever Leveling BiS through rwh_flb.lua. These tests use a tiny made-up
add-on of the same shape: the files the harness loads, and a few functions that rank a handful of made-up items."""
import contextlib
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
from test_rwh_game import StandIn, local_only, tsm_game  # noqa: E402
import relay_commands  # noqa: E402

FILES = ("Core.lua", "Locale.lua", "Player.lua", "Data/Tables.lua", "Data/Items.lua", "Data/Quests.lua",
         "Data/Zones.lua", "Data/Overrides.lua", "Data/ItemEffects.lua", "Data/ModelEffects.lua",
         "Data/SetBonuses.lua", "Data/ModelWeights.lua", "Weights.lua", "WeightProfiles.lua", "Racials.lua", "Hit.lua",
         "WeaponTypes.lua", "Scoring.lua", "Equipped.lua")
CORE = '''local _, ns = ...
-- The harness must leave the add-on no way to load a library, start a program or open a file.
for _, name in ipairs({ "io", "os", "package", "require", "module", "debug", "loadfile", "dofile", "load",
                        "loadstring", "setfenv", "getfenv" }) do
    if _G[name] ~= nil then error("the add-on can reach " .. name, 0) end
end
CreateFrame("Frame"):SetScript("OnEvent", function(_, event) if event == "ADDON_LOADED" then ns.db = ForeverLevelingBiSDB end end)
'''
# Made-up items, each scoring its `score`, and just enough of the add-on's functions to rank them.
SCORING = '''local _, ns = ...
assert(ns.WeaponTypes, "a file the .toc lists did not load")  -- (the real add-on split this out of Scoring.lua)
ns.Classes = { { id = 3, file = "HUNTER", name = "Hunter" } }
ns.Races = { { id = 8, name = "Troll", faction = "Horde" }, { id = 2, name = "Orc", faction = "Horde" } }
ns.SlotGroups = { { key = "head", label = "Head", inv = { [1] = true }, equip = { 1 } },
                  { key = "neck", label = "Neck", inv = { [2] = true }, equip = { 2 } } }
ns.WeaponSetups = { twohand = { label = "Two-hander" }, dualwield = { label = "Dual wield" } }
ns.Quests = { [500] = { name = "Hat Quest", start = { name = "Hat Giver", zoneId = 1, x = 40.5, y = 60 } },
              [501] = { name = "Done Quest" } }
ns.Items = {
    [10] = { name = "Old Hat", slot = 1, score = 5, sources = {} },
    [11] = { name = "Quest Hat", slot = 1, score = 9, sources = { { type = "quest", id = 500, level = 20 } } },
    [12] = { name = "Boss Hat", slot = 1, score = 8, sources = { { type = "drop", npc = "Big Boss", zone = "Old Cave", pct = 12.5 } } },
    [13] = { name = "Market Hat", slot = 1, score = 7, rand = 1, sources = { { type = "boe" }, { type = "boe", npc = "Hat Thief", zoneId = 1 } } },
    [14] = { name = "Worse Hat", slot = 1, score = 4, sources = { { type = "boe" } } },
    [15] = { name = "Crafted Hat", slot = 1, score = 6, sources = { { type = "crafted", profession = "Tailoring", skill = 100 } } },
    [16] = { name = "Done Hat", slot = 1, score = 10, sources = { { type = "quest", id = 501 } } },
    [17] = { name = "Future Hat", slot = 1, score = 12, sources = { { type = "quest", id = 500, level = 26 } } },
    [20] = { name = "Bead Necklace", slot = 2, score = 3, sources = { { type = "vendor", npc = "Bead Seller", zoneId = 1, x = 10, y = 20, price = 150 } } },
}
function ns.ItemName(id) return ns.Items[id] and ns.Items[id].name or ("item " .. id) end
function ns.WornItemName(w) return ns.ItemName(w.id) end
function ns.ItemSuffixes(item) return item.rand and { { id = 1 } } or {} end
function ns.SuffixText(id) return id == 1 and "of the Monkey" or nil end
function ns.SuffixLink(id, suffix) return "item:" .. id .. "::::::::::::1:" .. suffix end
function ns.NpcName(_, name) return name end
function ns.ZoneName(id) return id == 1 and "Hat Valley" or nil end
function ns.QuestName(id) return ns.Quests[id].name end
function ns.StartName(start) return start.name end
function ns.SpecLabel(key) return "Spec " .. key end
function ns.GroupLabel(g) return g.label end
function ns.GetProfile()
    local _, classFile = UnitClass("player")
    return { classFile = classFile, className = UnitClass("player"), level = UnitLevel("player"),
             faction = UnitFactionGroup("player"), spec = ns.charDB.spec or "beastmastery" }
end
function ns.GetEquipped()
    local out = {}
    for _, g in ipairs(ns.SlotGroups) do
        local id = GetInventoryItemID("player", g.equip[1])
        local item = id and ns.Items[id]
        out[g.key] = id and { { id = id, invSlot = g.equip[1], item = item, score = item and item.score } } or {}
    end
    return out
end
function ns.PlanGear(_, gear) return gear end
local function Entry(id)
    local item = ns.Items[id]
    return { id = id, item = item, score = item.score, sources = item.sources, suffix = item.rand }
end
function ns.Rank(p, opts)
    local chosen = ns.charDB.weapons and ns.charDB.weapons[p.classFile .. ":" .. p.spec]
    local out = { weapons = { setup = chosen or "twohand" }, upcoming = opts.ahead > 0 and {} or nil }
    for _, g in ipairs(ns.SlotGroups) do
        out[g.key] = { all = {} }
        for id, item in pairs(ns.Items) do
            local done = item.sources[1] and item.sources[1].type == "quest" and C_QuestLog.IsQuestFlaggedCompleted(item.sources[1].id)
            if g.inv[item.slot] and id ~= 17 and not done then table.insert(out[g.key].all, Entry(id)) end
        end
        table.sort(out[g.key].all, function(a, b) return a.score > b.score end)
    end
    if out.upcoming then
        local later = Entry(17)
        later.level, later.gain = 25, 3
        out.upcoming.head = { all = { later } }
    end
    return out
end
'''
SAVES = {
    "RookWoW.lua": '''RookWoWDB = { ["current"] = "Echo-", ["chars"] = { ["Echo-"] = { ["class"] = "Hunter", ["level"] = 24,
        ["race"] = 8, ["gear"] = { { ["slot"] = "Head", ["id"] = 10, ["name"] = "Old Hat" },
        { ["slot"] = "Neck", ["id"] = 99, ["name"] = "Bead \\"R\\195\\182ck\\"" } } } } }''',
    "ForeverLevelingBiS.lua": '''ForeverLevelingBiSDB = { ["chars"] = { ["Delta Four-"] = { ["spec"] = "survival" },
        ["Echo Five-Realm Two"] = { ["spec"] = "survival" }, ["Echo Five-"] = { ["spec"] = "marksmanship" } } }''',
    "Questie.lua": 'QuestieConfig = { ["char"] = { ["Echo Five"] = { ["complete"] = { [501] = true } } } }',
}


@unittest.skipUnless(shutil.which("luajit") or shutil.which("lua5.1"), "needs luajit or lua5.1")
class Upgrades(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(tempfile.mkdtemp(prefix="rwh-flb-"))
        self.server = StandIn()
        self.server.body = b"itemId,minBuyout,marketValue,updatedAt\n13,12345,23456,2026-11-30T10:00:00Z\n"
        self.game = tsm_game(self.scratch)
        self.addon = self.game / "Interface/AddOns/ForeverLevelingBiS"
        for name in FILES:
            (self.addon / name).parent.mkdir(parents=True, exist_ok=True)
            (self.addon / name).write_text({"Core.lua": CORE, "Scoring.lua": SCORING,
                                            "WeaponTypes.lua": "local _, ns = ...\nns.WeaponTypes = {}\n"}
                                           .get(name, "local _, ns = ...\n"))
        (self.addon / "ForeverLevelingBiS.toc").write_text(  # As in the real .toc: Windows paths, a translation.
            "## Interface: 16001\n\n" + "".join(name.replace("/", "\\") + "\n" for name in FILES)
            + "Locales\\deDE.lua [AllowLoadTextLocale deDE]\n")
        for name, text in SAVES.items():
            (self.game / "WTF/Account/ACCOUNT1/SavedVariables" / name).write_text(text)
        self.env = mock.patch.dict(os.environ, {"ROOK_WOW_DIR": str(self.game), "ROOK_WOW_TSM_URL": self.server.pattern(),
                                                "XDG_CACHE_HOME": str(self.scratch / "cache"),
                                                "XDG_STATE_HOME": str(self.scratch / "state")})
        self.env.start()
        self.net = mock.patch("socket.create_connection", local_only)
        self.net.start()

    def tearDown(self):
        self.net.stop()
        self.env.stop()
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.scratch)

    def upgrades(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                relay_commands.COMMANDS["wowhelp-upgrades"](list(argv))
            except SystemExit as stop:
                return stop.code, out.getvalue() + err.getvalue()
        return 0, out.getvalue()

    def test_ranks_with_the_players_own_addon(self):
        code, out = self.upgrades("--ahead", "2")
        self.assertEqual(code, 0, out)
        lines = out.splitlines()
        self.assertEqual(lines[0], "Upgrades for Echo, a level 24 Troll Hunter, by Forever Leveling BiS's scores for "
                                   "Spec marksmanship with a two-hander. Gain is in its score points.")
        self.assertRegex(lines[1], r"^Gear: The game last saved this .+ It saves at logout and at /reload\.$")
        self.assertEqual(lines[2:8], [
            "Head (worn: Old Hat [10]):",  # Done Hat's quest is done in Questie, and Worse Hat gains nothing.
            "- Quest Hat [11], +4.0: quest Hat Quest [500] (level 20), from Hat Giver in Hat Valley at 40.5, 60.",
            "- Boss Hat [12], +3.0: dungeon drop from Big Boss in Old Cave, 12.5% chance.",
            "- Market Hat [13], +2.0: BoE from the auction house, drops from Hat Thief in Hat Valley. Scored with its "
            "best suffix for you, of the Monkey. Lowest buyout 1g 23s 45c, TradeSkillMaster market value 2g 34s 56c. "
            "The price is the cheapest of any suffix, so check the suffix in the game.",
            "  And 1 more.",
            "- At level 25: Future Hat [17], +3.0 over the best before it: quest Hat Quest [500] (level 26), from Hat "
            "Giver in Hat Valley at 40.5, 60."])
        # An item the add-on has no data for keeps its saved name, and goes last: its gains count from zero.
        self.assertEqual(lines[8:10], [
            'Neck (worn: Bead "Röck" [99], which Forever Leveling BiS has no data for, so gains count from zero):',
            "- Bead Necklace [20], +3.0: vendor Bead Seller in Hat Valley at 10, 20 for 1s 50c."])
        self.assertIn("Pricing data from TradeSkillMaster, updated ", out)
        # Gear read from the screen replaces the save, and the filters narrow the answer.
        code, out = self.upgrades("--equipped", "head=12", "--slot", "head", "--source", "quest")
        self.assertIn("From the screen: Head.", out)
        self.assertIn("Head (worn: Boss Hat [12]):\n- Quest Hat [11], +1.0: quest Hat Quest", out)
        self.assertNotIn("Neck", out)
        self.assertNotIn("Market Hat", out)

    def test_what_the_player_said_wins(self):
        def prefs(*argv):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                try:
                    relay_commands.COMMANDS["wowhelp-prefs"](list(argv))
                except SystemExit as stop:
                    return str(stop.code)
            return out.getvalue()
        self.assertEqual(prefs(), "Nothing the player told me is kept for Echo.\n")
        # Told under the full two-word name, it still counts for the first name the game gives.
        prefs("name", "Echo Five", "spec", "survival")
        self.assertIn("scores for Spec survival", self.upgrades()[1])
        prefs("name", "Echo Five", "spec", "-")
        self.assertEqual(prefs("spec", "Beast Mastery", "setup", "dual-wield"),
                         "Echo, as the player told me: spec beastmastery, setup dualwield.\n")
        self.assertIn("scores for Spec beastmastery with a dual wield.", self.upgrades()[1])
        self.assertTrue(prefs("setup", "spear").startswith("setup takes twohand, dualwield"))
        prefs("setup", "-")
        self.assertIn("scores for Spec beastmastery with a two-hander.", self.upgrades()[1])
        self.assertTrue(prefs("spec").startswith("Usage: "))
        self.assertTrue(prefs("spec", "--").startswith("Usage: "))  # Nothing left once made a key.
        # A race the player says wins over the one the add-on saved.
        prefs("race", "Orc")
        self.assertIn("a level 24 Orc Hunter", self.upgrades()[1])

    def test_live_profile_and_gear_replace_saves_when_captured(self):
        from test_rwh_foreverlink import frame, PLAYER

        log = self.game / "Logs/General.log"
        now = int(time.time())
        log.write_bytes(frame(1, "player", now, {**PLAYER, "level": 25}) +
                        frame(2, "talents", now, {"active": 1, "groups": [{"group": 1, "trees": [
                            {"points": 0}, {"points": 4}, {"points": 16}]}]}))
        code, out = self.upgrades("--slot", "head", "--source", "quest")
        self.assertEqual(code, 0, out)
        self.assertIn("level 25 Troll Hunter", out)
        self.assertIn("Spec survival", out)
        self.assertIn("Old Hat [10]", out)
        with log.open("ab") as handle:
            handle.write(frame(3, "equip", now, {"items": [[1, 12, {"name": "Boss Hat"}]]}))
        code, out = self.upgrades("--slot", "head", "--source", "quest")
        self.assertEqual(code, 0, out)
        self.assertIn("Boss Hat [12]", out)
        self.assertIn("Gear: ForeverLink live", out)

    def test_what_is_missing_is_said(self):
        self.assertEqual(self.upgrades("--equipped", "Hat=1")[0], 2)
        saved = self.game / "WTF/Account/ACCOUNT1/SavedVariables/RookWoW.lua"
        saved.write_text(saved.read_text().replace('["race"] = 8,', ""))
        code, out = self.upgrades()
        self.assertTrue(code.startswith("I don't know this character's race"), code)
        relay_commands.notes_mod.save_seen("Echo", {"race": "troll"})
        self.assertEqual(self.upgrades("--slot", "neck")[0], 0)
        toc = self.addon / "ForeverLevelingBiS.toc"
        good = toc.read_text()
        toc.write_text(good + "..\\Other\\Evil.lua\n")
        self.assertIn("the .toc names a file outside the add-on: ../Other/Evil.lua", self.upgrades()[0])
        toc.write_text(good)
        (self.addon / "Scoring.lua").write_text("error('the data changed shape')")
        code, _ = self.upgrades()
        self.assertIn("could not run outside the game (", code)
        self.assertIn("the data changed shape", code)
        with mock.patch("shutil.which", return_value=None):
            self.assertEqual(self.upgrades()[0], "I need LuaJIT or Lua 5.1 to run Forever Leveling BiS: install the "
                                                 "luajit package.")
        shutil.rmtree(self.addon)
        self.assertTrue(self.upgrades()[0].startswith("Forever Leveling BiS is not installed, so I have no upgrade "
                                                      "data: get it from https://"))


if __name__ == "__main__":
    unittest.main()
