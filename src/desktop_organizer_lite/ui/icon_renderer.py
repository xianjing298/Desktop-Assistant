# -*- coding: utf-8 -*-
"""按（图标键, 显示尺寸）缓存已高质量缩放好的图标位图。

DrawIconEx 缩放走 DC 的拉伸模式（默认最近邻），48→38 这类非整数倍缩放
会出现阶梯与毛刺。这里先用 GDI+ 双三次把源图标重采样到最终像素尺寸，
再交给 DrawIconEx 做 1:1 绘制，边缘平滑且 alpha 正确。
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Callable

from ..win32 import api as W
from ..win32 import gdiplus

Rasterizer = Callable[..., int | None]
IconDestroyer = Callable[[int], None]


def normalize_size(size: object, min_size: int = 8, max_size: int = 256) -> int | None:
    """把外部传入的尺寸收敛成 [min_size, max_size] 的整数；非法值返回 None。"""
    try:
        px = int(size)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if px <= 0:
        return None
    return max(int(min_size), min(int(max_size), px))


class IconRenderer:
    """把源 HICON 重采样成目标尺寸的 32bpp 位图并缓存，句柄归本类所有。

    源 HICON 由 IconCache 持有与释放，本类只读不销毁；缩放后的新 HICON
    由本类 DestroyIcon。任一环节失败都返回 None，调用方回退直绘源图标。
    """

    def __init__(
        self,
        max_entries: int = 192,
        rasterizer: Rasterizer | None = None,
        destroyer: IconDestroyer | None = None,
        min_size: int = 8,
        max_size: int = 256,
    ) -> None:
        self.max_entries: int = max(1, int(max_entries))
        self.min_size: int = int(min_size)
        self.max_size: int = int(max_size)
        self._lru: OrderedDict[tuple[str, int, int], int] = OrderedDict()
        self._failed: set[tuple[str, int, int]] = set()
        self._rasterizer: Rasterizer = (
            rasterizer if rasterizer is not None else gdiplus.rasterize_bitmap
        )
        self._destroyer: IconDestroyer = destroyer if destroyer is not None else W.delete_object

    def get(
        self, key: object, source_hicon: int, size: object, background: int = 0,
    ) -> int | None:
        """返回 key 在 size 尺寸下的 HBITMAP；无法缩放时返回 None。

        ``background`` 非 0 时按该 ARGB 底色预合成，得到不透明位图，
        用于规避分层窗口上按像素 alpha 合成发黑的问题。
        """
        if not source_hicon:
            return None
        px = normalize_size(size, self.min_size, self.max_size)
        if px is None:
            return None
        cache_key = (str(key), px, int(background))
        cached = self._lru.get(cache_key)
        if cached is not None:
            self._lru.move_to_end(cache_key)
            return cached
        if cache_key in self._failed:
            return None
        try:
            scaled = self._rasterizer(int(source_hicon), px, int(background))
        except (OSError, ValueError, AttributeError):
            scaled = None
        if not scaled:
            # 失败只记一次，避免每帧重复调用开销大的重采样。
            if len(self._failed) >= self.max_entries:
                self._failed.clear()
            self._failed.add(cache_key)
            return None
        # 缓存值可以是 HBITMAP/GDI+ 位图句柄，也可以是像素字节串，保持原样。
        self._lru[cache_key] = scaled
        while len(self._lru) > self.max_entries:
            self._evict_oldest()
        return self._lru[cache_key]

    def _evict_oldest(self) -> None:
        """淘汰最久未用的缩放图标并释放句柄。"""
        _, evicted = self._lru.popitem(last=False)
        self._destroy(evicted)

    def _destroy(self, hicon: object) -> None:
        # 像素字节串没有句柄可释放。
        if not isinstance(hicon, int) or not hicon:
            return
        try:
            self._destroyer(int(hicon))
        except (OSError, ValueError):
            pass

    def clear(self) -> None:
        """释放全部缩放图标（面板销毁时调用）。"""
        for hicon in dict.fromkeys(self._lru.values()):
            self._destroy(hicon)
        self._lru.clear()
        self._failed.clear()

    def size(self) -> int:
        """返回当前缓存的缩放图标数量。"""
        return len(self._lru)

    def total_handles(self) -> int:
        """返回当前持有的唯一 HICON 数量。"""
        return len(set(self._lru.values()))