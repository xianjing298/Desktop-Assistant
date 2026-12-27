# -*- coding: utf-8 -*-
"""桌面项目分类规则引擎与排除策略。"""

from __future__ import annotations

import enum
from pathlib import Path

from .. import config


class CategoryRule(str, enum.Enum):
    """六个分类目录的枚举表示，同时也是对应中文名称字符串。"""

    PROGRAM = "程序"
    IMAGE = "图片"
    DOCUMENT = "文档"
    ARCHIVE = "压缩"
    FOLDER = "目录"
    OTHER = "其它"


class Classifier:
    """按优先级判定桌面一级项目的分类，并执行安全排除。"""

    EXT_MAP: dict[str, str] = config.EXT_TO_CATEGORY
    EXCLUDED_NAMES: frozenset[str] = frozenset({
        "desktop.ini",
        "thumbs.db",
        config.APP_SHORTCUT_NAME.lower(),
        "桌面助手.lnk",  # 兼容旧版桌面快捷方式，升级后也不会被误归类
    })
    APP_PATH_MARKERS: tuple[str, ...] = (
        "xianjingdesktopassistant",
        "desktop_organizer_lite",
        "desktopassistantlite",
    )

    def __init__(self, app_shortcut: Path | None = None) -> None:
        self.app_shortcut: Path = app_shortcut or Path(config.APP_SHORTCUT_NAME)

    def is_excluded(
        self,
        path: Path,
        category_root: Path,
        app_shortcut: Path | None = None,
    ) -> bool:
        """判断项目是否属于禁止移动的系统项、分类目录或应用入口。"""
        name = path.name
        lower = name.lower()
        if lower in self.EXCLUDED_NAMES or lower.startswith("~$"):
            return True

        shortcut = app_shortcut or self.app_shortcut
        if lower == shortcut.name.lower():
            return True

        try:
            root_resolved = category_root.resolve()
            path_resolved = path.resolve()
        except OSError:
            root_resolved = category_root
            path_resolved = path
        # 分类名可由用户增删，因此这里不再枚举固定分类，
        # 凡是「桌面整理」目录本身或其直接子项都排除。
        if path_resolved == root_resolved:
            return True
        if path_resolved.parent == root_resolved:
            return True

        # 系统隐藏/受保护属性：仅在 Windows 上查询文件属性。
        if self._is_hidden_or_system(path):
            return True

        # 快捷方式目标双重校验：名称或目标指向本应用均排除。
        if path.suffix.lower() == ".lnk" and self._is_app_shortcut(path):
            return True
        return False

    def classify(
        self,
        path: Path,
        category_root: Path,
        app_shortcut: Path | None = None,
    ) -> CategoryRule:
        """判定分类：实体文件夹 → .lnk → 扩展名 → 其它。"""
        del category_root, app_shortcut  # 排除判定由 is_excluded 前置处理
        if path.is_dir():
            return CategoryRule.FOLDER
        lower = path.name.lower()
        if lower.endswith(".lnk"):
            # 指向文件夹的快捷方式归「目录」，其余（程序/文档/网址等）归「程序」。
            return (CategoryRule.FOLDER
                    if self._is_folder_shortcut(path)
                    else CategoryRule.PROGRAM)
        suffix = path.suffix.lower()
        category = self.EXT_MAP.get(suffix)
        if category is not None:
            return CategoryRule(category)
        return CategoryRule.OTHER

    @staticmethod
    def _is_hidden_or_system(path: Path) -> bool:
        """查询 FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM。"""
        import sys

        if sys.platform != "win32":
            return False
        try:
            from ..win32.api import Win32API
            from ..win32.types import FILE_ATTRIBUTE_HIDDEN, FILE_ATTRIBUTE_SYSTEM
            from ..win32.types import INVALID_FILE_ATTRIBUTES

            attrs = Win32API.get_file_attributes(path)
            if attrs == INVALID_FILE_ATTRIBUTES:
                return False
            return bool(attrs & (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM))
        except (ImportError, OSError):
            return False

    @classmethod
    def _is_folder_shortcut(cls, path: Path) -> bool:
        """解析 .lnk 目标，判断是否指向文件夹。"""
        import sys

        if sys.platform != "win32":
            return False
        try:
            from ..win32.api import Win32API

            return Win32API.target_is_folder(path)
        except (ImportError, OSError):
            return False

    @classmethod
    def _is_app_shortcut(cls, path: Path) -> bool:
        """解析 .lnk 目标，判断是否指向本应用安装目录或入口脚本。"""
        import sys

        if sys.platform != "win32":
            return False
        try:
            from ..win32.api import Win32API

            target, arguments = Win32API.get_shortcut_info(path)
        except (ImportError, OSError):
            return False
        combined = f"{target} {arguments}".lower()
        return any(marker in combined for marker in cls.APP_PATH_MARKERS)
