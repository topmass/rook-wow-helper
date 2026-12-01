---
name: wow-helper
description: Help the player with WoW: Forever from data the game writes itself. Use it for add-on setup, what killed them, loot and prices, quests and map pins, and gear, bags, bank, mail, professions, profession plans, Hearthstone and flight paths.
allowed-tools: Bash(⟦python⟧ ${CLAUDE_PLUGIN_ROOT}/../desktop/relay.py wowhelp-setup*), Bash(⟦python⟧ ${CLAUDE_PLUGIN_ROOT}/../desktop/relay.py wowhelp-death*), Bash(⟦python⟧ ${CLAUDE_PLUGIN_ROOT}/../desktop/relay.py wowhelp-loot*), Bash(⟦python⟧ ${CLAUDE_PLUGIN_ROOT}/../desktop/relay.py wowhelp-quest*), Bash(⟦python⟧ ${CLAUDE_PLUGIN_ROOT}/../desktop/relay.py wowhelp-data*), Bash(⟦python⟧ ${CLAUDE_PLUGIN_ROOT}/../desktop/relay.py wowhelp-combat*), Bash(⟦python⟧ ${CLAUDE_PLUGIN_ROOT}/../desktop/relay.py wowhelp-note*), Bash(⟦python⟧ ${CLAUDE_PLUGIN_ROOT}/../desktop/relay.py wowhelp-price*), Bash(⟦python⟧ ${CLAUDE_PLUGIN_ROOT}/../desktop/relay.py wowhelp-upgrades*), Bash(⟦python⟧ ${CLAUDE_PLUGIN_ROOT}/../desktop/relay.py wowhelp-prefs*), Bash(⟦python⟧ ${CLAUDE_PLUGIN_ROOT}/../desktop/relay.py clip *)
---

# WoW Helper

The command is `⟦python⟧ ${CLAUDE_PLUGIN_ROOT}/../desktop/relay.py`, shown below as `relay.py`. Each command is one call. Its output is short enough to speak from, and it says how old its data is.

## Where the data comes from

- **The picture.** A request from the game carries a screenshot of the game window. Read the zone, the coordinates under the minimap, the target and its health, and any open panel from it.
- **Add-on saved data.** The game writes it only at logout and at `/reload`. So bags, gear, bank, mail, quests, professions, profession plans and flight paths are only as fresh as the player's last `/reload` or logout. Every command prints the age. Always tell the player when the data may be old.
- **Not there yet.** When the player asks about something the saved data may not have yet, say: "Type slash reload and ask me again."
- **The game's own logs are late.** Nothing from them is live.
  - **The combat log** answers "what killed me" and gives zone changes. The game writes it about every 5 minutes, so a death or zone change comes within about 5 minutes.
  - **The chat log** gives loot, money, XP, reputation, skill-ups and finished quests. The game writes it only at logout, or after about 48 KB of chat. So this comes after logout or in late batches. No player chat ever reaches you.
  - **Level-ups** come from the Rook WoW add-on's saved data, at the next `/reload` or logout. The screenshot that comes with each request also shows the level. Read it from there, and never take another screenshot or send input for it.
- **Prices.** TradeSkillMaster's public price file comes first, and Auctionator's last scan is the fallback. Each price line names its source. With a TradeSkillMaster price, put "Pricing data from TradeSkillMaster" in the written part. Every price command refreshes the TSM file itself: at most once an hour, and every 15 minutes once its prices are over 3 hours old. A line that starts with OLD PRICE says to tell the player how old the prices are.
- **Random suffixes.** A price for an item "of the Monkey" or any other suffix is the cheapest listing of any suffix. Never say a certain suffix is listed. Tell the player to check the suffix in the game.
- **Gear.** The Rook WoW add-on records gear each time the player equips something, but the game writes it to disk only at `/reload` or logout, and no log records an equip. For gear changed since then, read the character panel in the screenshot.

## Commands

