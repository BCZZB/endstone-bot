#!/usr/bin/env python3
"""把加密协议核心注入当前源码树。

用法：
    python tools/inject_core.py <目录或 wheel 路径>

核心 wheel 由闭源仓库 `BCZZB/endstone-bot-core` 构建，文件名带 Python 版本标签
（如 endstone_bot-4.3.0-cp311-cp311-manylinux_2_17_x86_64.win_amd64.whl）。
脚本会挑选与当前解释器匹配的 wheel，解压后复制：

    endstone_bot/protocol/
    endstone_bot/pyarmor_runtime_000000/
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "endstone_bot"
WANTED_DIRS = ("protocol",)
WANTED_PREFIXES = ("pyarmor_runtime_",)


def _candidates(source: Path) -> list[Path]:
    if source.is_file():
        return [source] if source.suffix == ".whl" else []
    return sorted(source.glob("*.whl"))


def _pick(wheels: list[Path]) -> Path | None:
    if not wheels:
        return None
    tag = f"cp{sys.version_info[0]}{sys.version_info[1]}"
    for wheel in wheels:
        if tag in wheel.name:
            return wheel
    return wheels[0] if len(wheels) == 1 else None


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__.strip())
        return 1
    source = Path(sys.argv[1]).expanduser().resolve()
    wheels = _candidates(source)
    wheel = _pick(wheels)
    if wheel is None:
        if wheels:
            print(f"! 目录中有多个 wheel，但没有匹配 cp{sys.version_info[0]}{sys.version_info[1]} 的包")
        else:
            print(f"! 在 {source} 中没有找到 .whl")
        return 1

    copied: list[str] = []
    with tempfile.TemporaryDirectory() as temp:
        with zipfile.ZipFile(wheel) as archive:
            archive.extractall(temp)
        extracted = Path(temp) / "endstone_bot"
        if not extracted.is_dir():
            print(f"! {wheel.name} 中没有 endstone_bot 目录")
            return 1
        for item in extracted.iterdir():
            if item.name in WANTED_DIRS or item.name.startswith(WANTED_PREFIXES):
                dest = TARGET / item.name
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.copytree(item, dest)
                copied.append(item.name)

    if not any(name == "protocol" for name in copied):
        print(f"! {wheel.name} 中没有加密核心 endstone_bot/protocol")
        return 1
    print(f"已从 {wheel.name} 注入：{', '.join(sorted(copied))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
