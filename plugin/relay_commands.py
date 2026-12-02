"""Rook WoW Helper's relay.py commands. Each prints plain lines short enough to speak from, in one call."""
import argparse
from datetime import datetime, timedelta
import importlib.util
from pathlib import Path
import re
import sys
import time

HELP = """relay.py wowhelp-setup [get NAME [ZIP]]  Say which WoW add-ons Rook reads are installed, and what each
                    missing one would add. get installs one, after the player said yes.
relay.py wowhelp-death      The player's last death from the combat log: the killing blow and the hits before.
relay.py wowhelp-loot [MINUTES]  Loot, money, XP, reputation, skill-ups and quests from the chat log, with prices
                    from TradeSkillMaster's public price file first and Auctionator after.
relay.py wowhelp-quest      The quest log, the latest Questie entries, and the saved map pins.
relay.py wowhelp-data PART  gear, bags, bank, mail, professions, professions-plan, hearth, flights, items,
                    seen, find WORDS, or peek ADDON [KEY...].
relay.py wowhelp-note FIELD VALUE [FIELD VALUE...]  Keep what Rook read on the game's screen, such as level 24 or
                    zone Westfall, for the character played. name NAME picks another character.
relay.py wowhelp-price ITEM  An item's auction house price by name or item ID: TradeSkillMaster's public price file
                    first, refreshed when it is over 3 hours old, then Auctionator's last scan, then vendors.
relay.py wowhelp-upgrades [--slot SLOT...] [--source quest|drop|crafted|boe|vendor...] [--ahead N]
                    [--equipped SLOT=ID...]  Gear upgrades per slot for the character played last, by the player's
                    own Forever Leveling BiS, with where to get each and auction house prices for BoE items.
                    --ahead adds upgrades that open up within N levels. --equipped is gear read from the screen.
relay.py wowhelp-prefs [FIELD VALUE ...]  Keep what the player says about a character, such as spec beastmastery,
                    setup dualwield or race Troll. Upgrades use it over the add-on's own choice. - clears a field.
relay.py wowhelp-combat     Exit 0 and say so while the player is in a fight, by the combat log; else exit 1."""

HERE = Path(__file__).resolve().parent


