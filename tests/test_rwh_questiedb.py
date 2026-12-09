import base64
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin"))
import rwh_questiedb as q

LUA = """
for _, name in ipairs({"io","os","package","require","loadfile","dofile","debug","module",
                       "load","loadstring","setfenv","getfenv","arg"}) do
    assert(_G[name] == nil, name .. " escaped the sandbox")
end
local addon, db = ...
local function rows(data)
    return {GetAllIds = function() local ids = {} for i in pairs(data) do ids[#ids + 1] = i end return ids end,
            Get = function(id, key) return data[id][key] end}
end
assert(addon == "QuestieDB")
local key = C_AddOns.GetAddOnMetadata(addon, "X-Npc-IDS")
local ids = C_EncodingUtil.DeserializeCBOR(C_EncodingUtil.DecompressString(C_EncodingUtil.DecodeBase64(key)))
assert(ids[1] == 5)
db.Enum = {zoneIDs={WESTFALL=40}, factionRaceMasks={Alliance=1, Horde=2}}
db.Npc = rows({[5]={name="Town Guard", friendlyToFaction="A", spawns={[40]={{23.5,42,-1}}}}})
db.Object = rows({[8]={name="Old Chest", spawns={[40]={{-1,-1},{13,12}}}}})
db.Quest = rows({[7]={name="Find the Chest", startedBy={[1]={5}}, finishedBy={[2]={8}},
                     requiredLevel=10, requiredRaces=1, objectivesText={"Search the chest."}}})
db.Item = rows({[44]={name="Linen Cloth", npcDrops={5}, objectDrops={8}, questRewards={7}}})
db.Support = {Get=function() return {wowheadData="return {[44]={[5]=12.5}}"} end}
"""


@unittest.skipUnless(shutil.which("luajit") or shutil.which("lua5.1"), "needs LuaJIT or Lua 5.1")
class Questie(unittest.TestCase):
    def setUp(self):
        dir = tempfile.TemporaryDirectory()
        self.addCleanup(dir.cleanup)
        self.base = Path(dir.name)
        self.folder = self.base / "Interface/AddOns/QuestieDB"
        self.folder.mkdir(parents=True)
        self.cache = self.base / "cache"
        mock = patch.object(q.rwh_game, "cache_dir", return_value=self.cache)
        mock.start()
        self.addCleanup(mock.stop)
        self.toc = self.folder / "QuestieDB_Forever.toc"
        ids = base64.b64encode(zlib.compress(bytes.fromhex("8105"))).decode()
        self.toc.write_text(f"## X-Npc-IDS: ~2~\n## X-Npc-IDS-1: {ids[:8]}\n## X-Npc-IDS-2: {ids[8:]}\ndata.lua\n")
        self.lua = self.folder / "data.lua"
        self.lua.write_text(LUA)

    def test_lookups_and_cache(self):
        data = q.database(self.base)
        self.assertIn("Westfall at 23.5, 42", "\n".join(q.lookup(data, "npc", "Guard", "A", "Westfall")))
        self.assertEqual(list(q.lookup(data, "npc", "5", "H")), [])
        self.assertEqual(list(q.lookup(data, "npc", "5", zone="Elwynn")), [])
        self.assertIn("Westfall at 13, 12", "\n".join(q.lookup(data, "object", "8")))
        quest = "\n".join(q.lookup(data, "quest", "7", "A"))
        self.assertIn("Ends at Old Chest", quest)
        self.assertIn("Requires level 10", quest)
        self.assertEqual(list(q.lookup(data, "quest", "7", "H")), [])
        item = "\n".join(q.lookup(data, "item", "Linen Cloth"))
        self.assertIn("12.5%", item)
        self.assertIn("Quest reward from Find the Chest", item)
        self.assertEqual(len(list(self.cache.glob("questiedb-*.json"))), 1)
        with patch.object(subprocess, "run", side_effect=AssertionError("Cache missed")):
            self.assertEqual(q.database(self.base), data)
        self.lua.write_text(LUA.replace("Town Guard", "New Guard"))
        self.assertIn("New Guard", "\n".join(q.lookup(q.database(self.base), "npc", "5")))

    def test_rejects_parent_drive_symlink_and_binary_files(self):
        outside = self.folder.parent / "outside.lua"
        outside.write_text("error('escaped')")
        (self.folder / "link.lua").symlink_to(outside)
        for reference in ("..\\outside.lua", "C:\\outside.lua", str(outside), "link.lua"):
            with self.subTest(reference=reference):
                self.toc.write_text(reference + "\n")
                with self.assertRaisesRegex(q.QuestieError, "outside"):
                    q.database(self.base)
        self.toc.write_text("data.lua\n")
        self.lua.write_bytes(b"\x1bLua fake")
        with self.assertRaisesRegex(q.QuestieError, "Lua source"):
            q.database(self.base)

    def test_legacy_toc_and_zone_module(self):
        self.toc.unlink()
        folder = self.folder.parent / "Questie"
        folder.mkdir()
        (folder / "Questie-Classic.toc").write_text("zoneTables.lua\nclassicNpcDB.lua\n")
        (folder / "zoneTables.lua").write_text('QuestieLoader:CreateModule("ZoneDB").private.zoneIDs = {WESTFALL=40}')
        (folder / "classicNpcDB.lua").write_text(
            'local db = QuestieLoader:ImportModule("QuestieDB")\n'
            'db.npcData = [[return {[5]={"Town Guard",{[40]={{1,2}}}}}]]\n'
            'db.npcKeys = {name=1,spawns=2}')
        data = q.database(self.base)
        self.assertIn("Westfall at 1, 2", "\n".join(q.lookup(data, "npc", "Guard")))
