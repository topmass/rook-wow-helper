import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "plugin"))
import rwh_lua  # noqa: E402

SAVED = HERE / "fixtures/SavedVariables"


class SavedVariables(unittest.TestCase):
    def test_questie(self):
        config = rwh_lua.load(SAVED / "Questie.lua")["QuestieConfig"]
        journey = rwh_lua.as_list(config["char"]["Echo Five"]["journey"])
        self.assertEqual(journey[0]["Event"], "Quest")
        self.assertIsInstance(journey[0]["Quest"], int)
        self.assertTrue(all(value is True for value in config["char"]["Echo Five"]["complete"].values()))

    def test_tomtom(self):
        pins = rwh_lua.load(SAVED / "TomTom.lua")["TomTomWaypointsM"]["profiles"]["Delta Four"][2521]
        pin = next(iter(pins.values()))
        self.assertEqual(pin[1], 2521)
        self.assertAlmostEqual(pin[2], 0.3871910112359551)
        self.assertEqual(pin["title"], "Zephras Isle: 38.72, 52.69")

    def test_tsm(self):
        db = rwh_lua.load(SAVED / "TradeSkillMaster.lua")["TradeSkillMasterDB"]
        self.assertEqual(db["s@Echo Five - Horde - PvP@internalData@bagQuantity"]["i:6948"], 1)

    def test_forever_leveling_bis(self):
        db = rwh_lua.load(SAVED / "ForeverLevelingBiS.lua")["ForeverLevelingBiSDB"]
        self.assertEqual(db["chars"]["Delta Four-Realm One"]["spec"], "combat")

    def test_auctionator_cbor(self):
        values = rwh_lua.load(SAVED / "Auctionator.lua")
        prices = rwh_lua.cbor(values["AUCTIONATOR_PRICE_DATABASE"]["PvP Horde"])
        self.assertEqual(prices["2589"]["m"], 23)
        self.assertEqual(prices["4306"]["h"]["2521"], 144)
        self.assertEqual(values["AUCTIONATOR_VENDOR_PRICE_CACHE"], {})

    def test_named_read_skips_the_rest(self):
        self.assertEqual(list(rwh_lua.load(SAVED / "Auctionator.lua", ["AUCTIONATOR_VENDOR_PRICE_CACHE"])),
                         ["AUCTIONATOR_VENDOR_PRICE_CACHE"])


class Grammar(unittest.TestCase):
    def test_values(self):
        got = rwh_lua.loads('X = {\n"a", -- [1]\n2, 1.5e3, -0, 0x1F, nil, true,\n["k"] = "q\\"\\n\\065\\\\", name = false; }')
        self.assertEqual(got["X"], {1: "a", 2: 2, 3: 1500.0, 4: 0, 5: 31, 6: None, 7: True, "k": 'q"\nA\\',
                                    "name": False})

    def test_binary_string_stays_bytes(self):
        self.assertEqual(rwh_lua.loads(b'X = "\\255\\1"')["X"], b"\xff\x01")

    def test_code_is_refused(self):
        for text in ('X = os.execute("true")', "X = function() end", 'X = {["a"] = y}', 'X = "open'):
            with self.assertRaises(rwh_lua.LuaError, msg=text):
                rwh_lua.loads(text)

    def test_deep_nesting_is_refused(self):
        with self.assertRaises(rwh_lua.LuaError):
            rwh_lua.loads("X = " + "{" * 500 + "}" * 500)


if __name__ == "__main__":
    unittest.main()
