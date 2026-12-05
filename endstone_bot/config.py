"""插件配置：服务器地址、传输方式、协议探测、正版验证检查与自检。"""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from endstone_bot.protocol.discovery import detect_nethernet, detect_server, probe_login
from endstone_bot.protocol.nethernet import nethernet_available, node_ok, node_status

CONFIG_FILE = "config.json"
TRANSPORTS = ("auto", "raknet", "nethernet")
SIGNALINGS = ("auto", "lan", "http")
LISTEN_HOSTS = {"0.0.0.0", "::", "[::]", "*"}
# Used when a live server responds to RakNet Ping but the Pong carries no MOTD
# (BDS 1.26.x). Kept adjustable so newer/older protocol numbers can work.
# 4.3.1: 更新为当前主流 BDS 1.26.51 的协议号。旧值 1001/1.26.32.2 会让
# 短 Pong 兜底用错协议登录，服务端返回 reason=70（协议不匹配）。
DEFAULT_PROTOCOL = 2193
DEFAULT_VERSION = "1.26.51"
# BDS 的版本号可能是 3 段或 4 段（如 1.26.63.1）
VERSION_PATTERN = re.compile(r"^\d+\.\d+(\.\d+){0,2}$")


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    if isinstance(value, (int, float)):
        return bool(value)
    return default


def _int_value(data: dict[str, Any], key: str, default: int, issues: list[str]) -> int:
    raw = data.get(key, default)
    try:
        return int(raw)
    except (TypeError, ValueError):
        issues.append(f"{key}={raw!r} 不是整数，已改用 {default}")
        return default


def _float_value(data: dict[str, Any], key: str, default: float, issues: list[str]) -> float:
    raw = data.get(key, default)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        issues.append(f"{key}={raw!r} 不是数字，已改用 {default}")
        return default
    # JSON 允许 NaN / Infinity，而它们会让退避计算与 Event.wait 失效
    if not math.isfinite(value):
        issues.append(f"{key}={raw!r} 不是有限数字，已改用 {default}")
        return default
    return value