def _load(name):
    """A sibling module by its exact path, so no folder on sys.path can shadow it."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


lua, logs, game_mod, notes_mod = _load("rwh_lua"), _load("rwh_logs"), _load("rwh_game"), _load("rwh_notes")
NO_GAME = ("I could not find WoW: Forever on this computer. Set ROOK_WOW_DIR to its _forever_ folder, "
           "the one that holds Interface and WTF.")


def _game():
    game = game_mod.find_game()
    if not game:
        sys.exit(NO_GAME)
    return game


def _saved_note(ago):
    return f"The game last saved this {game_mod.age(ago)}. It saves at logout and at /reload."


def setup(argv):
    game = _game()
    if argv[:1] == ["get"] and len(argv) in (2, 3):
        key = argv[1].lower()
        if key not in game_mod.ADDONS:
            sys.exit(f"I do not know {argv[1]}. I know {', '.join(game_mod.ADDONS)}.")
        try:
            print(game_mod.install(game, key, argv[2] if len(argv) == 3 else None))
        except (OSError, ValueError) as error:
            sys.exit(f"I could not install {game_mod.ADDONS[key]['label']}: {error}.")
        return
    if argv:
        sys.exit("Usage: relay.py wowhelp-setup [get NAME [ZIP]]")
    found = game_mod.scan(game)
    have = [spec["label"] for key, spec in game_mod.ADDONS.items() if found[key]]
    print(f"WoW: Forever is at {game}.")
    print("Wired in: " + (", ".join(have) if have else "none of the add-ons I read") + ".")
    for key, spec in game_mod.ADDONS.items():
        if not found[key]:
            how = ("I can install it from this plugin" if spec.get("bundled") else
                   f"I can fetch it from its GitHub release" if spec.get("github") else f"download page {spec['page']}")
            print(f"Missing: {spec['label']} ({key}), for {spec['gives']}. {how}.")
    logs_dir = game / "Logs"
    for stem, command, how in (
            ("WoWCombatLog", "/combatlog", "about every 5 minutes, so a death shows up within about 5 "
                                           "minutes"),
            ("WoWChatLog", "/chatlog", "only at logout, or after about 48 KB of chat, so loot, money, XP and quests "
                                       "come late")):
        path = logs.newest(logs_dir, stem)
        if not path:
            print(f"{stem}.txt: off: type {command} in the game to turn it on."
                  + (" The Rook WoW add-on turns it on at each login, unless /rw logs off." if found["rookwow"] else ""))
            continue
        try:
            info = path.stat()
        except OSError:
            print(f"{path.name}: on, but I could not read it.")
            continue
        size = (f"{info.st_size / 1048576:.1f} MB" if info.st_size >= 1048576 else
                f"{max(1, round(info.st_size / 1024))} KB")
        state = (f"on, {size}, last written {game_mod.age(time.time() - info.st_mtime)}" if info.st_size else
                 "on, but empty")
        print(f"{path.name}: {state}. The game writes it {how}.")
    try:
        found = re.search(r'(?m)^SET textLocale "(\w+)"', (game / "WTF/Config.wtf").read_text(errors="replace"))
    except OSError:
        found = None
    if found and not found.group(1).startswith("en"):
        print(f"Game language: {found.group(1)}. The chat log reader knows only the English client's lines, so it "
              "misses loot, money, XP and quests. Deaths from the combat log still work.")


def death(argv):
    path = logs.newest(_game() / "Logs", "WoWCombatLog")
    if not path:
        sys.exit("The combat log is off. Type /combatlog in the game, and it records until the game closes. "
                 "The Rook WoW add-on turns it on at each login.")
    found = logs.last_death(path)
    if not found:
        return print("The combat log holds no death of yours.")
    at = found["at"]
    if at is None:  # The game wrote the log long after the death, so its clock cannot be matched to this one.
        print(f"{found['player']} died at {found['when']:%H:%M:%S} by the game log's own clock, which may be UTC.")
    else:
        print(f"{found['player']} died {game_mod.age(time.time() - at)}, at {datetime.fromtimestamp(at):%H:%M:%S}.")
    if killer := found["killer"]:
        over = f", {killer['overkill']} past zero" if killer["overkill"] else ""
        print(f"Killing blow: {killer['attacker']}, {killer['attack']}, {killer['amount']} damage{over}.")
    hits = found["hits"]
    if not hits:
        return print(f"No damage to you shows in the {logs.DEATH_WINDOW} s before.")
    print(f"Damage in the {logs.DEATH_WINDOW} s before: {sum(hit['amount'] for hit in hits)}, from "
          + ", ".join(sorted({hit['attacker'] for hit in hits})) + ".")
    for hit in hits[-8:]:
        health = f", you at {hit['health']}%" if hit["health"] is not None else ""
        print(f"-{hit['before']} s: {hit['attacker']}, {hit['attack']}, {hit['amount']}{health}")


def loot(argv):
    minutes = int(argv[0]) if argv and argv[0].isascii() and argv[0].isdigit() else 30
    game = _game()
    path = logs.newest(game / "Logs", "WoWChatLog")
    if not path:
        sys.exit("The chat log is off. Type /chatlog in the game, and it records until the game closes. "
                 "The Rook WoW add-on turns it on at each login.")
    events = logs.chat_events(path, since=datetime.now() - timedelta(minutes=minutes))
    if not events:
        return print(f"Nothing looted or earned in the last {minutes} minutes of the chat log.")
    items = {}
    for event in events:
        if event["kind"] == "loot":
            row = items.setdefault(event["name"], {"id": event["id"], "count": 0})
            row["count"] += event["count"]
    total = lambda kind, field: sum(event[field] for event in events if event["kind"] == kind)
    print(f"In the last {minutes} minutes:")
    if items:
        ids = [row["id"] for row in items.values() if row["id"]]
        prices, vendor, ago, houses = game_mod.auction_prices(game, ids) if ids else ({}, {}, None, [])
        tsm, updated, why = game_mod.tsm_prices(game, houses) if ids else ({}, None, None)
        for name, row in items.items():
            line = f"{row['count']} x {name}"
            if row["id"] in tsm:  # TradeSkillMaster first, Auctionator only when TSM has no price.
                market, low = tsm[row["id"]]
                listed = f"lowest buyout {game_mod.money(low)} each" if low else "none listed now"
                line += f"; TradeSkillMaster market value {game_mod.money(market)} each, {listed}"
            elif row["id"] and prices.get(row["id"]):
                line += "; Auctionator " + "; ".join(f"{house} {game_mod.money(copper)} each (scan {seen})"
                                                     for house, copper, seen in prices[row["id"]])
            if row["id"] and vendor.get(row["id"]):
                line += f"; vendor {game_mod.money(vendor[row['id']])} each"
            if not row["id"]:
                line += "; no item ID in the log, so no price"
            elif row["id"] not in tsm and not prices.get(row["id"]) and not vendor.get(row["id"]):
                line += "; neither TradeSkillMaster nor Auctionator has a price"
            print(line)
        if any(row["id"] in tsm for row in items.values()):
            print(f"Pricing data from TradeSkillMaster, updated {game_mod.age(time.time() - updated)}.")
        if why:
            print(f"TradeSkillMaster: {why}" + (", so its prices are from the copy on disk." if tsm else
                                                ", so prices are from Auctionator."))
        if ago is not None:
            print("Auctionator and vendor prices are from Auctionator's last scan. " + _saved_note(ago))
    if copper := total("money", "copper"):
        print(f"Money looted: {game_mod.money(copper)}.")
    if xp := total("xp", "xp"):
        print(f"Experience: {xp}.")
    for event in events:
        if event["kind"] == "skill":
            print(f"Skill-up: {event['skill']} {event['rank']}.")
        elif event["kind"] == "reputation":
            print(f"Reputation: {event['faction']} +{event['amount']}.")
        elif event["kind"] == "quest":
            print(f"Quest done: {event['quest']}.")


def _seen_line():
    """What Rook last read on the game's screen, newest first, or ''."""
    name, fields = notes_mod.latest_seen()
    rows = sorted(fields.items(), key=lambda row: -row[1][1])
    return (f"Seen on screen for {name}: " + "; ".join(f"{field} {value} ({game_mod.age(time.time() - when)})"
                                                        for field, (value, when) in rows) + ".") if rows else ""


