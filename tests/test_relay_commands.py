"""wowhelp-loot prices: TradeSkillMaster first from a local stand-in server, with its credit, and Auctionator after."""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "plugin"))
from test_rwh_game import StandIn, local_only, tsm_game  # noqa: E402
import relay_commands  # noqa: E402

CREDIT = "Pricing data from TradeSkillMaster, updated "


class Loot(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(tempfile.mkdtemp(prefix="rwh-loot-"))
        self.server = StandIn()
        game = tsm_game(self.scratch)
        self.env = mock.patch.dict(os.environ, {"ROOK_WOW_DIR": str(game), "ROOK_WOW_TSM_URL": self.server.pattern(),
                                                "XDG_CACHE_HOME": str(self.scratch / "cache")})
        self.env.start()
        for name in ("ROOK_WOW_TSM_REALM", "ROOK_WOW_TSM_REGION"):
            os.environ.pop(name, None)
        self.net = mock.patch("socket.create_connection", local_only)
        self.net.start()

    def tearDown(self):
        self.net.stop()
        self.env.stop()
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.scratch)

    def loot(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            relay_commands.COMMANDS["wowhelp-loot"](["100000000"])
        return out.getvalue()

    def test_tsm_first_with_credit_then_auctionator(self):
        out = self.loot()
        self.assertIn("3 x Linen Cloth; TradeSkillMaster market value 30c each, lowest buyout 25c each\n", out)
        self.assertIn("1 x Silk Cloth; Auctionator PvP Horde ", out)  # TSM has no price for it.
        self.assertIn(CREDIT, out)
        self.assertNotIn("TradeSkillMaster: ", out)
        self.assertTrue((self.scratch / "cache/rook-wow-helper/tsm-us-pvp-horde.csv").is_file())

    def test_auctionator_when_tsm_fails(self):
        self.server.status = 404
        out = self.loot()
        self.assertIn("3 x Linen Cloth; Auctionator PvP Horde 23c each (scan Nov 26)", out)
        self.assertIn("TradeSkillMaster: it has no price file for us/pvp-horde, so prices are from Auctionator.", out)
        self.assertNotIn(CREDIT, out)

    def test_auctionator_when_the_download_is_damaged(self):
        for body in (b"itemId,minBuyout,marketValue\n2589,25,3", b"", b"itemId,minBuyout,marketValue\n2589,25\n"):
            self.server.etag, self.server.body = f'"{len(self.server.requests)}"', body
            shutil.rmtree(self.scratch / "cache", ignore_errors=True)  # No copy on disk, and the check is due.
            out = self.loot()
            self.assertIn("3 x Linen Cloth; Auctionator PvP Horde 23c each (scan Nov 26)", out)
            self.assertIn("TradeSkillMaster: the check failed (", out)
            self.assertNotIn(CREDIT, out)
            self.assertFalse((self.scratch / "cache/rook-wow-helper/tsm-us-pvp-horde.csv").exists())


if __name__ == "__main__":
    unittest.main()
