import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from endstone_bot.config import ConfigManager, Settings


class SettingsNormalizeTests(unittest.TestCase):
    def assert_fixed(self, settings, issues, **expected):
        for key, value in expected.items():
            self.assertEqual(getattr(settings, key), value, key)
        self.assertTrue(issues)

    def test_invalid_values_are_sanitized(self):
        settings, issues = Settings.normalize({
            "host": "0.0.0.0",
            "port": 70000,
            "protocol": -1,
            "version": "abc",
            "transport": "quic",
            "nethernet_signaling": "carrier-pigeon",
            "reconnect_delay": 0.2,
            "max_reconnect_delay": 0.1,
            "keep_radius": 100,
            "max_bots": 1000,
        })
        self.assert_fixed(
            settings, issues,
            host="127.0.0.1",
            port=0,
            protocol=0,
            version="",
            transport="auto",
            nethernet_signaling="auto",
            reconnect_delay=1.0,
            max_reconnect_delay=1.0,
            keep_radius=32,
            max_bots=100,
        )

    def test_defaults_are_valid(self):
        settings, issues = Settings.normalize({})
        self.assertEqual(issues, [])
        self.assertEqual(settings.host, "127.0.0.1")
        self.assertEqual(settings.max_bots, 20)

    def test_non_finite_delays_are_sanitized(self):
        # json.loads 默认接受 NaN / Infinity，不能让它流入退避计算
        settings, issues = Settings.normalize({
            "reconnect_delay": float("nan"),
            "max_reconnect_delay": float("inf"),
        })
        self.assertEqual(settings.reconnect_delay, 3.0)
        self.assertEqual(settings.max_reconnect_delay, 30.0)
        self.assertTrue(any("有限" in issue for issue in issues))

    def test_wrong_types_do_not_crash(self):
        settings, issues = Settings.normalize({
            "port": "not-a-port",
            "reconnect_delay": None,
            "auto_detect": "no",
            "max_bots": {},
        })
        self.assertTrue(issues)
        self.assertEqual(settings.port, 0)
        self.assertEqual(settings.reconnect_delay, 3.0)
        self.assertFalse(settings.auto_detect)

    def test_unknown_keys_are_kept(self):
        settings, issues = Settings.normalize({"host": "localhost", "foo": 1})
        self.assertEqual(settings.extra.get("foo"), 1)
        self.assertTrue(any("foo" in issue for issue in issues))

    def test_four_segment_version_is_kept(self):
        settings, issues = Settings.normalize({"version": "1.26.63.1"})
        self.assertEqual(settings.version, "1.26.63.1")
        self.assertEqual(issues, [])

    def test_five_segment_version_is_rejected(self):
        settings, issues = Settings.normalize({"version": "1.2.3.4.5"})
        self.assertEqual(settings.version, "")
        self.assertTrue(issues)


class ConfigManagerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self._tmp.name)
        self.logs = []
        self.logger = mock.Mock()
        self.logger.info.side_effect = self.logs.append
        self.logger.warning.side_effect = self.logs.append

    def tearDown(self):
        self._tmp.cleanup()

    def test_creates_default_config(self):
        manager = ConfigManager(self.folder, self.logger)
        self.assertTrue(manager.path.exists())
        data = json.loads(manager.path.read_text(encoding="utf-8"))
        self.assertEqual(data["max_bots"], 20)
        self.assertEqual(data["transport"], "auto")

    def test_broken_config_is_backed_up_and_replaced(self):
        (self.folder / "config.json").write_text("{ broken", encoding="utf-8")
        manager = ConfigManager(self.folder, self.logger)
        self.assertEqual(manager.settings.host, "127.0.0.1")
        self.assertTrue((self.folder / "config.json.broken").exists())
        self.assertTrue(manager.path.exists())
        json.loads(manager.path.read_text(encoding="utf-8"))
        self.assertTrue(any("broken" in line for line in self.logs))

    def test_normalized_config_is_saved_back(self):
        (self.folder / "config.json").write_text(
            json.dumps({"host": "0.0.0.0", "max_bots": 999}), encoding="utf-8"
        )
        manager = ConfigManager(self.folder, self.logger)
        data = json.loads(manager.path.read_text(encoding="utf-8"))
        self.assertEqual(data["host"], "127.0.0.1")
        self.assertEqual(data["max_bots"], 100)

    def test_preflight_requires_node_for_nethernet(self):
        manager = ConfigManager(self.folder, self.logger)
        manager.settings.transport = "nethernet"
        with mock.patch("endstone_bot.config.node_ok", return_value=False):
            self.assertIn("Node.js", manager.preflight_error())
        with mock.patch("endstone_bot.config.node_ok", return_value=True):
            self.assertEqual(manager.preflight_error(), "")

    def test_reload_keeps_port_from_server_properties(self):
        (self.folder / "server.properties").write_text(
            "server-port=19133\n", encoding="utf-8"
        )
        previous = os.getcwd()
        os.chdir(self.folder)
        try:
            manager = ConfigManager(self.folder / "data", self.logger)
            self.assertEqual(manager.settings.port, 19133)
            manager.load()  # 等价于 /bot reload
            self.assertEqual(manager.settings.port, 19133)
        finally:
            os.chdir(previous)

    def test_self_check_reports_transport(self):
        manager = ConfigManager(self.folder, self.logger)
        manager.detected_transport = "nethernet"
        text = "\n".join(manager.self_check())
        self.assertIn("NetherNet", text)
        self.assertIn("Node.js", text)

    def test_detected_transport_is_persisted(self):
        manager = ConfigManager(self.folder, self.logger)
        manager._remember_transport("nethernet")
        data = json.loads(manager.path.read_text(encoding="utf-8"))
        self.assertEqual(data["detected_transport"], "nethernet")

        reloaded = ConfigManager(self.folder, self.logger)
        self.assertEqual(reloaded.transport(), "nethernet")

    def test_known_version_skips_probe_when_transport_known(self):
        manager = ConfigManager(self.folder, self.logger)
        manager.settings.protocol = 2225
        manager.settings.version = "1.26.63.1"
        manager.detected_transport = "nethernet"
        with mock.patch("endstone_bot.config.detect_server") as raknet, \
                mock.patch("endstone_bot.config.detect_nethernet") as nethernet:
            self.assertTrue(manager.resolve())
            raknet.assert_not_called()
            nethernet.assert_not_called()

    def test_known_version_probes_when_transport_unknown(self):
        manager = ConfigManager(self.folder, self.logger)
        manager.settings.protocol = 2225
        manager.settings.version = "1.26.63.1"
        manager.detected_transport = ""
        info = {
            "protocol": 2225,
            "version": "1.26.63.1",
            "motd": "",
            "players": 0,
            "transport": "nethernet",
        }
        with mock.patch("endstone_bot.config.detect_server", return_value=None), \
                mock.patch("endstone_bot.config.detect_nethernet", return_value=info):
            self.assertTrue(manager.resolve())
        self.assertEqual(manager.transport(), "nethernet")

    def test_concurrent_saves_do_not_corrupt_config(self):
        manager = ConfigManager(self.folder, self.logger)
        errors: list[Exception] = []
        stop = threading.Event()

        def writer() -> None:
            for _ in range(40):
                manager.save()

        def reader() -> None:
            while not stop.is_set():
                try:
                    json.loads(manager.path.read_text(encoding="utf-8"))
                except json.JSONDecodeError as exc:  # 旧实现会在这里失败
                    errors.append(exc)
                except OSError:
                    pass

        readers = [threading.Thread(target=reader) for _ in range(2)]
        writers = [threading.Thread(target=writer) for _ in range(4)]
        for thread in readers:
            thread.start()
        for thread in writers:
            thread.start()
        for thread in writers:
            thread.join()
        stop.set()
        for thread in readers:
            thread.join()

        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
