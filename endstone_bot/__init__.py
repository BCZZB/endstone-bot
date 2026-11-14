"""endstone_bot：纯协议假人插件。

假人不是 NPC/SimulatedPlayer，而是以真实客户端身份登录服务器的协议客户端：
BDS 1.26.60+ 使用 NetherNet（WebRTC，经内置 Node 侧车桥接），
更早的版本使用纯 Python 实现的 RakNet。
因此在玩家列表、聊天、区块加载等行为上都与真人一致。

注意：协议假人使用自签名离线身份，服务器必须在 server.properties 中设置
``online-mode=false``（同时 ``allow-list=false``，否则 BDS 拒绝启动）。
"""

from __future__ import annotations

__version__ = "4.3.0"

__all__ = ["BotPlugin"]


def __getattr__(name: str):
    if name == "BotPlugin":
        from endstone_bot.plugin import BotPlugin

        return BotPlugin
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