def note(argv):
    usage = 'Usage: relay.py wowhelp-note FIELD VALUE [FIELD VALUE...], such as: level 24 zone "Westfall"'
    if not argv or len(argv) % 2:
        sys.exit(usage)
    fields = {argv[i].strip().lower(): " ".join(argv[i + 1].split()) for i in range(0, len(argv), 2)}
    if not all(fields) or not all(fields.values()):
        sys.exit(usage)
    name = fields.pop("name", None) or game_mod.current_character(_game())
    if not fields:
        sys.exit(usage)
    if not name:
        sys.exit("I don't know which character this is. Add: name NAME.")
    notes_mod.save_seen(name, fields)
    print(f"Noted for {name}: " + ", ".join(f"{field} {value}" for field, value in fields.items()) + ".")


SETUPS = ("twohand", "dualwield", "shield", "held", "onehand")  # Forever Leveling BiS's weapon setup keys.


def prefs(argv):
    usage = ('Usage: relay.py wowhelp-prefs [FIELD VALUE ...], such as: spec beastmastery setup dualwield race Troll. '
             'A value of - clears a field. name NAME picks another character.')
    if len(argv) % 2:
        sys.exit(usage)
    fields = {argv[i].strip().lower(): " ".join(argv[i + 1].split()) for i in range(0, len(argv), 2)}
    if not all(fields) or not all(fields.values()):
        sys.exit(usage)
    name = fields.pop("name", None) or game_mod.current_character(_game())
    if not name:
        sys.exit("I don't know which character this is. Add: name NAME.")
    for field in ("spec", "setup"):  # Forever Leveling BiS's keys: "beast mastery" is beastmastery.
        if fields.get(field, "-") != "-":
            fields[field] = re.sub(r"[\s_-]+", "", fields[field].lower())
    if not all(fields.values()):  # Such as a spec of only dashes.
        sys.exit(usage)
    if fields.get("setup", "-") not in ("-", *SETUPS):
        sys.exit("setup takes " + ", ".join(SETUPS) + ".")
    if fields:
        notes_mod.save_prefs(name, fields)
    saved = notes_mod.prefs(name)
    print(f"{name}, as the player told me: " + ", ".join(f"{field} {value}" for field, value in saved.items()) + "."
          if saved else f"Nothing the player told me is kept for {name}.")


def _rook_char(game):
    data, ago = game_mod.rookwow(game)
    if not data:
        return None, None
    chars = data.get("chars") or {}
    return chars.get(data.get("current")), ago


