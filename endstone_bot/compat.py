"""版本与环境兼容性自检。

回答两个问题：

1. 装的是不是"正确的插件"——插件层版本、已安装包元数据版本是否一致，
   协议核心（运行时注入的 ``endstone_bot/protocol``）是否完整可用；
2. 当前系统是否满足运行要求——Python、Endstone、cryptography、Node.js。

设计原则：只读探测、绝不抛异常到调用方、每项独立降级。任何一项失败都应
以 status="fail"/"warn" 呈现，而不是中断插件。这样既能给玩家一句结论，
也能让 ``/bot doctor`` 列出逐条明细来定位问题。
"""

from __future__ import annotations

import importlib
import importlib.metadata as _metadata
import platform
import sys
from typing import Any

# 运行下限：与 pyproject.toml 的 requires-python / dependencies 保持一致
MIN_PYTHON = (3, 10)
MIN_ENDSTONE = (0, 11)
MIN_CRYPTOGRAPHY = 41

# 协议核心必备模块，缺失任意一个都视为"核心没装全"
_CORE_MODULES = (
    "endstone_bot.protocol.codec",
    "endstone_bot.protocol.raknet",
    "endstone_bot.protocol.session",
    "endstone_bot.protocol.discovery",
    "endstone_bot.protocol.auth",
)

# 每个 Bedrock 协议号对应的游戏大版本，仅用于自检展示（不参与登录逻辑）
_KNOWN_PROTOCOLS = {
    649: "1.21.0", 662: "1.21.20", 671: "1.21.30", 686: "1.21.40",
    698: "1.21.50", 712: "1.21.60", 766: "1.21.80", 776: "1.21.90",
    786: "1.21.100", 800: "1.21.110", 818: "1.21.120", 838: "1.26.0",
    844: "1.26.10", 857: "1.26.20", 871: "1.26.30", 889: "1.26.40",
    898: "1.26.50", 907: "1.26.60",
    2193: "1.26.51", 2225: "1.26.66",
}


def _ver_tuple(text: str) -> tuple[int, ...]:
    """把 "0.11.16" 这类版本串转成可比较的整数元组，忽略非数字后缀。"""
    parts: list[int] = []
    for chunk in text.split(".")[:4]:
        digits = ""
        for ch in chunk:
            if ch.isdigit():
                digits += ch
            else:
                break
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def _ge(current: str, minimum: tuple[int, ...]) -> bool:
    cur = _ver_tuple(current)
    # 用 0 补齐到相同长度，避免 (0, 11) < (0, 11, 0)
    n = max(len(cur), len(minimum))
    return cur + (0,) * (n - len(cur)) >= minimum + (0,) * (n - len(minimum))


def _plugin_version() -> str:
    try:
        from endstone_bot import __version__

        return str(__version__)
    except Exception:
        return "未知"


def _dist_version() -> str | None:
    """已安装包元数据版本。源码直接运行（未 pip install）时返回 None。"""
    try:
        return _metadata.version("endstone-bot")
    except Exception:
        return None


def _core_state() -> tuple[bool, str, str | None]:
    """返回 (是否完整, 详情, 核心版本标记或 None)。"""
    missing: list[str] = []
    for name in _CORE_MODULES:
        try:
            importlib.import_module(name)
        except Exception as exc:
            missing.append(f"{name.rsplit('.', 1)[-1]}({type(exc).__name__})")
    version: str | None = None
    try:
        mod = importlib.import_module("endstone_bot.protocol")
        for attr in ("__version__", "CORE_VERSION"):
            value = getattr(mod, attr, None)
            if value:
                version = str(value)
                break
    except Exception:
        pass
    if missing:
        return False, "缺少核心模块：" + "、".join(missing), version
    return True, "协议核心模块齐全", version


def _node_state() -> tuple[bool, str]:
    try:
        from endstone_bot.protocol.nethernet import node_ok, node_status

        return bool(node_ok()), node_status()
    except Exception as exc:
        return False, f"无法检测 Node.js（{type(exc).__name__}）"


