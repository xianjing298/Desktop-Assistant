# -*- coding: utf-8 -*-
"""全局常量、分类扩展名表与本地路径解析。

本模块不依赖 Win32 平台层，可在任意环境导入；涉及动态桌面路径的函数
在调用时才延迟导入 ``win32.api``，便于单元测试注入虚拟桌面。
"""

from __future__ import annotations

import datetime
import os
from pathlib import Path

APP_NAME = "先净桌面助手"
APP_VERSION = "1.5.7"
CATEGORY_ROOT_NAME = "桌面整理"
APP_SHORTCUT_NAME = "先净桌面助手.lnk"
# 安装后的启动器文件名（升级脚本用它 taskkill / 重启）
LAUNCHER_NAME = "XianJingDesk.exe"
LOCAL_APPDATA_DIR_NAME = "DesktopOrganizerLite"
INSTALL_DIR_NAME = "XianJingDesktopAssistant"

CATEGORIES = ("程序", "图片", "文档", "压缩", "目录", "其它")
# 分类卡片可增删：至少保留 2 个、最多 12 个，每行最多排 6 个标签。
CATEGORY_MIN_COUNT = 2
CATEGORY_MAX_COUNT = 12
CATEGORY_TAGS_PER_ROW = 6
CATEGORY_NAME_MAX_LEN = 6
CATEGORY_FALLBACK_NAME = "其它"
INVALID_CATEGORY_CHARS = '\\/:*?"<>|'


def clean_category_name(name: object) -> str:
    """去掉首尾与重复空白，返回候选分类名（可能为空串）。"""
    if not isinstance(name, str):
        return ""
    return " ".join(name.split()).strip()


def category_name_error(name: str, existing: list[str] | tuple[str, ...]) -> str | None:
    """校验新分类名；合法返回 None，否则返回给用户看的中文原因。"""
    cleaned = clean_category_name(name)
    if not cleaned:
        return "分类名称不能为空"
    if len(cleaned) > CATEGORY_NAME_MAX_LEN:
        return f"分类名称最多 {CATEGORY_NAME_MAX_LEN} 个字"
    if any(ch in cleaned for ch in INVALID_CATEGORY_CHARS):
        return '分类名称不能包含 \\ / : * ? " < > | 等字符'
    if cleaned in (".", ".."):
        return "分类名称不合法"
    if cleaned.casefold() in {str(item).casefold() for item in existing}:
        return "已存在同名分类"
    return None


def normalize_categories(value: object) -> list[str]:
    """把配置里的分类列表规范化；数量或内容不合法时回退默认分类。"""
    result: list[str] = []
    if isinstance(value, (list, tuple)):
        for item in value:
            name = clean_category_name(item)
            if not name or len(name) > CATEGORY_NAME_MAX_LEN:
                continue
            if any(ch in name for ch in INVALID_CATEGORY_CHARS):
                continue
            if name.casefold() in {existing.casefold() for existing in result}:
                continue
            result.append(name)
            if len(result) >= CATEGORY_MAX_COUNT:
                break
    if len(result) < CATEGORY_MIN_COUNT:
        return list(CATEGORIES)
    return result

PROGRAM_EXTS = frozenset({
    ".lnk", ".exe", ".msi", ".bat", ".cmd", ".com", ".scr",
    ".ps1", ".vbs", ".appref-ms", ".url",
})
IMAGE_EXTS = frozenset({
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".ico", ".webp",
    ".tif", ".tiff", ".svg", ".heic", ".raw", ".psd", ".ai", ".eps",
})
DOCUMENT_EXTS = frozenset({
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".pdf", ".txt",
    ".md", ".rtf", ".csv", ".wps", ".et", ".dps", ".odt", ".ods",
    ".odp", ".epub", ".mobi", ".xml", ".json",
})
ARCHIVE_EXTS = frozenset({
    ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".cab", ".iso",
})

EXT_TO_CATEGORY: dict[str, str] = {}
for _category, _exts in (
    ("程序", PROGRAM_EXTS),
    ("图片", IMAGE_EXTS),
    ("文档", DOCUMENT_EXTS),
    ("压缩", ARCHIVE_EXTS),
):
    for _ext in _exts:
        EXT_TO_CATEGORY[_ext] = _category

# 面板点一下浮到最上层后，静置多少秒重新沉到普通窗口之下。
ZORDER_FLOAT_SECONDS = 8
# 面板贴底时每隔多少秒兜底重绘一次（防止全屏程序退出后画面残留空白）
ZORDER_REPAINT_SECONDS = 5.0

