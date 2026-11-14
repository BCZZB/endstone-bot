"""假人数据模型与名称校验。"""

from __future__ import annotations

import math
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

NAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{1,16}$")
BEIJING = timezone(timedelta(hours=8))


def generate_id() -> str:
    return uuid.uuid4().hex[:12]


def validate_name(name: str) -> str | None:
    name = (name or "").strip()
    if not name:
        return "名称不能为空"
    if not NAME_PATTERN.match(name):
        return "名称只能包含字母、数字、下划线，长度 1-16"
    return None


def now_text() -> str:
    return datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M:%S")


def _finite(value: object, default: float = 0.0) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


@dataclass
class FakePlayer:
    id: str
    name: str
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    owner_name: str = ""
    owner_uuid: str = ""
    created_at: str = field(default_factory=now_text)

    def to_record(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "x": round(self.x, 2),
            "y": round(self.y, 2),
            "z": round(self.z, 2),
            "owner_name": self.owner_name,
            "owner_uuid": self.owner_uuid,
            "created_at": self.created_at,
        }

    @classmethod
    def from_record(cls, data: dict) -> "FakePlayer":
        return cls(
            id=str(data.get("id") or generate_id()),
            name=str(data.get("name") or ""),
            x=_finite(data.get("x")),
            y=_finite(data.get("y")),
            z=_finite(data.get("z")),
            owner_name=str(data.get("owner_name", "")),
            owner_uuid=str(data.get("owner_uuid", "")),
            created_at=str(data.get("created_at") or now_text()),
        )
