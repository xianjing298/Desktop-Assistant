# -*- coding: utf-8 -*-
"""有界 LRU 的 HICON 缓存，统一负责图标提取与 DestroyIcon 生命周期。"""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from ..win32 import api as W

if TYPE_CHECKING:
    from .category_container import CategoryItem

IconProvider = Callable[[Path | str, bool], int | None]
IconDestroyer = Callable[[int], None]


class IconCache:
    """有界 LRU 缓存（默认 256），通用回退图标独立持有，总 HICON ≤ 257。

    ``_lru`` 只保存 provider 返回的自有图标句柄；提取失败的键记入
    ``_failed_keys`` 并复用独立持有的 ``_fallback_icon``，避免同一 HICON
    被多次 DestroyIcon 或淘汰后继续使用已释放句柄。
    """

    def __init__(
        self,
        max_size: int = 256,
        provider: IconProvider | None = None,
        destroyer: IconDestroyer | None = None,
    ) -> None:
        self.max_size: int = max(1, int(max_size))
        self._lru: OrderedDict[str, int] = OrderedDict()
        self._failed_keys: set[str] = set()
        self._fallback_icon: int = 0
        self._fallback_failed: bool = False
        self._provider: IconProvider = provider if provider is not None else W.get_file_icon
        self._destroyer: IconDestroyer = destroyer if destroyer is not None else W.destroy_icon

    def get(self, item: CategoryItem) -> int | None:
        """获取项的图标；命中移至 LRU 队尾，失败键直接复用通用回退图标。"""
        key = item.icon_key()
        if key in self._lru:
            self._lru.move_to_end(key)
            return self._lru[key]
        if key in self._failed_keys:
            return self._fallback()
        try:
            hicon = self._provider(item.path, False)
        except (OSError, ValueError):
            hicon = None
        if not hicon:
            # 记住失败结果；失败键不写入 LRU，故不会触发回退图标被淘汰/重复释放。
            self._remember_failure(key)
            return self._fallback()
        self._lru[key] = int(hicon)
        while len(self._lru) > self.max_size:
            self._evict_oldest()
        return self._lru[key]

    def _remember_failure(self, key: str) -> None:
        """记录提取失败的键，按 max_size 限量避免无界增长。"""
        if len(self._failed_keys) >= self.max_size:
            self._failed_keys.clear()
        self._failed_keys.add(key)

    def _evict_oldest(self) -> None:
        """淘汰最久未用项；仅当句柄不再被其他条目引用时才释放。"""
        _, evicted = self._lru.popitem(last=False)
        if evicted not in self._lru.values():
            self._destroy(evicted)

    def _fallback(self) -> int | None:
        """按需提取并独立持有通用文件图标（按扩展名语义加 USEFILEATTRIBUTES）。"""
        if self._fallback_icon:
            return self._fallback_icon
        if self._fallback_failed:
            return None
        try:
            hicon = self._provider(Path("generic_file.bin"), True)
        except (OSError, ValueError):
            hicon = None
        if not hicon:
            self._fallback_failed = True
            return None
        self._fallback_icon = int(hicon)
        return self._fallback_icon

    def _destroy(self, hicon: int) -> None:
        """释放单个 HICON（容错，不因 Win32 返回失败而中断 UI）。"""
        if hicon:
            try:
                self._destroyer(int(hicon))
            except (OSError, ValueError):
                pass

    def clear(self) -> None:
        """去重释放 LRU 句柄，再单独释放通用回退图标（WM_DESTROY 调用）。"""
        for hicon in dict.fromkeys(self._lru.values()):
            self._destroy(hicon)
        self._lru.clear()
        self._failed_keys.clear()
        if self._fallback_icon:
            self._destroy(self._fallback_icon)
            self._fallback_icon = 0
        self._fallback_failed = False

    def size(self) -> int:
        """返回当前 LRU 缓存条目数。"""
        return len(self._lru)

    def total_handles(self) -> int:
        """返回当前持有的唯一 HICON 总数（含独立回退图标）。"""
        unique = set(self._lru.values())
        return len(unique) + (1 if self._fallback_icon and self._fallback_icon not in unique else 0)