def quest(argv):
    if argv:
        sys.exit("Usage: relay.py wowhelp-quest")
    game = _game()
    name = game_mod.current_character(game)
    char, ago = _rook_char(game)
    if char:
        quests = lua.as_list(char.get("quests"))
        print(f"Quest log ({len(quests)}):")
        for entry in quests:
            goals = "; ".join(str(goal) for goal in lua.as_list(entry.get("goals")))
            way = entry.get("way")
            where = (f", next stop map {way.get('map')} at {way.get('x')}, {way.get('y')}"
                     if isinstance(way, dict) else "")
            done = ", ready to turn in" if entry.get("done") else ""
            print(f"- {entry.get('title')} (level {entry.get('level')}){': ' + goals if goals else ''}{done}{where}")
        for pin in lua.as_list(char.get("pins")):
            print(f"Rook WoW pin: {pin.get('label') or 'pin'} at {pin.get('x')}, {pin.get('y')} on map {pin.get('map')}.")
        print("Quest log: " + _saved_note(ago))
    elif name:
        journey, done, qago = game_mod.questie_journey(game, name)
        if journey:
            print(f"Questie, {name}: {done} quests completed. Latest:")
            for entry in journey:
                when = datetime.fromtimestamp(entry.get("Timestamp", 0)).strftime("%b %-d %H:%M")
                what = (f"level {entry.get('NewLevel')}" if entry.get("Event") == "Level"
                        else f"quest {entry.get('Quest')} {str(entry.get('SubType', '')).lower()}")
                print(f"- {when}: {what}")
            print("Questie: " + _saved_note(qago))
    if name:
        for map_id, x, y, title in game_mod.tomtom_waypoints(game, name):
            print(f"TomTom pin: {title or 'waypoint'} ({x}, {y}, map {map_id}).")
    if not char:
        print("The Rook WoW add-on would add the quest log with objectives. wowhelp-setup get rookwow installs it.")
    if seen := _seen_line():
        print(seen)


SHOWN = 8  # Items one price answer lists. ponytail: a short word matches many items; the answer says how many more.
SUFFIX = re.compile(r"\s+(of(?:\s+the)?\s+[A-Za-z']+(?:\s+Wrath)?)\Z", re.IGNORECASE)


def price(argv):
    query = " ".join(" ".join(argv).split())
    if not query:
        sys.exit("Usage: relay.py wowhelp-price ITEM, by name or item ID, such as Linen Cloth or 2589")
    game = _game()
    houses = game_mod.auction_prices(game, [])[3]
    tsm, updated, why = game_mod.tsm_prices(game, houses)
    names = game_mod.tsm_names(game, houses)

    def matches(text):
        text = text.lower()
        exact = [item for item, name in names.items() if name.lower() == text]
        return exact or sorted((item for item, name in names.items() if text in name.lower()),
                               key=lambda item: len(names[item]))
    suffix = None
    ids = [int(query)] if query.isascii() and query.isdigit() else matches(query)
    if not ids and (found := SUFFIX.search(query)):  # A random suffix, such as "of the Monkey", is not in TSM's names.
        ids, suffix = matches(query[:found.start()]), found.group(1)
    if not ids:
        sys.exit(f"No item named {query} in TradeSkillMaster's price file." if names else
                 "TradeSkillMaster's price file is not on disk, so I can look up an item by ID only."
                 + (f" TradeSkillMaster: {why}." if why else ""))
    prices, vendor, ago, _ = game_mod.auction_prices(game, ids[:SHOWN])
    credit = False
    for item in ids[:SHOWN]:
        line = f"{names.get(item) or 'Item'} [{item}]"
        warn = (f"; the cheapest listing of any suffix, so {suffix} is not confirmed listed. Check the suffix in the game"
                if suffix else "")
        if item in tsm:  # TradeSkillMaster first, Auctionator only when TSM has no price.
            market, low = tsm[item]
            credit = True
            line += (f": lowest buyout {game_mod.money(low)} each" if low else ": none listed now") + \
                f", TradeSkillMaster market value {game_mod.money(market)}{warn}"
            if game_mod.tsm_old(updated) and prices.get(item):  # TSM's prices are old, so the player's own scan too.
                line += "; Auctionator " + "; ".join(f"{house} {game_mod.money(copper)} each (scan {seen})"
                                                     for house, copper, seen in prices[item])
        elif prices.get(item):
            line += ": Auctionator " + "; ".join(f"{house} {game_mod.money(copper)} each (scan {seen})"
                                                 for house, copper, seen in prices[item]) + warn
        else:
            line += ": never seen on the auction house"
        if vendor.get(item):
            line += f"; vendor {game_mod.money(vendor[item])} each"
        print(line + ".")
    if len(ids) > SHOWN:
        print(f"And {len(ids) - SHOWN} more items match. Give the full name or the item ID.")
    if credit:
        print(f"Pricing data from TradeSkillMaster, updated {game_mod.age(time.time() - updated)}.")
        if game_mod.tsm_old(updated):
            print(f"OLD PRICE: TradeSkillMaster's prices are {game_mod.age(time.time() - updated)}. Say how old they are.")
    if why:
        print(f"TradeSkillMaster: {why}" + (", so its prices are from the copy on disk." if tsm else
                                            ", so prices are from Auctionator."))
    if ago is not None and any(prices.get(item) and (item not in tsm or game_mod.tsm_old(updated)) for item in ids[:SHOWN]):
        print("Auctionator prices are from the player's own last scan. " + _saved_note(ago))


