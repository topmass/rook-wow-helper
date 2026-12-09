# Rook WoW Helper

An optional [Rook](https://github.com/topmass/rook) plugin for **WoW: Forever**, powered by **[ForeverLink](https://github.com/hubeiqiao/foreverlink)**.

Ask Rook about your character, quests, gear upgrades, loot values, auction prices, combat deaths, professions, or where to find an NPC or item. Everything comes from data the game writes itself, with no keystrokes sent and no game memory read.

> **Credit:** **[ForeverLink](https://github.com/hubeiqiao/foreverlink)** (MIT) was created by **Joe ([hubeiqiao](https://github.com/hubeiqiao))**. It provides the live in-game add-on, companion, and local MCP server that power this plugin. Rook WoW Helper connects directly to Joe's upstream repository so you get ForeverLink updates cleanly while adding Rook's voice commands, Forever Leveling BiS gear scoring, TradeSkillMaster/Auctionator pricing, QuestieDB lookups, combat-log death recaps, and per-character notes.

---

## Quick Start

### Requirements

- [Rook](https://github.com/topmass/rook) installed and running
- **WoW: Forever** installed
- **Node.js 22.12+** and **npm** (for ForeverLink's 8 live MCP tools; Rook's relay commands also work directly from game logs and saved files)

### 1. Install the Rook plugin

```sh
git clone https://github.com/topmass/rook-wow-helper.git
cd rook-wow-helper
./install.sh
```

`./install.sh` copies the plugin into `~/.config/rook/plugins/rook-wow-helper` and enables it in Rook. Restart Rook once it finishes.

### 2. Install ForeverLink from Joe's repo

Either **ask Rook by voice** (*"install ForeverLink"* or *"check my WoW add-ons"*), or run:

```sh
python3 ~/.local/share/rook/live/desktop/relay.py wowhelp-setup get foreverlink
```

This clones [hubeiqiao/foreverlink](https://github.com/hubeiqiao/foreverlink) locally, configures it in `local` mode (preserving any existing keys), and installs the `ForeverLink` add-on into your WoW: Forever `Interface/AddOns` folder.

### 3. Reload WoW and restart Rook

1. Type `/reload` in WoW: Forever (and open your bank once so ForeverLink captures your bank items).
2. Restart Rook so it connects to ForeverLink's local MCP server.

You are ready to play.

---

## Updating

- **Update ForeverLink** (pulls Joe's latest add-on, companion, and MCP server): ask Rook *"update ForeverLink"* or run:
  ```sh
  python3 ~/.local/share/rook/live/desktop/relay.py wowhelp-setup update
  ```
  Then restart Rook and type `/reload` in WoW.
- **Update Rook WoW Helper:** pull this repo and re-run `./install.sh`, then restart Rook.

---

## Recommended Add-ons

Ask Rook *"check my WoW add-ons"* (or run `relay.py wowhelp-setup`) any time to see what is installed and what is missing.

| Add-on | Role | Notes |
| --- | --- | --- |
| **[ForeverLink](https://github.com/hubeiqiao/foreverlink)** *(by Joe / hubeiqiao)* | **Core live state** | Installed automatically by `wowhelp-setup get foreverlink`. Streams quests, gear, enchants, stats, talents, buffs, bags, bank, readiness, combat, professions, and coordinates through the game's own logs with no `/reload` or pixel strip. |
| **Forever Leveling BiS** | Gear upgrade scoring | Powers `wowhelp-upgrades` to rank upgrades against your character's class, spec, level, and equipped gear from ForeverLink. |
| **Auctionator** | Local AH scans | Augments TradeSkillMaster's public price file in `wowhelp-price` and `wowhelp-loot`. |
| **Questie** + **[QuestieDB](https://github.com/Questie/QuestieDB/releases)** | Quest history & offline DB | Questie tracks completed quests; QuestieDB (with LuaJIT or Lua 5.1) powers offline `wowhelp-lookup` queries for NPCs, quests, items, and world objects. |
| **TomTom** | Map pins | Rook copies `/way` commands to your clipboard for you to paste into game chat. |

---

## What You Can Ask Rook

| Ask Rook | How it answers |
| --- | --- |
| *"Where am I and what am I wearing?"* | ForeverLink's live character and equipment tools (`character`, `equipment`), with log and SavedVariables fallback. |
| *"Which quests can I turn in?"* | ForeverLink's live quest journal (`journal`) plus Questie's saved completion history. |
| *"What should I upgrade next?"* | `wowhelp-upgrades` combines your live ForeverLink character/gear with your installed Forever Leveling BiS data. |
| *"What did I just loot, and what is it worth?"* | `wowhelp-loot` and `wowhelp-price` check TradeSkillMaster's public price file, Auctionator scans, and vendor prices. Mention random suffixes (for example *"of the Bear"*) since public quotes cover the base item. |
| *"Where is that NPC, quest, herb, or item?"* | `wowhelp-lookup` queries your installed QuestieDB offline. |
| *"What just killed me?"* | `wowhelp-death` reads WoW's combat log (type `/combatlog` in WoW if it is not enabled). |
| *"Remember that I'm saving for my mount."* | `wowhelp-note` keeps a local per-character notebook (`add`, `recall`, `forget`). |

ForeverLink exposes eight local MCP tools to Rook: `character`, `journal`, `equipment`, `economy`, `activity`, `readiness`, `combat`, and `professions`.

---

## How It Works and Safety

- **Read-only on game files:** Rook WoW Helper only reads logs and add-on SavedVariables that WoW writes to disk. It never injects code, reads game memory, or sends keystrokes or clicks.
- **You stay in control:** You handle all gameplay and paste any `/way` pin yourself.
- **Legacy add-on support:** Existing Rook WoW saves still supply general mail, Hearthstone details, and flight paths. If you want the legacy add-on explicitly (for its `/rw way` command), run `relay.py wowhelp-setup get rookwow`.

---

## Configuration

| Environment variable | Purpose |
| --- | --- |
| `ROOK_WOW_DIR` | Path to your WoW: Forever `_forever_` folder if auto-detection does not find it. |
| `ROOK_FOREVERLINK_DIR` or `FOREVERLINK_DIR` | Point at an existing ForeverLink checkout (defaults to `$XDG_DATA_HOME/rook/foreverlink`). |
| `ROOK_RELAY` | Path to Rook's `relay.py` if Rook is installed outside `~/.local/share/rook/live`. |

---

## Uninstall

```sh
./install.sh --uninstall
```

Restart Rook afterwards. Your ForeverLink checkout, in-game add-ons, and local character notebooks stay untouched on disk.
