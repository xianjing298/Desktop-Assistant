# -*- coding: utf-8 -*-
"""整理映射清单的原子读写与损坏降级。"""

from __future__ import annotations

import datetime
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .. import config

SCHEMA_VERSION = 1


@dataclass
class MoveRecord:
    """单条移动映射记录。"""

    source_name: str
    category: str
    stored_name: str
    # "desktop"=用户桌面，"public"=公共桌面（还原时要回到原处）
    origin: str = "desktop"


@dataclass
class Manifest:
    """映射清单数据结构。"""

    schema_version: int = SCHEMA_VERSION
    organized: bool = False
    desktop_snapshot: str = ""
    items: list[MoveRecord] = field(default_factory=list)
    updated_at: str = ""


def now_iso() -> str:
    """返回带本地时区偏移的 ISO 8601 时间戳。"""
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


class ManifestStore:
    """负责 manifest.json 的安全持久化。"""

    def __init__(self, path: Path | None = None) -> None:
        self.path: Path = path if path is not None else config.get_manifest_path()

    def backup_corrupt(self) -> None:
        """将损坏清单重命名为 .bak（覆盖旧备份）。"""
        if self.path.exists():
            backup = self.path.with_name(self.path.name + ".bak")
            os.replace(self.path, backup)

    def load(self) -> Manifest:
        """加载清单；损坏或格式不合法时备份并返回空清单。"""
        if not self.path.exists():
            return Manifest()
        try:
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("manifest 根节点必须为对象")
            if int(data.get("schema_version", SCHEMA_VERSION)) != SCHEMA_VERSION:
                raise ValueError("manifest schema_version 不匹配")
            items: list[MoveRecord] = []
            for entry in data.get("items", []):
                if not isinstance(entry, dict):
                    raise ValueError("manifest items 元素必须为对象")
                items.append(MoveRecord(
                    source_name=str(entry["source_name"]),
                    category=str(entry["category"]),
                    stored_name=str(entry["stored_name"]),
                    origin=str(entry.get("origin", "desktop")),
                ))
            return Manifest(
                schema_version=SCHEMA_VERSION,
                organized=bool(data.get("organized", False)),
                desktop_snapshot=str(data.get("desktop_snapshot", "")),
                items=items,
                updated_at=str(data.get("updated_at", "")),
            )
        except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError):
            self.backup_corrupt()
            return Manifest()

    def save(self, manifest: Manifest) -> None:
        """先写 .tmp 再 os.replace 提交，避免半写文件。"""
        manifest.updated_at = now_iso()
        manifest.schema_version = SCHEMA_VERSION
        payload = {
            "schema_version": manifest.schema_version,
            "organized": manifest.organized,
            "desktop_snapshot": manifest.desktop_snapshot,
            "items": [
                {
                    "source_name": item.source_name,
                    "category": item.category,
                    "stored_name": item.stored_name,
                    "origin": item.origin,
                }
                for item in manifest.items
            ],
            "updated_at": manifest.updated_at,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, self.path)

    def clear(self) -> None:
        """写入空清单（保留分类目录，不删除任何用户文件）。"""
        self.save(Manifest(organized=False, desktop_snapshot=str(self.path.parent)))
