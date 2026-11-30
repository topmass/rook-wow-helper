# Rook WoW Helper

A plugin for [Rook](https://github.com/topmass/rook), the desktop voice assistant, that helps you play WoW: Forever.

Ask Rook things like "what killed me", "is this loot worth anything" or "where's my next quest".

## What it reads

Rook WoW Helper reads what the game shows you or writes to disk itself, plus one public price file:

- **The game window.** Rook already sees a screenshot of the focused window when you ask.
- **Add-on saved data.** It reads data from Questie, TomTom, TradeSkillMaster, Auctionator and Profession Planner. It can also look into any other add-on's saved data, such as Forever Leveling BiS. The game writes this data at logout and at `/reload`.
- **The combat log.** It reads the last part only.
- **The chat log.** It keeps loot, money, XP, reputation, skill-ups, finished quests, zone changes and level-ups. It drops everything players say, including whispers.
- **TradeSkillMaster's public price file.** It prices your loot. See [Prices](#prices).

## How fresh the data is

Add-on saved data is only as fresh as your last `/reload` or logout. That covers bags, gear, bank, mail, quests, professions, profession plans and flight paths. Every command says how old its data is. If you ask about something the game has not saved yet, Rook asks you to type `/reload` and ask again.

Deaths, loot, level-ups and zone changes come live from the game's own chat and combat logs.

## Recommended add-ons

Setup recommends these, most useful first:

1. **TradeSkillMaster.** Rook prices loot from TSM's public price file, with or without the add-on. The add-on adds item counts for the bags, bank and mail of every character. On Linux the add-on alone shows no prices in the game: that needs TSM's Desktop App, which TSM does not support on Linux.
2. **Auctionator**, for prices when TSM has none.
3. **Forever Leveling BiS**, for gear upgrade scores.
4. **Questie**, for quests and map pins in the game. Rook reads its quest history.
5. **TomTom**, **Bagnon** and **Syndicator**, for waypoints and every character's items.
6. **Profession Planner**, for the cheapest way to level a profession. Rook reads its saved plan: your skill and target, the next crafts, and what is still to buy.
7. The bundled **Rook WoW** add-on, for your quest log, gear and professions.

Rook names at most three at a time. After setup, it may suggest a first project together: level a profession with Profession Planner.

## Prices

`wowhelp-loot` prices each item from TradeSkillMaster first and Auctionator after. Each line names its source. Rook follows TSM's terms for the public file:

- Each answer with a TSM price says "Pricing data from TradeSkillMaster".
- Rook asks at most once an hour, with a conditional request, so it downloads the file only after TSM updates it.
- It keeps a copy in `$XDG_CACHE_HOME/rook-wow-helper` and uses that copy when the network fails. A request waits at most 5 seconds.
- The request names only the plugin, as `Rook-WoW-Helper/0.1`.

Rook works out the file from your character's realm, and the region from the game's `Config.wtf`, or `us`. For WoW: Forever, the realm `PvP` with Auctionator's house `PvP Horde` gives `https://public-data.tradeskillmaster.com/forever/us/realm/pvp-horde/items.csv`. Only that file has been checked. The names of TSM's files for other houses, such as PvE, are not known. When TSM has no file, or the check fails, Auctionator answers and Rook says why. Three settings change this:

- `ROOK_WOW_TSM_REALM` and `ROOK_WOW_TSM_REGION` set the realm and region, such as `pvp-horde` and `us`.
- `ROOK_WOW_TSM_URL` sets the whole address, with `{region}` and `{realm}` in it. Set it to `off` to turn TSM off.

The chat log reader knows only the English client's lines. With the game in another language, such as German, it misses loot, money, XP and quests, and the setup says so. The combat log names its events the same way in every language, so "what killed me" still works.

It never sends keys, clicks or chat to the game. It never reads game memory and never automates play. The optional Rook WoW add-on uses only the normal add-on API and has no combat code.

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

A Rook build with plugin event support speaks up on its own when you enter a new zone, reach a new level or die. It reads these only from the two logs, never from what players say:

- **A new zone** gets one gold-making tip for that zone and a line on your quests there. Rook keeps a small notebook of the tips it gave each character, so a tip never repeats.
- **A level-up** gets one line.
- **A death** gets what killed you, in one sentence.

Fights get no running commentary. Rook drops an event that waited more than 30 seconds, such as through a long fight or a call. A channel rejoin in the same zone is no zone change, and a zone you left less than 10 minutes ago is not told again.

An older Rook ignores this. Its plugin check names the new field, and the rest of the plugin runs as normal.

## Licence

MIT. See [LICENSE](LICENSE).
