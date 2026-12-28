# -*- coding: utf-8 -*-
"""分类内嵌图标容器：目录一级扫描、动态网格绘制、悬停/选中与滚轮。

网格行列数由 Layout 依据面板宽度、内容区高度与图标尺寸实时计算，
因此拉宽/拉高窗口或调整图标大小后，命中与绘制始终与网格一致。
"""

from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from ..core import i18n
from ..core.organizer import Organizer
from ..win32 import gdi as G
from ..win32 import gdiplus
from ..win32 import types as T
from . import theme
from .icon_cache import IconCache
from .icon_renderer import IconRenderer
from .layout import (
    CONTAINER_COLS,
    CONTAINER_GAP_X,
    CONTAINER_GAP_Y,
    CONTAINER_MARGIN_X,
    CONTAINER_ROWS_VISIBLE,
    CONTAINER_SCROLLBAR_W,
    CONTAINER_TITLE_H,
    WHEEL_DELTA,
    WHEEL_STEP_ROWS,
    Layout,
    Rect,
)

EXCLUDED_NAMES = frozenset({"desktop.ini", "thumbs.db"})

def colorref_to_argb(color: int) -> int:
    """COLORREF(0x00BBGGRR) 转 GDI+ 的 ARGB(0xAARRGGBB)，并强制不透明。"""
    red = int(color) & 0xFF
    green = (int(color) >> 8) & 0xFF
    blue = (int(color) >> 16) & 0xFF
    return 0xFF000000 | (red << 16) | (green << 8) | blue


@dataclass(frozen=True)
class CategoryItem:
    """分类目录一级的单个可展示项。"""

    name: str           # 磁盘文件名（含扩展名），用于排序与打开
    display_name: str   # .lnk 去掉 .lnk 后缀；其余为 name
    path: Path          # 完整路径，双击 ShellExecuteW 打开
    is_dir: bool
    suffix: str         # name 的小写扩展名，如 ".lnk" / ".jpg" / ""

    def icon_key(self) -> str:
        """返回图标缓存键：.lnk 用全路径，其余用扩展名（无扩展名用 <none>）。"""
        return self.path.as_posix().casefold() if self.suffix == ".lnk" else (self.suffix or "<none>")


