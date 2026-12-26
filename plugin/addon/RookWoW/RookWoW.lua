-- Rook WoW: saves what Rook WoW Helper reads, in RookWoWDB. The game writes that file at logout and at /reload.
-- It only reads the game's normal add-on APIs. It never acts for the player, and it has no combat code.
-- At each login it turns on the game's own combat and chat logs, which the game forgets, unless /rw logs off.
local DB_VERSION = 1
local HEARTHSTONE = 6948

local function readable(value)
    return value ~= nil and not (issecretvalue and issecretvalue(value))
end

local function pass(ok, ...)
    if ok and not (issecretvalue and issecretvalue((...))) then
        return ...
    end
end

-- A game call's results, or nil when the call is missing, fails, or returns a secret value first.
local function safe(fn, ...)
    if type(fn) == "function" then
        return pass(pcall(fn, ...))
    end
end

local function me()
    local name, realm = safe(UnitName, "player"), safe(GetRealmName)
    return (name or "Unknown") .. "-" .. (realm or "")
end

local function record()
    RookWoWDB = type(RookWoWDB) == "table" and RookWoWDB or {}
    RookWoWDB.version, RookWoWDB.chars = DB_VERSION, RookWoWDB.chars or {}
    local key = me()
    RookWoWDB.current = key
    RookWoWDB.chars[key] = RookWoWDB.chars[key] or {}
    return RookWoWDB.chars[key]
end

local function itemRow(link, count)
    if type(link) ~= "string" or not readable(link) then
        return nil
    end
    return { id = tonumber(link:match("item:(%d+)")), name = link:match("%[(.-)%]") or link, count = count or 1 }
end

