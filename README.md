# Rook WoW Helper

A plugin for [Rook](https://github.com/topmass/rook), the desktop voice assistant, that helps you play WoW: Forever.

Ask Rook things like "what killed me", "is this loot worth anything" or "where's my next quest".

## What it reads

Rook WoW Helper reads what the game shows you or writes to disk itself, plus one public price file:

- **The game window.** Rook already sees a screenshot of the focused window when you ask.
- **Add-on saved data.** It reads data from Questie, TomTom, TradeSkillMaster, Auctionator and Profession Planner. It can also look into any other add-on's saved data. The game writes this data at logout and at `/reload`.
- **Forever Leveling BiS.** It runs your own install of it to rank gear upgrades. See [Gear upgrades](#gear-upgrades).
- **The combat log.** It reads deaths and zone changes. The game writes it about every 5 minutes.
- **The chat log.** It keeps loot, money, XP, reputation, skill-ups and finished quests. It drops everything players say, including whispers. The game writes it only at logout, or after about 48 KB of chat.
- **TradeSkillMaster's public price file.** It prices your loot. See [Prices](#prices).

## How fresh the data is

Add-on saved data is only as fresh as your last `/reload` or logout. That covers bags, gear, bank, mail, quests, professions, profession plans and flight paths. Every command says how old its data is. If you ask about something the game has not saved yet, Rook asks you to type `/reload` and ask again.

The game's own logs are not live:

- Deaths and zone changes come from the combat log within about 5 minutes. The game writes it in batches about that often.
- Loot, money, XP and quests come from the chat log after logout, or in late batches. The game holds the chat log in memory until about 48 KB of chat builds up. A `/reload` does not write it.
- Level-ups come from the Rook WoW add-on's saved data at the next `/reload` or logout. The chat log leaves out the game's level-up line, and the combat log has none (tested on WoW: Forever). Rook can also read the level from the screenshot it gets with each request.

The game writes the chat log only after about 48 KB of chat or at logout, and an add-on cannot make it write sooner (tested on WoW: Forever).

The game forgets `/combatlog` and `/chatlog` when it closes. The Rook WoW add-on turns both on at each login, so you type them only once, if ever. `/rw logs off` stops that, and `/rw logs on` brings it back.

`wowhelp-setup` shows each log's size and when the game last wrote it.

Between saves, Rook notes what it reads on the game's screen during your own requests, such as your level and zone, with `wowhelp-note`. `wowhelp-data seen` shows those notes and their age. They stay in the plugin's folder under Rook's state folder.

## Recommended add-ons

Setup recommends these, most useful first:

1. **TradeSkillMaster.** Rook prices loot from TSM's public price file, with or without the add-on. The add-on adds item counts for the bags, bank and mail of every character. On Linux the add-on alone shows no prices in the game: that needs TSM's Desktop App, which TSM does not support on Linux.
2. **Auctionator**, for prices when TSM has none.
3. **Forever Leveling BiS**, for gear upgrades and where to get them.
4. **Questie**, for quests and map pins in the game. Rook reads its quest history.
5. **TomTom**, **Bagnon** and **Syndicator**, for TomTom's saved waypoints and every character's items. Map pins need no add-on but Rook WoW: Rook gives `/rw way`.
6. **Profession Planner**, for the cheapest way to level a profession. Rook reads its saved plan: your skill and target, the next crafts, and what is still to buy.
7. The bundled **Rook WoW** add-on, for your quest log, gear and professions.

Rook names at most three at a time. After setup, it may suggest a first project together: level a profession with Profession Planner.

## Prices

`wowhelp-loot` and `wowhelp-price` price each item from TradeSkillMaster first and Auctionator after. Each line names its source. Rook follows TSM's terms for the public file:

- Each answer with a TSM price says "Pricing data from TradeSkillMaster".
- Rook asks at most once an hour, with a conditional request, so it downloads the file only after TSM updates it. Once the copy's prices are over 3 hours old, it asks every 15 minutes, and an answer from an older copy says how old it is.
- It keeps a copy in `$XDG_CACHE_HOME/rook-wow-helper` and uses that copy when the network fails. A request waits at most 5 seconds.
- The request names only the plugin, as `Rook-WoW-Helper/0.1`.

Rook works out the file from your character's realm, and the region from the game's `Config.wtf`, or `us`. WoW: Forever gives add-ons no realm name, so Rook reads it from your own name in the combat log, such as `Name-PvP-US`. For WoW: Forever, the realm `PvP` with Auctionator's house `PvP Horde` gives `https://public-data.tradeskillmaster.com/forever/us/realm/pvp-horde/items.csv`. Only that file has been checked. The names of TSM's files for other houses, such as PvE, are not known. When TSM has no file, or the check fails, Auctionator answers and Rook says why. Three settings change this:

- `ROOK_WOW_TSM_REALM` and `ROOK_WOW_TSM_REGION` set the realm and region, such as `pvp-horde` and `us`.
- `ROOK_WOW_TSM_URL` sets the whole address, with `{region}` and `{realm}` in it. Set it to `off` to turn TSM off.

The chat log reader knows only the English client's lines. With the game in another language, such as German, it misses loot, money, XP and quests, and the setup says so. The combat log names its events the same way in every language, so "what killed me" still works.

It never sends keys, clicks or chat to the game. It never reads game memory and never automates play. The optional Rook WoW add-on uses only the normal add-on API and has no combat code.

## Gear upgrades

`wowhelp-upgrades` ranks gear upgrades for each slot, for the character you played last. It uses your own install of Forever Leveling BiS: its item data, its stat weights and its scores, for the spec and weapon setup you picked in it. Each upgrade names the quest, dungeon boss, craft or vendor, and BoE items get an auction house price from TradeSkillMaster first and Auctionator after. For an item with random suffixes, the price is the cheapest of any suffix, so check the suffix in the game.

- It needs Forever Leveling BiS installed in the game, and LuaJIT or Lua 5.1 on your computer to run it.
- Nothing from Forever Leveling BiS ships with this helper. The helper runs the copy you installed, on your own computer.
- Your gear, class, level and race come from the Rook WoW add-on's save, and your completed quests from Questie.

## Install

Install Rook first. Then run:

```sh
git clone https://github.com/topmass/rook-wow-helper
cd rook-wow-helper
./install.sh
```

Restart Rook, then say "set up the WoW helper". Rook checks which add-ons and logs you have, and asks before it gets any add-on. It downloads add-ons only from their official pages.

If Rook is not in its default place, set `ROOK_RELAY` to the path of its `desktop/relay.py`.

Rook fills in its own path in the plugin's skill at each start, so the plugin keeps working if Rook moves. An older Rook cannot do this. For it, the installer writes the full path to `relay.py`, so run `./install.sh` again after you move that Rook.

To remove the helper, run `./install.sh --uninstall`.

## Holding updates in a fight

A Rook build with plugin hold support waits to give routine updates while you are in a fight. An older Rook ignores this and runs the rest of the plugin as normal.

## Live events

A Rook build with plugin event support speaks up on its own when you enter a capital city or reach a new level. It reads zones from the combat log, and level-ups from the Rook WoW add-on's saved data. It never reads what players say:

- **A capital city**, such as Orgrimmar or Stormwind City, gets one short tip for the visit, such as mail, the auction house, a trainer or the bank, and a line on quests to hand in there. Other zone changes never wake Rook, so questing is not interrupted. Rook keeps a small notebook of the tips it gave each character, so a tip never repeats.
- **A level-up** gets one line, after the next `/reload` or logout.
- **A death** never wakes Rook: the log comes minutes late, and you know already. Ask "what killed me" and Rook reads it.

Fights get no running commentary. The combat log comes in batches about 5 minutes apart, so each event says how long ago it happened, such as "3 minutes ago". Rook drops an event it could not speak within 30 seconds of reading it, such as through a call. An event more than 10 minutes old when read is never told, such as one from before Rook started. A city is told only when a batch ends in it, and a city you left less than 10 minutes ago is not told again.

An older Rook ignores this. Its plugin check names the new field, and the rest of the plugin runs as normal.

## Licence

MIT. See [LICENSE](LICENSE).