class CategoryContainerView:
    """单个分类的图标网格视图，惰性获取可视格图标。"""

    def __init__(
        self, organizer: Organizer, icon_cache: IconCache,
        icon_renderer: IconRenderer | None = None,
    ) -> None:
        self.organizer: Organizer = organizer
        self.icon_cache: IconCache = icon_cache
        # 按最终像素尺寸缓存的缩放图标，句柄归本视图所有。
        self._pixel_cache: dict[tuple[str, int, int], tuple[object, int] | None] = {}
        self.icon_renderer: IconRenderer = (
            icon_renderer if icon_renderer is not None else IconRenderer(
                rasterizer=gdiplus.render_icon_pixels,
                destroyer=lambda _value: None,
            )
        )
        self.category: str = ""
        # 界面语言（面板注入）：只影响标题与空态文案，目录名始终是中文。
        self.language: str = "zh"
        self.items: list[CategoryItem] = []
        self.scroll_row: int = 0
        self.hover_index: int | None = None
        self.selected_index: int | None = None
        # 拖拽排序时的插入位置（0..len(items)），None 表示未在排序。
        self.drop_slot: int | None = None

    def open(self, category: str, layout: Layout) -> None:
        """切换分类、扫描目录并重置滚动与悬停/选中状态。"""
        self.category = category
        self.scroll_row = 0
        self.hover_index = None
        self.selected_index = None
        self.drop_slot = None
        self.refresh(layout)

    def close(self) -> None:
        """清空分类与列表状态；共享 IconCache 由 FloatingPanel.on_destroy 统一释放。"""
        self.category = ""
        self.items = []
        self.scroll_row = 0
        self.hover_index = None
        self.selected_index = None
        self.drop_slot = None

    def release_icons(self) -> None:
        """释放所有缩放图标句柄（面板销毁时调用）。"""
        self.icon_renderer.clear()
        self._pixel_cache.clear()

    def refresh(self, layout: Layout | None = None) -> None:
        """重新扫描当前分类；保持滚动位置并夹取到新上界，按路径保留选中项。"""
        if not self.category:
            return
        selected_path: Path | None = None
        if self.selected_index is not None and 0 <= self.selected_index < len(self.items):
            selected_path = self.items[self.selected_index].path
        directory = self.organizer.category_root / self.category
        self.items = self.scan(directory)
        self.scroll_row = min(self.scroll_row, self.max_scroll_row(layout))
        self.hover_index = None
        self.drop_slot = None
        if selected_path is not None:
            self.selected_index = next(
                (index for index, item in enumerate(self.items) if item.path == selected_path),
                None,
            )
        else:
            self.selected_index = None

    @staticmethod
    def scan(directory: Path) -> list[CategoryItem]:
        """仅扫描分类目录一级；跳过隐藏/系统/临时项，按文件名 casefold 升序。"""
        if not directory.is_dir():
            return []
        use_win32_attrs = sys.platform == "win32"
        if use_win32_attrs:
            try:
                from ..win32 import api as W
            except (ImportError, OSError):
                use_win32_attrs = False
                W = None  # type: ignore[assignment]
        items: list[CategoryItem] = []
        try:
            entries = list(os.scandir(directory))
        except OSError:
            return []
        for entry in entries:
            name = entry.name
            folded = name.casefold()
            if folded in EXCLUDED_NAMES or name.startswith("~$"):
                continue
            if use_win32_attrs:
                attrs = W.get_file_attributes(entry.path)
                if attrs != T.INVALID_FILE_ATTRIBUTES and (
                    attrs & (T.FILE_ATTRIBUTE_HIDDEN | T.FILE_ATTRIBUTE_SYSTEM)
                ):
                    continue
            suffix = Path(name).suffix.casefold()
            display_name = name[:-4] if suffix == ".lnk" else name
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                continue
            items.append(CategoryItem(name, display_name, Path(entry.path), is_dir, suffix))
        items.sort(key=lambda item: item.name.casefold())
        return items

    def max_scroll_row(self, layout: Layout | None = None) -> int:
        """返回允许的最大起始行；未提供布局时按默认网格计算。"""
        cols = layout.container_cols if layout is not None else CONTAINER_COLS
        rows = layout.container_rows if layout is not None else CONTAINER_ROWS_VISIBLE
        total_rows = math.ceil(len(self.items) / max(1, cols))
        return max(0, total_rows - rows)

    def grid_geometry(self, layout: Layout) -> tuple[int, int, int, int]:
        """返回容器网格的 (起点x, 起点y, 单元模式宽, 单元模式高)，均为物理像素。"""
        rect = layout.container_rect
        s = layout.scale
        return (
            rect.x + s(CONTAINER_MARGIN_X),
            rect.y + s(CONTAINER_TITLE_H),
            s(layout.container_cell_w + CONTAINER_GAP_X),
            s(layout.container_cell_h + CONTAINER_GAP_Y),
        )

    def hit_index(self, x: int, y: int, layout: Layout) -> int:
        """返回可见网格命中的 items 下标，未命中返回 -1。"""
        rect = layout.container_rect
        if rect.w <= 0 or rect.h <= 0 or not rect.contains(x, y):
            return -1
        s = layout.scale
        grid_top = rect.y + s(CONTAINER_TITLE_H)
        if y < grid_top:
            return -1
        local_x = x - rect.x - s(CONTAINER_MARGIN_X)
        local_y = y - grid_top
        if local_x < 0 or local_y < 0:
            return -1
        pitch_x, pitch_y = self.grid_geometry(layout)[2:]
        if pitch_x <= 0 or pitch_y <= 0:
            return -1
        col = local_x // pitch_x
        row = local_y // pitch_y
        if col >= layout.container_cols or row >= layout.container_rows:
            return -1
        if local_x - col * pitch_x >= s(layout.container_cell_w):
            return -1
        if local_y - row * pitch_y >= s(layout.container_cell_h):
            return -1
        index = (self.scroll_row + row) * layout.container_cols + col
        return index if 0 <= index < len(self.items) else -1

    def set_hover(self, x: int, y: int, layout: Layout) -> bool:
        """更新悬停索引，返回是否发生变化。"""
        index = self.hit_index(x, y, layout)
        resolved = index if index >= 0 else None
        if resolved == self.hover_index:
            return False
        self.hover_index = resolved
        return True

    def apply_order(self, names: list[str] | tuple[str, ...]) -> bool:
        """按已保存的文件名顺序重排当前列表；未知名称保持原有相对顺序追加在后。"""
        if not names or not self.items:
            return False
        position = {str(name).casefold(): index for index, name in enumerate(names)}
        fallback = len(position)
        selected_path = None
        if self.selected_index is not None and 0 <= self.selected_index < len(self.items):
            selected_path = self.items[self.selected_index].path
        ordered = sorted(self.items, key=lambda item: position.get(item.name.casefold(), fallback))
        if [item.name for item in ordered] == [item.name for item in self.items]:
            return False
        self.items = ordered
        self.hover_index = None
        if selected_path is not None:
            self.selected_index = next(
                (index for index, item in enumerate(ordered) if item.path == selected_path),
                None,
            )
        return True

    def slot_at(self, x: int, y: int, layout: Layout) -> int:
        """返回指针处的插入位置（0..len(items)），用于拖拽排序。"""
        if not self.items:
            return 0
        cols = max(1, layout.container_cols)
        rows = max(1, layout.container_rows)
        s = layout.scale
        grid_x, grid_y, pitch_x, pitch_y = self.grid_geometry(layout)
        if pitch_x <= 0 or pitch_y <= 0:
            return len(self.items)
        local_x = x - grid_x
        local_y = y - grid_y
        col = max(0, min(cols - 1, int(local_x // pitch_x))) if local_x > 0 else 0
        row = max(0, min(rows - 1, int(local_y // pitch_y))) if local_y > 0 else 0
        slot = (self.scroll_row + row) * cols + col
        # 落在格子右半边时插到该格之后，手感更接近资源管理器。
        if local_x - col * pitch_x > s(layout.container_cell_w) / 2:
            slot += 1
        return max(0, min(slot, len(self.items)))

    def move_item(self, source: int, slot: int | None) -> int | None:
        """把第 source 项挪到插入位置 slot，返回移动后的下标（无效输入返回 None）。"""
        if slot is None or not (0 <= source < len(self.items)):
            return None
        target = int(slot)
        if target > source:
            target -= 1
        target = max(0, min(target, len(self.items) - 1))
        if target == source:
            return source
        item = self.items.pop(source)
        self.items.insert(target, item)
        self.hover_index = None
        self.selected_index = target
        return target

    def set_selected(self, index: int) -> None:
        """设置单选索引，负数或越界时清空。"""
        self.selected_index = index if 0 <= index < len(self.items) else None

    def on_wheel(self, delta: int, layout: Layout) -> bool:
        """每格滚轮滚动 1 行，夹取 [0, max_scroll_row]，返回是否变化。"""
        if not self.items or delta == 0:
            return False
        max_row = self.max_scroll_row(layout)
        if max_row <= 0:
            return False
        steps = max(1, abs(delta) // WHEEL_DELTA) * WHEEL_STEP_ROWS
        direction = -1 if delta > 0 else 1
        new_row = min(max(self.scroll_row + direction * steps, 0), max_row)
        if new_row == self.scroll_row:
            return False
        self.scroll_row = new_row
        self.hover_index = None
        return True

    def blit_icon(
        self, hdc: int, index: int, hicon: int,
        x: int, y: int, px: int, bg: int,
    ) -> None:
        """把图标以 GDI+ 高质量缩放并预合成到格子底色后按像素贴图，避免锯齿与透明区发黑。"""
        key = self.items[index].icon_key() if index < len(self.items) else "?"
        argb = colorref_to_argb(bg)
        bitmap = 0
        try:
            bitmap = self.icon_renderer.get(key, hicon, px, argb)
        except TypeError:
            bitmap = self.icon_renderer.get(key, hicon, px)
        except Exception:  # 渲染失败时回落到 GDI 绘制，绝不丢图标
            bitmap = 0
        if bitmap and gdiplus.draw_pixels(hdc, bitmap, px, x, y):
            return
        G.draw_icon(hdc, hicon or 0, x, y, px, px)

    def draw(self, hdc: int, layout: Layout, gdi: G.GdiResources) -> None:
        """绘制容器标题、空态、动态网格、悬停/选中态与右侧细滚动指示条。"""
        rect = layout.container_rect
        if rect.w <= 0 or rect.h <= 0:
            return
        s = layout.scale
        G.fill_rect(hdc, rect.as_tuple(), theme.CAL_BG, gdi)
        G.draw_line(hdc, 0, rect.y, layout.w, rect.y, theme.DIVIDER_COLOR, gdi)

        title_rect = Rect(
            rect.x + s(CONTAINER_MARGIN_X), rect.y,
            rect.w - s(CONTAINER_MARGIN_X * 2), s(CONTAINER_TITLE_H),
        )
        title = "{} · {}".format(
            i18n.display_category(self.category, self.language),
            i18n.tr("items", self.language, n=len(self.items)),
        )
        G.draw_text_ellipsis(
            hdc, title_rect.as_tuple(), title, theme.TEXT_MAIN, gdi,
            11, True, T.DT_LEFT,
        )

        grid = layout.container_grid_rect
        grid_h = grid.h
        if not self.items:
            empty_rect = (rect.x + s(CONTAINER_MARGIN_X), grid.y,
                          rect.x + rect.w - s(CONTAINER_MARGIN_X), grid.y + max(grid_h, s(60)))
            G.draw_text_ellipsis(
                hdc, empty_rect, i18n.tr("empty_items", self.language),
                theme.EMPTY_HINT_COLOR, gdi,
                11, False, T.DT_CENTER,
            )
            return

        start = self.scroll_row * layout.container_cols
        icon_px = s(layout.icon_px)
        cell_w = s(layout.container_cell_w)
        cell_h = s(layout.container_cell_h)
        pitch_x, pitch_y = self.grid_geometry(layout)[2:]
        for offset in range(layout.container_rows * layout.container_cols):
            index = start + offset
            if index >= len(self.items):
                break
            row, col = divmod(offset, layout.container_cols)
            cell = Rect(grid.x + col * pitch_x, grid.y + row * pitch_y, cell_w, cell_h)
            selected = index == self.selected_index
            hovered = index == self.hover_index
            bg = theme.ACCENT_BG if selected else (theme.CARD_HOVER if hovered else theme.CARD_COLOR)
            G.round_rect(hdc, cell.as_tuple(), bg, 4, gdi)
            if selected:
                x1, y1, x2, y2 = cell.as_tuple()
                G.draw_line(hdc, x1, y1, x2, y1, theme.ACCENT, gdi)
                G.draw_line(hdc, x1, y2, x2, y2, theme.ACCENT, gdi)
                G.draw_line(hdc, x1, y1, x1, y2, theme.ACCENT, gdi)
                G.draw_line(hdc, x2, y1, x2, y2, theme.ACCENT, gdi)

            # 仅对可视格惰性取图标，命中 LRU 不产生系统调用。
            hicon = self.icon_cache.get(self.items[index])
            icon_y = cell.y + s(3)
            icon_x = cell.x + (cell.w - icon_px) // 2
            self.blit_icon(hdc, index, hicon or 0, icon_x, icon_y, icon_px, bg)
            label_top = icon_y + icon_px + s(1)
            label_h = max(s(12), min(s(18), cell.y + cell.h - label_top))
            name_rect = Rect(
                cell.x + s(2), label_top, cell.w - s(4), label_h,
            )
            G.draw_text_ellipsis(
                hdc, name_rect.as_tuple(), self.items[index].display_name,
                theme.TEXT_MAIN if selected else theme.TEXT_SUB, gdi,
                10, False, T.DT_CENTER,
            )

        if self.drop_slot is not None:
            self._draw_drop_slot(hdc, layout, gdi)

        max_row = self.max_scroll_row(layout)
        if max_row > 0:
            bar_w = max(s(CONTAINER_SCROLLBAR_W), 2)
            bar_x = rect.x + rect.w - bar_w - s(2)
            G.fill_rect(hdc, (bar_x, grid.y, bar_x + bar_w, grid.y + grid_h),
                        theme.DIVIDER_COLOR, gdi)
            thumb_h = max(s(12), grid_h // (max_row + 1))
            thumb_y = grid.y + (grid_h - thumb_h) * self.scroll_row // max_row
            G.fill_rect(hdc, (bar_x, thumb_y, bar_x + bar_w, thumb_y + thumb_h),
                        theme.SCROLLBAR_COLOR, gdi)

    def _draw_drop_slot(self, hdc: int, layout: Layout, gdi: G.GdiResources) -> None:
        """绘制拖拽排序时的竖直插入指示线。"""
        cols = max(1, layout.container_cols)
        slot = max(0, min(int(self.drop_slot or 0), len(self.items)))
        row = slot // cols
        col = slot % cols
        if row < self.scroll_row or row >= self.scroll_row + layout.container_rows:
            return
        s = layout.scale
        grid_x, grid_y, pitch_x, pitch_y = self.grid_geometry(layout)
        cell_w = s(layout.container_cell_w)
        cell_h = s(layout.container_cell_h)
        x = grid_x + col * pitch_x if col < cols - 1 else grid_x + col * pitch_x + cell_w
        top = grid_y + (row - self.scroll_row) * pitch_y
        G.fill_rect(hdc, (x - s(1), top + s(2), x + s(2), top + cell_h - s(2)),
                    theme.ACCENT, gdi)

