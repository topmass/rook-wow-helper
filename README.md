# Rook WoW Helper

Rook WoW Helper is an optional [Rook](https://github.com/topmass/rook) plugin for WoW: Forever. It answers questions about the character you are playing using data the game writes to disk.

**Joe (hubeiqiao) built ForeverLink**, the MIT-licensed project that provides the live add-on, the companion, and the local MCP server. Rook installs ForeverLink from Joe's repository so players can receive his updates directly. [ForeverLink source, documentation, and license](https://github.com/hubeiqiao/foreverlink)

## Install

1. Run ./install.sh and restart Rook. The installer enables the plugin in your Rook settings.
2. Ask Rook to check your WoW add-ons, or run relay.py wowhelp-setup.
3. Run relay.py wowhelp-setup get foreverlink to install Joe's checkout and its add-on. Use Node.js 22.12 or newer and npm for the MCP tools.
4. Type /reload in the game and restart Rook. Visit the bank to capture your bank contents.
5. Run relay.py wowhelp-setup update when you want the latest ForeverLink changes. Restart Rook and type /reload to use the update.

Set ROOK_WOW_DIR to the game's _forever_ folder if Rook cannot find it. ForeverLink uses the checkout in $XDG_DATA_HOME/rook/foreverlink by default. ROOK_FOREVERLINK_DIR and FOREVERLINK_DIR select an existing checkout. The companion runs in local mode. Existing ForeverLink configuration keys are preserved.

## What to ask

| Question | Data source |
| --- | --- |
| Where am I and what am I wearing? | ForeverLink's live character and equipment captures, with older companion and SavedVariables captures when needed. |
| Which quests can I turn in? | ForeverLink's active objectives, plus Questie's saved completion history. |
| Where is that NPC, herb, quest or item? | wowhelp-lookup reads your installed QuestieDB. Install LuaJIT and the [Forever build of QuestieDB](https://github.com/Questie/QuestieDB/releases). |
| What should I upgrade? | wowhelp-upgrades ranks your gear against your own Forever Leveling BiS data. |
| What did I loot, and what is it worth? | wowhelp-loot uses recent ForeverLink events and the game's chat log. wowhelp-price checks TradeSkillMaster's public price file, Auctionator scans, and available vendor prices. |
| What killed me? | wowhelp-death reads the game's combat log. Type /combatlog in WoW if needed. |
| Can you remember my goals? | wowhelp-note add CHARACTER KIND TEXT keeps a local notebook. Use recall CHARACTER or forget CHARACTER TEXT to read or remove an entry. |

ForeverLink exposes eight tools to Rook. They are character, journal, equipment, economy, activity, readiness, combat and professions. The relay commands also answer questions from game-written files before the companion has refreshed. Tell Rook if an item has a random suffix. The public quote covers any suffix.

Rook can copy a TomTom /way command to the clipboard for you to paste into game chat. Legacy Rook WoW saves still supply general mail, Hearthstone details and flight paths. You can install that add-on explicitly with wowhelp-setup get rookwow for its /rw way command.

The helper reads game logs and add-on saves. You handle all gameplay and map pin entry. Rook answers when asked. The game's combat and chat logs may reach disk in batches, and saved add-on data updates at logout or /reload.

## Remove

Run ./install.sh --uninstall and restart Rook. Your ForeverLink checkout, its add-on, and your local notebooks stay on disk.
