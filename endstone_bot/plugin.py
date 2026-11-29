"""Endstone 插件入口：命令与生命周期。"""

from __future__ import annotations

import math
import threading
import time
from typing import Any

from endstone.command import Command, CommandSender
from endstone.plugin import Plugin

from endstone_bot import compat
from endstone_bot.config import ConfigManager
from endstone_bot.gui import BotGUI
from endstone_bot.manager import FakeBotManager

PREFIX = "§b[假人]§r "


class BotPlugin(Plugin):
    api_version = "0.11"
    description = "纯协议假人：GUI 召唤、传送、聊天、断线自愈。"
    authors = ["endstone-bot"]

    commands = {
        "bot": {
            "description": "管理协议假人。",
            # message 是贪婪参数，会把剩余整行合并成一个字符串；拆出 name 才能让
            # /bot tp <名称> <x> <y> <z> 与 /bot say <名称> <消息> 正确分组。
            "usages": ["/bot [action: string] [name: string] [args: message]"],
            "permissions": ["endstone_bot.command"],
        }
    }

    permissions = {
        "endstone_bot.command": {
            "description": "允许使用 /bot。",
            "default": True,
        }
    }

    # ---------------------------------------------------------------- 生命周期
    def on_enable(self) -> None:
        try:
            from endstone_bot.protocol.session import BedrockSession  # noqa: F401
        except ImportError:
            self.logger.error(
                "缺少闭源协议核心 endstone_bot.protocol，插件不会启用。"
                "请从 Releases 下载完整 wheel，或参考 README 的“从源码构建”注入核心。"
            )
            return
        self.data_folder.mkdir(parents=True, exist_ok=True)
        self._config = ConfigManager(self.data_folder, self.logger)
        if not self._config.resolve():
            self.logger.warning(
                "启动时未探测到目标服务器，假人会在服务器就绪后自动重试。"
            )
        self._preflight()
        self.manager = FakeBotManager(self, self.data_folder, self._config, self.logger)
        self.manager.restore()
        self.manager.ensure_all()
        self._gui = BotGUI(self)
        self._ticks = 0
        self._cooldowns: dict[str, float] = {}

        scheduler = self.server.scheduler
        scheduler.run_task(self, self._tick, delay=100, period=200)
        self._start_probe()
        # 启动时做一次版本/环境自检：正常给一行摘要，发现问题明确告警
        results = compat.check(
            protocol=self._config.settings.protocol,
            need_nethernet=self._config.transport() == "nethernet",
        )
        line = compat.summary_line(results)
        if compat.worst_status(results) == "fail":
            self.logger.warning(line)
        else:
            self.logger.info(line)
        self.logger.info(
            f"协议假人插件已启用（/bot 打开菜单，/bot status 查看自检；"
            f"配置：{self._config.path}，传输：{self._config.transport_label()}）"
        )

    def _preflight(self) -> None:
        """启动时的防呆检查：把常见配置错误直接说清楚。"""
        error = self._config.preflight_error()
        if error:
            self.logger.warning(f"配置检查未通过：{error}")
        if self._config.transport() == "nethernet":
            self.logger.info(
                "NetherNet 传输：首次连接会自动安装 Node 依赖；"
                "若服务器在远程，请确认游戏端口的 TCP 可达（HTTP 信令）。"
            )

    def on_disable(self) -> None:
        if hasattr(self, "manager"):
            self.manager.shutdown()

    def _tick(self) -> None:
        self._ticks += 1
        self.manager.ensure_all()
        if self._ticks % 3 == 0:
            self.manager.save_positions()

    # ---------------------------------------------------------------- 命令
    def on_command(self, sender: CommandSender, command: Command, args: list[str]) -> bool:
        if command.name.lower() != "bot":
            return False
        if not hasattr(self, "manager"):
            sender.send_message(
                PREFIX + "§c缺少闭源协议核心，插件未启用。请从 Releases 下载完整 wheel。"
            )
            return True
        if not args:
            if self._is_player(sender):
                self._gui.open_main_menu(sender)
            else:
                self._help(sender)
            return True

        action = args[0].lower()
        rest = args[1:]

        if action == "gui":
            if not self._is_player(sender):
                sender.send_message(PREFIX + "§c控制台无法打开 GUI。")
            else:
                self._gui.open_main_menu(sender)
        elif action == "spawn":
            if not rest:
                sender.send_message(PREFIX + "§e用法：/bot spawn <名称>")
                return True
            if not self._is_player(sender):
                sender.send_message(
                    PREFIX + "§c控制台没有坐标。请在游戏内执行 /bot spawn <名称>，"
                    "或直接用 GUI 创建。"
                )
                return True
            self._gui_spawn(sender, rest[0].strip())
        elif action == "remove":
            self._remove(sender, rest)
        elif action == "list":
            self._list(sender)
        elif action == "tp":
            self._tp(sender, rest)
        elif action == "here":
            self._here(sender, rest)
        elif action == "say":
            self._say(sender, rest)
        elif action == "reload":
            if not self._is_admin(sender):
                sender.send_message(PREFIX + "§c需要管理员权限。")
            else:
                self._config.load()
                ok = self._config.resolve(force=True)
                self._preflight()
                sender.send_message(PREFIX + (
                    "§a配置已重载，假人会在下次重连时使用新配置。"
                    if ok else "§e配置已重载，但服务器暂不可达；假人会自动重试。"
                ))
                self._start_probe(sender)
        elif action in ("status", "info", "doctor"):
            self._status(sender)
        elif action == "check":
            if self._rate_limited(sender, "check", 5.0):
                return True
            sender.send_message(PREFIX + "§7正在检测服务器是否关闭正版验证…")
            self._start_probe(sender)
        elif action in ("help", "?"):
            self._help(sender)
        elif action == "credits":
            sender.send_message(PREFIX + "§7协议假人：RakNet（Python）+ NetherNet（WebRTC）。")
        else:
            self._help(sender)
        return True

    # ---------------------------------------------------------------- 子命令
    def _rate_limited(self, sender: Any, action: str, seconds: float) -> bool:
        """按发送者 + 操作做简单冷却，避免刷屏式创建假人或发言。"""
        key = f"{action}:{getattr(sender, 'unique_id', '') or 'console'}"
        now = time.monotonic()
        if len(self._cooldowns) > 512:
            # 长期运行的服务器会不断有玩家进出，清理过期的冷却记录
            self._cooldowns = {
                k: v for k, v in self._cooldowns.items() if now - v < 600
            }
        last = self._cooldowns.get(key)
        if last is not None and now - last < seconds:
            sender.send_message(PREFIX + f"§c操作太快，请 {seconds:.0f} 秒后再试。")
            return True
        self._cooldowns[key] = now
        return False

    def _gui_spawn(self, player: Any, name: str) -> None:
        from endstone_bot.models import validate_name

        name = (name or "").strip()
        error = validate_name(name)
        if error:
            player.send_message(PREFIX + f"§c{error}")
            return
        if self._rate_limited(player, "spawn", 3.0):
            return
        loc = player.location
        fp, error = self.manager.spawn(player, name, loc.x, loc.y, loc.z)
        if fp is None:
            player.send_message(PREFIX + f"§c{error}")
            return
        player.send_message(PREFIX + f"§a已创建假人 §b{fp.name}§a，正在登录服务器…")
        self.manager.move_to(fp, loc.x, loc.y, loc.z)

    def _remove(self, sender: Any, rest: list[str]) -> None:
        if not rest:
            sender.send_message(PREFIX + "§e用法：/bot remove <名称|all>")
            return
        if rest[0].lower() == "all":
            if not self._is_admin(sender):
                sender.send_message(PREFIX + "§c需要管理员权限。")
                return
            count = self.manager.remove_all()
            sender.send_message(PREFIX + f"§a已删除 {count} 个假人。")
            return
        fp = self.manager.get_by_name(rest[0])
        if fp is None:
            sender.send_message(PREFIX + "§c找不到该假人。")
            return
        if not self.manager.can_manage(sender, fp):
            sender.send_message(PREFIX + "§c你不是该假人的主人。")
            return
        self.manager.remove(fp)
        sender.send_message(PREFIX + f"§a已删除假人 §b{fp.name}§a。")

    def _list(self, sender: Any) -> None:
        # 普通玩家只能看到自己创建的假人，管理员可查看全部
        bots = [
            fp for fp in self.manager.bots.values()
            if self.manager.can_manage(sender, fp)
        ]
        if not bots:
            sender.send_message(PREFIX + "§7当前没有假人。")
            return
        lines = [PREFIX + f"§7共 {len(bots)} 个假人："]
        for fp in bots:
            snap = self.manager.status(fp)
            state = "§a在线" if snap["online"] else "§c离线"
            lines.append(
                f"  §b{fp.name}§r {state}§r "
                f"§7({snap['x']:.1f}, {snap['y']:.1f}, {snap['z']:.1f})"
            )
        sender.send_message("\n".join(lines))

    def _tp(self, sender: Any, rest: list[str]) -> None:
        if len(rest) < 2:
            sender.send_message(PREFIX + "§e用法：/bot tp <名称> <玩家> 或 /bot tp <名称> <x> <y> <z>")
            return
        fp = self.manager.get_by_name(rest[0])
        if fp is None:
            sender.send_message(PREFIX + "§c找不到该假人。")
            return
        if not self.manager.can_manage(sender, fp):
            sender.send_message(PREFIX + "§c你不是该假人的主人。")
            return
        # message 参数会把 "1 2 3" 作为一个字符串传进来，这里再按空格拆开；
        # 若命令框架逐 token 传参（rest 更长），也保持兼容。
        tokens = rest[1].split() if len(rest) == 2 else rest[1:4]
        if len(tokens) == 3:
            try:
                x, y, z = float(tokens[0]), float(tokens[1]), float(tokens[2])
            except ValueError:
                sender.send_message(PREFIX + "§c坐标必须是数字。")
                return
            # float32 装不下过大的坐标，同时避免把假人传到世界边界外
            if not all(math.isfinite(v) and abs(v) <= 3.0e7 for v in (x, y, z)):
                sender.send_message(PREFIX + "§c坐标无效。")
                return
        else:
            target = self._find_player(rest[1])
            if target is None:
                sender.send_message(PREFIX + "§c找不到在线玩家。")
                return
            loc = target.location
            x, y, z = loc.x, loc.y, loc.z
        if not self.manager.move_to(fp, x, y, z):
            sender.send_message(PREFIX + "§c假人未在线。")
            return
        sender.send_message(PREFIX + f"§a已把 §b{fp.name} §a传送到 ({x:.1f}, {y:.1f}, {z:.1f})")

    def _here(self, sender: Any, rest: list[str]) -> None:
        if not rest:
            sender.send_message(PREFIX + "§e用法：/bot here <名称>")
            return
        if not self._is_player(sender):
            sender.send_message(PREFIX + "§c请在游戏内使用。")
            return
        fp = self.manager.get_by_name(rest[0])
        if fp is None:
            sender.send_message(PREFIX + "§c找不到该假人。")
            return
        if not self.manager.can_manage(sender, fp):
            sender.send_message(PREFIX + "§c你不是该假人的主人。")
            return
        loc = sender.location
        self.manager.move_to(fp, loc.x, loc.y, loc.z)
        sender.send_message(PREFIX + f"§a已把 §b{fp.name} §a传送到你身边。")

    def _say(self, sender: Any, rest: list[str]) -> None:
        if len(rest) < 2:
            sender.send_message(PREFIX + "§e用法：/bot say <名称> <消息>")
            return
        fp = self.manager.get_by_name(rest[0])
        if fp is None:
            sender.send_message(PREFIX + "§c找不到该假人。")
            return
        if not self.manager.can_manage(sender, fp):
            sender.send_message(PREFIX + "§c你不是该假人的主人。")
            return
        message = " ".join(rest[1:]).strip()
        if not message:
            sender.send_message(PREFIX + "§c消息不能为空。")
            return
        if len(message) > 256:
            sender.send_message(PREFIX + "§c消息过长（最多 256 字符）。")
            return
        if self._rate_limited(sender, "say", 1.0):
            return
        if not self.manager.say(fp, message):
            sender.send_message(PREFIX + "§c假人未在线。")
            return
        sender.send_message(PREFIX + f"§a已让 §b{fp.name} §a说话。")

    def _help(self, sender: Any) -> None:
        sender.send_message(
            PREFIX + "\n"
            "§e/bot§7 打开 GUI\n"
            "§e/bot spawn <名称>§7 在当前脚下召唤假人（名称 1-16 位字母/数字/下划线）\n"
            "§e/bot remove <名称|all>§7 删除假人\n"
            "§e/bot list§7 列出假人\n"
            "§e/bot tp <名称> <玩家|x y z>§7 传送假人\n"
            "§e/bot here <名称>§7 把假人传送到你身边\n"
            "§e/bot say <名称> <消息>§7 让假人发言\n"
            "§e/bot status§7 查看配置、传输方式与自检结果\n"
            "§e/bot check§7 检测服务器是否关闭正版验证\n"
            "§e/bot reload§7 重载配置（管理员）\n"
            f"§7配置文件：{self._config.path}"
        )

    # ---------------------------------------------------------------- 自检
    def _status(self, sender: Any) -> None:
        bots = list(self.manager.bots.values())
        online = sum(1 for fp in bots if self.manager.status(fp)["online"])
        lines = [PREFIX + f"§e自检（假人 {len(bots)} 个，在线 {online} 个）"]
        lines += [f"  §7{line}" for line in self._config.self_check()]
        error = self._config.preflight_error()
        lines.append("  §c⚠ " + error if error else "  §a未发现配置问题")
        # 版本与系统兼容性逐条自检
        results = compat.check(
            protocol=self._config.settings.protocol,
            need_nethernet=self._config.transport() == "nethernet",
        )
        colors = {"ok": "§a", "warn": "§e", "fail": "§c"}
        marks = {"ok": "✔", "warn": "!", "fail": "✘"}
        lines.append("  §7版本与环境自检：")
        for item in results:
            st = item.get("status", "warn")
            color = colors.get(st, "§7")
            mark = marks.get(st, "?")
            lines.append(f"    {color}{mark} {item['name']}§7 {item['detail']}")
        lines.append("  §7" + compat.summary_line(results))
        sender.send_message("\n".join(lines))

    # ---------------------------------------------------------------- 验证检测
    def _start_probe(self, reply_to: Any | None = None) -> None:
        threading.Thread(
            target=self._probe_offline,
            args=(reply_to,),
            name="endstone-bot-probe",
            daemon=True,
        ).start()

    def _probe_offline(self, reply_to: Any | None = None) -> None:
        try:
            self._config.probe_offline()
        except Exception as exc:
            self.logger.warning(f"服务器验证检测失败：{exc}")
        if reply_to is None:
            return
        text = PREFIX + "服务器验证：" + self._status_text()
        try:
            # 回到主线程再给玩家发消息
            self.server.scheduler.run_task(self, lambda: reply_to.send_message(text))
        except Exception:
            self.logger.info(text)

    def _status_text(self) -> str:
        colors = {"offline": "§a", "online": "§c", "unsupported": "§e", "unknown": "§7"}
        status = self._config.offline_status
        return colors.get(status, "§7") + self._config.offline_label()

    # ---------------------------------------------------------------- 工具
    @staticmethod
    def _is_player(sender: Any) -> bool:
        return hasattr(sender, "location") and hasattr(sender, "unique_id")

    def _find_player(self, name: str) -> Any | None:
        for player in self.server.online_players:
            if str(getattr(player, "name", "")).lower() == name.lower():
                return player
        return None

    def _is_admin(self, sender: CommandSender) -> bool:
        try:
            is_op = getattr(sender, "is_op", None)
            if is_op is not None:
                return bool(is_op)
        except Exception:
            pass
        return not self._is_player(sender)
