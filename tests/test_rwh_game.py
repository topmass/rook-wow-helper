from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
import time
import shutil
import socket
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "plugin"))
import rwh_game  # noqa: E402


def make_game(root, addons=("Questie", "Auctionator", "TomTom", "TradeSkillMaster")):
    """A scratch _forever_ folder with the fixtures where the game keeps them."""
    game = Path(root) / "drive_c/Program Files (x86)/World of Warcraft/_forever_"
    for name in addons:
        (game / "Interface/AddOns" / name).mkdir(parents=True)
        (game / "Interface/AddOns" / name / f"{name}.toc").write_text("## Interface: 16001\n")
    shutil.copytree(HERE / "fixtures/SavedVariables", game / "WTF/Account/ACCOUNT1/SavedVariables")
    (game / "WTF/Account/ACCOUNT1/91/Echo-Five/SavedVariables").mkdir(parents=True)
    shutil.copytree(HERE / "fixtures/Logs", game / "Logs")
    return game


TSM_CSV = b"itemId,minBuyout,marketValue,updatedAt\n2589,25,30,2026-11-30T10:00:00Z\n"


class StandIn(ThreadingHTTPServer):
    """A local stand-in for TSM's price server. It answers 304 to its current ETag, else status with body."""

    def __init__(self):
        self.body, self.status, self.etag, self.requests = TSM_CSV, 200, '"v1"', []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                server.requests.append((self.path, dict(self.headers)))
                if server.status != 200:
                    return self.send_error(server.status)
                if self.headers.get("If-None-Match") == server.etag:
                    self.send_response(304)
                    return self.end_headers()
                self.send_response(200)
                self.send_header("ETag", server.etag)
                self.send_header("Last-Modified", "Mon, 30 Nov 2026 10:00:00 GMT")
                self.send_header("Content-Length", str(len(server.body)))
                self.end_headers()
                self.wfile.write(server.body)

            def log_message(self, *args):
                pass
        super().__init__(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def pattern(self):
        return f"http://127.0.0.1:{self.server_address[1]}/forever/{{region}}/realm/{{realm}}/items.csv"


def local_only(address, *args, **kwargs):
    """socket.create_connection for tests: the stand-in server only, never the network."""
    if address[0] not in ("127.0.0.1", "localhost"):
        raise OSError(f"tests make no network call, and {address[0]} is not local")
    return REAL_CONNECT(address, *args, **kwargs)


REAL_CONNECT = socket.create_connection


def tsm_game(root):
    """make_game, with the character on the realm PvP, as WoW: Forever names it, so TSM's realm is pvp-horde."""
    game = make_game(root)
    (game / "WTF/Account/ACCOUNT1/PvP/Echo-Five/SavedVariables").mkdir(parents=True)
    return game


def zip_bytes(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


class Game(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.mkdtemp(prefix="rwh-game-")
        self.game = make_game(self.scratch)

    def tearDown(self):
        shutil.rmtree(self.scratch)

    def test_find_game_under_a_wine_prefix(self):
        with mock.patch.dict(os.environ, {"HOME": self.scratch}), \
                mock.patch.object(rwh_game, "INSTALL_GLOBS", ("~/drive_c/Program Files*/World of Warcraft/_forever_",)):
            os.environ.pop("ROOK_WOW_DIR", None)
            self.assertEqual(rwh_game.find_game(), self.game)
        with mock.patch.dict(os.environ, {"ROOK_WOW_DIR": str(self.game)}):
            self.assertEqual(rwh_game.find_game(), self.game)

    def test_scan(self):
        found = rwh_game.scan(self.game)
        self.assertEqual({key for key, on in found.items() if on}, {"questie", "auctionator", "tomtom", "tsm"})

    def test_readers(self):
        self.assertEqual(rwh_game.current_character(self.game), "Echo Five")
        journey, done, _ = rwh_game.questie_journey(self.game, "Echo Five")
        self.assertEqual(len(journey), 8)
        self.assertEqual(done, 4)
        pins = rwh_game.tomtom_waypoints(self.game, "Delta Four")
        self.assertIn((2521, 38.7, 52.7, "Zephras Isle: 38.72, 52.69"), pins)
        inventory, _ = rwh_game.tsm_inventory(self.game)
        self.assertEqual(inventory["Echo Five"]["bags"][6948], 1)
        self.assertEqual(inventory["Delta Four"]["money"], 44789)
        prices, vendor, _, houses = rwh_game.auction_prices(self.game, [2589, 999999])
        self.assertEqual(prices[2589], [("PvP Horde", 23, "Nov 26")])
        self.assertEqual(prices[999999], [])
        self.assertEqual(houses, ["PvP Horde"])
        plans, _ = rwh_game.profession_plans(self.game, "delta four")  # Any realm when none matches.
        self.assertEqual([(plan["profession"], plan["steps"]) for plan in plans],
                         [("Tailoring", [("Other Character Wrap", None, None)])])
        self.assertEqual(rwh_game.profession_plans(self.game, "Nobody")[0], [])

    def test_profession_plans_from_a_damaged_file(self):
        (self.game / "WTF/Account/ACCOUNT1/SavedVariables/ProfPlanner.lua").write_text("""ProfPlannerDB = {
["itemNames"] = { [900001] = "", [900002] = "  ", [900004] = {} },
["needs"] = {
["Echo Five-Other"] = { ["Cooking"] = { ["skill"] = 1, ["target"] = 75, ["step"] = "Wrong Realm Stew" } },
["echo five-PVP"] = {
["Tailoring"] = { ["skill"] = true, ["target"] = 150, ["step"] = "Fallback Step", ["items"] = {
[900001] = { ["need"] = 3, ["buy"] = 5 },
[900002] = { ["need"] = true, ["buy"] = 2 },
[900003] = { ["craft"] = -4, ["buy"] = 0 },
[900004] = { ["craft"] = true, ["buy"] = 1 },
[900005] = { ["need"] = 6, ["buy"] = false },
} },
["Alchemy"] = { ["skill"] = 5, ["target"] = 75, ["step"] = "" },
["Cooking"] = { ["skill"] = 10, ["target"] = true },
},
},
["professions"] = {
["Tailoring"] = { ["frozen"] = { ["echo five-PVP"] = { ["to"] = 40, ["segments"] = {
{ ["from"] = 1, ["to"] = 20 },
{ ["recipe"] = {}, ["from"] = 20, ["to"] = 30 },
{ ["recipe"] = "Real Step", ["from"] = true, ["to"] = 40 },
} } } },
["Alchemy"] = { ["keptStep"] = { ["echo five-PVP"] = { ["recipe"] = 7, ["from"] = 1, ["to"] = 10 } } },
},
}
""")
        plans, _ = rwh_game.profession_plans(self.game, "Echo Five", "PvP")
        self.assertEqual(plans, [
            {"profession": "Tailoring", "skill": 0, "target": 150, "steps": [("Real Step", None, 40)],
             "buy": [("item 900001", 5, 5), ("item 900002", 2, 2), ("item 900004", 1, 1)], "craft": []},
            {"profession": "Alchemy", "skill": 5, "target": 75, "steps": [], "buy": [], "craft": []}])

    def test_install_from_a_zip(self):
        addons = self.game / "Interface/AddOns"
        (addons / "TomTom/old.lua").write_text("old")
        archive = Path(self.scratch) / "tomtom.zip"
        archive.write_bytes(zip_bytes({"TomTom/TomTom.toc": "## Interface: 16001\n", "TomTom/TomTom.lua": "-- new"}))
        line = rwh_game.install(self.game, "tomtom", archive, cache=Path(self.scratch) / "cache")
        self.assertIn("Installed TomTom", line)
        self.assertEqual((addons / "TomTom/TomTom.lua").read_text(), "-- new")
        backups = list((Path(self.scratch) / "cache/replaced").iterdir())
        self.assertEqual((backups[0] / "old.lua").read_text(), "old")  # The old folder is kept, never deleted.

    def test_bad_zips_are_refused(self):
        for files in ({"../evil/x.toc": ""}, {"/abs/x.toc": ""}, {"Loose.lua": ""}, {"NoToc/NoToc.lua": ""}):
            archive = Path(self.scratch) / "bad.zip"
            archive.write_bytes(zip_bytes(files))
            with self.assertRaises(ValueError, msg=files):
                rwh_game.install(self.game, "tomtom", archive, cache=Path(self.scratch) / "cache")
        self.assertFalse((Path(self.scratch) / "evil").exists())
        self.assertEqual(sorted(path.name for path in (self.game / "Interface/AddOns").iterdir()),
                         ["Auctionator", "Questie", "TomTom", "TradeSkillMaster"])

    def test_bundled_addon_and_no_download_without_github(self):
        line = rwh_game.install(self.game, "rookwow", cache=Path(self.scratch) / "cache")
        self.assertIn("Installed Rook WoW", line)
        self.assertTrue((self.game / "Interface/AddOns/RookWoW/RookWoW.toc").is_file())
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no download")):
            self.assertIn("https://www.curseforge.com/wow/addons/auctionator", rwh_game.install(self.game, "auctionator"))

    def test_github_zip_must_be_the_addons_own(self):
        answer = mock.MagicMock()
        answer.__enter__.return_value = io.BytesIO(
            b'{"tag_name": "v1", "assets": [{"name": "x.zip", "browser_download_url": "https://evil.example/x.zip"}]}')
        with mock.patch("urllib.request.urlopen", return_value=answer):
            with self.assertRaises(ValueError):
                rwh_game.install(self.game, "questie", cache=Path(self.scratch) / "cache")


class TsmPrices(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(tempfile.mkdtemp(prefix="rwh-tsm-"))
        self.game = tsm_game(self.scratch)
        self.cache = self.scratch / "cache"
        self.server = StandIn()
        self.env = mock.patch.dict(os.environ, {"ROOK_WOW_TSM_URL": self.server.pattern()})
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

    def prices(self):
        return rwh_game.tsm_prices(self.game, ["PvP Horde"], cache=self.cache)

    def test_realm_and_region_slugs(self):
        self.assertEqual(rwh_game.tsm_place(self.game, ["PvP Horde", "PvE"]), ("us", "pvp-horde"))
        (self.game / "WTF/Config.wtf").write_text('SET portal "EU"\n')
        self.assertEqual(rwh_game.tsm_place(self.game, []), ("eu", "pvp"))
        with mock.patch.dict(os.environ, {"ROOK_WOW_TSM_REALM": "PvE Alliance", "ROOK_WOW_TSM_REGION": "us"}):
            self.assertEqual(rwh_game.tsm_place(self.game, ["PvP Horde"]), ("us", "pve-alliance"))

    def test_fetch_then_cache_then_conditional_request(self):
        items, updated, why = self.prices()
        self.assertEqual((items, why), ({2589: (30, 25)}, None))
        self.assertEqual(updated, 1796032800.0)  # 2026-11-30T10:00:00Z, TSM's own update time.
        path, headers = self.server.requests[0]
        self.assertEqual(path, "/forever/us/realm/pvp-horde/items.csv")
        self.assertEqual(headers["User-Agent"], rwh_game.USER_AGENT)
        self.assertNotIn("If-None-Match", headers)
        self.assertEqual((self.cache / "tsm-us-pvp-horde.csv").read_bytes(), TSM_CSV)
        self.assertEqual(self.prices()[0], items)  # Within the hour: the copy on disk, no request.
        self.assertEqual(len(self.server.requests), 1)
        with mock.patch.multiple(rwh_game, TSM_CHECK=0, TSM_STALE_CHECK=0):
            self.assertEqual(self.prices(), (items, updated, None))  # A 304 keeps the copy.
        headers = self.server.requests[1][1]
        self.assertEqual((headers["If-None-Match"], headers["If-Modified-Since"]),
                         ('"v1"', "Mon, 30 Nov 2026 10:00:00 GMT"))

    def test_an_old_copy_is_checked_every_15_minutes(self):
        self.prices()  # The stand-in's prices are from 2026-11-30, over 3 hours old.
        meta = self.cache / "tsm-us-pvp-horde.json"
        record = json.loads(meta.read_text())
        record["checked"] -= 1000  # Past TSM_STALE_CHECK, within TSM_CHECK.
        meta.write_text(json.dumps(record))
        self.prices()
        self.assertEqual(len(self.server.requests), 2)
        record = json.loads(meta.read_text())
        record["checked"], record["updated"] = record["checked"] - 1000, time.time()  # A fresh copy waits the hour.
        meta.write_text(json.dumps(record))
        self.prices()
        self.assertEqual(len(self.server.requests), 2)

    def test_realm_from_the_combat_log(self):
        # WoW: Forever gives add-ons no realm name and names the realm folder by number, but the log names it.
        game = make_game(self.scratch / "numbered")
        self.assertEqual(rwh_game.current_realm(game), "91")
        with open(game / "Logs/WoWCombatLog.txt", "a") as log:
            log.write('11/30/2026 10:00:00.000  SWING_DAMAGE,Player-1-00000001,"Echo Five-PvP-US",0x511,0x0,'
                      'Creature-0-1-1-1-1-0000000001,"Boar",0xa48,0x0,1,0,0,0,0\n')
        self.assertEqual(rwh_game.current_realm(game), "PvP")
        self.assertEqual(rwh_game.tsm_place(game, ["PvP Horde", "PvE"])[1], "pvp-horde")
        # A two-word name keeps its own hyphen, and a line where the player is only the target counts too.
        with open(game / "Logs/WoWCombatLog.txt", "a") as log:
            log.write('11/30/2026 10:00:01.000  SWING_DAMAGE,Creature-0-1-1-1-1-0000000001,"Boar",0xa48,0x0,'
                      'Player-1-00000001,"Echo-Five-PvE-US",0x511,0x0,1,0,0,0,0\n')
        self.assertEqual(rwh_game.current_realm(game), "PvE")

    def test_an_old_record_learns_the_copys_age(self):
        self.prices()
        meta = self.cache / "tsm-us-pvp-horde.json"
        record = json.loads(meta.read_text())
        del record["updated"]  # As a record from before the age was kept.
        record["checked"] -= 1000
        meta.write_text(json.dumps(record))
        self.prices()  # The copy says its prices are old, so the 15-minute check is due.
        self.assertEqual(len(self.server.requests), 2)

    def test_failures_keep_the_copy_on_disk(self):
        self.prices()
        with mock.patch.multiple(rwh_game, TSM_CHECK=0, TSM_STALE_CHECK=0):
            self.server.status = 500
            self.assertEqual(self.prices()[::2], ({2589: (30, 25)}, "the check failed (HTTP 500)"))
            self.server.status, self.server.etag, self.server.body = 200, '"v2"', b"itemId,price\n2589,1\n"
            self.assertEqual(self.prices()[::2],  # A broken file never replaces the copy.
                             ({2589: (30, 25)}, "the check failed (the file has no marketValue column)"))
            (self.cache / "tsm-us-pvp-horde.csv").unlink()
            self.server.status = 404
            self.assertEqual(self.prices()[::2], ({}, "it has no price file for us/pvp-horde"))
        self.assertEqual(len(self.server.requests), 4)

    def test_damaged_downloads_keep_the_copy(self):
        self.prices()
        for body, why in ((TSM_CSV[:-9], "the file is empty or stops mid-line"),
                          (b"", "the file is empty or stops mid-line"),
                          (b"itemId,minBuyout,marketValue\n2589,25\n", "a row is cut short"),
                          (b"minBuyout,marketValue,itemId\n25,30\n", "the file has no prices"),  # itemId is None.
                          (b"itemId,minBuyout,marketValue\n" + b"9" * 200000 + b",1,2\n",
                           "the file is damaged (field larger than field limit (131072))")):
            self.server.etag, self.server.body = f'"{len(self.server.requests)}"', body
            with mock.patch.multiple(rwh_game, TSM_CHECK=0, TSM_STALE_CHECK=0):
                self.assertEqual(self.prices()[::2], ({2589: (30, 25)}, f"the check failed ({why})"), body)
            self.assertEqual((self.cache / "tsm-us-pvp-horde.csv").read_bytes(), TSM_CSV)
        self.assertEqual(len(self.server.requests), 6)

    def test_damaged_record_starts_over(self):
        for record in ("[]", "null", '{"checked": true}', '{"checked": "soon", "etag": ["x"], "note": 5}'):
            self.cache.mkdir(exist_ok=True)
            (self.cache / "tsm-us-pvp-horde.json").write_text(record)
            self.assertEqual(self.prices(), ({2589: (30, 25)}, 1796032800.0, None), record)
        self.assertEqual(len(self.server.requests), 4)
        self.assertEqual(sorted(path.name for path in self.cache.iterdir()),
                         ["tsm-us-pvp-horde.csv", "tsm-us-pvp-horde.json"])  # No temp file is left.

    def test_no_request_without_a_realm_or_region(self):
        for env in ({"ROOK_WOW_TSM_REALM": "---"}, {"ROOK_WOW_TSM_REGION": "!!"}):
            with mock.patch.dict(os.environ, env):
                self.assertEqual(self.prices(), ({}, None, "no realm or region found to ask for"))
        self.assertEqual(self.server.requests, [])

    def test_no_network_call(self):
        os.environ.pop("ROOK_WOW_TSM_URL")  # TSM's real address: the guard refuses it before any packet leaves.
        items, _, why = self.prices()
        self.assertEqual(items, {})
        self.assertTrue(why.startswith("the check failed (") and "is not local" in why, why)
        os.environ["ROOK_WOW_TSM_URL"] = "off"
        self.assertEqual(self.prices(), ({}, None, "it is turned off"))
        self.assertEqual(self.server.requests, [])


if __name__ == "__main__":
    unittest.main()
