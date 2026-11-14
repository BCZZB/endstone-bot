import tempfile
import unittest
from pathlib import Path
from unittest import mock

from endstone_bot.bot import BotInstance
from endstone_bot.config import Settings
from endstone_bot.models import FakePlayer
from endstone_bot.protocol.session import SessionError


class _FakeConfig:
    def __init__(self, folder: Path, port: int = 0) -> None:
        self.settings = Settings(
            host="127.0.0.1", port=port, protocol=2225, version="1.26.63"
        )
        self.offline_status = "offline"
        self.nethernet_runtime = folder

    def resolve(self) -> bool:
        return True

    def preflight_error(self) -> str:
        return ""

    def transport(self) -> str:
        return "raknet"


class BotRunTests(unittest.TestCase):
    def test_zero_port_falls_back_to_19132(self):
        captured = {}
        holder = {}

        class FakeSession:
            spawned = False

            def __init__(self, host, port, *args, **kwargs):
                captured["port"] = port

            def connect(self):
                holder["bot"]._stop.set()
                raise SessionError("stop")

            def close(self):
                pass

        with tempfile.TemporaryDirectory() as folder:
            bot = BotInstance(
                FakePlayer(id="id", name="Bot"), _FakeConfig(Path(folder)), mock.Mock()
            )
            holder["bot"] = bot
            with mock.patch("endstone_bot.bot.BedrockSession", FakeSession):
                bot.start()
                bot._thread.join(5)

        self.assertEqual(captured.get("port"), 19132)

    def test_stop_during_resolve_does_not_connect(self):
        connected = []
        holder = {}

        config = _FakeConfig(Path(tempfile.gettempdir()))

        def slow_resolve() -> bool:
            holder["bot"]._stop.set()  # 模拟 resolve 期间假人被删除
            return True

        config.resolve = slow_resolve

        class FakeSession:
            spawned = False

            def __init__(self, *args, **kwargs):
                connected.append(True)

            def connect(self):
                connected.append(True)

            def close(self):
                pass

        bot = BotInstance(
            FakePlayer(id="id", name="Bot"), config, mock.Mock()
        )
        holder["bot"] = bot
        with mock.patch("endstone_bot.bot.BedrockSession", FakeSession):
            bot.start()
            bot._thread.join(5)

        self.assertEqual(connected, [])


if __name__ == "__main__":
    unittest.main()
