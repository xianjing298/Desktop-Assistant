# -*- coding: utf-8 -*-
"""面板位置、尺寸、图标大小与开关状态的本地持久化。"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .. import config


@dataclass
class Settings:
    """用户设置；pos_x/pos_y 为 -1 时表示默认右下角。

    panel_width / bottom_height / icon_size 均为逻辑 96 DPI 像素，
    加载时统一夹取到合法区间，避免手改配置导致布局越界。
    """

    pos_x: int = -1
    pos_y: int = -1
    expanded: bool = True
    always_on_top: bool = False
    panel_width: int = config.PANEL_WIDTH_DEFAULT
    bottom_height: int = config.BOTTOM_HEIGHT_DEFAULT
    icon_size: int = config.ICON_SIZE_DEFAULT
    # 分类卡片可增删：顺序即面板标签顺序，默认 6 个内置分类。
    categories: list[str] = field(default_factory=lambda: list(config.CATEGORIES))
    # 是否把「公共桌面」的图标也纳入整理；移动公共桌面项目需要管理员权限。
    organize_public_desktop: bool = False
    # 界面语言：zh / en / fr / ja；非中文只显示公历日期。
    language: str = "zh"
    # 各分类内的图标顺序：分类名 -> 磁盘文件名列表（用户拖拽排序的结果）。
    icon_order: dict[str, list[str]] = field(default_factory=dict)


def normalize_icon_order(value: object) -> dict[str, list[str]]:
    """净化「分类 -> 文件名列表」：丢弃非字符串与非列表项，限制长度避免异常配置。"""
    if not isinstance(value, dict):
        return {}
    result: dict[str, list[str]] = {}
    for key, names in value.items():
        if not isinstance(key, str) or not isinstance(names, list):
            continue
        cleaned = [str(name) for name in names if isinstance(name, str) and name][:2000]
        if cleaned:
            result[key] = cleaned
    return result


class SettingsStore:
    """settings.json 原子读写，损坏时降级默认值。"""

    def __init__(self, path: Path | None = None) -> None:
        self.path: Path = path if path is not None else config.get_settings_path()

    def load(self) -> Settings:
        """加载设置，忽略旧版本遗留字段，异常时返回默认配置。"""
        if not self.path.exists():
            return Settings()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return Settings()
            return Settings(
                pos_x=int(data.get("pos_x", -1)),
                pos_y=int(data.get("pos_y", -1)),
                expanded=bool(data.get("expanded", True)),
                # v1.3 起默认「沉到普通窗口之下，点击才浮起」。
                # 旧版本没有置顶开关，历史写入的 true 只是硬编码默认值，
                # 因此用 zorder_v2 标记做一次性迁移，避免老用户被永久置顶。
                always_on_top=(
                    bool(data.get("always_on_top", False))
                    if data.get("zorder_v2") is True else False
                ),
                panel_width=config.clamp_int(
                    int(data.get("panel_width", config.PANEL_WIDTH_DEFAULT)),
                    config.PANEL_WIDTH_MIN, config.PANEL_WIDTH_MAX,
                ),
                bottom_height=config.clamp_int(
                    int(data.get("bottom_height", config.BOTTOM_HEIGHT_DEFAULT)),
                    config.BOTTOM_HEIGHT_MIN, config.BOTTOM_HEIGHT_MAX,
                ),
                icon_size=config.clamp_int(
                    int(data.get("icon_size", config.ICON_SIZE_DEFAULT)),
                    config.ICON_SIZE_MIN, config.ICON_SIZE_MAX,
                ),
                categories=config.normalize_categories(
                    data.get("categories", config.CATEGORIES)
                ),
                organize_public_desktop=bool(data.get("organize_public_desktop", False)),
                language=str(data.get("language", "zh")),
                icon_order=normalize_icon_order(data.get("icon_order", {})),
            )
        except (OSError, UnicodeDecodeError, ValueError, TypeError, AttributeError):
            return Settings()

    def save(self, settings: Settings) -> None:
        """原子写入设置（仅输出当前版本字段）。"""
        payload = {
            "pos_x": settings.pos_x,
            "pos_y": settings.pos_y,
            "expanded": settings.expanded,
            "always_on_top": bool(settings.always_on_top),
            # Z 序语义版本标记：存在即表示该文件的置顶值按 v1.3 之后语义解释。
            "zorder_v2": True,
            "panel_width": config.clamp_int(
                settings.panel_width, config.PANEL_WIDTH_MIN, config.PANEL_WIDTH_MAX
            ),
            "bottom_height": config.clamp_int(
                settings.bottom_height, config.BOTTOM_HEIGHT_MIN, config.BOTTOM_HEIGHT_MAX
            ),
            "icon_size": config.clamp_int(
                settings.icon_size, config.ICON_SIZE_MIN, config.ICON_SIZE_MAX
            ),
            "categories": config.normalize_categories(settings.categories),
            "organize_public_desktop": bool(settings.organize_public_desktop),
            "language": settings.language,
            "icon_order": normalize_icon_order(settings.icon_order),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)