import base64
import gzip
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin"))
import rwh_foreverlink as flk

PLAYER = {"name": "Echo", "realm": "Realm One", "class": "HUNTER", "race": "Troll", "faction": "Horde",
          "level": 24, "zone": "Westfall", "subzone": "Moonbrook", "xp": 35, "xpMax": 100, "money": 123}


def frame(seq, kind, at, body, session="live", part_size=None, compress=None):
    raw = json.dumps(body, ensure_ascii=False).encode()
    if compress:
        raw = b"z:" + base64.b64encode(compress(raw))
    size = part_size or len(raw)
    chunks = [raw[i:i + size] for i in range(0, len(raw), size)]
    return b"".join(f"Console FLK1 {session} {seq} {kind} {i}/{len(chunks)} {at} ".encode() + chunk + b"\r\n"
                    for i, chunk in enumerate(chunks, 1))


class ForeverLink(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.game = self.root / "game"
        self.folder = self.root / "foreverlink"
        self.folder.mkdir()
        self.log = self.game / "Logs/General.log"
        self.log.parent.mkdir(parents=True)
        self.now = int(time.time())

    def test_directory_and_config_update(self):
        with patch.dict(os.environ, {"ROOK_FOREVERLINK_DIR": str(self.folder),
                                     "FOREVERLINK_DIR": str(self.root), "XDG_DATA_HOME": str(self.root)}):
            self.assertEqual(flk.directory(), self.folder)
        config = self.folder / flk.CONFIG
        config.write_text('{"mode":"cloud", "other":{"keep":true}}')
        config.chmod(0o644)
        self.assertEqual(flk.ensure_config(self.folder, self.game), config)
        self.assertEqual(json.loads(config.read_text()), {
            "mode": "cloud", "other": {"keep": True}, "wow_dir": str(self.game),
        })
        self.assertEqual(stat.S_IMODE(config.stat().st_mode), 0o600)
        config.write_text("{damaged")
        with self.assertRaises(flk.ForeverLinkError):
            flk.ensure_config(self.folder, self.game)
        self.assertEqual(config.read_text(), "{damaged")

    def test_direct_log_chunks_compression_and_xp(self):
        t = self.now
        self.log.write_bytes(b"x" * flk.LOG_TAIL + b"\n" +
                             frame(1, "player", t - 3, {**PLAYER, "name": "Other"}, session="older") +
                             frame(1, "player", t - 2, PLAYER, part_size=31) +
                             frame(2, "pos", t - 1, {"map": "Westfall", "x": 23, "y": 42}, compress=gzip.compress) +
                             frame(3, "equip", t - 1, {"items": [[1, 6070, {"name": "Helm", "enchant": 3,
                                                                         "cur": 6, "max": 9}]]}, compress=zlib.compress) +
                             frame(4, "bags", t - 1, {"items": [[7, 5]], "money": 200}) +
                             frame(5, "loot", t, {"id": 7, "name": "Linen Cloth", "count": 2, "vendor": 3}) +
                             frame(6, "moneyLoot", t, {"copper": 17}) +
                             frame(7, "player", t, {**PLAYER, "xp": 75}) +
                             frame(8, "bank", t, {"items": [[13, 1]]}, part_size=8).splitlines(keepends=True)[0] +
                             frame(9, "mail", t, {"items": [[20, 1]]}).rstrip())
        state = flk.live_state(self.game, self.folder)
        char = state["character"]
        self.assertEqual((char["source"], char["name"]), ("ForeverLink live", "Echo"))
        self.assertLess(char["age"], 5)
        self.assertEqual(char["pos"], {"map": "Westfall", "x": 23, "y": 42})
        self.assertEqual(char["equip"][0], {"slot": "Head", "slot_id": 1, "id": 6070, "name": "Helm",
                                           "enchant": 3, "ilvl": None, "durability": {"current": 6, "max": 9}})
        self.assertEqual(char["bags"][0]["name"], "Linen Cloth")
        self.assertNotIn("bank", char["captures"])
        self.assertNotIn("mail", char["captures"])
        self.assertEqual([(e["kind"], e.get("xp")) for e in state["events"]],
                         [("loot", None), ("moneyLoot", None), ("xp", 40)])

    def test_companion_and_saved_fallbacks_keep_owners_separate(self):
        save = self.game / "WTF/Account/ONE/SavedVariables/ForeverLink.lua"
        save.parent.mkdir(parents=True)
        body = json.dumps(json.dumps(PLAYER))
        save.write_text(f'ForeverLinkDB = {{ last = {{ player = {{ body = {body}, t = {self.now - 90},'
                        ' owner = "Echo-Realm One" }, bank = { owner = "Other-Realm One",'
                        ' body = "{\\"items\\": [[3,1]]}" } } }')
        saved = flk.live_character(self.game, self.folder)
        self.assertEqual((saved["name"], saved["source"], saved["bank"]), ("Echo", "ForeverLink saved", []))
        (self.folder / flk.CONFIG).write_text('{"state_dir":"capture"}')
        state = self.folder / "capture"
        state.mkdir()
        (state / "latest.json").write_text(json.dumps({
            "characters": [{"id": "other", "name": "Different", "realm": "Realm Two", "job": "MAGE",
                            "bags": {"0": [{"id": 3, "count": 9}]}}],
            "auctionItems": {"itemNames": {"3": "Cloth"}},
        }))
        (state / "live-state.json").write_text(json.dumps({
            "currentCharacter": "other", "characters": {"other": {"sections": {"player": {
                "eventTime": self.now, "data": {"level": 30}}, "stats": {"data": {"armor": 100}}}}},
        }))
        result = flk.live_character(self.game, self.folder)
        self.assertEqual((result["source"], result["name"], result["stats"]), ("ForeverLink companion", "Different", {"armor": 100}))
        self.assertEqual(result["bags"][0]["name"], "Cloth")
        self.assertIsNone(result["race"])

    def test_install_update_and_refuse_dirty_checkout(self):
        upstream = self.root / "upstream"
        upstream.mkdir()
        addon = upstream / "addon/ForeverLink"
        addon.mkdir(parents=True)
        toc = addon / "ForeverLink.toc"

        def git(*args):
            return subprocess.run(["git", "-C", str(upstream), *args], check=True, capture_output=True)

        git("init")
        git("config", "user.name", "Fixture")
        git("config", "user.email", "fixture@users.noreply.github.com")
        (upstream / ".gitignore").write_text("forever.config.json\n.forever-state/\n")
        toc.write_text("## Version: 1.0\n")
        git("add", ".")
        git("commit", "-m", "Add fixture")
        with patch.dict(os.environ, {"ROOK_FOREVERLINK_REPO": upstream.as_uri()}):
            self.assertIn("ForeverLink 1.0", flk.install_or_update(self.game, self.folder, run_npm=False, seed=False))
        installed = self.game / "Interface/AddOns/ForeverLink"
        (installed / "old.lua").touch()
        toc.write_text("## Version: 1.1\n")
        git("add", ".")
        git("commit", "-m", "Update fixture")
        self.assertIn("ForeverLink 1.1", flk.install_or_update(self.game, self.folder, run_npm=False, seed=False))
        self.assertEqual(flk.version(installed), "1.1")
        self.assertFalse((installed / "old.lua").exists())
        self.assertEqual(json.loads((self.folder / flk.CONFIG).read_text())["mode"], "local")
        (self.folder / "local-change").touch()
        with self.assertRaisesRegex(flk.ForeverLinkError, "local changes"):
            flk.install_or_update(self.game, self.folder, run_npm=False, seed=False)
        self.assertEqual(flk.version(installed), "1.1")