@dataclass
class Settings:
    host: str = "127.0.0.1"
    port: int = 0                # 0 = 从 server.properties 读取
    protocol: int = 0            # 0 = 自动探测
    version: str = ""            # 空 = 自动探测
    auto_detect: bool = True
    transport: str = "auto"      # auto / raknet / nethernet
    detected_transport: str = ""  # 上次探测到的实际传输，持久化后重启可直接复用
    nethernet_signaling: str = "auto"  # auto / lan / http
    nethernet_bridge: str = ""   # 自定义桥接命令（留空使用内置 Node 桥）
    reconnect_delay: float = 3.0
    max_reconnect_delay: float = 30.0
    keep_radius: int = 8
    max_bots: int = 20           # 假人数量上限
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def normalize(cls, data: dict[str, Any]) -> tuple["Settings", list[str]]:
        """把配置文件里的值修正为可用值，并返回修正说明（防呆）。"""
        issues: list[str] = []
        if not isinstance(data, dict):
            return cls(), ["配置文件内容不是 JSON 对象，已全部使用默认值"]

        host = str(data.get("host", cls.host) or "").strip()
        if not host:
            host = "127.0.0.1"
            issues.append("host 为空，已改用 127.0.0.1")
        elif host in LISTEN_HOSTS:
            issues.append(f"host={host} 是监听地址，已改用 127.0.0.1")
            host = "127.0.0.1"

        port = _int_value(data, "port", 0, issues)
        if not 0 <= port <= 65535:
            issues.append(f"port={port} 超出范围，已改用 0（自动读取）")
            port = 0

        protocol = _int_value(data, "protocol", 0, issues)
        if protocol < 0:
            issues.append(f"protocol={protocol} 无效，已改用 0（自动探测）")
            protocol = 0

        version = str(data.get("version", "") or "").strip()
        if version and not VERSION_PATTERN.match(version):
            issues.append(f"version={version!r} 格式不对，已改用自动探测")
            version = ""

        transport = str(data.get("transport", "auto") or "auto").strip().lower()
        if transport not in TRANSPORTS:
            issues.append(f"transport={transport!r} 不支持，已改用 auto")
            transport = "auto"

        detected = str(data.get("detected_transport", "") or "").strip().lower()
        if detected not in ("", "raknet", "nethernet"):
            issues.append(f"detected_transport={detected!r} 不支持，已清空")
            detected = ""

        signaling = str(data.get("nethernet_signaling", "auto") or "auto").strip().lower()
        if signaling not in SIGNALINGS:
            issues.append(f"nethernet_signaling={signaling!r} 不支持，已改用 auto")
            signaling = "auto"

        bridge = str(data.get("nethernet_bridge", "") or "").strip()

        reconnect_delay = _float_value(data, "reconnect_delay", 3.0, issues)
        if not 1.0 <= reconnect_delay <= 600.0:
            issues.append(f"reconnect_delay={reconnect_delay} 超出 1-600，已限制")
            reconnect_delay = min(max(reconnect_delay, 1.0), 600.0)

        max_delay = _float_value(data, "max_reconnect_delay", 30.0, issues)
        if not 1.0 <= max_delay <= 3600.0:
            issues.append(f"max_reconnect_delay={max_delay} 超出 1-3600，已限制")
            max_delay = min(max(max_delay, 1.0), 3600.0)
        if max_delay < reconnect_delay:
            issues.append("max_reconnect_delay 小于 reconnect_delay，已对齐")
            max_delay = reconnect_delay

        keep_radius = _int_value(data, "keep_radius", 8, issues)
        if not 2 <= keep_radius <= 32:
            issues.append(f"keep_radius={keep_radius} 超出 2-32，已限制")
            keep_radius = min(max(keep_radius, 2), 32)

        max_bots = _int_value(data, "max_bots", 20, issues)
        if not 1 <= max_bots <= 100:
            issues.append(f"max_bots={max_bots} 超出 1-100，已限制")
            max_bots = min(max(max_bots, 1), 100)

        extra = data.get("extra") if isinstance(data.get("extra"), dict) else {}
        known = set(cls.__dataclass_fields__) - {"extra"}
        unknown = sorted(k for k in data if k not in known and k != "extra")
        if unknown:
            issues.append("未识别的配置项：" + "、".join(unknown) + "（已保留）")
            for key in unknown:
                extra[key] = data[key]

        settings = cls(
            host=host,
            port=port,
            protocol=protocol,
            version=version,
            auto_detect=_as_bool(data.get("auto_detect", True), True),
            transport=transport,
            detected_transport=detected,
            nethernet_signaling=signaling,
            nethernet_bridge=bridge,
            reconnect_delay=reconnect_delay,
            max_reconnect_delay=max_delay,
            keep_radius=keep_radius,
            max_bots=max_bots,
            extra=extra,
        )
        return settings, issues

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Settings":
        return cls.normalize(data)[0]


