import configparser
import zipfile
from pathlib import Path
import unittest

from endstone_bot import __version__


class WheelTests(unittest.TestCase):
    def test_release_entry_point_and_payload(self):
        wheels = list(Path("dist").glob(f"endstone_bot-{__version__}-*.whl"))
        self.assertEqual(len(wheels), 1)
        with zipfile.ZipFile(wheels[0]) as zf:
            names = set(zf.namelist())
            self.assertIn("endstone_bot/plugin.py", names)
            self.assertIn("endstone_bot/protocol/session.py", names)
            self.assertIn("endstone_bot/protocol/auth.py", names)
            self.assertIn("endstone_bot/protocol/nethernet.py", names)
            self.assertIn("endstone_bot/protocol/nethernet_bridge.js", names)
            ep_name = next(x for x in names if x.endswith(".dist-info/entry_points.txt"))
            cfg = configparser.ConfigParser()
            cfg.read_string(zf.read(ep_name).decode())
            self.assertEqual(cfg["endstone"]["bot"], "endstone_bot:BotPlugin")


if __name__ == "__main__":
    unittest.main()
