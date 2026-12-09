-- Export the installed add-on's lookup data. Python resolves the .toc paths and decodes baked metadata.
local compile, set_env, read_file, input, write = loadstring, setfenv, io.open, io.lines, io.write
local function source(text, name, env)
    assert(text:byte(1) ~= 27, "Questie lookup accepts Lua source only")
    local fn = assert(compile(text, name))
    set_env(fn, env)
    return fn
end

local lines = input()
local request = source(assert(lines()), "lookup request", {})()
local metadata, decoded = request.metadata, {}
for line in lines do
    local entry = source(line, "QuestieDB metadata", {})()
    decoded[entry[1]] = entry[2]
end

local function copy(value)
    if type(value) ~= "table" then return value end
    local out = {}
    for key, item in pairs(value) do out[key] = copy(item) end
    return out
end

local function noop() end
local modules, db = {}, { private = {} }
modules.QuestieDB = db
local function module(_, name)
    modules[name] = modules[name] or { private = {} }
    return modules[name]
end

-- Give add-on code only these client stubs and Lua libraries.
local env = {
    assert = assert, error = error, ipairs = ipairs, pairs = pairs, next = next, pcall = pcall, xpcall = xpcall,
    rawget = rawget, rawset = rawset, rawequal = rawequal, setmetatable = setmetatable, getmetatable = getmetatable,
    select = select, tonumber = tonumber, tostring = tostring, type = type, unpack = unpack,
    math = copy(math), string = copy(string), table = copy(table), coroutine = copy(coroutine),
    print = noop, tinsert = table.insert, tremove = table.remove, bit = copy(bit),
    wipe = function(t) for key in pairs(t) do t[key] = nil end return t end,
    GetLocale = function() return "enUS" end,
    UnitFactionGroup = function() return request.faction == "H" and "Horde" or "Alliance" end,
    UnitClassBase = function() return "WARRIOR", 1 end,
    UnitClass = function() return "Warrior", "WARRIOR", 1 end,
    UnitRace = function() return "Human", "Human", 1 end,
    UnitLevel = function() return 60 end,
    GetRealmName = function() return "" end,
    IsSpellKnown = function() return false end,
    WOW_PROJECT_CLASSIC = 2, WOW_PROJECT_ID = 2,
    QuestieLoader = { ImportModule = module, CreateModule = module },
}
env._G = env
env.GetAddOnMetadata = function(_, key)
    return decoded[key] ~= nil and key or metadata[key]
end
env.C_AddOns = { GetAddOnMetadata = env.GetAddOnMetadata }
env.C_EncodingUtil = { DecodeBase64 = function(key) return key end, DecompressString = function(key) return key end,
                       DeserializeCBOR = function(key) return copy(decoded[key]) end }

loadfile, dofile, io, os, package, require, module, debug = nil, nil, nil, nil, nil, nil, nil, nil
load, loadstring, setfenv, getfenv, arg = nil, nil, nil, nil, nil
local ns = {}
for _, path in ipairs(request.files) do
    local file = assert(read_file(path, "rb"))
    local text = file:read("*a")
    file:close()
    source(text, "@" .. path, env)(request.name, ns)
end

local fields = {
    npc = { "name", "minLevel", "maxLevel", "subName", "zoneID", "spawns", "friendlyToFaction" },
    quest = { "name", "requiredLevel", "questLevel", "requiredRaces", "zoneOrSort", "startedBy", "finishedBy",
              "objectivesText", "objectives", "nextQuestInChain" },
    item = { "name", "itemLevel", "requiredLevel", "npcDrops", "objectDrops", "itemDrops", "vendors", "questRewards" },
    object = { "name", "zoneID", "spawns", "friendlyToFaction", "factionID" },
}
local function json(value)
    local t = type(value)
    if t == "string" then
        return '"' .. value:gsub('[%z\1-\31"\\]', function(c) return string.format("\\u%04x", c:byte()) end) .. '"'
    end
    if t == "number" then
        return value > -math.huge and value < math.huge and tostring(value) or "null"
    end
    if t == "boolean" then return tostring(value) end
    if t ~= "table" then return "null" end
    local size, max, out = 0, 0, {}
    for key in pairs(value) do
        size = size + 1
        if max and type(key) == "number" and key > 0 and key % 1 == 0 then max = math.max(max, key)
        else max = nil end
    end
    if size == max then
        for i = 1, size do out[i] = json(value[i]) end
        return "[" .. table.concat(out, ",") .. "]"
    end
    for key, item in pairs(value) do out[#out + 1] = json(tostring(key)) .. ":" .. json(item) end
    return "{" .. table.concat(out, ",") .. "}"
end

local legacy_zones = modules.ZoneDB or {}
local zones = ns.Enum and ns.Enum.zoneIDs or legacy_zones.zoneIDs or (legacy_zones.private or {}).zoneIDs or {}
local zone_names = {}
for label, id in pairs(zones) do
    if type(id) == "number" and type(label) == "string" then zone_names[tostring(id)] = label end
end
local masks = ns.Enum and ns.Enum.factionRaceMasks or { Alliance = 77, Horde = 178 }
local result = { zones = zone_names, masks = { A = masks.Alliance, H = masks.Horde } }
local drop_data = ns.Support and ns.Support.Get("QuestieClassicItemDrops")
local drops = drop_data and drop_data.wowheadData
if type(drops) == "string" then drops = source(drops, "Questie drop data", {})() end
for kind, keys in pairs(fields) do
    local entity = ns[kind:sub(1, 1):upper() .. kind:sub(2)]
    local data, mapping = db[kind .. "Data"], db[kind .. "Keys"]
    if type(data) == "string" then data = source(data, kind .. " data", {})() end
    local rows = {}
    result[kind] = rows
    local function add(id, get)
        local name = get("name")
        if type(id) ~= "number" or type(name) ~= "string" or name == "" then return end
        local row = { name = name }
        for _, key in ipairs(keys) do
            if key ~= "name" then row[key] = get(key) end
        end
        if kind == "item" and type(drops) == "table" then row.drops = drops[id] end
        rows[tostring(id)] = row
    end
    if entity and entity.GetAllIds then
        for _, id in ipairs(entity.GetAllIds()) do add(id, function(key) return entity.Get(id, key) end) end
    elseif type(data) == "table" then
        for id, entry in pairs(data) do
            if type(entry) == "table" then
                add(id, function(key) return entry[key] or entry[(mapping or {})[key]] end)
            end
        end
    end
end
write(json(result))