class ConfigManager:
    def __init__(self, data_folder: Path, logger) -> None:
        self.data_folder = Path(data_folder)
        self._path = self.data_folder / CONFIG_FILE
        self._logger = logger
        self._save_lock = threading.Lock()
        self.settings = Settings()
        self.offline_status = "unknown"   # offline / online / unsupported / unknown
        self.offline_detail = ""
        self.detected_transport = ""      # raknet / nethernet
        self.properties_transport = ""    # server.properties 中的 transport
        # 本次运行是否在使用"临时默认协议号"（服务端在线但 MOTD 暂缺）。
        # 为真时禁止 resolve() 短路，确保下次重连会重新探测真实协议号。
        self.provisional = False
        self.load()
        self.detected_transport = self.settings.detected_transport

    @property
    def nethernet_runtime(self) -> Path:
        """NetherNet 桥接的 Node 依赖目录（npm install 安装到这里）。"""
        return self.data_folder / "nethernet"

    @property
    def path(self) -> Path:
        return self._path

    def transport(self) -> str:
        """当前应使用的传输：raknet 或 nethernet。"""
        want = (self.settings.transport or "auto").strip().lower()
        if want in ("raknet", "nethernet"):
            return want
        return (
            self.detected_transport
            or self.settings.detected_transport
            or self.properties_transport
            or "raknet"
        )

    def transport_label(self) -> str:
        return "NetherNet（WebRTC）" if self.transport() == "nethernet" else "RakNet"

    # ---------------------------------------------------------------- 读写
    def load(self) -> None:
        self._load_file()
        self.detected_transport = self.settings.detected_transport
        # 重新读盘后，上一段运行期用的临时协议号已失效，交给后续 resolve() 重新判定
        self.provisional = False
        # server.properties 可能被修改（端口/传输/正版验证），reload 时也要重新读取
        self._read_server_properties()

    def _load_file(self) -> None:
        if not self._path.exists():
            self.save()
            self._logger.info(
                f"已生成默认配置 {self._path}，如需连接其他服务器请修改 host / port。"
            )
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            self._recover_broken(f"无法解析 {CONFIG_FILE}：{exc}")
            return
        if not isinstance(data, dict):
            self._recover_broken(f"{CONFIG_FILE} 内容不是 JSON 对象")
            return

        self.settings, issues = Settings.normalize(data)
        for issue in issues:
            self._logger.warning(f"配置已自动修正：{issue}")
        if issues:
            self.save()

    def _recover_broken(self, reason: str) -> None:
        backup = self._path.with_suffix(".json.broken")
        try:
            self._path.replace(backup)
            saved = f"，原文件已备份为 {backup.name}"
        except OSError:
            saved = ""
        self.settings = Settings()
        self.detected_transport = ""
        self.save()
        self._logger.warning(f"{reason}{saved}；已恢复默认配置，请按需修改后 /bot reload。")

    def save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(self.settings.to_dict(), ensure_ascii=False, indent=2)
            # 并发写同一个固定 .tmp 会互相截断；每次用唯一临时文件 + 原子替换
            with self._save_lock:
                fd, tmp_name = tempfile.mkstemp(
                    prefix=self._path.name + ".", suffix=".tmp", dir=str(self._path.parent)
                )
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as handle:
                        handle.write(payload)
                    os.replace(tmp_name, self._path)
                except OSError:
                    try:
                        os.unlink(tmp_name)
                    except OSError:
                        pass
                    raise
        except OSError as exc:
            self._logger.warning(f"保存配置失败：{exc}")

    # ---------------------------------------------------------------- 探测
    def _remember_transport(self, transport: str) -> None:
        """记录探测到的传输方式并持久化，避免重启后退回 RakNet。"""
        if transport not in ("raknet", "nethernet"):
            return
        if self.detected_transport == transport and self.settings.detected_transport == transport:
            return
        self.detected_transport = transport
        if self.settings.detected_transport != transport:
            self.settings.detected_transport = transport
            self.save()

    def resolve(self, force: bool = False) -> bool:
        """探测传输方式与协议号/版本，返回是否可用。"""
        want = (self.settings.transport or "auto").strip().lower()
        if want not in TRANSPORTS:
            want = "auto"
        self._warn_transport_conflicts(want)

        if not self.settings.auto_detect and self.settings.protocol and self.settings.version:
            if want in ("raknet", "nethernet"):
                self._remember_transport(want)
            return True
        if (
            not force
            and not self.provisional  # 临时默认协议号不能被当成"已知"，必须重探
            and self.settings.protocol
            and self.settings.version
        ):
            if want in ("raknet", "nethernet"):
                self._remember_transport(want)
                return True
            if self.detected_transport:
                return True
            # 协议/版本已知但传输方式未知（例如手工填写的旧配置）：继续探测

        port = self.settings.port or 19132
        info = None
        if want in ("auto", "raknet"):
            info = detect_server(self.settings.host, port)
            if info is not None:
                self._remember_transport("raknet")
        if info is None and want in ("auto", "nethernet"):
            info = detect_nethernet(self.settings.host, port)
            if info is not None:
                self._remember_transport("nethernet")
        if info is None:
            lines = [f"无法连接 {self.settings.host}:{port}，请确认服务器已启动且端口正确。"]
            if self.properties_transport == "nethernet":
                lines.append(
                    "server.properties 中 transport=nethernet：BDS 1.26.60+ 已移除 RakNet，"
                    "需要 Node.js 18+，且游戏端口的 TCP 可达（HTTP 信令）。"
                )
            elif self._tcp_reachable():
                lines.append("端口上有 TCP 监听但没有 NetherNet 状态接口，可能被其他服务占用。")
            self._logger.warning(" ".join(lines))
            return False

        changed = False
        # Fallback for servers that are online but whose RakNet Pong omits MOTD.
        # 关键：默认值只用于本次临时运行，绝不持久化。否则错误协议号会被写进配置，
        # 下次启动时 `if not force and protocol and version: return` 会跳过探测，
        # 导致协议号永久错误、登录探测一直失败。detect_server 已对短 Pong 做过
        # 延时重试，到这里仍无协议号说明服务端确实暂未提供，留待下次重新探测。
        if info.get("detected_online") and not info.get("protocol"):
            # 在线但 MOTD 暂缺：写回内存供本次会话使用，否则 _run() 会用
            # settings.protocol=0 创建会话，必然登录失败；但标记 provisional
            # 并跳过 save()，避免把猜测的默认值持久化，下次重连仍会重探真实值。
            self.settings.protocol = DEFAULT_PROTOCOL
            self.settings.version = info.get("version") or DEFAULT_VERSION
            self.provisional = True
            self._logger.warning(
                f"服务器 {self.settings.host}:{port} 在线但 Pong 未携带 MOTD，"
                f"本次临时使用兼容默认值 版本 {self.settings.version}（协议 {self.settings.protocol}），"
                "稍后会自动重新探测，不会写入配置。"
            )
        else:
            self.provisional = False
            if self.settings.protocol != info["protocol"]:
                self.settings.protocol = info["protocol"]
                changed = True
            if self.settings.version != info["version"]:
                self.settings.version = info["version"]
                changed = True
        if changed:
            self.save()
        self._logger.info(
            f"目标服务器 {self.settings.host}:{port} "
            f"版本 {info['version']}（协议 {info['protocol']}，{self.transport_label()} 传输）"
        )
        return True

    def _warn_transport_conflicts(self, want: str) -> None:
        if want == "raknet" and self.properties_transport == "nethernet":
            self._logger.warning(
                "配置强制 transport=raknet，但 server.properties 中是 nethernet。"
                "BDS 1.26.60+ 已移除 RakNet，假人将无法登录，建议改为 auto。"
            )
        elif want == "nethernet" and self.properties_transport == "raknet":
            self._logger.warning(
                "配置强制 transport=nethernet，但 server.properties 中是 raknet；"
                "只有服务器确实启用了 NetherNet 时才需要这样设置。"
            )

    # ---------------------------------------------------------------- 自检
    def preflight_error(self) -> str:
        """连接前的硬性检查，返回错误说明（空串表示通过）。"""
        if (
            self.transport() == "nethernet"
            and not self.settings.nethernet_bridge
            and not node_ok()
        ):
            return (
                f"NetherNet 传输需要 Node.js 18+，当前 {node_status()}。"
                "请安装 Node.js 后执行 /bot reload，"
                "或用 nethernet_bridge 指定自定义桥接命令。"
            )
        return ""

    def self_check(self) -> list[str]:
        """返回给 /bot status 的人类可读自检结果。"""
        port = self.settings.port or 19132
        lines = [
            f"配置：{self._path}",
            f"目标：{self.settings.host}:{port}",
            f"传输：{self.transport_label()}",
        ]
        if self.settings.protocol and self.settings.version:
            lines.append(f"版本：{self.settings.version}（协议 {self.settings.protocol}）")
        else:
            lines.append("版本：尚未探测")
        lines.append(f"正版验证：{self.offline_label()}")
        if self.transport() == "nethernet":
            if self.settings.nethernet_bridge:
                lines.append(f"桥接：自定义命令 {self.settings.nethernet_bridge}")
            else:
                lines.append(f"Node.js：{node_status()}")
                ready = nethernet_available(self.nethernet_runtime)
                lines.append(
                    "nethernet 依赖："
                    + ("已安装" if ready else "尚未安装（首次连接时自动安装）")
                )
        return lines

    # ---------------------------------------------------------------- 离线验证检测
    def probe_offline(self) -> str:
        """用自签名身份试登录，检测服务器是否关闭了正版验证。"""
        if not (self.settings.protocol and self.settings.version):
            self.resolve()
        target = f"{self.settings.host}:{self.settings.port or 19132}"
        if self.transport() == "nethernet":
            self.offline_status = "unknown"
            self.offline_detail = "NetherNet 传输无法用 RakNet 试登录探测"
            self._logger.info(
                f"{target} 使用 NetherNet 传输，无法用 RakNet 试登录判断正版验证。"
                "自签名离线身份仍要求服务器 online-mode=false；"
                "如果假人连上后被断开（reason=92 等），请检查该设置。"
            )
            return self.offline_status
        result = probe_login(
            self.settings.host,
            self.settings.port or 19132,
            self.settings.protocol or None,
            self.settings.version or None,
        )
        self.offline_status = result["status"]
        self.offline_detail = result["detail"]
        if self.offline_status == "offline":
            self._logger.info(f"服务器 {target} 已关闭正版验证，协议假人可正常登录。")
        elif self.offline_status == "online":
            self._logger.warning(
                f"服务器 {target} 开启了正版验证（online-mode=true）：{result['detail']}。"
                "协议假人使用自签名离线身份，必须改为 online-mode=false 并重启服务器。"
            )
        elif self.offline_status == "unsupported":
            self._logger.warning(
                f"服务器 {target} 的登录探测失败：{result['detail']}。"
                f"当前客户端适配 {result['version']}（协议 {result['protocol']}），可能是版本不兼容。"
            )
        else:
            self._logger.warning(f"无法确认服务器 {target} 是否关闭正版验证：{result['detail']}")
        return self.offline_status

    def offline_label(self) -> str:
        return {
            "offline": "离线（online-mode=false）",
            "online": "正版（online-mode=true，假人无法登录）",
            "unsupported": "不兼容（登录探测失败）",
            "unknown": "未知（尚未探测到）",
        }.get(self.offline_status, "未知")

    def _tcp_reachable(self) -> bool:
        import socket

        try:
            with socket.create_connection(
                (self.settings.host, self.settings.port or 19132), timeout=1.0
            ):
                return True
        except OSError:
            return False

    # ---------------------------------------------------------------- server.properties
    def _read_server_properties(self) -> None:
        props = self._find_properties()
        if not props:
            return
        if not self.settings.port:
            try:
                self.settings.port = int(props.get("server-port", "19132"))
            except ValueError:
                self.settings.port = 19132
                self._logger.warning("server.properties 的 server-port 不是数字，已改用 19132")

        self.properties_transport = (props.get("transport") or "").strip().lower()
        if self.properties_transport not in ("", "raknet", "nethernet"):
            self._logger.warning(
                f"server.properties 的 transport={self.properties_transport!r} 无法识别，"
                "按 auto 处理"
            )
            self.properties_transport = ""

        local = self.settings.host in {"127.0.0.1", "localhost", "::1"}
        if props.get("online-mode", "true").lower() == "true":
            if local:
                self.offline_status = "online"
                self.offline_detail = "server.properties: online-mode=true"
            self._logger.warning(
                "检测到 server.properties 中 online-mode=true。"
                "协议假人使用自签名离线身份，必须设置为 online-mode=false。"
            )
        if props.get("allow-list", "false").lower() == "true":
            self._logger.warning(
                "检测到 allow-list=true。BDS 要求 online-mode 与 allow-list 同时为 false，"
                "否则服务器无法启动。"
            )
        if self.properties_transport == "nethernet" and local:
            if props.get("enable-lan-visibility", "true").lower() != "true":
                self._logger.info(
                    "server.properties 中 enable-lan-visibility=false："
                    "NetherNet 将只能使用 HTTP 信令，请确保游戏端口的 TCP 可达。"
                )

    def _find_properties(self) -> dict[str, str] | None:
        candidates: list[Path] = []
        for base in (Path.cwd(), *Path.cwd().parents[:3], Path(__file__).resolve().parents[3]):
            candidates.append(base / "server.properties")
            candidates.append(base / "config" / "default" / "server.properties")
        for path in candidates:
            if not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            props: dict[str, str] = {}
            for line in text.splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                props[key.strip()] = value.strip()
            if props:
                return props
        return None
