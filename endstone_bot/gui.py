"""GUI 表单：召唤、列表、传送、发言、删除。"""

from __future__ import annotations

import json
import math
from typing import Any

from endstone.form import ActionForm, ModalForm, TextInput

from endstone_bot.models import FakePlayer


class BotGUI:
    def __init__(self, plugin: Any) -> None:
        self._plugin = plugin

    def _can_manage(self, player: Any, fp: FakePlayer) -> bool:
        if self._plugin.manager.can_manage(player, fp):
            return True
        player.send_message("§c你没有权限管理这个假人。")
        return False

    @staticmethod
    def _reply_values(result: str, count: int) -> list | None:
        """解析表单回复并校验形状：必须是长度足够的 JSON 数组。"""
        try:
            data = json.loads(result)
        except (json.JSONDecodeError, TypeError):
            return None
        if not isinstance(data, list) or len(data) < count:
            return None
        return data

    def _server_status(self) -> str:
        config = self._plugin._config
        colors = {"offline": "§a", "online": "§c", "unsupported": "§e", "unknown": "§7"}
        return colors.get(config.offline_status, "§7") + config.offline_label()

    # ---------------------------------------------------------------- 主菜单
    def _visible_bots(self, player: Any) -> list[FakePlayer]:
        """普通玩家只看到自己的假人，管理员看到全部。"""
        bots = list(self._plugin.manager.bots.values())
        if self._plugin._is_admin(player):
            return bots
        return [fp for fp in bots if self._plugin.manager.can_manage(player, fp)]

    def open_main_menu(self, player: Any) -> None:
        bots = self._visible_bots(player)
        online = sum(1 for fp in bots if self._plugin.manager.status(fp)["online"])
        config = self._plugin._config
        form = ActionForm(
            title="§l§b假人管理",
            content=(
                f"§f共 §a{len(bots)}§f/§f{config.settings.max_bots} §f个假人，"
                f"§a{online} §f个在线\n"
                f"§f服务器验证：{self._server_status()}\n"
                f"§f传输方式：§f{config.transport_label()}\n"
                "§f假人是真实协议客户端，会出现在玩家列表里。\n"
                "§f请选择操作："
            ),
        )
        # 表单按钮底为浅灰：统一用黑色系文字保证对比度，不用亮色。
        form.add_button("§0创建假人\n§8在当前位置召唤", on_click=self.open_create_form)
        form.add_button("§0假人列表\n§8管理已有假人", on_click=self.open_bot_list)
        if self._plugin._is_admin(player):
            form.add_button("§0删除全部\n§8清空所有假人", on_click=self.open_clear_all)
        form.add_button("§0刷新", on_click=self.open_main_menu)
        player.send_form(form)

    # ---------------------------------------------------------------- 创建
    def open_create_form(self, player: Any) -> None:
        config = self._plugin._config
        if config.offline_status == "online":
            player.send_message(
                "§c服务器开启了正版验证（online-mode=true），假人无法登录。\n"
                "§7请把 server.properties 的 online-mode 改为 false 并重启服务器。"
            )
            return
        error = config.preflight_error()
        if error:
            player.send_message("§c" + error)
            return
        form = ModalForm(
            title="§l§a创建假人",
            controls=[
                TextInput(label="假人名称", placeholder="字母/数字/下划线，1-16 字符"),
            ],
            submit_button="创建",
        )

        def on_submit(p: Any, result: str) -> None:
            if not result:
                return
            values = self._reply_values(result, 1)
            if values is None:
                p.send_message("§c表单数据解析失败。")
                return
            name = str(values[0]).strip() if values[0] else ""
            self._plugin._gui_spawn(p, name)

        form.on_submit = on_submit
        player.send_form(form)

    # ---------------------------------------------------------------- 列表
    def open_bot_list(self, player: Any) -> None:
        bots = self._visible_bots(player)
        if not bots:
            form = ActionForm(title="§l§f假人列表", content="§f当前没有假人。")
            form.add_button("§0创建假人", on_click=self.open_create_form)
            form.add_button("§0返回", on_click=self.open_main_menu)
            player.send_form(form)
            return

        form = ActionForm(
            title="§l§f假人列表",
            content=f"§f共 §a{len(bots)} §f个假人，点击管理：",
        )
        for fp in bots:
            snap = self._plugin.manager.status(fp)
            # 按钮是浅灰底：文字用黑色系，状态不用亮色。
            btn_state = "在线" if snap["online"] else "离线"
            form.add_button(
                f"§0{fp.name}\n§8{btn_state} §8({snap['x']:.0f}, {snap['y']:.0f}, {snap['z']:.0f})",
                on_click=(lambda target=fp: lambda p: self.open_bot_manage(p, target))(),
            )
        form.add_button("§0返回", on_click=self.open_main_menu)
        player.send_form(form)

    # ---------------------------------------------------------------- 管理
    def open_bot_manage(self, player: Any, fp: FakePlayer) -> None:
        if not self._can_manage(player, fp):
            return
        snap = self._plugin.manager.status(fp)
        state = "§a在线" if snap["online"] else "§c离线"
        form = ActionForm(
            title=f"§l§b{fp.name}",
            content=(
                f"§f状态：{state}\n"
                f"§f坐标：§f({snap['x']:.1f}, {snap['y']:.1f}, {snap['z']:.1f})\n"
                f"§f主人：§f{fp.owner_name or '控制台'}\n"
                f"§f创建：§f{fp.created_at}"
                + (f"\n§c错误：{snap['error']}" if snap["error"] else "")
            ),
        )
        form.add_button("§0传送到我身边", on_click=lambda p: self._teleport_here(p, fp))
        form.add_button("§0传送到坐标", on_click=lambda p: self.open_teleport_form(p, fp))
        form.add_button("§0让假人发言", on_click=lambda p: self.open_say_form(p, fp))
        form.add_button("§0删除假人", on_click=lambda p: self.open_delete_confirm(p, fp))
        form.add_button("§8返回列表", on_click=self.open_bot_list)
        player.send_form(form)

    def open_teleport_form(self, player: Any, fp: FakePlayer) -> None:
        if not self._can_manage(player, fp):
            return
        snap = self._plugin.manager.status(fp)
        form = ModalForm(
            title=f"§l§e传送 {fp.name}",
            controls=[
                TextInput(label="X", placeholder=f"{snap['x']:.2f}"),
                TextInput(label="Y", placeholder=f"{snap['y']:.2f}"),
                TextInput(label="Z", placeholder=f"{snap['z']:.2f}"),
            ],
            submit_button="传送",
        )

        def on_submit(p: Any, result: str) -> None:
            if not result or not self._can_manage(p, fp):
                return
            values = self._reply_values(result, 3)
            if values is None:
                p.send_message("§c坐标格式错误。")
                return
            try:
                x = float(values[0]) if values[0] else snap["x"]
                y = float(values[1]) if values[1] else snap["y"]
                z = float(values[2]) if values[2] else snap["z"]
            except (TypeError, ValueError):
                p.send_message("§c坐标格式错误。")
                return
            if not all(math.isfinite(v) and abs(v) <= 3.0e7 for v in (x, y, z)):
                p.send_message("§c坐标无效。")
                return
            if not self._plugin.manager.move_to(fp, x, y, z):
                p.send_message("§c假人未在线。")
                return
            p.send_message(f"§a已传送 §b{fp.name} §a到 ({x:.1f}, {y:.1f}, {z:.1f})")

        form.on_submit = on_submit
        player.send_form(form)

    def open_say_form(self, player: Any, fp: FakePlayer) -> None:
        if not self._can_manage(player, fp):
            return
        form = ModalForm(
            title=f"§l§b{fp.name} 发言",
            controls=[TextInput(label="消息", placeholder="要发送的聊天内容")],
            submit_button="发送",
        )

        def on_submit(p: Any, result: str) -> None:
            if not result or not self._can_manage(p, fp):
                return
            values = self._reply_values(result, 1)
            if values is None:
                p.send_message("§c消息格式错误。")
                return
            message = str(values[0]).strip() if values[0] else ""
            if not message:
                return
            if len(message) > 256:
                p.send_message("§c消息过长（最多 256 字符）。")
                return
            if self._plugin._rate_limited(p, "say", 1.0):
                return
            if not self._plugin.manager.say(fp, message):
                p.send_message("§c假人未在线。")
                return
            p.send_message("§a已发送。")

        form.on_submit = on_submit
        player.send_form(form)

    def open_delete_confirm(self, player: Any, fp: FakePlayer) -> None:
        if not self._can_manage(player, fp):
            return
        form = ActionForm(
            title="§l§c删除假人",
            content=f"§f确定删除 §b{fp.name}§f 吗？此操作不可撤销。",
        )
        form.add_button("§0确认删除", on_click=lambda p: self._delete(p, fp))
        form.add_button("§8取消", on_click=lambda p: self.open_bot_manage(p, fp))
        player.send_form(form)

    def open_clear_all(self, player: Any) -> None:
        form = ActionForm(
            title="§l§c删除全部",
            content="§f确定删除所有假人吗？此操作不可撤销。",
        )
        form.add_button("§0确认删除", on_click=self._clear_all)
        form.add_button("§8取消", on_click=self.open_main_menu)
        player.send_form(form)

    # ---------------------------------------------------------------- 动作
    def _teleport_here(self, player: Any, fp: FakePlayer) -> None:
        if not self._can_manage(player, fp):
            return
        loc = player.location
        if not self._plugin.manager.move_to(fp, loc.x, loc.y, loc.z):
            player.send_message("§c假人未在线。")
            return
        player.send_message(f"§a已把 §b{fp.name} §a传送到你身边。")

    def _delete(self, player: Any, fp: FakePlayer) -> None:
        if not self._plugin.manager.can_manage(player, fp):
            player.send_message("§c你没有权限。")
            return
        self._plugin.manager.remove(fp)
        player.send_message(f"§a已删除假人 §b{fp.name}§a。")
        self.open_bot_list(player)

    def _clear_all(self, player: Any) -> None:
        if not self._plugin._is_admin(player):
            player.send_message("§c需要管理员权限。")
            return
        count = self._plugin.manager.remove_all()
        player.send_message(f"§a已删除 {count} 个假人。")
        self.open_main_menu(player)