UPGRADES_SHOWN = 3  # Upgrades listed per slot. ponytail: 15 slots of 3 is long already; the answer says how many more.
# The Rook WoW add-on's gear slots, by inventory slot number, as --equipped names them.
GEAR_SLOTS = ("Head", "Neck", "Shoulder", "Shirt", "Chest", "Waist", "Legs", "Feet", "Wrist", "Hands", "Finger1",
              "Finger2", "Trinket1", "Trinket2", "Back", "MainHand", "SecondaryHand", "Ranged", "Tabard")
UPGRADE_SLOTS = ("head", "neck", "shoulder", "back", "chest", "wrist", "hands", "waist", "legs", "feet", "finger",
                 "trinket", "mainhand", "offhand", "ranged")
UPGRADE_SOURCES = ("quest", "drop", "crafted", "boe", "vendor")


def _named(keys, name, realm=""):
    """The saved key of this character among add-on keys like "First Last-Realm" or "First Last". The game gives
    add-ons the first name only, and WoW: Forever often a blank realm. Keys with a realm other than this one lose."""
    def match(key):
        who, _, theirs = str(key).partition("-")
        return (who.lower() == name.lower() or who.lower().startswith(name.lower() + " ")) and \
            (not realm or not theirs or theirs == realm)
    return sorted((key for key in keys if match(key)),
                  key=lambda key: (str(key).partition("-")[0].lower() != name.lower(), str(key).partition("-")[2] != realm))


def _upgrade_args(argv):
    parser = argparse.ArgumentParser(prog="relay.py wowhelp-upgrades")
    parser.add_argument("--slot", nargs="+", action="extend", default=[], choices=UPGRADE_SLOTS, metavar="SLOT")
    parser.add_argument("--source", nargs="+", action="extend", default=[], choices=UPGRADE_SOURCES, metavar="SOURCE")
    parser.add_argument("--ahead", type=int, default=0)
    parser.add_argument("--equipped", nargs="+", action="extend", default=[], metavar="SLOT=ID")
    args = parser.parse_args(argv)
    worn, names = {}, [name.lower() for name in GEAR_SLOTS]
    for pair in args.equipped:
        slot, _, item = pair.partition("=")
        if slot.lower() not in names or not (item.isascii() and item.isdigit()):
            parser.error(f"--equipped takes SLOT=ID, with SLOT one of {', '.join(GEAR_SLOTS)} and ID 0 for empty")
        worn[names.index(slot.lower()) + 1] = int(item)
    return args, worn


def _source_text(source):
    where = f" in {source['zone']}" if source.get("zone") else ""
    at = f" at {source['x']}, {source['y']}" if source.get("x") is not None and source.get("y") is not None else ""
    kind = source["type"]
    if kind == "quest":
        level = f" (level {source['level']})" if source.get("level") else ""
        giver = {"object": "which starts at", "item": "which starts from the item"}.get(source.get("kind"), "from")
        giver = f", {giver} {source['giver']}{where}{at}" if source.get("giver") else where
        return f"quest {source['quest']} [{source['id']}]{level}{giver}"
    if kind == "drop":
        chance = f", {source['pct']}% chance" if source.get("pct") else ""
        return f"dungeon drop from {source.get('npc') or 'a monster'}{where}{chance}"
    if kind == "crafted":
        return "crafted" + (f" with {source['profession']}" if source.get("profession") else "") + \
            (f" {source['skill']}" if source.get("skill") else "")
    if kind in ("vendor", "pvp"):
        cost = f" for {game_mod.money(source['price'])}" if source.get("price") else ""
        seller = f" {source['npc']}" if source.get("npc") else ""
        return f"{'PvP vendor' if kind == 'pvp' else 'vendor'}{seller}{where}{at}{cost}"
    return "BoE from the auction house" + (f", drops from {source['npc']}{where}" if source.get("npc") else "")