CLOCK_TIMER_MS = 250  # 250ms 轮询：前台切换后能立刻重画面板（1s 太慢，会空白一阵）
CLOCK_TIMER_ID = 1

# 面板尺寸与图标尺寸可调范围（逻辑 96 DPI 像素）
PANEL_WIDTH_DEFAULT = 260
PANEL_WIDTH_MIN = 220
PANEL_WIDTH_MAX = 640
BOTTOM_HEIGHT_DEFAULT = 200
BOTTOM_HEIGHT_MIN = 170
BOTTOM_HEIGHT_MAX = 820
RESIZE_GRIP_PX = 16

# 图标尺寸预设：设置面板依次展示「小 / 中 / 大 / 特大」
ICON_SIZE_CHOICES = (("小", 18), ("中", 24), ("大", 30), ("特大", 38))
ICON_SIZE_DEFAULT = 24
ICON_SIZE_MIN = 16
ICON_SIZE_MAX = 48

MIN_LUNAR_DATE = datetime.date(1900, 1, 31)
MAX_LUNAR_DATE = datetime.date(2100, 12, 31)

DEFAULT_MARGIN_PX = 24
LOG_MAX_BYTES = 100 * 1024


def clamp_int(value: int, low: int, high: int) -> int:
    """把整数夹取到 [low, high] 区间。"""
    return max(low, min(high, int(value)))


def get_desktop_path() -> Path:
    """通过 SHGetKnownFolderPath 动态获取桌面路径（兼容 OneDrive 重定向）。"""
    from .win32.api import Win32API

    return Win32API.get_desktop_path()


def get_public_desktop_path() -> Path:
    """返回公共桌面路径；取不到时退回 PUBLIC 环境变量下的 Desktop。"""
    try:
        from .win32.api import Win32API

        return Win32API.get_public_desktop_path()
    except (ImportError, OSError):
        base = os.environ.get("PUBLIC", r"C:\Users\Public")
        return Path(base) / "Desktop"


def get_local_appdata() -> Path:
    """返回当前用户的 LOCALAPPDATA 目录。"""
    raw = os.environ.get("LOCALAPPDATA", "")
    if raw:
        return Path(raw)
    return Path.home() / "AppData" / "Local"


def get_app_data_dir() -> Path:
    """返回本工具本地数据目录。"""
    return get_local_appdata() / LOCAL_APPDATA_DIR_NAME


def get_install_dir() -> Path:
    """返回安装包默认安装目录（未安装时该目录可能不存在）。"""
    return get_local_appdata() / "Programs" / INSTALL_DIR_NAME


def get_category_root(desktop: Path | None = None) -> Path:
    """返回桌面分类根目录。"""
    base = desktop if desktop is not None else get_desktop_path()
    return base / CATEGORY_ROOT_NAME


def get_manifest_path() -> Path:
    """返回映射清单文件路径。"""
    return get_app_data_dir() / "manifest.json"


def get_settings_path() -> Path:
    """返回设置文件路径。"""
    return get_app_data_dir() / "settings.json"


def get_log_path() -> Path:
    """返回运行日志文件路径。"""
    return get_app_data_dir() / "app.log"


__all__ = [
    "APP_NAME", "APP_VERSION", "CATEGORY_ROOT_NAME", "APP_SHORTCUT_NAME",
    "LAUNCHER_NAME",
    "LOCAL_APPDATA_DIR_NAME", "INSTALL_DIR_NAME", "CATEGORIES", "PROGRAM_EXTS",
    "IMAGE_EXTS", "DOCUMENT_EXTS", "ARCHIVE_EXTS", "EXT_TO_CATEGORY",
    "CLOCK_TIMER_MS", "CLOCK_TIMER_ID", "MIN_LUNAR_DATE", "MAX_LUNAR_DATE",
    "DEFAULT_MARGIN_PX", "LOG_MAX_BYTES",
    "PANEL_WIDTH_DEFAULT", "PANEL_WIDTH_MIN", "PANEL_WIDTH_MAX",
    "BOTTOM_HEIGHT_DEFAULT", "BOTTOM_HEIGHT_MIN", "BOTTOM_HEIGHT_MAX",
    "RESIZE_GRIP_PX", "ICON_SIZE_CHOICES", "ICON_SIZE_DEFAULT",
    "ICON_SIZE_MIN", "ICON_SIZE_MAX", "clamp_int",
    "get_desktop_path", "get_public_desktop_path", "get_local_appdata",
    "get_app_data_dir",
    "get_install_dir", "get_category_root", "get_manifest_path",
    "get_settings_path", "get_log_path",
]