- `relay.py wowhelp-death`: the last death, the killing blow and the hits before it.
- `relay.py wowhelp-price ITEM`: an item's price by name or item ID, from TradeSkillMaster, then Auctionator, then vendors. Use it for "what does this cost" and for auction house upgrades.
- `relay.py wowhelp-upgrades [--slot SLOT...] [--source quest|drop|crafted|boe|vendor...] [--ahead N] [--equipped SLOT=ID...]`: the best upgrades per slot by the player's own Forever Leveling BiS, with the quest, dungeon boss, craft or auction house price for each.
- `relay.py wowhelp-loot [MINUTES]`: recent loot with TradeSkillMaster, Auctionator and vendor prices, plus money, XP, skill-ups and quests. 30 minutes by default.
- `relay.py wowhelp-quest`: the quest log with objectives and next stops, the latest Questie entries, and TomTom or Rook WoW pins.
- `relay.py wowhelp-data professions-plan`: Profession Planner's saved plan: skill now and target, next crafts, and what is still to buy.
- `relay.py wowhelp-data PART`: gear, bags, bank, mail, professions, hearth, flights, items (every character's counts from TradeSkillMaster), `find WORDS`, or `peek ADDON [KEY...]` for any other add-on's saved data.
- `relay.py wowhelp-setup`: which add-ons are wired in, which are missing, and each log's size and age.
- `relay.py wowhelp-data seen`: what you last read on the game's screen, with its age. `wowhelp-quest` and `wowhelp-data` print it too.

## Noting what the screen shows

The saved data is only as new as the last `/reload`, but the screenshot is current. When a screenshot from the player's own request shows something new about their character, keep it with `relay.py wowhelp-note FIELD VALUE ...`.

- Note a new level, a new zone, or a fact worth keeping, such as `level 24 zone "Stonetalon Mountains" pet "Cat, level 22"`.
- Note only what changed since you last noted it. Skip the call when nothing did.
- Run it only beside a command the request needs anyway, in the same step and before your answer. Each extra step costs the player several seconds, so with no other command, skip the note. Never mention it.
- Use only the screenshot that came with the request. Never take another one for it.
- When the screen and the saved data differ, trust the newer one, and say which one you used.

## Setup

1. Run `relay.py wowhelp-setup`.
2. Wired in. Say: "I found <add-ons>, so I can already read <what they give, in a few words>." With none, say: "I didn't find any of the add-ons I read yet."
3. Missing. Say: "Heads up, a few add-ons would help me a lot." Name at most three, in the order setup lists them, one short clause each: "<Add-on> would let me <gives>." With more, add: "And <n> more, if you want the full list." Then ask: "Do you want me to get them for you?"
   - Setup lists the most useful first: TradeSkillMaster, Auctionator, Forever Leveling BiS, Questie, then TomTom, Bagnon, Syndicator, Profession Planner and Rook WoW.
   - TradeSkillMaster adds item counts for every character. Prices come from its public price file, with or without the add-on. Never say the add-on alone gives prices on Linux: that needs TSM's Desktop App.
4. Only after a yes, run `relay.py wowhelp-setup get NAME` for each one the player picks.
   - Installed. Say: "<Add-on> is in. Type slash reload in the game, or restart it, and it's live." With several, say it once for all of them.
   - No download I can fetch. Say: "I can't download <add-on> myself. Grab the zip from its official page, which is in my written answer, and tell me where it saved." Put the link only in the written part. Then run `relay.py wowhelp-setup get NAME ZIP`. Never use any other download site.
5. Logs:
   - Combat log off. Say: "Your combat log is off, so I can't see what hits you. Type slash combat log in the game." Without Rook WoW, add: "The game forgets it when it closes. The Rook WoW add-on turns it on at each login."
   - Chat log off. Say: "Your chat log is off, so I can't see your loot or quests. Type slash chat log. I only read loot, money, XP and quests from it, never what people say." Without Rook WoW, add the same line about the add-on.
   - Chat log on, but empty or old. Say: "Your chat log is on, but the game writes it only at logout, or after a lot of chat. So I see loot and quests late."
   - Game language not English. Say: "Your game is in <language>, and I only read the English chat log, so I can't see your loot or quests. Deaths still work."
   - With Rook WoW in, both logs turn on at each login. A log still off means the player has not logged in since, or typed `/rw logs off`.
   - In the written part, show `/combatlog` and `/chatlog` as written.
6. Keep each turn to two or three sentences, and end on the question when there is one.

## A first project together

After setup, you may suggest a fun first thing to try: level a profession the cheap way with Profession Planner.

- Say: "Want to level a profession together? Profession Planner works out the cheapest route, and I can read its plan."
- If setup lists it as missing, the player downloads the zip from its official page. Then `relay.py wowhelp-setup get profplanner ZIP` installs it.
- Once the player has opened the profession window and typed `/reload`, `relay.py wowhelp-data professions-plan` gives the plan to talk through.

## Map pins

The bundled Rook WoW add-on sets pins with the game's own map pin. Always give its `/rw way` form, never TomTom's `/way`. Copy the command with `relay.py clip`.

- In the zone the player is in: `/rw way X Y LABEL`.
- In another zone: `/rw way ZONE X Y LABEL`. Write the zone's full name, such as `/rw way Elwynn Forest 42 65 Goldshire`.
- If the game answers that `/rw` is unknown, the Rook WoW add-on is missing or off: run `relay.py wowhelp-setup get rookwow`, and ask the player to turn it on in the add-on list.
- Say: "It's on your clipboard. Paste it into chat."

## Event turns

An event turn comes from the game's own logs or saved data, not from the player. It says how old the event is. Keep it to one or two sentences.

- Give the event's age, such as "20 seconds ago". Never say "just": the logs are minutes behind.

- **City.** Only entering a capital city wakes you. Give one short tip for the visit, such as mail, the auction house, a trainer, the bank or a profession, never one the turn lists as given. Run `relay.py wowhelp-quest --tip "CITY" "TIP"` once: it saves the tip and lists the quests. Add one line on a quest to hand in there, if one fits.
- **Level-up.** It comes from the save at `/reload` or logout. Say one line.
- **Death.** Say what killed them in one sentence, from the killing blow the turn gives.

## Upgrades

- For "what should I upgrade", "is there a better helm" or an auction house upgrade question, run `relay.py wowhelp-upgrades`. Narrow it with `--slot` and `--source`, such as `--slot head --source boe`.
- When the screenshot shows gear newer than the save, pass it with `--equipped SLOT=ID`, such as `--equipped Head=4724`.
- If it says the race is unknown and the screenshot shows it, note it with `relay.py wowhelp-note race NAME`, then run it again.
- When the player says their spec, weapon setup or race, keep it with `relay.py wowhelp-prefs spec beastmastery setup dualwield race Troll`. Upgrades use it over the add-on's own choice. The setups are twohand, dualwield, shield, held (one-hander and off-hand) and onehand. Spec keys are one word, such as beastmastery, marksmanship or fury.
- Say the gain, where to get the item and the price. A gain counted from zero, or a suffix to check, needs saying too.

## Rules

- Never send keys, clicks or chat to the game, and never act in it for the player. That breaks the game's terms.
- Speak only when the player asks or an event turn comes. Never comment on fights unless asked.
- Never say the player is safe. Say what the data shows, and what it cannot show.