def upgrades(argv):
    args, override = _upgrade_args(argv)
    game = _game()
    data, ago = game_mod.rookwow(game)
    char = (data or {}).get("chars", {}).get((data or {}).get("current")) if data else None
    if not char:
        sys.exit("The Rook WoW add-on has no saved data yet, and I need its class, level and gear. "
                 "wowhelp-setup get rookwow installs it; then /reload once in the game.")
    if not char.get("class") or type(char.get("level")) is not int:
        sys.exit("The Rook WoW save has no class or level for this character yet. /reload in the game, then ask again.")
    name, _, realm = str(data["current"]).partition("-")
    seen_name, seen = notes_mod.latest_seen()
    seen = seen if seen_name and _named([seen_name], name) else {}
    level, race = char.get("level"), char.get("race")
    if "level" in seen and seen["level"][0].isascii() and seen["level"][0].isdigit() and seen["level"][1] > time.time() - ago:
        level = int(seen["level"][0])  # The screen is newer than the save.
    told_keys = _named(notes_mod.prefs_names(), name)
    told = notes_mod.prefs(told_keys[0]) if told_keys else {}  # What the player said wins over the add-on's own choice.
    race = told.get("race") or race
    if not race and "race" in seen:
        race = seen["race"][0]
    if not race:
        sys.exit("I don't know this character's race, which Forever Leveling BiS needs: run wowhelp-setup get rookwow "
                 "and /reload in the game, or note the race from the screen with wowhelp-note race NAME.")
    worn = {GEAR_SLOTS.index(row["slot"]) + 1: {"id": row["id"], "name": row.get("name") or None}
            for row in lua.as_list(char.get("gear")) if row.get("slot") in GEAR_SLOTS and row.get("id")}
    for index, item in override.items():
        worn.pop(index, None)
        if item:
            worn[index] = {"id": item}
    owned = {}
    for row in [*lua.as_list(char.get("bags")), *lua.as_list((char.get("bank") or {}).get("items")), *worn.values()]:
        if isinstance(row, dict) and isinstance(row.get("id"), int):
            owned[row["id"]] = owned.get(row["id"], 0) + (row.get("count") or 1)
    values, _ = game_mod.read(game, "ForeverLevelingBiS", ["ForeverLevelingBiSDB"])
    table = lambda value: value if isinstance(value, dict) else {}  # A damaged part reads as empty.
    flb = dict(table(values.get("ForeverLevelingBiSDB")))
    chars = table(flb.pop("chars", None))
    keys = _named(chars, name, realm)
    mine = {key: value for key, value in table(chars[keys[0]] if keys else None).items() if key != "sim"}
    if told.get("spec"):
        mine["spec"] = told["spec"]
    questie, _ = game_mod.read(game, "Questie", ["QuestieConfig"])
    questie = table(table(questie.get("QuestieConfig")).get("char"))
    done = [quest for key in _named(questie, name)[:1] for quest in table(table(questie[key]).get("complete"))
            if isinstance(quest, int)]
    request = {"name": name, "class": char.get("class"), "level": level, "race": race, "equipped": worn,
               "professions": [{"name": row.get("name"), "rank": row.get("rank")}
                               for row in lua.as_list(char.get("professions")) if isinstance(row, dict)],
               "completed": {quest: True for quest in done}, "owned": owned, "db": flb, "char": mine,
               "slots": args.slot, "sources": args.source, "ahead": max(0, args.ahead), "limit": UPGRADES_SHOWN,
               "setup": told.get("setup")}
    try:
        ranked = game_mod.flb_rank(game, request)
    except game_mod.FlbError as error:
        sys.exit(str(error))

    print(f"Upgrades for {name}, a level {level} {ranked['race']} {ranked['class']}, by Forever Leveling BiS's "
          f"scores for {ranked['specLabel']} with a {ranked['setupLabel'].lower()}. Gain is in its score points.")
    if not mine.get("spec"):  # The add-on saves a spec only when it is not the class's first.
        print(f"Forever Leveling BiS scores {name} for {ranked['specLabel']}, its default. If that is wrong, tell me "
              "the spec, or pick it in its window, then /reload.")
    print("Gear: " + _saved_note(ago) + (" From the screen: " + ", ".join(GEAR_SLOTS[index - 1] for index in override)
                                         + "." if override else ""))
    if not done and questie:
        print("Questie has no completed quests for this character, so done quests may still show.")
    # Biggest gain first, but a slot whose worn item has no data last: its gains count from zero.
    slots = sorted(ranked["slots"], key=lambda slot: (not all(w["known"] for w in slot["worn"]),
                                                      -max([u["gain"] for u in slot["upgrades"]] or [0])))
    boe = [u for slot in slots for u in slot["upgrades"] + slot["later"] if any(s["type"] == "boe" for s in u["sources"])]
    ids = sorted({u["id"] for u in boe})
    prices, vendor, auction_ago, houses = game_mod.auction_prices(game, ids) if ids else ({}, {}, None, [])
    tsm, updated, why = game_mod.tsm_prices(game, houses) if ids else ({}, None, None)

    def line(entry, lead, over=""):
        sources = [source for source in entry["sources"] if source["type"] != "boe"]
        boe = [source for source in entry["sources"] if source["type"] == "boe"]
        sources += [next((source for source in boe if source.get("npc")), boe[0])] if boe else []
        text = f"{lead}{entry['name']} [{entry['id']}], +{entry['gain']:.1f}{over}: " + "; or ".join(
            map(_source_text, sources))
        if entry["random"]:
            text += f". Scored with its best suffix for you, {entry.get('suffix') or 'unknown'}"
        if boe:
            item = entry["id"]
            if item in tsm:
                market, low = tsm[item]
                text += (f". Lowest buyout {game_mod.money(low)}" if low else ". None listed now") + \
                    f", TradeSkillMaster market value {game_mod.money(market)}"
                if game_mod.tsm_old(updated) and prices.get(item):
                    text += "; Auctionator " + "; ".join(f"{house} {game_mod.money(copper)} (scan {when})"
                                                         for house, copper, when in prices[item])
            elif prices.get(item):
                text += ". Auctionator " + "; ".join(f"{house} {game_mod.money(copper)} (scan {when})"
                                                     for house, copper, when in prices[item])
            else:
                text += ". No auction house price"
            if entry["random"] and (item in tsm or prices.get(item)):
                text += ". The price is the cheapest of any suffix, so check the suffix in the game"
        print(text + ".")
    empty = []
    for slot in slots:
        if not slot["upgrades"] and not slot["later"]:
            empty.append(slot["label"])
            continue
        worn_text = "; ".join(
            f"{w['name']} [{w['id']}]"
            + ("" if w["known"] else ", which Forever Leveling BiS has no data for, so gains count from zero")
            + (", whose suffix I can't see, so it counts without one" if w.get("unknownSuffix") else "")
            for w in slot["worn"]) or "empty"
        print(f"{slot['label']} (worn: {worn_text}):")
        for entry in slot["upgrades"]:
            line(entry, "- ")
        if slot["total"] > len(slot["upgrades"]):
            print(f"  And {slot['total'] - len(slot['upgrades'])} more.")
        for entry in slot["later"]:
            line(entry, f"- At level {entry['level']}: ", " over the best before it")
    if empty:
        print("No upgrade found for: " + ", ".join(empty) + ".")
    if any(item in tsm for item in ids):
        print(f"Pricing data from TradeSkillMaster, updated {game_mod.age(time.time() - updated)}.")
        if game_mod.tsm_old(updated):
            print(f"OLD PRICE: TradeSkillMaster's prices are {game_mod.age(time.time() - updated)}. Say how old they are.")
    if why and ids:
        print(f"TradeSkillMaster: {why}" + (", so its prices are from the copy on disk." if tsm else
                                            ", so prices are from Auctionator."))
    if auction_ago is not None and any(prices.get(item) and (item not in tsm or game_mod.tsm_old(updated)) for item in ids):
        print("Auctionator prices are from the player's own last scan. " + _saved_note(auction_ago))


