"""Run the Rook WoW add-on under Lua 5.1 with stand-in game APIs, save RookWoWDB as the game writes it, and read
it back with the plugin's parser."""
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "plugin"))
import rwh_lua  # noqa: E402

ADDON = HERE.parent / "plugin/addon/RookWoW/RookWoW.lua"
STUB = r'''
local handlers, printed = {}, {}
function CreateFrame() return { RegisterEvent = function() end,
    SetScript = function(_, _, fn) handlers.event = fn end } end
SlashCmdList, NUM_BAG_SLOTS, NUM_BANKBAGSLOTS, BANK_CONTAINER = {}, 4, 1, -1
function print(text) printed[#printed + 1] = text end
function time() return 1795700000 end
function GetTime() return 100 end
function UnitName() return "Echo Five" end
function GetRealmName() return "Realm One" end
function UnitLevel() return 12 end
function UnitClass() return "Priest" end
function GetZoneText() return "Elwynn Forest" end
function GetMoney() return 12345 end
function GetBindLocation() return "Goldshire" end
function GetInventoryItemLink(_, slot)
    if slot == 1 then return "|cff1eff00|Hitem:6070::::|h[Wolfshead Helm]|h|r" end
end
function GetDetailedItemLevelInfo() return 20 end
local skills = { { "Professions", true }, { "Tailoring", false, nil, 76, nil, nil, 150 },
    { "Weapon Skills", true }, { "Maces", false, nil, 60, nil, nil, 60 } }
function GetNumSkillLines() return #skills end
function GetSkillLineInfo(i) return unpack(skills[i]) end
local bag = { [0] = { { hyperlink = "|cffffffff|Hitem:6948::::|h[Hearthstone]|h|r", stackCount = 1, itemID = 6948 },
    { hyperlink = "|cffffffff|Hitem:2589::::|h[Linen Cloth]|h|r", stackCount = 12, itemID = 2589 } },
    [-1] = { { hyperlink = "|cffffffff|Hitem:4306::::|h[Silk Cloth]|h|r", stackCount = 5, itemID = 4306 } } }
C_Container = { GetContainerNumSlots = function(id) return bag[id] and #bag[id] or 0 end,
    GetContainerItemInfo = function(id, slot) return bag[id][slot] end,
    GetContainerItemCooldown = function() return 40, 1800 end }
C_QuestLog = { GetNumQuestLogEntries = function() return 2 end,
    GetInfo = function(i) return i == 1 and { isHeader = true, title = "Elwynn Forest" } or
        { questID = 176, title = "Wanted: \"Hogger\"", level = 11 } end,
    GetQuestObjectives = function() return { { text = "Huge Gnoll Claw: 0/1" } } end,
    IsComplete = function() return false end,
    GetNextWaypoint = function() return 1429, 0.255, 0.75 end }
local maps = { [1429] = { name = "Elwynn Forest", mapType = 3, parentMapID = 1415 },
    [1415] = { name = "Eastern Kingdoms", mapType = 2 } }
C_Map = { GetBestMapForUnit = function() return 1429 end, GetMapInfo = function(id) return maps[id] end,
    CanSetUserWaypointOnMap = function() return true end, SetUserWaypoint = function() end,
    ClearUserWaypoint = function() end }
UiMapPoint = { CreateFromCoordinates = function() return {} end }
function NumTaxiNodes() return 2 end
function TaxiNodeGetType(i) return i == 1 and "CURRENT" or "DISTANT" end
function TaxiNodeName(i) return i == 1 and "Stormwind, Elwynn" or "Far Away" end
function GetInboxNumItems() return 1 end
function GetInboxHeaderInfo() return nil, nil, "Sender", "Subject", 500, 0, 3, true end
function GetInboxItem() return "Linen Cloth", 2589, nil, 4 end
function GetInboxItemLink(_, a) if a == 1 then return "|Hitem:2589::::|h[Linen Cloth]|h" end end
ATTACHMENTS_MAX_RECEIVE = 2

dofile(arg[1])
for _, event in ipairs({ "PLAYER_LOGIN", "BANKFRAME_OPENED", "MAIL_INBOX_UPDATE", "TAXIMAP_OPENED" }) do
    handlers.event(nil, event)
end
SlashCmdList.ROOKWOW("way 40.5 60 the camp")
handlers.event(nil, "PLAYER_LOGOUT")

-- Write RookWoWDB the way the game writes SavedVariables.
local function write(value, indent)
    if type(value) == "table" then
        local keys = {}
        for key in pairs(value) do keys[#keys + 1] = key end
        table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
        io.write("{\n")
        for _, key in ipairs(keys) do
            io.write(type(key) == "number" and ("[" .. key .. "] = ") or ("[%q] = "):format(key))
            write(value[key])
            io.write(",\n")
        end
        io.write("}")
    elseif type(value) == "string" then
        io.write(("%q"):format(value))
    else
        io.write(tostring(value))
    end
end
io.write("\nRookWoWDB = ")
write(RookWoWDB)
io.write("\n-- printed: " .. table.concat(printed, " | ") .. "\n")
'''


