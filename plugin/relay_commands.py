"""Rook WoW Helper's relay.py commands. Each prints plain lines short enough to speak from, in one call."""
import argparse
from datetime import datetime, timedelta
import importlib.util
from pathlib import Path
import re
import shutil
import sys
import time

HELP = """relay.py wowhelp-setup [get NAME [ZIP] | update]  List add-ons, install one, or update ForeverLink.
relay.py wowhelp-death      The player's last death from the combat log: the killing blow and the hits before.
relay.py wowhelp-loot [MINUTES]  Loot, money and XP from ForeverLink or the chat log, with prices
                    from TradeSkillMaster's public price file first and Auctionator after.
relay.py wowhelp-lookup npc|quest|item|object QUERY [--faction A|H] [--zone ZONE]
relay.py wowhelp-quest      The quest log, the latest Questie entries, and the saved map pins.
relay.py wowhelp-data PART  gear, bags, bank, mail, professions, professions-plan, hearth, flights, items,
                    status, location, stats, talents, buffs, reputation, lockouts, seen, find, or peek.
relay.py wowhelp-note FIELD VALUE [FIELD VALUE...]  Keep what Rook read on the game's screen, such as level 24 or
                    zone Westfall, for the character played. name NAME picks another character.
relay.py wowhelp-note add CHARACTER KIND TEXT | recall CHARACTER | forget CHARACTER TEXT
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


lua, logs = _load("rwh_lua"), _load("rwh_logs")
flk, game_mod = _load("rwh_foreverlink"), _load("rwh_game")
notes_mod, questiedb = _load("rwh_notes"), _load("rwh_questiedb")
NO_GAME = ("I could not find WoW: Forever on this computer. Set ROOK_WOW_DIR to its _forever_ folder, "
           "the one that holds Interface and WTF.")


def _game():
    game = game_mod.find_game()
    if not game:
        sys.exit(NO_GAME)
    return game


def _saved_note(ago):
    return f"The game last saved this {game_mod.age(ago)}. It saves at logout and at /reload."


def _capture_note(character, section=None):
    capture = character.get("captures", {}).get(section, character)
    return f"{capture['source']}, captured {game_mod.age(capture['age'])}."


def setup(argv):
    game = _game()
    if argv == ["update"]:
        argv = ["get", "foreverlink"]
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
        sys.exit("Usage: relay.py wowhelp-setup [get NAME [ZIP] | update]")
    found = game_mod.scan(game)
    have = [spec["label"] for key, spec in game_mod.ADDONS.items() if found[key]]
    print(f"WoW: Forever is at {game}.")
    print("Wired in: " + (", ".join(have) if have else "none of the add-ons I read") + ".")
    folder = flk.directory()
    version = flk.version(game / "Interface/AddOns/ForeverLink")
    print(f"ForeverLink by Joe (hubeiqiao). Add-on: {version or 'missing'}.")
    print(f"ForeverLink checkout: {folder} ({'present' if (folder / '.git').exists() else 'missing'}).")
    node = shutil.which("node")
    print("ForeverLink MCP: " + ("ready" if node and flk.mcp_path(folder) else
                               "Node.js is missing" if not node else "run wowhelp-setup get foreverlink") + ".")
    if capture := flk.live_character(game, folder):
        print("Latest capture: " + _capture_note(capture))
    else:
        print("ForeverLink has no character capture yet.")
    for key in game_mod.RECOMMENDED:
        spec = game_mod.ADDONS[key]
        if not found[key]:
            how = ("I can install it from Joe's GitHub repository" if key == "foreverlink" else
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
    events = logs.chat_events(path, since=datetime.now() - timedelta(minutes=minutes)) if path else []
    names = {"loot": ("loot", "count"), "moneyLoot": ("money", "copper"), "xp": ("xp", "xp"), "xpGain": ("xp", "xp")}
    live = []
    for event in flk.live_state(game)["events"]:
        mapped = names.get(event["kind"])
        if mapped and event["at"] >= time.time() - minutes * 60:
            kind, field = mapped
            value = event.get(field)
            if type(value) is int and value > 0 and (kind != "loot" or event.get("name") or event.get("id")):
                live.append({**event, "kind": kind, "when": datetime.fromtimestamp(event["at"]),
                             "name": event.get("name") or f"Item {event.get('id')}", "id": event.get("id")})
    latest_chat = {kind: max((event["when"] for event in events if event["kind"] == kind), default=datetime.min)
                   for kind in ("loot", "money", "xp")}
    live = [event for event in live if event["when"] > latest_chat[event["kind"]]]
    if not path and not live:
        sys.exit("The chat log is off. Type /chatlog in the game, and it records until the game closes. "
                 "The Rook WoW add-on turns it on at each login.")
    events.extend(live)
    if not events:
        return print(f"Nothing looted or earned in the last {minutes} minutes of the chat log.")
    items = {}
    for event in events:
        if event["kind"] == "loot":
            row = items.setdefault(event["name"], {"id": event["id"], "count": 0})
            row["count"] += event["count"]
            if type(event.get("vendor")) is int and event["vendor"] > 0:
                row["vendor"] = event["vendor"]
    total = lambda kind, field: sum(event[field] for event in events if event["kind"] == kind)
    print(f"In the last {minutes} minutes:")
    if live:
        print("ForeverLink live adds recent events from General.log.")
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
            vendor_price = vendor.get(row["id"]) or row.get("vendor")
            if vendor_price:
                line += f"; vendor {game_mod.money(vendor_price)} each"
            if not row["id"]:
                line += "; no item ID in the log, so no price"
            elif row["id"] not in tsm and not prices.get(row["id"]) and not vendor_price:
                line += "; neither TradeSkillMaster nor Auctionator has a price"
            if SUFFIX.search(name) and (row["id"] in tsm or prices.get(row["id"])):
                line += ". The auction price covers any suffix. Check the suffix in the game"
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
    action = argv[0] if argv else ""
    if action in ("add", "recall", "forget"):
        if len(argv) < 2 or not argv[1].strip():
            sys.exit("Name the character whose notebook you want to use.")
        name = argv[1].strip()
        if action == "recall" and len(argv) == 2:
            rows = notes_mod.notebook(name)
            return print("\n".join(f"{row['kind'].title()}: {row['text']}" for row in rows) or f"No notes for {name}.")
        if action == "add" and len(argv) >= 4 and argv[2].lower() in notes_mod.KINDS and " ".join(argv[3:]).strip():
            notes_mod.notebook(name, add=(argv[2].lower(), " ".join(argv[3:]).strip()))
            return print(f"Saved a {argv[2].lower()} for {name}.")
        if action == "forget" and len(argv) >= 3 and " ".join(argv[2:]).strip():
            removed = notes_mod.notebook(name, forget=" ".join(argv[2:]).strip())
            return print(f"Removed {removed} matching notes for {name}." if removed else f"No matching note for {name}.")
        sys.exit("Use wowhelp-note add CHARACTER goal|reminder|tip|note TEXT, recall CHARACTER, or forget CHARACTER TEXT.")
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


def _rook_char(game, live=None):
    data, ago = game_mod.rookwow(game)
    if not data:
        return None, None
    chars = data.get("chars") or {}
    if live:
        keys = _named(chars, live["name"], live["realm"] or "") if live.get("name") else []
        return (chars[keys[0]], ago) if keys else (None, None)
    return chars.get(data.get("current")), ago


def lookup(argv):
    parser = argparse.ArgumentParser(prog="relay.py wowhelp-lookup")
    parser.add_argument("kind", choices=("npc", "quest", "item", "object"))
    parser.add_argument("query", nargs="+")
    parser.add_argument("--faction", type=str.upper, choices=("A", "H"))
    parser.add_argument("--zone")
    args = parser.parse_args(argv)
    query = " ".join(args.query).strip()
    if not query:
        parser.error("Enter a name or ID.")
    try:
        found = questiedb.lookup(questiedb.database(_game(), args.faction), args.kind, query, args.faction, args.zone)
        print("\n".join(found) or f"No {args.kind} matches {query}.")
    except questiedb.QuestieError as error:
        sys.exit(str(error))


def quest(argv):
    if argv:
        sys.exit("Usage: relay.py wowhelp-quest")
    game = _game()
    live = flk.live_character(game)
    name = (live or {}).get("name") or game_mod.current_character(game)
    char, ago = _rook_char(game, live)
    if live and "quests" in live["captures"]:
        print(f"Quest log ({len(live['quests'])}):")
        for entry in live["quests"]:
            goals = []
            for objective in entry.get("objectives") or []:
                text = objective.get("objectiveText") or objective.get("type")
                have, need = objective.get("have"), objective.get("need")
                if text:
                    counts = f" ({have}/{need})" if have is not None and need and f"{have}/{need}" not in text else ""
                    goals.append(text + counts)
            status = " Ready to turn in." if entry.get("readyForTurnIn") or entry.get("complete") else ""
            status = " Failed." if entry.get("failed") else status
            title = entry.get("title") or entry.get("id")
            details = "; ".join(goals) or entry.get("objectiveSummary")
            print(f"- {title} (level {entry.get('level', '?')})." + (f" {details}." if details else "") + status)
        print("Quest log: " + _capture_note(live, "quests"))
    elif char:
        quests = lua.as_list(char.get("quests"))
        print(f"Quest log ({len(quests)}):")
        for entry in quests:
            goals = "; ".join(str(goal) for goal in lua.as_list(entry.get("goals")))
            way = entry.get("way")
            where = (f", next stop map {way.get('map')} at {way.get('x')}, {way.get('y')}"
                     if isinstance(way, dict) else "")
            done = ", ready to turn in" if entry.get("done") else ""
            print(f"- {entry.get('title')} (level {entry.get('level')}){': ' + goals if goals else ''}{done}{where}")
        print("Quest log: " + _saved_note(ago))
    if name:
        realm = (live or {}).get("realm") or ""
        journey, done, qago = game_mod.questie_journey(game, name, realm=realm)
        if qago is not None:
            print(f"Questie, {name}: {done} quests completed.")
        elif live and live.get("questie_completed"):
            print(f"Questie, {name}: {len(live['questie_completed'])} quests completed in the companion snapshot.")
        if journey:
            print("Latest Questie entries:")
            for entry in journey:
                when = datetime.fromtimestamp(entry.get("Timestamp", 0)).strftime("%b %-d %H:%M")
                what = (f"level {entry.get('NewLevel')}" if entry.get("Event") == "Level"
                        else f"quest {entry.get('Quest')} {str(entry.get('SubType', '')).lower()}")
                print(f"- {when}: {what}")
            print("Questie: " + _saved_note(qago))
        pins = game_mod.tomtom_waypoints(game, name, realm=realm)
        for map_id, x, y, title in pins:
            print(f"TomTom pin: {title or 'waypoint'} ({x}, {y}, map {map_id}).")
        if not pins and char:
            for pin in lua.as_list(char.get("pins")):
                print(f"Rook WoW pin: {pin.get('label') or 'pin'} at {pin.get('x')}, {pin.get('y')} on map {pin.get('map')}.")
    if not char and not (live and "quests" in live["captures"]):
        print("The quest log is missing. Enable ForeverLink in the game and type /reload.")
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
GEAR_SLOTS = flk.SLOTS
UPGRADE_SLOTS = ("head", "neck", "shoulder", "back", "chest", "wrist", "hands", "waist", "legs", "feet", "finger",
                 "trinket", "mainhand", "offhand", "ranged")
UPGRADE_SOURCES = ("quest", "drop", "crafted", "boe", "vendor")


_named = game_mod.character_keys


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


TALENT_TREES = {
    "DRUID": ("Balance", "Feral", "Restoration"), "HUNTER": ("Beast Mastery", "Marksmanship", "Survival"),
    "MAGE": ("Arcane", "Fire", "Frost"), "PALADIN": ("Holy", "Protection", "Retribution"),
    "PRIEST": ("Discipline", "Holy", "Shadow"), "ROGUE": ("Assassination", "Combat", "Subtlety"),
    "SHAMAN": ("Elemental", "Enhancement", "Restoration"), "WARLOCK": ("Affliction", "Demonology", "Destruction"),
    "WARRIOR": ("Arms", "Fury", "Protection"),
}


def _talent_trees(char, group):
    labels = TALENT_TREES.get(str(char.get("class")).upper(), ())
    return [(row.get("name") or (labels[i] if i < len(labels) else None), row)
            for i, row in enumerate(group.get("trees") or []) if isinstance(row, dict)]


def _live_spec(char):
    if char.get("spec"):
        label = char["spec"]
    else:
        talents = char.get("talents") or {}
        active = next((row for row in talents.get("groups") or [] if row.get("group") == talents.get("active")), {})
        trees = sorted(_talent_trees(char, active), key=lambda entry: entry[1].get("points", 0), reverse=True)
        if not trees or trees[0][1].get("points", 0) <= (trees[1][1].get("points", 0) if len(trees) > 1 else 0):
            return None
        label = trees[0][0]
    return re.sub(r"[^a-z0-9]+", "", label.casefold()) if isinstance(label, str) else None


def upgrades(argv):
    args, override = _upgrade_args(argv)
    game = _game()
    live = flk.live_character(game)
    if live:
        legacy, legacy_age = _rook_char(game, live)
        char = {**(legacy or {}), **{key: value for key, value in live.items() if value is not None}}
        ago = live["age"]
        name, realm = live["name"] or "this character", live.get("realm") or ""
    else:
        data, ago = game_mod.rookwow(game)
        current = (data or {}).get("current")
        char = (data or {}).get("chars", {}).get(current)
        name, _, realm = str(current or "").partition("-")
        legacy, legacy_age = char, ago
    if not char:
        sys.exit("I need this character's class, level and gear. Enable ForeverLink in the game and type /reload.")
    if not char.get("class") or type(char.get("level")) is not int:
        sys.exit("I have no class or level for this character yet. Type /reload in the game and ask again.")
    seen_name, seen = notes_mod.latest_seen()
    seen = seen if seen_name and _named([seen_name], name) else {}
    level, race = char.get("level"), char.get("race")
    profile_age = live.get("captures", {}).get("player", {}).get("age", ago) if live else ago
    if "level" in seen and seen["level"][0].isascii() and seen["level"][0].isdigit() and seen["level"][1] > time.time() - profile_age:
        level = int(seen["level"][0])  # The screen is newer than the save.
    told_keys = _named(notes_mod.prefs_names(), name)
    told = notes_mod.prefs(told_keys[0]) if told_keys else {}  # What the player said wins over the add-on's own choice.
    race = told.get("race") or race
    if not race and "race" in seen:
        race = seen["race"][0]
    if not race:
        sys.exit("I don't know this character's race. Tell me the race or use wowhelp-note race NAME.")
    live_gear = live and "equip" in live["captures"]
    gear = live["equip"] if live_gear else lua.as_list(char.get("gear"))
    worn = {GEAR_SLOTS.index(row["slot"]) + 1: {"id": row["id"], "name": row.get("name") or None}
            for row in gear if row.get("slot") in GEAR_SLOTS and row.get("id")}
    for index, item in override.items():
        worn.pop(index, None)
        if item:
            worn[index] = {"id": item}
    owned = {}
    old = legacy or {}
    bags = live["bags"] if live and "bags" in live["captures"] else lua.as_list(old.get("bags"))
    bank = live["bank"] if live and "bank" in live["captures"] else lua.as_list((old.get("bank") or {}).get("items"))
    for row in [*bags, *bank, *worn.values()]:
        if isinstance(row, dict) and isinstance(row.get("id"), int):
            owned[row["id"]] = owned.get(row["id"], 0) + (row.get("count") or 1)
    values, _ = game_mod.read(game, "ForeverLevelingBiS", ["ForeverLevelingBiSDB"])
    table = lambda value: value if isinstance(value, dict) else {}  # A damaged part reads as empty.
    flb = dict(table(values.get("ForeverLevelingBiSDB")))
    chars = table(flb.pop("chars", None))
    keys = _named(chars, name, realm)
    mine = {key: value for key, value in table(chars[keys[0]] if keys else None).items() if key != "sim"}
    if spec := told.get("spec") or (_live_spec(live) if live else None):
        mine["spec"] = spec
    questie, _ = game_mod.read(game, "Questie", ["QuestieConfig"])
    questie = table(table(questie.get("QuestieConfig")).get("char"))
    done = [quest for key in _named(questie, name, realm)[:1] for quest in table(table(questie[key]).get("complete"))
            if isinstance(quest, int)]
    if live:
        done = set(done) | {quest for quest in live.get("questie_completed", []) if type(quest) is int}
    professions = live["professions"] if live and "skills" in live["captures"] else lua.as_list(old.get("professions"))
    request = {"name": name, "class": char.get("class"), "level": level, "race": race, "equipped": worn,
               "professions": [{"name": row.get("name"), "rank": row.get("rank")}
                               for row in professions if isinstance(row, dict)],
               "completed": {quest: True for quest in done}, "owned": owned, "db": flb, "char": mine,
               "slots": args.slot, "sources": args.source, "ahead": max(0, args.ahead), "limit": UPGRADES_SHOWN,
               "setup": told.get("setup"), "faction": live.get("faction") if live else None}
    try:
        ranked = game_mod.flb_rank(game, request)
    except game_mod.FlbError as error:
        sys.exit(str(error))

    print(f"Upgrades for {name}, a level {level} {ranked['race']} {ranked['class']}, by Forever Leveling BiS's "
          f"scores for {ranked['specLabel']} with a {ranked['setupLabel'].lower()}. Gain is in its score points.")
    if not mine.get("spec"):  # The add-on saves a spec only when it is not the class's first.
        print(f"Forever Leveling BiS scores {name} for {ranked['specLabel']}, its default. If that is wrong, tell me "
              "the spec, or pick it in its window, then /reload.")
    if live_gear:
        gear_note = _capture_note(live, "equip")
    elif live and legacy:
        gear_note = _saved_note(legacy_age)
    elif live:
        gear_note = "ForeverLink has no equipment capture yet. Gains count from empty slots."
    else:
        gear_note = _saved_note(ago)
    print("Gear: " + gear_note + (" From the screen: " + ", ".join(GEAR_SLOTS[index - 1] for index in override)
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
    entries = entries if isinstance(entries, list) else lua.as_list(entries)
    rows = [f"{entry.get('count', 1)} x {entry.get('name') or 'item'} [{entry.get('id')}]"
            if isinstance(entry, dict) else str(entry) for entry in entries]
    return rows or [empty]


LIVE_PARTS = {"gear": "equip", "bags": "bags", "bank": "bank", "mail": "mail", "professions": "skills",
              "stats": "stats", "talents": "talents", "buffs": "auras", "reputation": "rep", "lockouts": "lockouts",
              "status": "player", "location": "pos"}


def _live_data(part, char):
    section = LIVE_PARTS[part]
    if part in ("status", "location"):
        pos = char["pos"]
        where = ", ".join(dict.fromkeys(str(value) for value in (char.get("zone"), char.get("subzone")) if value))
        if pos["x"] is not None and pos["y"] is not None:
            where = f"{pos['map'] or where or 'Unknown map'} at {pos['x']}, {pos['y']}"
        money = game_mod.money(char["money"]) if char["money"] is not None else "unknown gold"
        print(f"{char['name'] or 'Current character'}, level {char['level'] or '?'} "
              f"{(char['class'] or 'unknown class').title()}, {money}. {where or 'Unknown location'}.")
        if "pos" in char["captures"] and part == "status":
            print("Position: " + _capture_note(char, "pos"))
    elif part == "gear":
        for row in char["equip"]:
            details = []
            if row["ilvl"]:
                details.append(f"item level {row['ilvl']}")
            if row["enchant"]:
                details.append(f"enchant {row['enchant']}")
            if isinstance(row["durability"], dict):
                details.append(f"durability {row['durability'].get('current')}/{row['durability'].get('max')}")
            print(f"{row['slot']}: {row['name'] or 'item'} [{row['id']}]" +
                  (", " + ", ".join(details) if details else ""))
        if not char["equip"]:
            print("No equipment was captured.")
    elif part in ("bags", "bank", "mail"):
        if char.get(part + "_gold"):
            print(f"Gold attached: {game_mod.money(char[part + '_gold'])}.")
        print("\n".join(_lines(char[part], f"No items in the {part} capture.")))
    elif part == "professions":
        for row in char[part]:
            print(f"{row.get('name')}: {row.get('rank')} of {row.get('max', row.get('cap', '?'))}.")
    elif part == "stats":
        def stat_lines(values, prefix=""):
            for key, value in values.items():
                label = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", key)
                if isinstance(value, dict):
                    stat_lines(value, prefix + label + " ")
                elif isinstance(value, (int, float)):
                    print(f"{(prefix + label).capitalize()}: {value:g}.")
        stat_lines(char[part])
    elif part == "talents":
        talents = char[part]
        for group in talents.get("groups") or []:
            active = " (active)" if group.get("group") == talents.get("active") else ""
            print(f"Talent group {group.get('group')}{active}.")
            for tree, row in _talent_trees(char, group):
                entries = ", ".join(f"{entry.get('name')} {entry.get('rank')}" for entry in row.get("talents") or [])
                print(f"{tree or 'Talent tree'}: {row.get('points', 0)} points." + (f" {entries}." if entries else ""))
        if talents.get("unspent") is not None:
            print(f"Unspent points: {talents['unspent']}.")
    else:
        rows = char["auras"] if part == "buffs" else char[part]
        for row in rows:
            detail = ""
            if part == "buffs" and row.get("remainingSeconds") is not None:
                detail = f", {row['remainingSeconds']} seconds left at capture"
            elif part == "reputation":
                detail = f", {row.get('label') or row.get('standing', 'unknown standing')}, {row.get('value', '?')} points"
            elif part == "lockouts":
                detail = f", {row.get('killed', '?')} of {row.get('bosses', '?')} bosses, reset in {row.get('resetIn', '?')} seconds at capture"
            print(f"{row.get('name') or 'Unknown'}{detail}.")
        if not rows:
            print(f"No {part} in the capture.")
    print(_capture_note(char, section))


def _find_items(game, live, words):
    rows = []
    if live:
        for where in ("bags", "bank", "mail"):
            for entry in live[where]:
                name = entry.get("name") or f"item {entry['id']}"
                if words in name.casefold() or words == str(entry["id"]):
                    rows.append(f"{live['name'] or 'Current character'} {where}: {entry['count']} x {name}. "
                                + _capture_note(live, where))
    data_all, _ = game_mod.rookwow(game)
    for who, record in ((data_all or {}).get("chars") or {}).items():
        same = bool(live and live["name"] and _named([who], live["name"], live["realm"] or ""))
        for where in ("bags", "bank", "mail"):
            if same and where in live["captures"]:
                continue
            block = record.get(where) if where == "bags" else (record.get(where) or {}).get("items")
            for entry in lua.as_list(block):
                if isinstance(entry, dict) and words in str(entry.get("name", "")).casefold():
                    rows.append(f"{who} {where}: {entry.get('count', 1)} x {entry.get('name')}")
    print("\n".join(rows) or f"No captured item matches {words}.")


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
    live = flk.live_character(game)
    if part == "find" and len(argv) > 1:
        return _find_items(game, live, " ".join(argv[1:]).casefold())
    if part in LIVE_PARTS and live:
        if part in ("status", "location") or LIVE_PARTS[part] in live["captures"]:
            return _live_data(part, live)
    if part in ("status", "location", "stats", "talents", "buffs", "reputation", "lockouts"):
        sys.exit(f"ForeverLink has no {part} capture. Enable the add-on and type /reload in the game.")
    char, ago = _rook_char(game, live)
    if not char:
        sys.exit(f"I have no {part or 'character'} data. Enable ForeverLink and type /reload in the game.")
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
    else:
        sys.exit("Usage: relay.py wowhelp-data " + "|".join(LIVE_PARTS) +
                 "|professions-plan|hearth|flights|items|seen|find WORDS|peek ADDON [KEY...]")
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
    ("wowhelp-price", price), ("wowhelp-upgrades", upgrades), ("wowhelp-prefs", prefs), ("wowhelp-lookup", lookup))}