-- Items in the given containers, one row per stack.
local function containers(bags)
    local rows, C = {}, C_Container
    for _, bag in ipairs(bags) do
        for slot = 1, safe(C and C.GetContainerNumSlots, bag) or 0 do
            local info = safe(C.GetContainerItemInfo, bag, slot)
            local row = type(info) == "table" and itemRow(info.hyperlink, info.stackCount)
            if row then
                rows[#rows + 1] = row
            end
        end
    end
    return rows
end

local function bagIds()
    local ids = {}
    for bag = 0, NUM_BAG_SLOTS or 4 do
        ids[#ids + 1] = bag
    end
    return ids
end

local function bankIds()
    local ids = { BANK_CONTAINER or -1 }
    for i = 1, NUM_BANKBAGSLOTS or 7 do
        ids[#ids + 1] = (NUM_BAG_SLOTS or 4) + i
    end
    return ids
end

local SLOTS = { "Head", "Neck", "Shoulder", "Shirt", "Chest", "Waist", "Legs", "Feet", "Wrist", "Hands", "Finger1",
    "Finger2", "Trinket1", "Trinket2", "Back", "MainHand", "SecondaryHand", "Ranged", "Tabard" }

-- At logout the game may give an item's link with no name, and no item level, so the last known ones stay.
local function gear(old)
    local known, rows = {}, {}
    for _, row in ipairs(type(old) == "table" and old or {}) do
        if type(row) == "table" and row.id then
            known[row.id] = row
        end
    end
    for index, slot in ipairs(SLOTS) do
        local row = itemRow(safe(GetInventoryItemLink, "player", index))
        if row then
            local before = known[row.id] or {}
            row.slot, row.count = slot, nil
            if row.name == "" then
                row.name = safe(C_Item and C_Item.GetItemInfo or GetItemInfo, row.id) or before.name or ""
            end
            row.ilvl = safe(C_Item and C_Item.GetDetailedItemLevelInfo or GetDetailedItemLevelInfo, row.id) or before.ilvl
            rows[#rows + 1] = row
        end
    end
    return rows
end

-- The professions from GetProfessions, which names no heading, as other add-ons read them on this client.
-- Without it, the skill lines under the Professions and Secondary Skills headings, as the character sheet groups them.
-- A rogue's Lockpicking and Poisons never come from GetProfessions, so they always come from the skill lines.
-- ponytail: English heading and skill names; add the localized names when a non-English client needs them.
local PROFESSION_HEADERS = { Professions = true, ["Secondary Skills"] = true }
local ROGUE_SKILLS = { Lockpicking = true, Poisons = true }

-- Skill line i as its name, whether it is a heading, its rank and its cap. WoW: Forever gives the skill lines only
-- through C_SkillInfo, so the old global calls are the fallback.
local function skillLine(i)
    if C_SkillInfo and C_SkillInfo.GetSkillLineInfo then
        local info = safe(C_SkillInfo.GetSkillLineInfo, i)
        if type(info) == "table" then
            return info.name, info.isHeader, info.rank, info.maxRank or info.max
        end
        return nil
    end
    local name, isHeader, _, rank, _, _, cap = safe(GetSkillLineInfo, i)
    return name, isHeader, rank, cap
end

local function professions()
    local rows, seen, header, list = {}, {}, nil, { safe(GetProfessions) }
    for i = 1, 6 do -- Two professions, then archaeology, fishing, cooking and first aid, each nil when unlearned.
        local name, _, rank, cap = safe(GetProfessionInfo, list[i])
        if type(name) == "string" and type(rank) == "number" then
            rows[#rows + 1], seen[name] = { name = name, rank = rank, cap = cap }, true
        end
    end
    local listed = #rows > 0
    local count = C_SkillInfo and C_SkillInfo.GetNumSkillLines and safe(C_SkillInfo.GetNumSkillLines) or
        safe(GetNumSkillLines)
    for i = 1, type(count) == "number" and count or 0 do
        local name, isHeader, rank, cap = skillLine(i)
        if isHeader then
            header = name
        elseif type(name) == "string" and type(rank) == "number" and not seen[name] and
            (ROGUE_SKILLS[name] or not listed and PROFESSION_HEADERS[header]) then
            rows[#rows + 1], seen[name] = { name = name, rank = rank, cap = cap }, true
        end
    end
    return rows
end

local function hearth()
    local out, C = { place = safe(GetBindLocation), inBags = false }, C_Container
    for _, bag in ipairs(bagIds()) do
        for slot = 1, safe(C and C.GetContainerNumSlots, bag) or 0 do
            local info = safe(C.GetContainerItemInfo, bag, slot)
            if type(info) == "table" and info.itemID == HEARTHSTONE then
                out.inBags = true
                local start, duration = safe(C.GetContainerItemCooldown, bag, slot)
                if type(start) == "number" and type(duration) == "number" and start > 0 and duration > 2 then
                    out.ready = math.floor(time() + start + duration - GetTime())
                end
            end
        end
    end
    return out
end

local function quests()
    local rows, Q = {}, C_QuestLog
    for i = 1, safe(Q and Q.GetNumQuestLogEntries) or 0 do
        local info = safe(Q.GetInfo, i)
        if type(info) == "table" and not info.isHeader and not info.isHidden and type(info.title) == "string" then
            local row = { id = info.questID, title = info.title, level = info.level, goals = {} }
            for _, goal in ipairs(safe(Q.GetQuestObjectives, info.questID) or {}) do
                if type(goal) == "table" and type(goal.text) == "string" and goal.text ~= "" then
                    row.goals[#row.goals + 1] = goal.text
                end
            end
            row.done = safe(Q.IsComplete, info.questID) == true or nil
            local map, x, y = safe(Q.GetNextWaypoint, info.questID)
            if type(map) == "number" and type(x) == "number" then
                row.way = { map = map, x = math.floor(x * 1000 + 0.5) / 10, y = math.floor(y * 1000 + 0.5) / 10 }
            end
            rows[#rows + 1] = row
        end
    end
    return rows
end

local function flights(char)
    char.flights = char.flights or {}
    local map = safe(C_Map.GetBestMapForUnit, "player")
    local info = map and safe(C_Map.GetMapInfo, map)
    while type(info) == "table" and info.mapType and info.mapType > 2 and info.parentMapID do
        info = safe(C_Map.GetMapInfo, info.parentMapID)
    end
    local continent = type(info) == "table" and info.name or "Unknown"
    local known, list = {}, char.flights[continent] or {}
    for _, name in ipairs(list) do
        known[name] = true
    end
    for i = 1, safe(NumTaxiNodes) or 0 do
        local kind, name = safe(TaxiNodeGetType, i), safe(TaxiNodeName, i)
        if (kind == "CURRENT" or kind == "REACHABLE") and type(name) == "string" and not known[name] then
            known[name], list[#list + 1] = true, name
        end
    end
    table.sort(list)
    char.flights[continent] = list
end

local function mail()
    local out = { seen = time(), gold = 0, items = {} }
    for i = 1, safe(GetInboxNumItems) or 0 do
        local _, _, _, _, gold, _, _, hasItem = safe(GetInboxHeaderInfo, i)
        out.gold = out.gold + (type(gold) == "number" and gold or 0)
        for a = 1, hasItem and (ATTACHMENTS_MAX_RECEIVE or 16) or 0 do
            local row = itemRow(safe(GetInboxItemLink, i, a), select(4, safe(GetInboxItem, i, a)))
            if row then
                out.items[#out.items + 1] = row
            end
        end
    end
    return out
end

-- Everything that can be read at any time is read once, at logout and at /reload, so it costs nothing in play.
local function snapshot()
    local char = record()
    char.saved, char.level, char.class = time(), safe(UnitLevel, "player"), safe(UnitClass, "player")
    char.race = select(3, safe(UnitRace, "player")) -- The race ID, which Forever Leveling BiS's scores need.
    char.zone, char.money = safe(GetZoneText), safe(GetMoney)
    char.gear, char.bags, char.professions = gear(char.gear), containers(bagIds()), professions()
    char.hearth, char.quests = hearth(), quests()
end

-- The game's own /combatlog and /chatlog, turned on with its standard calls when off.
local function logsOn()
    if not safe(LoggingCombat) then safe(LoggingCombat, true) end
    if not safe(LoggingChat) then safe(LoggingChat, true) end
end

local frame = CreateFrame("Frame")
for _, event in ipairs({ "PLAYER_LOGIN", "PLAYER_LOGOUT", "PLAYER_EQUIPMENT_CHANGED", "BANKFRAME_OPENED", "BANKFRAME_CLOSED",
    "PLAYERBANKSLOTS_CHANGED", "MAIL_INBOX_UPDATE", "TAXIMAP_OPENED" }) do
    frame:RegisterEvent(event)
end
local atBank = false
frame:SetScript("OnEvent", function(_, event)
    if event == "PLAYER_LOGIN" then
        local char = record()
        char.gear = gear(char.gear)  -- Names and item levels while the game still knows them, for the logout save.
        if RookWoWDB.logs ~= false then logsOn() end
    elseif event == "PLAYER_LOGOUT" then
        snapshot()
    elseif event == "PLAYER_EQUIPMENT_CHANGED" then  -- Saved to disk at the next /reload or logout, as all saved data.
        local char = record()
        char.gear = gear(char.gear)
    elseif event == "BANKFRAME_CLOSED" then
        atBank = false
    elseif event == "BANKFRAME_OPENED" or (event == "PLAYERBANKSLOTS_CHANGED" and atBank) then
        atBank = true
        record().bank = { seen = time(), items = containers(bankIds()) }
    elseif event == "MAIL_INBOX_UPDATE" then
        record().mail = mail()
    elseif event == "TAXIMAP_OPENED" then
        flights(record())
    end
end)

-- The map at the top of the player's map tree, such as the world or a continent, or nil.
local function topMap()
    local info = safe(C_Map.GetMapInfo, safe(C_Map.GetBestMapForUnit, "player") or 0)
    -- At most 20 steps up: a broken parent chain that loops back on itself must not hang the game.
    for _ = 1, 20 do
        if not (type(info) == "table" and type(info.parentMapID) == "number" and info.parentMapID > 0) then
            break
        end
        local parent = safe(C_Map.GetMapInfo, info.parentMapID)
        if type(parent) ~= "table" then
            break
        end
        info = parent
    end
    return type(info) == "table" and info.mapID or nil
end

-- (uiMapID, name) of the map with this name in any case, from every map under the world map, or else under the
-- top of the player's map tree. A map that takes a pin wins over one that does not, such as a city's cave with the
-- city's name. nil when no map has the name.
local function findMap(name)
    local wanted, fallback = name:lower(), nil
    for _, root in ipairs({ safe(C_Map.GetFallbackWorldMapID) or false, topMap() or false }) do
        for _, info in ipairs(root and safe(C_Map.GetMapChildrenInfo, root, nil, true) or {}) do
            if type(info) == "table" and type(info.name) == "string" and info.name:lower() == wanted then
                if safe(C_Map.CanSetUserWaypointOnMap, info.mapID) then
                    return info.mapID, info.name
                end
                fallback = fallback or info
            end
        end
    end
    if fallback then
        return fallback.mapID, fallback.name
    end
end

-- /rw way [zone] X Y [label] pins a spot with the game's own waypoint, on the named zone's map or else the current
-- one. The zone is all before the first pair of numbers, the label all after it. /rw way clear removes the pin.
SLASH_ROOKWOW1 = "/rw"
SlashCmdList.ROOKWOW = function(text)
    local zone, x, y, label = (text or ""):match("^%s*way%s+(.-)%s*([%d.]+)[,%s]+([%d.]+)%s*(.*)$")
    local char = record()
    local logs = (text or ""):match("^%s*logs%s+(%a+)")
    if logs == "on" then
        RookWoWDB.logs = nil
        logsOn()
        return print("Rook WoW: combat and chat logs are on, and turn on at each login.")
    elseif logs == "off" then
        RookWoWDB.logs = false
        safe(LoggingCombat, false)
        safe(LoggingChat, false)
        return print("Rook WoW: combat and chat logs are off, and stay off at login. /rw logs on turns them back on.")
    end
    if (text or ""):match("^%s*way%s+clear") then
        safe(C_Map.ClearUserWaypoint)
        char.pins = {}
        return print("Rook WoW: pin cleared.")
    end
    local map, where = safe(C_Map.GetBestMapForUnit, "player"), ""
    if zone and zone ~= "" then
        map, where = findMap(zone)
        if not map then
            return print(("Rook WoW: I cannot find the zone %s."):format(zone))
        end
        where = " in " .. where
    end
    if not x or not map then
        return print("Rook WoW saves your data at logout and /reload. /rw way [zone] X Y [label] sets a map pin. "
            .. "/rw logs on|off sets the game's logs at login.")
    end
    x, y = tonumber(x), tonumber(y)
    if not (x and y and x >= 0 and x <= 100 and y >= 0 and y <= 100) or not safe(C_Map.CanSetUserWaypointOnMap, map) then
        return print("Rook WoW: I cannot pin that spot on this map.")
    end
    safe(C_Map.SetUserWaypoint, UiMapPoint.CreateFromCoordinates(map, x / 100, y / 100))
    safe(C_SuperTrack and C_SuperTrack.SetSuperTrackedUserWaypoint, true)
    char.pins = { { map = map, x = x, y = y, label = label ~= "" and label or nil } }
    print(("Rook WoW: pin at %.1f, %.1f%s%s."):format(x, y, where, label ~= "" and " (" .. label .. ")" or ""))
end
