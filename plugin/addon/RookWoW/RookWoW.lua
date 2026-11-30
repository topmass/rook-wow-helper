-- Rook WoW: saves what Rook WoW Helper reads, in RookWoWDB. The game writes that file at logout and at /reload.
-- It only reads the game's normal add-on APIs. It never acts for the player, and it has no combat code.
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

local function gear()
    local rows = {}
    for index, slot in ipairs(SLOTS) do
        local row = itemRow(safe(GetInventoryItemLink, "player", index))
        if row then
            row.slot, row.count = slot, nil
            row.ilvl = safe(C_Item and C_Item.GetDetailedItemLevelInfo or GetDetailedItemLevelInfo, row.id)
            rows[#rows + 1] = row
        end
    end
    return rows
end

-- The professions from GetProfessions, which names no heading, as other add-ons read them on this client.
-- Without it, the skill lines under the Professions and Secondary Skills headings, as the character sheet groups them.
-- ponytail: English heading names in the fallback; add the localized names when a non-English client needs them.
local PROFESSION_HEADERS = { Professions = true, ["Secondary Skills"] = true }
local function professions()
    local rows, header, list = {}, nil, { safe(GetProfessions) }
    for i = 1, 6 do -- Two professions, then archaeology, fishing, cooking and first aid, each nil when unlearned.
        local name, _, rank, cap = safe(GetProfessionInfo, list[i])
        if type(name) == "string" and type(rank) == "number" then
            rows[#rows + 1] = { name = name, rank = rank, cap = cap }
        end
    end
    if #rows > 0 then
        return rows
    end
    for i = 1, safe(GetNumSkillLines) or 0 do
        local name, isHeader, _, rank, _, _, cap = safe(GetSkillLineInfo, i)
        if isHeader then
            header = name
        elseif PROFESSION_HEADERS[header] and type(name) == "string" and type(rank) == "number" then
            rows[#rows + 1] = { name = name, rank = rank, cap = cap }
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
    char.zone, char.money = safe(GetZoneText), safe(GetMoney)
    char.gear, char.bags, char.professions = gear(), containers(bagIds()), professions()
    char.hearth, char.quests = hearth(), quests()
end

-- The game holds the chat log in memory until about 48 KB build up. Turning logging off and on again may write it
-- out, so Rook sees loot and quests sooner. This runs only when the chat log is on already, at most once a minute.
-- LoggingChat itself prints nothing: the yellow line comes from the /chatlog command. /rw flush turns this off or on.
local FLUSH_EVENTS = { PLAYER_LEVEL_UP = true, ZONE_CHANGED_NEW_AREA = true, LOOT_CLOSED = true,
    QUEST_TURNED_IN = true }
local FLUSH_GAP = 60
local lastFlush
local function flushChat()
    local now = safe(GetTime)
    if (type(RookWoWDB) == "table" and RookWoWDB.flushChat == false) or not now
        or (lastFlush and now - lastFlush < FLUSH_GAP) or not safe(LoggingChat) then
        return
    end
    lastFlush = now
    safe(LoggingChat, false)
    safe(LoggingChat, true)
end

local frame = CreateFrame("Frame")
for _, event in ipairs({ "PLAYER_LOGIN", "PLAYER_LOGOUT", "BANKFRAME_OPENED", "BANKFRAME_CLOSED",
    "PLAYERBANKSLOTS_CHANGED", "MAIL_INBOX_UPDATE", "TAXIMAP_OPENED", "PLAYER_LEVEL_UP", "ZONE_CHANGED_NEW_AREA",
    "LOOT_CLOSED", "QUEST_TURNED_IN" }) do
    frame:RegisterEvent(event)
end
local atBank = false
frame:SetScript("OnEvent", function(_, event)
    if FLUSH_EVENTS[event] then
        flushChat()
    elseif event == "PLAYER_LOGIN" then
        record()
    elseif event == "PLAYER_LOGOUT" then
        snapshot()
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
    if (text or ""):match("^%s*flush%s*$") then
        RookWoWDB.flushChat = RookWoWDB.flushChat == false
        return print("Rook WoW: chat log flush " .. (RookWoWDB.flushChat and "on." or "off."))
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
            .. "/rw flush turns the chat log flush off or on.")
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
