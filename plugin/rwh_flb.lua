-- Runs the player's own Forever Leveling BiS add-on outside the game, to rank gear upgrades with its data and scores.
-- Nothing of that add-on ships here: this file loads it from the player's install, with small stand-ins for the
-- few game calls it makes while loading and scoring.
-- Usage: luajit rwh_flb.lua ADDON_FOLDER < REQUEST, where REQUEST is a Lua chunk that returns the request table.
-- It prints one JSON object: the profile it ranked for and, per slot, the worn gear and the upgrades.
local folder = assert(arg[1], "usage: rwh_flb.lua ADDON_FOLDER < REQUEST")
local NAME = "ForeverLevelingBiS"
-- The add-on's files, in its own .toc order, so a file it adds or splits loads as in the game. Translations stay out.
local FILES = {}
for line in io.lines(folder .. "/" .. NAME .. ".toc") do
    local file = line:match("^([^#%s][^%[]-%.lua)%s*$")
    if file then
        file = file:gsub("\\", "/")
        -- Only files inside the add-on's own folder: no absolute path, drive or parent folder.
        if file:find("^/") or file:find(":") or ("/" .. file .. "/"):find("/%.%./") then
            error("the .toc names a file outside the add-on: " .. file, 0)
        end
        FILES[#FILES + 1] = file
    end
end

local chunk = assert(loadstring(io.read("*a"), "request"))
setfenv(chunk, {})
local req = chunk()

local function json(v)
    local t = type(v)
    if t == "table" then
        local out = {}
        if v[1] ~= nil or next(v) == nil then
            for i, x in ipairs(v) do out[i] = json(x) end
            return "[" .. table.concat(out, ",") .. "]"
        end
        for k, x in pairs(v) do out[#out + 1] = json(tostring(k)) .. ":" .. json(x) end
        return "{" .. table.concat(out, ",") .. "}"
    elseif t == "string" then
        return '"' .. (v:gsub('[%c"\\]', function(c) return string.format("\\u%04x", c:byte()) end)) .. '"'
    elseif t == "number" and v == v and v ~= math.huge and v ~= -math.huge then
        return string.format("%.14g", v)
    elseif t == "boolean" then
        return tostring(v)
    end
    return "null"
end

-- Stand-ins for the game ------------------------------------------------------------------------------------------
if not bit then -- (Lua 5.1 has no bit library; LuaJIT does)
    bit = { band = function(a, b)
        local out, place = 0, 1
        while a > 0 and b > 0 do
            if a % 2 == 1 and b % 2 == 1 then out = out + place end
            a, b, place = math.floor(a / 2), math.floor(b / 2), place * 2
        end
        return out
    end }
end
local loading, coreFrames = nil, {}
local function noop() end
function CreateFrame()
    local frame = setmetatable({}, { __index = function() return noop end })
    function frame:SetScript(_, func) if loading == "Core.lua" then coreFrames[#coreFrames + 1] = func end end
    return frame
end
function GetLocale() return "enUS" end
CreateFont, SlashCmdList, StaticPopupDialogs = CreateFrame, {}, {}  -- (its window's files touch these as they load)
print = function() end  -- Only the JSON answer goes to stdout.
local who = {}
function UnitClass() return who.className, who.classFile, who.classId end
function UnitRace() return who.raceName, who.raceFile, who.raceId end
function UnitLevel() return req.level end
function UnitFactionGroup() return who.faction end
function UnitName() return req.name end
function GetRealmName() return "" end
function GetInventoryItemID(_, slot) return req.equipped[slot] and req.equipped[slot].id end
-- A worn item's link: its name, and the random suffix that name ends with, when it has one.
function GetInventoryItemLink(_, slot)
    local worn = req.equipped[slot]
    return worn and worn.link
end
function GetNumSkillLines() return #req.professions end
function GetSkillLineInfo(i) return req.professions[i].name, false, nil, req.professions[i].rank end
C_QuestLog = { IsQuestFlaggedCompleted = function(id) return req.completed[id] == true end }
C_Item = { GetItemCount = function(id) return req.owned[id] or 0 end }
GetItemCount = C_Item.GetItemCount
ForeverLevelingBiSDB = req.db

-- Load the add-on -------------------------------------------------------------------------------------------------
-- The add-on runs with no way to start programs or open files: it needs neither, and its folder is the player's own.
local load_file, write = loadfile, io.write
-- The add-on uses none of these. Without them it can load no library, start no program, and open no file.
loadfile, dofile, io, os, package, require, module, debug = nil, nil, nil, nil, nil, nil, nil, nil
load, loadstring, setfenv, getfenv, arg = nil, nil, nil, nil, nil  -- module() and load() could bring the rest back.
local ns = {}
for _, file in ipairs(FILES) do
    local load, err = load_file(folder .. "/" .. file)
    if not load then error("missing " .. file .. ": " .. tostring(err), 0) end
    loading = file
    load(NAME, ns)
end
loading = nil
for _, func in ipairs(coreFrames) do func(nil, "ADDON_LOADED", NAME) end
ns.charDB = req.char

local function find(list, text, ...)
    text = tostring(text or ""):lower():gsub("%s", "")
    for _, e in ipairs(list) do
        for _, field in ipairs({ ... }) do
            if tostring(e[field] or ""):lower():gsub("%s", "") == text then return e end
        end
    end
end
local class = find(ns.Classes, req.class, "name", "file")
if not class then error("unknown class " .. tostring(req.class), 0) end
local race = tonumber(req.race) and find(ns.Races, req.race, "id") or find(ns.Races, req.race, "name")
if not race and tostring(req.race):lower() == "undead" then race = find(ns.Races, "Scourge", "name") end
if not race then error("unknown race " .. tostring(req.race), 0) end
who = { className = class.name, classFile = class.file, classId = class.id, raceName = race.name,
        raceFile = race.name, raceId = race.id, faction = req.faction or race.faction }

-- Worn items with a random suffix: the link carries the suffix whose words end the saved name.
for slot, worn in pairs(req.equipped) do
    local base = ns.Items[worn.id]
    if base and base.rand then
        for _, s in ipairs(ns.ItemSuffixes(base)) do
            local words = ns.SuffixText(s.id)
            if words and worn.name == base.name .. " " .. words then
                worn.link = string.format("|cffffffff|H%s|h[%s]|h|r", ns.SuffixLink(worn.id, s.id), worn.name)
            end
        end
        worn.unknownSuffix = worn.link == nil
    end
end

-- Rank ------------------------------------------------------------------------------------------------------------
local p = ns.GetProfile()
if req.setup then  -- The weapon setup the player told Rook, in place of the one picked in the add-on's window.
    ns.charDB.weapons = type(ns.charDB.weapons) == "table" and ns.charDB.weapons or {}
    ns.charDB.weapons[p.classFile .. ":" .. p.spec] = req.setup
end
local gear = ns.GetEquipped(p)
local ranked = ns.Rank(p, { owned = gear, ahead = req.ahead })
if not ranked then error("no stat weights for " .. p.classFile .. " " .. tostring(p.spec), 0) end
gear = ns.PlanGear(p, gear, ranked)

local wanted, slots = {}, {}
for _, t in ipairs(req.sources) do wanted[t] = true end
wanted.pvp = wanted.vendor  -- A PvP vendor is a vendor too.
for _, key in ipairs(req.slots) do slots[key] = true end
local anySource = next(wanted) == nil

local function Source(s)
    local out = { type = s.type, npc = s.npc and ns.NpcName(s.npcId, s.npc), zone = s.zone or ns.ZoneName(s.zoneId),
                  x = s.x, y = s.y, pct = s.pct, price = s.price, profession = s.profession, skill = s.skill }
    if s.type == "quest" then
        local q = ns.Quests[s.id] or {}
        local start = q.start or {}
        out.quest, out.id, out.level, out.reqLevel = ns.QuestName(s.id, s.name), s.id, s.level or q.level, s.reqLevel
        out.zone = ns.ZoneName(start.zoneId or s.zoneId or q.zoneId)
        out.giver, out.kind, out.x, out.y = start.name and ns.StartName(start), start.kind, start.x, start.y
    end
    return out
end

local function Entry(e, gain)
    local sources = {}
    for _, s in ipairs(e.sources or {}) do
        if anySource or wanted[s.type] then sources[#sources + 1] = Source(s) end
    end
    return { id = e.id, name = ns.ItemName(e.id), score = e.score, gain = gain, level = e.level,
             suffix = e.suffix and ns.SuffixText(e.suffix), random = e.item.rand ~= nil, sources = sources }
end

local function Wanted(e)
    if anySource then return true end
    for _, s in ipairs(e.sources or {}) do
        if wanted[s.type] then return true end
    end
end

local out = { spec = p.spec, specLabel = ns.SpecLabel(p.spec, p.classFile), class = p.className, race = race.name,
              faction = p.faction, setup = ranked.weapons.setup, setupLabel = ns.WeaponSetups[ranked.weapons.setup].label,
              slots = {} }
for _, g in ipairs(ns.SlotGroups) do
    local bucket = ranked[g.key]
    if bucket and (#req.slots == 0 or slots[g.key]) then
        local worn, wornIds, base = {}, {}, nil
        for _, w in ipairs(gear[g.key] or {}) do
            local saved = w.invSlot and req.equipped[w.invSlot] or {}
            worn[#worn + 1] = { id = w.id, name = (not w.item and saved.name) or ns.WornItemName(w), score = w.score,
                                known = w.item ~= nil, unknownSuffix = saved.unknownSuffix }
            wornIds[w.id] = true
            base = (base and math.min(base, w.score or 0)) or w.score or 0
        end
        if #worn < (g.slots or 1) then base = 0 end
        if g.key == "mainhand" and not ranked.offhand then -- (a two-hander replaces an off hand worn too)
            for _, w in ipairs(gear.offhand or {}) do
                local saved = w.invSlot and req.equipped[w.invSlot] or {}
                worn[#worn + 1] = { id = w.id, name = (not w.item and saved.name) or ns.WornItemName(w), score = w.score,
                                    known = w.item ~= nil, unknownSuffix = saved.unknownSuffix }
                base = base + (w.score or 0)
            end
        end
        local upgrades, total = {}, 0
        for _, e in ipairs(bucket.all) do
            if not (e.owned or wornIds[e.id]) and e.score > (base or 0) and Wanted(e) then
                total = total + 1
                if total <= req.limit then upgrades[#upgrades + 1] = Entry(e, e.score - (base or 0)) end
            end
        end
        local later, seen = {}, {}
        local paths = ranked.upcoming and ranked.upcoming[g.key]
        local kinds = anySource and { "all" } or req.sources
        if wanted.pvp then kinds = { unpack(kinds) }; kinds[#kinds + 1] = "pvp" end  -- A PvP vendor is a vendor too.
        for _, t in ipairs(kinds) do
            for _, e in ipairs(paths and paths[t] or {}) do
                if not (wornIds[e.id] or seen[e.id]) then  -- An item with two sources counts once.
                    seen[e.id] = true
                    later[#later + 1] = Entry(e, e.gain)
                end
            end
        end
        table.sort(later, function(a, b) return a.level < b.level end)
        for i = #later, req.limit + 1, -1 do later[i] = nil end  -- The soonest ones, after the sort.
        out.slots[#out.slots + 1] = { key = g.key, label = ns.GroupLabel(g, p), worn = worn, upgrades = upgrades,
                                      total = total, later = later }
    end
end
write(json(out), "\n")
