"""回归测试：坐标持久化与 MovePlayer 实体过滤。"""
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from endstone_bot.bot import BotInstance
from endstone_bot.config import ConfigManager, DEFAULT_PROTOCOL, DEFAULT_VERSION, Settings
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


class ProvisionalProtocolTests(unittest.TestCase):
    """服务端在线但 MOTD 暂缺时，必须给会话一个可用的协议号，且不污染持久化配置。"""

    @staticmethod
    def _short_pong():
        return {"protocol": 0, "version": "", "motd": "", "players": 0,
                "detected_online": True}

    def _cfg(self, folder):
        cfg = ConfigManager(Path(folder), mock.Mock())
        # 屏蔽 server.properties 读取，避免依赖真实文件
        cfg._read_server_properties = mock.Mock()
        return cfg

    def test_provisional_fills_settings_without_persisting(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg = self._cfg(folder)
            with mock.patch("endstone_bot.config.detect_server", return_value=self._short_pong()):
                self.assertTrue(cfg.resolve())
            # 本次会话必须拿到非零协议号，否则 _run() 用 protocol=0 登录必失败
            self.assertEqual(cfg.settings.protocol, DEFAULT_PROTOCOL)
            self.assertEqual(cfg.settings.version, DEFAULT_VERSION)
            self.assertTrue(cfg.provisional)
            # 但绝不能写进 config.json
            saved = json.loads((Path(folder) / "config.json").read_text())
            self.assertNotEqual(saved.get("protocol", 0), DEFAULT_PROTOCOL)

    def test_provisional_does_not_short_circuit_next_resolve(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg = self._cfg(folder)
            with mock.patch("endstone_bot.config.detect_server", return_value=self._short_pong()):
                cfg.resolve()
            # 下次 resolve 必须重新探测，不能因 settings 已有值而短路
            real = {"protocol": 2225, "version": "1.26.66", "motd": "BDS", "players": 0}
            with mock.patch("endstone_bot.config.detect_server", return_value=real) as probe:
                cfg.resolve()
                probe.assert_called_once()
            self.assertEqual(cfg.settings.protocol, 2225)
            self.assertEqual(cfg.settings.version, "1.26.66")
            self.assertFalse(cfg.provisional)

    def test_known_protocol_still_short_circuits(self):
        """非 provisional 的已知协议号不应被影响，仍走短路以省去探测开销。"""
        with tempfile.TemporaryDirectory() as folder:
            cfg = self._cfg(folder)
            cfg.settings.protocol = 2225
            cfg.settings.version = "1.26.66"
            cfg.settings.transport = "raknet"
            cfg.detected_transport = "raknet"
            cfg.provisional = False
            with mock.patch("endstone_bot.config.detect_server") as probe:
                self.assertTrue(cfg.resolve())
                probe.assert_not_called()


class FallbackProtocolTests(unittest.TestCase):
    """短 Pong 兜底默认值必须匹配当前主流 BDS 1.26.51 / 协议 2193。"""

    def test_default_protocol_matches_1_26_51(self):
        self.assertEqual(DEFAULT_PROTOCOL, 2193)
        self.assertEqual(DEFAULT_VERSION, "1.26.51")


class SpawnHandshakeTests(unittest.TestCase):
    """StartGame 后必须主动完成出生，不依赖服务端发 status=3。"""

    @staticmethod
    def _start_game_body(runtime_id=7, x=1.0, y=2.0, z=3.0):
        # entity_id(zigzag), runtime_id, gamemode 均为 varint；随后 12 字节坐标。
        return (varint(1) + varint(runtime_id) + varint(1)
                + struct.pack("<fff", x, y, z))

    def _session(self):
        # nethernet=True 使 rak=None，避免真实建连；send_packet 随后被 mock。
        return BedrockSession("127.0.0.1", 19132, "Bot", 2193, "1.26.51",
                              nethernet=True)

    def test_start_game_marks_spawned_and_sends_handshake(self):
        s = self._session()
        try:
            with mock.patch.object(s, "send_packet") as sp:
                s._on_start_game(self._start_game_body())
            self.assertTrue(s.spawned)
            self.assertEqual(s.runtime_id, 7)
            self.assertEqual((round(s.x), round(s.y), round(s.z)), (1, 2, 3))
            # 必须发出 SetLocalPlayerAsInitialized(113)，body 为 runtime_id 的 varint
            sp.assert_called_once()
            self.assertEqual(sp.call_args[0][0], 113)
            self.assertEqual(sp.call_args[0][1], varint(7))
        finally:
            s.close()

    def test_spawn_is_idempotent(self):
        """已出生时再收 StartGame 不应重复发握手包。"""
        s = self._session()
        try:
            s.spawned = True
            with mock.patch.object(s, "send_packet") as sp:
                s._on_start_game(self._start_game_body())
            sp.assert_not_called()
        finally:
            s.close()

    def test_status3_after_start_game_does_not_duplicate(self):
        """start_game 已出生，随后 status=3 不应再发一次握手。"""
        s = self._session()
        try:
            with mock.patch.object(s, "send_packet") as sp:
                s._on_start_game(self._start_game_body())
                s._on_play_status(struct.pack(">i", 3))
            self.assertEqual(sp.call_count, 1)
        finally:
            s.close()


if __name__ == "__main__":
    unittest.main()