def _lines(entries, empty):
    rows = [f"{entry.get('count', 1)} x {entry.get('name')} [{entry.get('id')}]" if isinstance(entry, dict)
            else str(entry) for entry in lua.as_list(entries)]
    return rows or [empty]


def data(argv):
    if argv[:1] == ["seen"]:
        return print(_seen_line() or "Nothing seen on screen yet.")
    _data(argv)
    if seen := _seen_line():
        print(seen)


def _data(argv):
    game = _game()
    part = argv[0] if argv else ""
    if part == "peek" and len(argv) >= 2:
        found = game_mod.peek(game, argv[1], argv[2:])
        return print(found if found is not None else f"No saved data for {argv[1]} at that path.")
    if part == "items":
        inventory, ago = game_mod.tsm_inventory(game)
        if not inventory:
            sys.exit("TradeSkillMaster has no saved item counts.")
        for who, parts in inventory.items():
            for kind in ("bags", "bank", "mail"):
                if parts.get(kind):
                    print(f"{who} {kind}: " + ", ".join(f"{count} x item {item}" for item, count in parts[kind].items()))
            if "money" in parts:
                print(f"{who} gold: {game_mod.money(parts['money'])}")
        return print("TradeSkillMaster: " + _saved_note(ago))
    if part == "professions-plan":
        name = game_mod.current_character(game)
        plans, ago = game_mod.profession_plans(game, name, game_mod.current_realm(game))
        if not plans:
            sys.exit(f"Profession Planner has no saved plan for {name or 'this character'}. Open the profession "
                     "window in the game so it plans a route, then /reload.")
        for plan in plans:
            print(f"{plan['profession']}: {plan['skill']}, planned to {plan['target']}.")
            if plan["steps"]:
                print("Next crafts: " + "; ".join(f"{recipe} {low} to {high}" if low is not None and high else
                                                  str(recipe) for recipe, low, high in plan["steps"]) + ".")
            print("Still to buy: " + (", ".join(f"{count} x {item} (you hold {need - count} of {need})"
                                                for item, count, need in plan["buy"]) or "nothing") + ".")
            if plan["craft"]:
                print("Craft on the way: " + ", ".join(f"{count} x {item}" for item, count in plan["craft"]) + ".")
        return print("Profession Planner: " + _saved_note(ago))
    char, ago = _rook_char(game)
    if not char:
        sys.exit("The Rook WoW add-on has no saved data yet. wowhelp-setup get rookwow installs it; "
                 "then /reload once in the game.")
    note = _saved_note(ago)
    if part == "gear":
        for row in lua.as_list(char.get("gear")):
            ilvl = f", item level {row['ilvl']}" if row.get("ilvl") else ""
            print(f"{row.get('slot')}: {row.get('name') or 'an item'} [{row.get('id')}]{ilvl}")
    elif part in ("bags", "bank", "mail"):
        block = {"items": char.get("bags")} if part == "bags" else char.get(part) or {}
        if block.get("seen"):
            note = f"Seen at the last {part} visit, {game_mod.age(time.time() - block['seen'])}."
        if block.get("gold"):
            print(f"Gold attached: {game_mod.money(block['gold'])}")
        print("\n".join(_lines(block.get("items"), f"No {part} saved.")))
    elif part == "professions":
        for row in lua.as_list(char.get("professions")):
            print(f"{row.get('name')}: {row.get('rank')} of {row.get('cap')}")
    elif part == "hearth":
        hearth = char.get("hearth") or {}
        ready = hearth.get("ready")
        when = ("ready" if not ready or ready <= time.time() else f"ready in {round((ready - time.time()) / 60)} min")
        print(f"Hearthstone: {hearth.get('place', 'unknown')}, {when if hearth.get('inBags') else 'not in bags'}.")
    elif part == "flights":
        for continent, names in (char.get("flights") or {}).items():
            print(f"{continent}: " + ", ".join(map(str, lua.as_list(names))))
    elif part == "find" and len(argv) > 1:
        words = " ".join(argv[1:]).lower()
        rows = []
        data_all, _ = game_mod.rookwow(game)
        for who, record in ((data_all or {}).get("chars") or {}).items():
            for where in ("bags", "bank", "mail"):
                block = record.get(where) if where == "bags" else (record.get(where) or {}).get("items")
                for entry in lua.as_list(block):
                    if isinstance(entry, dict) and words in str(entry.get("name", "")).lower():
                        rows.append(f"{who} {where}: {entry.get('count', 1)} x {entry.get('name')}")
        print("\n".join(rows) or f"No saved item matches {words}.")
    else:
        sys.exit("Usage: relay.py wowhelp-data gear|bags|bank|mail|professions|professions-plan|hearth|flights|items|seen|find WORDS|peek ADDON [KEY...]")
    print(note)


def combat(argv):
    game = game_mod.find_game()
    if game and (path := logs.newest(game / "Logs", "WoWCombatLog")) and logs.in_combat(path):
        return print("In combat.")
    print("Not in combat.")
    sys.exit(1)


def _plain(command):
    """The command, with a missing, locked or broken file ending in one plain sentence instead of a traceback."""
    def run(argv):
        try:
            return command(argv)
        except OSError as error:
            name = Path(error.filename).name if error.filename else "a game file"
            sys.exit(f"I could not read {name}: {(error.strerror or str(error)).lower()}.")
        except lua.LuaError as error:
            sys.exit(f"I could not read that add-on's saved data: {error}.")
    return run


COMMANDS = {name: _plain(command) for name, command in (
    ("wowhelp-setup", setup), ("wowhelp-death", death), ("wowhelp-loot", loot), ("wowhelp-quest", quest),
    ("wowhelp-data", data), ("wowhelp-combat", combat), ("wowhelp-note", note),
    ("wowhelp-price", price), ("wowhelp-upgrades", upgrades), ("wowhelp-prefs", prefs))}
