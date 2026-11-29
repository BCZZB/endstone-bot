"""假人管理器：创建、删除、持久化、状态查询。"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from endstone_bot.bot import BotInstance
from endstone_bot.config import ConfigManager
from endstone_bot.models import FakePlayer, generate_id, validate_name

DB_FILE = "bots.json"
DB_VERSION = 5


class FakeBotManager:
    def __init__(self, plugin: Any, data_folder: Path, config: ConfigManager, logger) -> None:
        self._plugin = plugin
        self._config = config
        self._logger = logger
        self._db_path = data_folder / DB_FILE
        self.bots: dict[str, FakePlayer] = {}
        self.instances: dict[str, BotInstance] = {}
        self.name_index: dict[str, str] = {}
        # 超过 max_bots 而未加载的记录，原样保留并在每次保存时写回，
        # 否则下一次 save() 会把它们从 bots.json 中永久抹掉。
        self._overflow: list = []
        # 上次落盘的坐标快照。fakeplayer 与 BotInstance.record 是同一个对象，
        # 直接拿两者自比永远相等，坐标变化无法被检测。必须单独记住上次的值。
        self._last_saved: dict[str, tuple[float, float, float]] = {}

    # ---------------------------------------------------------------- 持久化
    def save(self) -> None:
        try:
            data = {
                "version": DB_VERSION,
                "bots": [fp.to_record() for fp in self.bots.values()] + self._overflow,
            }
            tmp = self._db_path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self._db_path)
        except OSError as exc:
            self._logger.warning(f"保存 {DB_FILE} 失败：{exc}")
        else:
            # 仅在写入成功后更新快照，避免落盘失败时误以为已同步
            self._last_saved = {fp.id: (fp.x, fp.y, fp.z) for fp in self.bots.values()}

    def restore(self) -> None:
        if not self._db_path.exists():
            return
        try:
            data = json.loads(self._db_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            self._logger.warning(f"读取 {DB_FILE} 失败：{exc}")
            return
        if not isinstance(data, dict) or not isinstance(data.get("bots"), list):
            self._logger.warning(f"{DB_FILE} 格式不正确，已跳过恢复（不会覆盖原文件）")
            return
        restored = 0
        skipped_over_limit = 0
        self._overflow.clear()
        limit = max(self._config.settings.max_bots, 0)
        for item in data["bots"]:
            if len(self.bots) >= limit:
                skipped_over_limit += 1
                self._overflow.append(item)
                continue
            if not isinstance(item, dict):
                self._logger.warning("跳过无效假人记录：不是 JSON 对象")
                continue
            try:
                fp = FakePlayer.from_record(item)
            except (KeyError, TypeError, ValueError) as exc:
                self._logger.warning(f"跳过无效假人记录：{exc}")
                continue
            error = validate_name(fp.name)
            if error:
                self._logger.warning(f"跳过假人 {fp.name!r}：{error}")
                continue
            key = fp.name.lower()
            if fp.id in self.bots or key in self.name_index:
                continue
            self.bots[fp.id] = fp
            self.name_index[key] = fp.id
            self._last_saved[fp.id] = (fp.x, fp.y, fp.z)
            restored += 1
        if restored:
            self._logger.info(f"已恢复 {restored} 个假人记录")
        if skipped_over_limit:
            self._logger.warning(
                f"{DB_FILE} 中有 {skipped_over_limit} 条记录超过 max_bots={limit}，"
                "本次未加载但已原样保留；调大 max_bots 后重启即可恢复。"
            )

    # ---------------------------------------------------------------- 查询
    def get_by_name(self, name: str) -> FakePlayer | None:
        bot_id = self.name_index.get((name or "").strip().lower())
        return self.bots.get(bot_id) if bot_id else None

    def get_instance(self, fp: FakePlayer) -> BotInstance | None:
        return self.instances.get(fp.id)

    def status(self, fp: FakePlayer) -> dict:
        instance = self.instances.get(fp.id)
        if instance is None:
            return {"online": False, "spawned": False, "x": fp.x, "y": fp.y, "z": fp.z,
                    "error": "未启动", "uptime": 0.0}
        return instance.snapshot()

    def can_manage(self, sender: Any, fp: FakePlayer) -> bool:
        if fp.owner_uuid:
            sender_uuid = str(getattr(sender, "unique_id", "") or "")
            if sender_uuid and sender_uuid == fp.owner_uuid:
                return True
        elif fp.owner_name and fp.owner_name == str(getattr(sender, "name", "") or ""):
            return True
        return self._plugin._is_admin(sender)

    # ---------------------------------------------------------------- 创建 / 删除
    def spawn(self, owner: Any, name: str, x: float, y: float, z: float) -> tuple[FakePlayer | None, str]:
        error = validate_name(name)
        if error:
            return None, error
        if not all(math.isfinite(v) for v in (x, y, z)):
            return None, "坐标无效，请确认不是 NaN 或无穷大"
        if self._config.offline_status == "online":
            return None, "服务器开启了正版验证（online-mode=true），协议假人无法登录"
        preflight = self._config.preflight_error()
        if preflight:
            return None, preflight
        limit = self._config.settings.max_bots
        if len(self.bots) >= limit:
            return None, f"假人数量已达上限 {limit}，可在 config.json 调整 max_bots"
        if self.get_by_name(name):
            return None, "同名假人已存在"
        if any(str(getattr(p, "name", "")).lower() == name.lower() for p in self._plugin.server.online_players):
            return None, "该名称的玩家在线，请换一个名称"

        fp = FakePlayer(
            id=generate_id(),
            name=name,
            x=float(x), y=float(y), z=float(z),
            owner_name=str(getattr(owner, "name", "") or ""),
            owner_uuid=str(getattr(owner, "unique_id", "") or ""),
        )
        self.bots[fp.id] = fp
        self.name_index[fp.name.lower()] = fp.id
        instance = self._create_instance(fp)
        instance.start()
        instance.move_to(x, y, z)
        self.save()
        self._logger.info(f"已创建假人 {fp.name}")
        return fp, ""

    def _create_instance(self, fp: FakePlayer) -> BotInstance:
        instance = BotInstance(fp, self._config, self._logger)
        self.instances[fp.id] = instance
        return instance

    def remove(self, fp: FakePlayer) -> None:
        instance = self.instances.pop(fp.id, None)
        if instance is not None:
            instance.stop()
        self.bots.pop(fp.id, None)
        self.name_index.pop(fp.name.lower(), None)
        self.save()
        self._logger.info(f"已删除假人 {fp.name}")

    def remove_all(self) -> int:
        count = len(self.bots)
        for fp in list(self.bots.values()):
            instance = self.instances.pop(fp.id, None)
            if instance is not None:
                instance.stop()
        self.bots.clear()
        self.name_index.clear()
        # 显式"删除全部"时也要清掉未加载的溢出记录，否则它们会在重启后复活
        self._overflow.clear()
        self.save()
        return count

    # ---------------------------------------------------------------- 动作
    def move_to(self, fp: FakePlayer, x: float, y: float, z: float) -> bool:
        instance = self.instances.get(fp.id)
        if instance is None:
            return False
        instance.move_to(x, y, z)
        return True

    def say(self, fp: FakePlayer, message: str) -> bool:
        instance = self.instances.get(fp.id)
        if instance is None:
            return False
        instance.say(message)
        return True

    # ---------------------------------------------------------------- 调度
    def ensure_all(self) -> None:
        for fp in list(self.bots.values()):
            instance = self.instances.get(fp.id)
            if instance is None:
                instance = self._create_instance(fp)
            if not instance.alive:
                instance.start()

    def save_positions(self) -> None:
        # fp 与 instance.record 是同一个对象，不能用两者互相比对来判断坐标是否变化。
        # 改为与上次落盘的快照 _last_saved 比较；同时把实例的最新坐标写回 fp 记录。
        changed = False
        for fp in self.bots.values():
            instance = self.instances.get(fp.id)
            if instance is None:
                continue
            snap = instance.snapshot()
            new = (round(snap["x"], 2), round(snap["y"], 2), round(snap["z"], 2))
            # 先把实例的实时坐标同步到持久化记录，再决定是否落盘
            fp.x, fp.y, fp.z = new
            if self._last_saved.get(fp.id) != new:
                changed = True
        if changed:
            self.save()

    def shutdown(self) -> None:
        for instance in list(self.instances.values()):
            instance.stop()
        self.instances.clear()
        self.save()
