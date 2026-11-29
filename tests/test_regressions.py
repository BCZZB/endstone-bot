"""回归测试：坐标持久化与 MovePlayer 实体过滤。"""
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from endstone_bot.bot import BotInstance
from endstone_bot.config import Settings
from endstone_bot.manager import FakeBotManager
from endstone_bot.models import FakePlayer
from endstone_bot.protocol.codec import varint
from endstone_bot.protocol.session import BedrockSession


class _Cfg:
    settings = Settings(max_bots=20)
    offline_status = "offline"

    def preflight_error(self):
        return ""

    @property
    def nethernet_runtime(self):
        return Path(".")


class PositionPersistenceTests(unittest.TestCase):
    def test_save_positions_persists_moved_coords(self):
        """假人移动后，save_positions 必须把新坐标写回 bots.json。"""
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            mgr = FakeBotManager(mock.Mock(), folder, _Cfg(), mock.Mock())
            fp = FakePlayer(id="abc", name="TestBot", x=0.0, y=64.0, z=0.0)
            mgr.bots[fp.id] = fp
            mgr.name_index[fp.name.lower()] = fp.id
            mgr.instances[fp.id] = BotInstance(fp, _Cfg(), mock.Mock())

            mgr.save()
            self.assertEqual(
                json.loads((folder / "bots.json").read_text())["bots"][0]["x"], 0.0
            )

            fp.x, fp.y, fp.z = 100.0, 70.0, 200.0
            mgr.save_positions()
            rec = json.loads((folder / "bots.json").read_text())["bots"][0]
            self.assertEqual((rec["x"], rec["y"], rec["z"]), (100.0, 70.0, 200.0))

    def test_no_rewrite_when_unchanged(self):
        """坐标未变化时不重复落盘（_last_saved 快照生效）。"""
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            mgr = FakeBotManager(mock.Mock(), folder, _Cfg(), mock.Mock())
            fp = FakePlayer(id="abc", name="TestBot", x=1.0, y=2.0, z=3.0)
            mgr.bots[fp.id] = fp
            mgr.name_index[fp.name.lower()] = fp.id
            mgr.instances[fp.id] = BotInstance(fp, _Cfg(), mock.Mock())
            mgr.save()

            with mock.patch.object(mgr, "save") as save_spy:
                mgr.save_positions()
                save_spy.assert_not_called()


class MovePlayerFilterTests(unittest.TestCase):
    @staticmethod
    def _packet(entity_id, x, y, z):
        body = varint(entity_id)
        body += struct.pack("<fff", x, y, z)
        body += struct.pack("<fff", 0.0, 0.0, 0.0)
        return body

    def test_ignores_other_entities(self):
        s = BedrockSession("127.0.0.1", 19132, "Bot", 2225, "1.26.66")
        try:
            s.runtime_id = 1
            s.x, s.y, s.z = 10.0, 20.0, 30.0
            s._on_move_player(self._packet(999, 5.0, 6.0, 7.0))
            self.assertEqual((s.x, s.y, s.z), (10.0, 20.0, 30.0))
        finally:
            s.close()

    def test_accepts_own_movement(self):
        s = BedrockSession("127.0.0.1", 19132, "Bot", 2225, "1.26.66")
        try:
            s.runtime_id = 1
            s._on_move_player(self._packet(1, 11.0, 22.0, 33.0))
            self.assertEqual((round(s.x), round(s.y), round(s.z)), (11, 22, 33))
        finally:
            s.close()


if __name__ == "__main__":
    unittest.main()
