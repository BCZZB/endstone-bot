"""假人实例：后台线程维护一条协议会话，断线自动重连。"""

from __future__ import annotations

import threading
import time
from collections import deque

from endstone_bot.config import ConfigManager, Settings
from endstone_bot.models import FakePlayer
from endstone_bot.protocol.nethernet import NetherNetBridge
from endstone_bot.protocol.session import BedrockSession, SessionError


class BotInstance:
    def __init__(self, record: FakePlayer, config: ConfigManager, logger) -> None:
        self.record = record
        self.config = config
        self._logger = logger
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._actions: deque[tuple] = deque()
        self._session: BedrockSession | None = None

        self.online = False
        self.spawned = False
        self.connected_at = 0.0
        self.last_error = ""
        self._spawn_warn_at = 0.0  # 未出生时动作暂缓的日志节流

    # ---------------------------------------------------------------- 生命周期
    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._run,
                name=f"endstone-bot-{self.record.name}",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            session = self._session
        if session is not None:
            session.close()
        thread = self._thread
        if thread and thread.is_alive():
            # 线程可能卡在 DNS 探测/握手，这里只做短等待，避免主线程被成倍阻塞
            thread.join(timeout=0.2)

    @property
    def alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    # ---------------------------------------------------------------- 外部动作
    def say(self, message: str) -> None:
        with self._lock:
            self._actions.append(("chat", message))

    def move_to(self, x: float, y: float, z: float) -> None:
        with self._lock:
            self.record.x, self.record.y, self.record.z = float(x), float(y), float(z)
            self._actions.append(("move", float(x), float(y), float(z)))

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "online": self.online,
                "spawned": self.spawned,
                "x": self.record.x,
                "y": self.record.y,
                "z": self.record.z,
                "error": self.last_error,
                "uptime": time.time() - self.connected_at if self.online else 0.0,
            }

    # ---------------------------------------------------------------- 线程主体
    def _run(self) -> None:
        settings = self.config.settings
        delay = max(settings.reconnect_delay, 1.0)
        while not self._stop.is_set():
            session: BedrockSession | None = None
            try:
                if not self.config.resolve():
                    raise SessionError("无法探测目标服务器，请检查地址与端口")
                # resolve() 可能耗时数秒，期间被 stop() 的假人不应再继续登录
                if self._stop.is_set():
                    break
                if self.config.offline_status == "online":
                    raise SessionError(
                        "服务器开启了正版验证（online-mode=true），协议假人无法登录"
                    )
                preflight = self.config.preflight_error()
                if preflight:
                    raise SessionError(preflight)
                current: Settings = self.config.settings
                port = current.port or 19132
                use_nethernet = self.config.transport() == "nethernet"
                session = BedrockSession(
                    current.host,
                    port,
                    self.record.name,
                    current.protocol,
                    current.version,
                    logger=lambda msg: self._logger.info(f"[{self.record.name}] {msg}"),
                    on_chat=self._on_chat,
                    nethernet=use_nethernet,
                )
                if use_nethernet:
                    key_pem, token = session.nethernet_credentials()
                    session.rak = NetherNetBridge(
                        current.host,
                        port,
                        logger=lambda msg: self._logger.info(f"[{self.record.name}] {msg}"),
                        command=current.nethernet_bridge,
                        runtime_dir=self.config.nethernet_runtime,
                        identity_key=key_pem,
                        identity_token=token,
                        signaling=current.nethernet_signaling,
                    )
                with self._lock:
                    self._session = session
                session.connect()
                with self._lock:
                    self.online = True
                    self.spawned = False
                    self.connected_at = time.time()
                    self.last_error = ""
                self._logger.info(f"假人 {self.record.name} 已连接服务器")
                self._session_loop(session)
            except Exception as exc:  # 网络/协议异常统一重连
                # 主动 stop() 会先关闭会话，此时会话线程必然抛错，不应伪装成断线告警
                stopped = self._stop.is_set()
                with self._lock:
                    self.last_error = "" if stopped else str(exc)
                if not stopped:
                    self._logger.warning(f"假人 {self.record.name} 连接中断：{exc}")
            finally:
                with self._lock:
                    self.online = False
                    self.spawned = False
                    self._session = None
                if session is not None:
                    if session.spawned:
                        # 完整登录成功后复位退避，避免一次短暂故障后长期保持最大间隔
                        delay = max(self.config.settings.reconnect_delay, 1.0)
                    session.close()
            if self._stop.wait(delay):
                break
            delay = min(delay * 2, max(self.config.settings.max_reconnect_delay, 1.0))

    def _session_loop(self, session: BedrockSession) -> None:
        began = time.time()
        while not self._stop.is_set():
            session.pump(0.01)
            session.tick()
            self._apply_actions(session)
            with self._lock:
                if session.spawned:
                    self.spawned = True
                    self.record.x = session.x
                    self.record.y = session.y
                    self.record.z = session.z
            if not session.spawned and time.time() - began > 20:
                raise SessionError("登录超时")
            if time.time() - session.rak.last_recv > 30:
                raise SessionError("连接超时")
            time.sleep(0.005)

    def _apply_actions(self, session: BedrockSession) -> None:
        if not session.spawned:
            # 未出生时动作会被暂缓；每 5 秒提示一次，避免刷屏。
            now = time.time()
            if self._actions and now - self._spawn_warn_at >= 5.0:
                self._spawn_warn_at = now
                self._logger.warning(
                    f"[{self.record.name}] 假人尚未完成出生，{len(self._actions)} 个动作暂缓执行。"
                )
            return
        while True:
            with self._lock:
                if not self._actions:
                    return
                action = self._actions.popleft()
            if action[0] == "chat":
                session.send_chat(str(action[1]))
            elif action[0] == "move":
                session.teleport(float(action[1]), float(action[2]), float(action[3]))

    def _on_chat(self, source: str, message: str) -> None:
        prefix = f"<{source}> " if source else ""
        self._logger.info(f"[{self.record.name}] {prefix}{message}")
