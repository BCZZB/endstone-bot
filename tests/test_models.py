import importlib.util
from pathlib import Path
import sys
import unittest

spec = importlib.util.spec_from_file_location("models_under_test", Path("endstone_bot/models.py"))
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
FakePlayer = module.FakePlayer
validate_name = module.validate_name


class ModelTests(unittest.TestCase):
    def test_record_round_trip(self):
        fp = FakePlayer(id="x", name="Bot", x=1.234, y=64, z=-3, owner_name="Alex")
        restored = FakePlayer.from_record(fp.to_record())
        self.assertEqual(restored.name, "Bot")
        self.assertEqual(restored.owner_name, "Alex")
        self.assertAlmostEqual(restored.x, 1.23)

    def test_old_record_defaults(self):
        fp = FakePlayer.from_record({"id": "x", "name": "Old"})
        self.assertEqual(fp.x, 0.0)
        self.assertEqual(fp.owner_name, "")

    def test_validate_name(self):
        self.assertIsNone(validate_name("Bot_1"))
        self.assertIsNotNone(validate_name(""))
        self.assertIsNotNone(validate_name("bad name"))
        self.assertIsNotNone(validate_name("x" * 17))


if __name__ == "__main__":
    unittest.main()