@unittest.skipUnless(shutil.which("lua5.1") or shutil.which("luajit"), "needs lua5.1 or luajit")
class AddOn(unittest.TestCase):
    def test_saves_what_the_plugin_reads(self):
        lua = shutil.which("lua5.1") or shutil.which("luajit")
        done = subprocess.run([lua, "-", str(ADDON)], input=STUB, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Rook WoW: pin at 40.5, 60.0 (the camp).", done.stdout)
        db = rwh_lua.loads(done.stdout)["RookWoWDB"]
        self.assertEqual(db["current"], "Echo Five-Realm One")
        char = db["chars"]["Echo Five-Realm One"]
        self.assertEqual(char["gear"][1], {"slot": "Head", "id": 6070, "name": "Wolfshead Helm", "ilvl": 20})
        self.assertEqual(char["bags"][2], {"id": 2589, "name": "Linen Cloth", "count": 12})
        self.assertEqual(char["bank"]["items"][1]["name"], "Silk Cloth")
        self.assertEqual(char["mail"]["gold"], 500)
        self.assertEqual(char["mail"]["items"][1], {"id": 2589, "name": "Linen Cloth", "count": 4})
        self.assertEqual(rwh_lua.as_list(char["professions"]), [{"name": "Tailoring", "rank": 76, "cap": 150}])
        self.assertEqual(char["hearth"], {"place": "Goldshire", "inBags": True, "ready": 1795700000 + 40 + 1800 - 100})
        self.assertEqual(char["flights"]["Eastern Kingdoms"], {1: "Stormwind, Elwynn"})
        self.assertEqual(char["quests"][1]["title"], 'Wanted: "Hogger"')
        self.assertEqual(char["quests"][1]["way"], {"map": 1429, "x": 25.5, "y": 75})
        self.assertEqual(char["pins"][1], {"map": 1429, "x": 40.5, "y": 60, "label": "the camp"})
        # A client with GetProfessions: no English heading is needed, and an unlearned slot is skipped.
        modern = ('function GetProfessions() return nil, 7 end\n'
                  'function GetProfessionInfo(i) if i == 7 then return "Schneiderei", nil, 80, 150 end end\n')
        done = subprocess.run([lua, "-", str(ADDON)], input=modern + STUB, capture_output=True, text=True, timeout=30)
        char = rwh_lua.loads(done.stdout)["RookWoWDB"]["chars"]["Echo Five-Realm One"]
        self.assertEqual(rwh_lua.as_list(char["professions"]), [{"name": "Schneiderei", "rank": 80, "cap": 150}])

    def test_chat_log_flush(self):
        # Each step: the clock, whether chat logging is on, then an event or a /rw command. Each output line is the
        # step's LoggingChat calls with an argument, or the add-on's printed reply.
        flush = r'''
local handlers, registered, now, logging, calls = {}, {}, 0, false, {}
function CreateFrame() return { RegisterEvent = function(_, event) registered[event] = true end,
    SetScript = function(_, _, fn) handlers.event = fn end } end
SlashCmdList, C_Map = {}, {}
function print(text) io.write(text, "\n") end
function GetTime() return now end
function UnitName() return "Echo Five" end
function GetRealmName() return "Realm One" end
function LoggingChat(on)
    if on ~= nil then logging, calls[#calls + 1] = on, tostring(on) end
    return logging
end
dofile(arg[1])
for _, event in ipairs({ "PLAYER_LEVEL_UP", "ZONE_CHANGED_NEW_AREA", "LOOT_CLOSED", "QUEST_TURNED_IN" }) do
    assert(registered[event], event)
end
local steps = {
    { 0, false, "LOOT_CLOSED" },              -- Off: it never turns logging on.
    { 1, true, "LOOT_CLOSED" },               -- On: off, then on again.
    { 30, true, "PLAYER_LEVEL_UP" },          -- Within 60 s of the last flush.
    { 60.5, true, "ZONE_CHANGED_NEW_AREA" },  -- 59.5 s after it: still too soon.
    { 61, true, "ZONE_CHANGED_NEW_AREA" },
    { 200, true, "BAG_UPDATE" },              -- Not one of the four events.
    { 200, true, "QUEST_TURNED_IN" },
    { 300, true, "/rw flush" },               -- Turned off by the player.
    { 400, true, "PLAYER_LEVEL_UP" },
    { 401, true, "/rw flush" },               -- And on again.
    { 402, true, "PLAYER_LEVEL_UP" },
}
for _, step in ipairs(steps) do
    now, logging, calls = step[1], step[2], {}
    if step[3] == "/rw flush" then SlashCmdList.ROOKWOW("flush") else handlers.event(nil, step[3]) end
    io.write(step[3], ": ", table.concat(calls, " "), "\n")
end
io.write("saved flushChat: ", tostring(RookWoWDB.flushChat), "\n")
'''
        lua = shutil.which("lua5.1") or shutil.which("luajit")
        done = subprocess.run([lua, "-", str(ADDON)], input=flush, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines(), [
            "LOOT_CLOSED: ", "LOOT_CLOSED: false true", "PLAYER_LEVEL_UP: ", "ZONE_CHANGED_NEW_AREA: ",
            "ZONE_CHANGED_NEW_AREA: false true", "BAG_UPDATE: ", "QUEST_TURNED_IN: false true",
            "Rook WoW: chat log flush off.", "/rw flush: ", "PLAYER_LEVEL_UP: ",
            "Rook WoW: chat log flush on.", "/rw flush: ", "PLAYER_LEVEL_UP: false true", "saved flushChat: true"])

    def test_pin_in_this_or_another_zone(self):
        # A made-up map tree: the world, a continent, three zones, and a cave named like a zone and listed before it,
        # which takes no pin. The player stands in Ashfen. Each output line is the add-on's reply, then the waypoint
        # it set, if any. Last, a broken parent chain loops, and the add-on still answers.
        pins = r'''
local set, tracked = nil, false
SlashCmdList = {}
function CreateFrame() return { RegisterEvent = function() end, SetScript = function() end } end
function UnitName() return "Echo Five" end
function GetRealmName() return "Realm One" end
function print(text) io.write(text, "\n") end
local maps = { [1] = { mapID = 1, name = "Azeroth", mapType = 1, parentMapID = 0 },
    [99] = { mapID = 99, name = "Misty Vale", mapType = 4, parentMapID = 101 },
    [10] = { mapID = 10, name = "Northlands", mapType = 2, parentMapID = 1 },
    [100] = { mapID = 100, name = "Misty Vale", mapType = 3, parentMapID = 10 },
    [101] = { mapID = 101, name = "Ashfen", mapType = 3, parentMapID = 10 },
    [102] = { mapID = 102, name = "Old Mill Cave", mapType = 4, parentMapID = 100 } }
local function under(id)
    local out = {}
    for _, info in pairs(maps) do
        local up, steps = info.parentMapID, 0
        while up and up ~= 0 and up ~= id and steps < 10 do up, steps = maps[up] and maps[up].parentMapID, steps + 1 end
        if up == id then out[#out + 1] = info end
    end
    table.sort(out, function(a, b) return a.mapID < b.mapID end)
    return out
end
C_Map = { GetBestMapForUnit = function() return 101 end, GetMapInfo = function(id) return maps[id] end,
    GetFallbackWorldMapID = function() return 1 end,
    GetMapChildrenInfo = function(id, _, all) assert(all == true); return under(id) end,
    CanSetUserWaypointOnMap = function(id) return maps[id].mapType == 3 end,
    SetUserWaypoint = function(point) set = point end, ClearUserWaypoint = function() set = nil end }
C_SuperTrack = { SetSuperTrackedUserWaypoint = function(on) tracked = on end }
UiMapPoint = { CreateFromCoordinates = function(map, x, y) return { map = map, x = x, y = y } end }
dofile(arg[1])
for _, command in ipairs({ "way 40.5 60 the camp", "way Misty Vale 12.5 80 old mill 2", "way misty VALE 30,30",
    "way Nowhere Land 30 30", "way Misty Vale 140 60", "way 4.0.0 60", "way Northlands 50 50", "way Ashfen 20 20",
    "loop" }) do
    set, tracked = nil, false
    if command == "loop" then
        maps[1].parentMapID, C_Map.GetFallbackWorldMapID = 10, function() end
        command = "way Misty Vale 30 30"
    end
    SlashCmdList.ROOKWOW(command)
    io.write(set and ("set %d %.3f %.3f %s"):format(set.map, set.x, set.y, tostring(tracked)) or "set nothing", "\n")
end
'''
        lua = shutil.which("lua5.1") or shutil.which("luajit")
        done = subprocess.run([lua, "-", str(ADDON)], input=pins, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines(), [
            "Rook WoW: pin at 40.5, 60.0 (the camp).", "set 101 0.405 0.600 true",  # This zone, as before.
            "Rook WoW: pin at 12.5, 80.0 in Misty Vale (old mill 2).", "set 100 0.125 0.800 true",
            "Rook WoW: pin at 30.0, 30.0 in Misty Vale.", "set 100 0.300 0.300 true",  # Any case.
            "Rook WoW: I cannot find the zone Nowhere Land.", "set nothing",
            "Rook WoW: I cannot pin that spot on this map.", "set nothing",  # Past 100.
            "Rook WoW: I cannot pin that spot on this map.", "set nothing",  # No number.
            "Rook WoW: I cannot pin that spot on this map.", "set nothing",  # The game allows no pin there.
            "Rook WoW: pin at 20.0, 20.0 in Ashfen.", "set 101 0.200 0.200 true",
            "Rook WoW: pin at 30.0, 30.0 in Misty Vale.", "set 100 0.300 0.300 true"])  # Found under the loop.


if __name__ == "__main__":
    unittest.main()