def check(
    protocol: int | None = None,
    need_nethernet: bool = False,
) -> list[dict[str, str]]:
    """执行一次完整自检。

    每项返回 ``{"name", "status", "detail"}``，status 取值：

    - ``ok``   通过
    - ``warn`` 非致命提醒
    - ``fail`` 不满足要求 / 装错版本
    """
    results: list[dict[str, str]] = []

    def add(name: str, status: str, detail: str) -> None:
        results.append({"name": name, "status": status, "detail": detail})

    # 1) 插件层版本
    pv = _plugin_version()
    add("插件版本", "ok", pv)

    # 2) 已安装包元数据版本 vs 插件层版本（检测"装错版本"）
    dist = _dist_version()
    if dist is None:
        add("安装记录", "warn", "未通过 pip 安装（源码直接运行），跳过包版本比对")
    elif dist == pv:
        add("安装记录", "ok", f"包版本与插件一致（{dist}）")
    else:
        add("安装记录", "fail", f"版本错配：包元数据={dist}，插件层={pv}，请重装匹配版本")

    # 3) 协议核心完整性
    core_ok, core_detail, core_ver = _core_state()
    if core_ok:
        extra = f"（核心标记 {core_ver}）" if core_ver and core_ver == pv else ""
        mismatch = bool(core_ver and core_ver != pv)
        add(
            "协议核心",
            "fail" if mismatch else "ok",
            (f"核心版本错配：{core_ver} ≠ 插件 {pv}" if mismatch else core_detail + extra),
        )
    else:
        add("协议核心", "fail", core_detail)

    # 4) Python
    py = "{}.{}.{}".format(*sys.version_info[:3])
    add(
        "Python",
        "ok" if _ge(py, MIN_PYTHON) else "fail",
        f"{py}（要求 ≥ {'.'.join(map(str, MIN_PYTHON))}，{platform.machine()}）",
    )

    # 5) Endstone
    try:
        import endstone

        es = str(getattr(endstone, "__version__", "未知"))
        mc = str(getattr(endstone, "__minecraft_version__", ""))
        es_ok = _ge(es, MIN_ENDSTONE) if es != "未知" else False
        add(
            "Endstone",
            "ok" if es_ok else "warn",
            f"{es}" + (f"（Minecraft {mc}）" if mc else "") + f"（要求 ≥ {'.'.join(map(str, MIN_ENDSTONE))}）",
        )
    except Exception as exc:
        add("Endstone", "fail", f"无法导入（{type(exc).__name__}）")

    # 6) cryptography
    try:
        crypto = _metadata.version("cryptography")
        add(
            "cryptography",
            "ok" if _ge(crypto, (MIN_CRYPTOGRAPHY,)) else "fail",
            f"{crypto}（要求 ≥ {MIN_CRYPTOGRAPHY}）",
        )
    except Exception:
        add("cryptography", "fail", "未安装（要求 ≥ 41）")

    # 7) Node.js（仅 NetherNet 必需）
    node_ok, node_detail = _node_state()
    if need_nethernet:
        add("Node.js", "ok" if node_ok else "fail", node_detail + "（NetherNet 传输必需）")
    else:
        add("Node.js", "ok" if node_ok else "warn", node_detail + "（RakNet 传输可不装）")

    # 8) 目标 BDS 协议号
    if protocol and protocol > 0:
        label = _KNOWN_PROTOCOLS.get(protocol, "未知版本")
        add("目标协议", "ok", f"协议 {protocol}（{label}）")
    else:
        add("目标协议", "warn", "尚未探测到协议号")

    return results


def worst_status(results: list[dict[str, str]]) -> str:
    """总体结论：任一 fail 则为 fail，否则任一 warn 为 warn，反之为 ok。"""
    statuses = {item.get("status") for item in results}
    if "fail" in statuses:
        return "fail"
    if "warn" in statuses:
        return "warn"
    return "ok"


def summary_line(results: list[dict[str, str]]) -> str:
    """给日志/聊天用的一行结论。"""
    overall = worst_status(results)
    fails = [r["name"] for r in results if r.get("status") == "fail"]
    warns = [r["name"] for r in results if r.get("status") == "warn"]
    label = {"ok": "全部正常", "warn": "有提醒", "fail": "发现问题"}[overall]
    parts = [f"版本自检：{label}"]
    if fails:
        parts.append("异常：" + "、".join(fails))
    if warns:
        parts.append("提醒：" + "、".join(warns))
    return "；".join(parts)
