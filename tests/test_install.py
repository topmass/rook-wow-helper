"""install.sh end to end, in scratch folders: install, Rook's own plugin list and check, every command through
Rook's relay.py, then uninstall and show nothing is left. ROOK_CHECKOUT names the Rook checkout to test against."""
from datetime import datetime, timezone
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_RookWoW import ADDON, STUB  # noqa: E402
from test_rwh_game import make_game  # noqa: E402

ROOK = Path(os.environ.get("ROOK_CHECKOUT", Path.home() / "Code/rook"))
RELAY = ROOK / "desktop/relay.py"
PYTHON = "/usr/bin/python" if os.path.exists("/usr/bin/python") else sys.executable


@unittest.skipUnless(RELAY.is_file(), "needs a Rook checkout")
class Install(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="rwh-install-"))
        self.env = {"PATH": "/usr/bin:/bin", "HOME": str(self.base / "home"), "LANG": "C.UTF-8",
                    "XDG_RUNTIME_DIR": str(self.base / "run"), "ROOK_RELAY": str(RELAY), "ROOK_WOW_TSM_URL": "off",
                    **{f"XDG_{name}_HOME": str(self.base / name.lower()) for name in ("CONFIG", "STATE", "DATA", "CACHE")}}
        (self.base / "run").mkdir(mode=0o700)
        (self.base / "home").mkdir()
        game = make_game(self.base / "wine")
        lua = shutil.which("lua5.1") or shutil.which("luajit")
        saved = subprocess.run([lua, "-", str(ADDON)], input=STUB, capture_output=True, text=True, timeout=30).stdout
        (game / "WTF/Account/ACCOUNT1/SavedVariables/RookWoW.lua").write_text(saved)
        (game / "WTF/Config.wtf").write_text('SET gxWindow "1"\nSET textLocale "deDE"\n')
        self.env["ROOK_WOW_DIR"] = str(game)

    def tearDown(self):
        shutil.rmtree(self.base)

    def run_in(self, *args):
        done = subprocess.run(list(args), env=self.env, capture_output=True, text=True, timeout=120)
        return done.returncode, done.stdout + done.stderr

    def relay(self, *args):
        return self.run_in(PYTHON, str(RELAY), *args)

    def test_install_use_uninstall(self):
        config = self.base / "config/rook"
        code, out = self.run_in("sh", str(HERE.parent / "install.sh"))
        self.assertEqual(code, 0, out)
        self.assertIn("The rook-wow-helper plugin is on.", out)
        code, listing = self.relay("plugin", "list")
        print("\n$ relay.py plugin list\n" + listing)
        self.assertIn("rook-wow-helper: on, turned on in settings.", listing)
        code, check = self.relay("plugin", "check")
        print("$ relay.py plugin check\n" + check)
        self.assertEqual(code, 0, check)
        self.assertIn("Every plugin checks out.", check)
        # A Rook that renders user plugin skills fills in the path at each start; for an older one install.sh wrote it.
        code, skill = self.run_in(PYTHON, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import harness; "
                                  "print(*(p.joinpath('wow-helper/SKILL.md').read_text() for p in harness.plugin_user_skills()))",
                                  str(ROOK / "desktop"))
        self.assertEqual(code, 0, skill)
        renders = "_rendered_skills" in (ROOK / "desktop/harness.py").read_text()
        relay = f"{PYTHON} {ROOK}/plugin/../desktop/relay.py" if renders else f"{PYTHON} {RELAY}"
        self.assertIn(f"Bash({relay} wowhelp-death*)", skill)
        self.assertNotIn("⟦", skill)
        self.assertNotIn("${CLAUDE_PLUGIN_ROOT}", skill)
        code, out = self.run_in("sh", str(HERE.parent / "install.sh"))  # A second install changes nothing.
        self.assertEqual(code, 0, out)
        fragment = (config / "plugins/rook-wow-helper/prompts/skills.md").read_text()
        self.assertLessEqual(len(fragment), 600)
        self.assertTrue(fragment.endswith("\n\n"))
        self.assertIn("relay.py wowhelp-death", self.relay("--help")[1])
        outputs = {}
        for args in (["wowhelp-setup"], ["wowhelp-death"], ["wowhelp-loot", "100000000"], ["wowhelp-quest"],
                     ["wowhelp-data", "gear"], ["wowhelp-data", "bank"], ["wowhelp-data", "items"],
                     ["wowhelp-data", "find", "linen"], ["wowhelp-data", "peek", "TomTom"], ["wowhelp-combat"]):
            code, out = self.relay(*args)
            outputs[" ".join(args)] = (code, out)
            print(f"$ relay.py {' '.join(args)}  (exit {code})\n{out}")
        self.assertIn("Wired in: TradeSkillMaster, Auctionator, Questie, TomTom.", outputs["wowhelp-setup"][1])
        self.assertIn("Game language: deDE. The chat log reader knows only the English", outputs["wowhelp-setup"][1])
        self.assertIn("Killing blow: Defias Thug, melee, 140 damage, 37 past zero.", outputs["wowhelp-death"][1])
        # No network here: TSM is off, so Auctionator answers. test_relay_commands checks TSM against a stand-in.
        self.assertIn("3 x Linen Cloth; Auctionator PvP Horde 23c each (scan Nov 26)", outputs["wowhelp-loot 100000000"][1])
        self.assertIn("TradeSkillMaster: it is turned off, so prices are from Auctionator.",
                      outputs["wowhelp-loot 100000000"][1])
        self.assertNotIn("Bravo", outputs["wowhelp-loot 100000000"][1])
        self.assertIn('Wanted: "Hogger" (level 11): Huge Gnoll Claw: 0/1, next stop map 1429 at 25.5, 75',
                      outputs["wowhelp-quest"][1])
        self.assertIn("Head: Wolfshead Helm [6070], item level 20", outputs["wowhelp-data gear"][1])
        self.assertIn("Echo Five-Realm One bags: 12 x Linen Cloth", outputs["wowhelp-data find linen"][1])
        self.assertEqual(outputs["wowhelp-combat"], (1, "Not in combat.\n"))
        # The event command runs through Rook's relay.py for as long as it is kept, and prints each event at once.
        events = subprocess.Popen([PYTHON, str(RELAY), "wowhelp-events"], env=self.env, stdout=subprocess.PIPE,
                                  text=True)
        time.sleep(2)
        with open(Path(self.env["ROOK_WOW_DIR"], "Logs/WoWCombatLog.txt"), "a") as out:
            out.write(datetime.now(timezone.utc).strftime("%m/%d/%Y %H:%M:%S.0000") + '  ZONE_CHANGE,1,"Stormwind City",0\n')
        time.sleep(2)
        events.terminate()
        line, _ = events.communicate(timeout=10)
        self.assertEqual(events.returncode, 0)
        self.assertRegex(json.loads(line)["text"], r"^The player entered Stormwind City \d+ seconds? ago\. ")
        code, out = self.relay("wowhelp-quest", "--tip", "Stormwind City", "Sell the Linen Cloth.")
        self.assertIn("Quest log", out)
        self.assertTrue((self.base / "state/rook/plugins/rook-wow-helper/tips.json").is_file())
        log = Path(self.env["ROOK_WOW_DIR"], "Logs/WoWCombatLog.txt")
        log.chmod(0)  # A locked log gives one plain sentence.
        self.assertEqual(self.relay("wowhelp-death"), (1, "I could not read WoWCombatLog.txt: permission denied.\n"))
        log.chmod(0o600)
        # Uninstall: the folder and its settings entry go, and Rook lists no such plugin.
        code, out = self.run_in("sh", str(HERE.parent / "install.sh"), "--uninstall")
        self.assertEqual(code, 0, out)
        self.assertFalse((config / "plugins/rook-wow-helper").exists())
        settings = json.loads((config / "settings.json").read_text())
        self.assertNotIn("rook-wow-helper", settings.get("plugins", {}))
        self.env["ROOK_RELAY"] = str(self.base / "no-rook/relay.py")  # A second uninstall needs no Rook either.
        self.assertEqual(self.run_in("sh", str(HERE.parent / "install.sh"), "--uninstall"), (0, out))
        self.env["ROOK_RELAY"] = str(RELAY)
        self.assertNotIn("rook-wow-helper", self.relay("plugin", "list")[1])
        self.assertNotEqual(self.relay("wowhelp-death")[0], 0)
        self.assertEqual(self.run_in(PYTHON, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import harness; "
                                     "print(harness.plugin_user_skills())", str(ROOK / "desktop")), (0, "()\n"))
        left = sorted(str(path.relative_to(self.base)) for path in self.base.rglob("*")
                      if "wow" in path.name.lower() and "wine" not in path.parts)
        print("$ leftovers named *wow* outside the scratch game:", left)
        self.assertEqual(left, [])


if __name__ == "__main__":
    unittest.main()
