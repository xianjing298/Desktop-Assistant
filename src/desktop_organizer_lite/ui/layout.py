# -*- coding: utf-8 -*-
"""展开/折叠/日历/分类/设置布局矩形、命中盒与 DPI 缩放。

面板宽度、下方内容区高度与图标尺寸均可由用户调整：所有矩形在
``rebuild`` 时按当前宽度、内容区高度与图标尺寸重新计算，因此缩放窗口
或切换图标大小后命中盒与绘制区域始终一致。
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from .. import config


class HitTarget(enum.IntEnum):
    """面板可交互元素枚举（14 为旧版自动整理预留，禁止复用）。"""

    NONE = 0
    TITLE_BAR = 1
    COLLAPSE = 2
    EXPAND = 3
    CLOSE = 4
    DATE_ROW = 5
    TAG_PROGRAM = 6
    TAG_IMAGE = 7
    TAG_DOCUMENT = 8
    TAG_ARCHIVE = 9
    TAG_FOLDER = 10
    TAG_OTHER = 11
    ORGANIZE = 12
    RESTORE = 13
    CALC = 15
    CAL_PREV = 16
    CAL_NEXT = 17
    CAL_TODAY = 18
    RESIZE = 19
    SETTINGS = 20
    ICON_SMALL = 21
    ICON_MEDIUM = 22
    ICON_LARGE = 23
    ICON_XLARGE = 24
    RESET_SIZE = 25
    UNINSTALL = 26
    # 设置里的「整理公共桌面图标」开关
    PUBLIC_DESKTOP = 27
    # 设置里的「检查更新」按钮
    UPDATE = 28
    LANGUAGE_ZH = 40
    LANGUAGE_EN = 41
    LANGUAGE_FR = 42
    LANGUAGE_JA = 43
    STARTUP = 44
    # 用户自定义分类的标签命中段（第 7~12 个标签）
    TAG_EXTRA_1 = 30
    TAG_EXTRA_2 = 31
    TAG_EXTRA_3 = 32
    TAG_EXTRA_4 = 33
    TAG_EXTRA_5 = 34
    TAG_EXTRA_6 = 35


TAG_TARGETS = (
    HitTarget.TAG_PROGRAM,
    HitTarget.TAG_IMAGE,
    HitTarget.TAG_DOCUMENT,
    HitTarget.TAG_ARCHIVE,
    HitTarget.TAG_FOLDER,
    HitTarget.TAG_OTHER,
)

# 分类卡片可增删：第 7 个及以后的标签使用扩展命中段（从 30 开始）。
TAG_EXTRA_BASE = 30


def tag_target(index: int) -> HitTarget:
    """第 index 个分类标签的命中目标；前 6 个沿用固定枚举值。"""
    if 0 <= index < len(TAG_TARGETS):
        return TAG_TARGETS[index]
    extra = index - len(TAG_TARGETS)
    return HitTarget(TAG_EXTRA_BASE + extra)


def tag_index(target: HitTarget) -> int:
    """命中目标反查标签序号；非标签返回 -1。"""
    for index, candidate in enumerate(TAG_TARGETS):
        if candidate == target:
            return index
    value = int(target)
    limit = config.CATEGORY_MAX_COUNT - len(TAG_TARGETS)
    if TAG_EXTRA_BASE <= value < TAG_EXTRA_BASE + limit:
        return len(TAG_TARGETS) + value - TAG_EXTRA_BASE
    return -1


# 图标尺寸档位与设置面板按钮的对应关系（顺序与 config.ICON_SIZE_CHOICES 一致）
LANGUAGE_TARGETS = (
    HitTarget.LANGUAGE_ZH,
    HitTarget.LANGUAGE_EN,
    HitTarget.LANGUAGE_FR,
    HitTarget.LANGUAGE_JA,
)
ICON_SIZE_TARGETS = (
    HitTarget.ICON_SMALL,
    HitTarget.ICON_MEDIUM,
    HitTarget.ICON_LARGE,
    HitTarget.ICON_XLARGE,
)

# 分类容器网格常量（逻辑 96 DPI）
CONTAINER_TITLE_H = 22
CONTAINER_MARGIN_X = 8
CONTAINER_CELL_PAD_W = 36      # 单元宽 = 图标宽 + 36
CONTAINER_CELL_PAD_H = 30      # 单元高 = 图标高 + 30
CONTAINER_GAP_X = 1
CONTAINER_GAP_Y = 1
CONTAINER_SCROLLBAR_W = 4
# 默认宽度 260 + 默认图标 24 + 默认内容区 200 时的网格（供测试与默认值引用）
CONTAINER_COLS = 4
CONTAINER_ROWS_VISIBLE = 3
CONTAINER_CELL_W = config.ICON_SIZE_DEFAULT + CONTAINER_CELL_PAD_W
CONTAINER_CELL_H = config.ICON_SIZE_DEFAULT + CONTAINER_CELL_PAD_H
CONTAINER_ICON_PX = config.ICON_SIZE_DEFAULT
WHEEL_DELTA = 120
WHEEL_STEP_ROWS = 1  # 每格滚轮滚动 1 行，保持行对齐
# 窗口最下方的固定块：提示行 22 + 间距 4 + 动作行 26 + 底部留白 6。
BOTTOM_BLOCK_H = 58


@dataclass(frozen=True)
class Rect:
    """以物理像素表示的矩形。"""

    x: int
    y: int
    w: int
    h: int

    def as_tuple(self) -> tuple[int, int, int, int]:
        """返回 (left, top, right, bottom)。"""
        return (self.x, self.y, self.x + self.w, self.y + self.h)

    def contains(self, x: int, y: int) -> bool:
        """判断点是否落在矩形内。"""
        return self.x <= x < self.x + self.w and self.y <= y < self.y + self.h

    def intersects(self, other: tuple[int, int, int, int]) -> bool:
        """判断与 (left, top, right, bottom) 裁剪区是否相交。"""
        left, top, right, bottom = other
        return (
            self.x < right and self.x + self.w > left
            and self.y < bottom and self.y + self.h > top
        )


class Layout:
    """逻辑 96 DPI 尺寸定义，按实际 DPI 缩放为物理像素。"""

    BASE_WIDTH = config.PANEL_WIDTH_DEFAULT
    EXPANDED_HEIGHT = 240
    COLLAPSED_HEIGHT = 40
    BOTTOM_PANEL_HEIGHT = config.BOTTOM_HEIGHT_DEFAULT

    def __init__(
        self,
        dpi: int,
        expanded: bool,
        calendar_open: bool = False,
        container_open: bool = False,
        settings_open: bool = False,
        width: int | None = None,
        bottom_height: int | None = None,
        icon_size: int | None = None,
        categories: list[str] | tuple[str, ...] | None = None,
    ) -> None:
        self.dpi: int = max(96, int(dpi))
        self.expanded: bool = bool(expanded)
        # 日历、分类容器与设置面板共用下方内容区，构造内强制互斥。
        requested = (bool(calendar_open), bool(container_open), bool(settings_open))
        exclusive = sum(requested) == 1
        self.calendar_open: bool = bool(expanded and requested[0] and exclusive)
        self.container_open: bool = bool(expanded and requested[1] and exclusive)
        self.settings_open: bool = bool(expanded and requested[2] and exclusive)
        self.width_px: int = config.clamp_int(
            config.PANEL_WIDTH_DEFAULT if width is None else width,
            config.PANEL_WIDTH_MIN, config.PANEL_WIDTH_MAX,
        )
        self.bottom_px: int = config.clamp_int(
            config.BOTTOM_HEIGHT_DEFAULT if bottom_height is None else bottom_height,
            config.BOTTOM_HEIGHT_MIN, config.BOTTOM_HEIGHT_MAX,
        )
        # 设置面板内容较高（图标 + 语言 + 还原 + 公共桌面 + 开机启动 + 卸载 + 检查更新），
        # 打开设置时把内容区抬到至少 404，保证所有行都在可视范围内。
        if self.settings_open:
            self.bottom_px = max(self.bottom_px, self.scale(404))
        self.icon_px: int = config.clamp_int(
            config.ICON_SIZE_DEFAULT if icon_size is None else icon_size,
            config.ICON_SIZE_MIN, config.ICON_SIZE_MAX,
        )
        self.categories: tuple[str, ...] = tuple(categories or config.CATEGORIES)
        self.tag_rows: int = 1
        self.tag_block_height: int = 28
        self.action_top: int = 148
        self.notice_top: int = 180
        # 顶部区总高度（分类标签多于一行时自动加高，下方内容区顺延）。
        self.expanded_height: int = self.EXPANDED_HEIGHT
        self.title_rect: Rect = Rect(0, 0, 0, 0)
        self.time_rect: Rect = Rect(0, 0, 0, 0)
        self.date_rect: Rect = Rect(0, 0, 0, 0)
        self.tag_row_rect: Rect = Rect(0, 0, 0, 0)
        self.action_row_rect: Rect = Rect(0, 0, 0, 0)
        self.calendar_rect: Rect = Rect(0, 0, 0, 0)
        self.container_rect: Rect = Rect(0, 0, 0, 0)
        self.settings_rect: Rect = Rect(0, 0, 0, 0)
        self.notice_rect: Rect = Rect(0, 0, 0, 0)
        self.grip_rect: Rect = Rect(0, 0, 0, 0)
        self.hit_boxes: list[tuple[Rect, HitTarget]] = []
        self.tag_rects: list[Rect] = []
        self.organize_rect: Rect = Rect(0, 0, 0, 0)
        self.calc_rect: Rect = Rect(0, 0, 0, 0)
        self.settings_button_rect: Rect = Rect(0, 0, 0, 0)
        self.collapse_rect: Rect = Rect(0, 0, 0, 0)
        self.close_rect: Rect = Rect(0, 0, 0, 0)
        self.cal_prev_rect: Rect = Rect(0, 0, 0, 0)
        self.cal_next_rect: Rect = Rect(0, 0, 0, 0)
        self.cal_today_rect: Rect = Rect(0, 0, 0, 0)
        self.calendar_grid_rect: Rect = Rect(0, 0, 0, 0)
        self.settings_title_rect: Rect = Rect(0, 0, 0, 0)
        self.setting_label_rect: Rect = Rect(0, 0, 0, 0)
        self.setting_chip_rects: list[Rect] = []
        self.language_label_rect: Rect = Rect(0, 0, 0, 0)
        self.language_chip_rects: list[Rect] = []
        self.restore_rect: Rect = Rect(0, 0, 0, 0)
        self.reset_size_rect: Rect = Rect(0, 0, 0, 0)
        self.uninstall_rect: Rect = Rect(0, 0, 0, 0)
        self.public_toggle_rect: Rect = Rect(0, 0, 0, 0)
        self.public_hint_rect: Rect = Rect(0, 0, 0, 0)
        self.startup_toggle_rect: Rect = Rect(0, 0, 0, 0)
        self.settings_hint_rect: Rect = Rect(0, 0, 0, 0)
        # 设置页「检查更新」按钮（含版本号提示）
        self.update_rect: Rect = Rect(0, 0, 0, 0)
        # 分类容器动态网格（随宽度与图标尺寸变化）
        self.container_cell_w: int = self.icon_px + CONTAINER_CELL_PAD_W
        self.container_cell_h: int = self.icon_px + CONTAINER_CELL_PAD_H
        self.container_cols: int = CONTAINER_COLS
        self.container_rows: int = CONTAINER_ROWS_VISIBLE
        self.container_grid_rect: Rect = Rect(0, 0, 0, 0)
        self.rebuild()

    # ---------- 基础换算 ----------
    def scale(self, px: int) -> int:
        """逻辑像素转物理像素。"""
        return round(px * self.dpi / 96)

    def has_bottom_panel(self) -> bool:
        """下方内容区（日历/分类/设置）是否展开。"""
        return self.calendar_open or self.container_open or self.settings_open

    def window_size(self) -> tuple[int, int]:
        """返回窗口物理尺寸 (width, height)。"""
        width = self.scale(self.width_px)
        if not self.expanded:
            height = self.scale(self.COLLAPSED_HEIGHT)
        else:
            height = self.scale(self.expanded_height)
            if self.has_bottom_panel():
                height += self.scale(self.bottom_px)
            # 动作行挪到窗口最底部，单独占一块固定高度。
            height += self.scale(BOTTOM_BLOCK_H)
        return (width, height)

    def _update_container_metrics(self) -> None:
        """按面板宽度、内容区高度与图标尺寸计算网格行列数。"""
        cell_w = self.icon_px + CONTAINER_CELL_PAD_W
        cell_h = self.icon_px + CONTAINER_CELL_PAD_H
        available_w = self.width_px - CONTAINER_MARGIN_X * 2
        available_h = self.bottom_px - CONTAINER_TITLE_H
        cols = (available_w + CONTAINER_GAP_X) // (cell_w + CONTAINER_GAP_X)
        rows = (available_h + CONTAINER_GAP_Y) // (cell_h + CONTAINER_GAP_Y)
        self.container_cell_w = cell_w
        self.container_cell_h = cell_h
        self.container_cols = max(2, min(8, int(cols)))
        self.container_rows = max(1, min(12, int(rows)))

    def _update_tag_metrics(self) -> None:
        """按分类数量计算标签行数与顶部区各锚点（每行 6 个标签）。"""
        per_row = max(1, int(config.CATEGORY_TAGS_PER_ROW))
        count = max(1, len(self.categories))
        self.tag_rows = (count + per_row - 1) // per_row
        self.tag_block_height = self.tag_rows * 28 + (self.tag_rows - 1) * 2
        # 顶部区只到标签行：下方内容区紧贴标签，视觉上更连贯。
        self.expanded_height = 116 + self.tag_block_height + 8
        # 动作行位置在 rebuild 里按窗口高度重算（固定在窗口最下）。
        self.action_top = self.expanded_height
        self.notice_top = self.action_top

    def rebuild(self) -> None:
        """根据当前状态重建所有矩形与命中盒（按钮优先，拖拽区兜底）。"""
        s = self.scale
        self._update_tag_metrics()
        width, height = self.window_size()
        self.w: int = width
        self.h: int = height
        self.hit_boxes.clear()
        self._update_container_metrics()

        grip = s(config.RESIZE_GRIP_PX)
        self.grip_rect = Rect(width - grip, height - grip, grip, grip)
        self.hit_boxes.append((self.grip_rect, HitTarget.RESIZE))

        if not self.expanded:
            self.title_rect = Rect(0, 0, width, s(self.COLLAPSED_HEIGHT))
            self.time_rect = Rect(0, 0, width - s(56), s(self.COLLAPSED_HEIGHT))
            self.date_rect = Rect(0, 0, 0, 0)
            self.tag_row_rect = Rect(0, 0, 0, 0)
            self.action_row_rect = Rect(0, 0, 0, 0)
            self.calendar_rect = Rect(0, 0, 0, 0)
            self.container_rect = Rect(0, 0, 0, 0)
            self.settings_rect = Rect(0, 0, 0, 0)
            self.notice_rect = Rect(0, 0, 0, 0)
            self.settings_button_rect = Rect(0, 0, 0, 0)
            self.tag_rects = []
            self.setting_chip_rects = []
            self.collapse_rect = Rect(width - s(56), s(8), s(24), s(24))
            self.close_rect = Rect(width - s(28), s(8), s(24), s(24))
            # 设置入口挪到标题栏，与折叠/关闭排在一起（图标为「≡」）。
            self.settings_button_rect = Rect(width - s(84), s(8), s(24), s(24))
            self.hit_boxes.extend([
                (self.collapse_rect, HitTarget.EXPAND),
                (self.close_rect, HitTarget.CLOSE),
                (self.settings_button_rect, HitTarget.SETTINGS),
                (self.time_rect, HitTarget.TITLE_BAR),
            ])
            return

        self.title_rect = Rect(0, 0, width, s(32))
        self.collapse_rect = Rect(width - s(56), s(4), s(24), s(24))
        self.close_rect = Rect(width - s(28), s(4), s(24), s(24))
        # 设置入口挪到标题栏，与折叠/关闭排在一起（图标为「≡」）。
        self.settings_button_rect = Rect(width - s(84), s(4), s(24), s(24))
        self.time_rect = Rect(0, s(32), width, s(54))
        self.date_rect = Rect(s(8), s(88), width - s(16), s(22))
        self.tag_row_rect = Rect(
            s(8), s(116), width - s(16), s(self.tag_block_height)
        )
        # 动作行固定在窗口最底部：提示行在其上方。
        action_y = height - s(6) - s(26)
        self.action_row_rect = Rect(s(8), action_y, width - s(16), s(26))
        self.notice_rect = Rect(s(8), action_y - s(26), width - s(16), s(22))
        self.action_top = action_y
        self.notice_top = self.notice_rect.y

        # 标签按每行 6 个排布，行内等分宽度；分类变多时自动换行。
        per_row = max(1, int(config.CATEGORY_TAGS_PER_ROW))
        self.tag_rects = []
        for row_index in range(self.tag_rows):
            names = self.categories[row_index * per_row:(row_index + 1) * per_row]
            if not names:
                break
            gap = s(2)
            tag_width = (self.tag_row_rect.w - gap * (len(names) - 1)) // len(names)
            y = self.tag_row_rect.y + row_index * (s(28) + gap)
            for index in range(len(names)):
                self.tag_rects.append(Rect(self.tag_row_rect.x + index * (tag_width + gap), y, tag_width, s(28)))
        row = self.action_row_rect
        gap = s(6)
        # 底部只剩两个按钮：整理桌面 + 计算器，左右等分。
        organize_w = max(s(70), (row.w - gap) // 2)
        calc_w = max(s(60), row.w - gap - organize_w)
        self.organize_rect = Rect(row.x, row.y, organize_w, s(26))
        self.calc_rect = Rect(row.x + organize_w + gap, row.y, calc_w, s(26))

        self.hit_boxes.extend([
            (self.collapse_rect, HitTarget.COLLAPSE),
            (self.close_rect, HitTarget.CLOSE),
            (self.date_rect, HitTarget.DATE_ROW),
        ])
        self.hit_boxes.extend(
            (rect, tag_target(index)) for index, rect in enumerate(self.tag_rects)
        )
        self.hit_boxes.extend([
            (self.organize_rect, HitTarget.ORGANIZE),
            (self.calc_rect, HitTarget.CALC),
            (self.settings_button_rect, HitTarget.SETTINGS),
        ])

        panel_top = s(self.expanded_height)
        panel_height = s(self.bottom_px)
        self.calendar_rect = (
            Rect(0, panel_top, width, panel_height) if self.calendar_open else Rect(0, 0, 0, 0)
        )
        self.container_rect = (
            Rect(0, panel_top, width, panel_height) if self.container_open else Rect(0, 0, 0, 0)
        )
        self.settings_rect = (
            Rect(0, panel_top, width, panel_height) if self.settings_open else Rect(0, 0, 0, 0)
        )
        if self.calendar_open:
            self.cal_prev_rect = Rect(s(8), panel_top + s(4), s(24), s(20))
            self.cal_next_rect = Rect(width - s(32), panel_top + s(4), s(24), s(20))
            self.cal_today_rect = Rect(width - s(92), panel_top + s(4), s(56), s(20))
            self.calendar_grid_rect = Rect(s(8), panel_top + s(50), width - s(16), s(144))
            self.hit_boxes.extend([
                (self.cal_prev_rect, HitTarget.CAL_PREV),
                (self.cal_next_rect, HitTarget.CAL_NEXT),
                (self.cal_today_rect, HitTarget.CAL_TODAY),
            ])
        else:
            self.cal_prev_rect = Rect(0, 0, 0, 0)
            self.cal_next_rect = Rect(0, 0, 0, 0)
            self.cal_today_rect = Rect(0, 0, 0, 0)
            self.calendar_grid_rect = Rect(0, 0, 0, 0)

        if self.container_open:
            grid_w = s(self.container_cols * self.container_cell_w
                       + (self.container_cols - 1) * CONTAINER_GAP_X)
            grid_h = s(self.container_rows * self.container_cell_h
                       + (self.container_rows - 1) * CONTAINER_GAP_Y)
            self.container_grid_rect = Rect(
                s(CONTAINER_MARGIN_X), panel_top + s(CONTAINER_TITLE_H), grid_w, grid_h,
            )
        else:
            self.container_grid_rect = Rect(0, 0, 0, 0)

        self._rebuild_settings_rects(panel_top, width, s)

        # 非按钮区域均支持拖拽。
        self.hit_boxes.extend([
            (self.title_rect, HitTarget.TITLE_BAR),
            (self.time_rect, HitTarget.TITLE_BAR),
        ])

    def _rebuild_settings_rects(self, panel_top: int, width: int, s) -> None:
        """设置面板：图标尺寸、语言、还原桌面、默认尺寸、公共桌面、开机启动与卸载。"""
        self.setting_chip_rects = []
        self.language_chip_rects = []
        if not self.settings_open:
            self.settings_title_rect = Rect(0, 0, 0, 0)
            self.setting_label_rect = Rect(0, 0, 0, 0)
            self.language_label_rect = Rect(0, 0, 0, 0)
            self.restore_rect = Rect(0, 0, 0, 0)
            self.reset_size_rect = Rect(0, 0, 0, 0)
            self.uninstall_rect = Rect(0, 0, 0, 0)
            self.public_toggle_rect = Rect(0, 0, 0, 0)
            self.public_hint_rect = Rect(0, 0, 0, 0)
            self.startup_toggle_rect = Rect(0, 0, 0, 0)
            self.settings_hint_rect = Rect(0, 0, 0, 0)
            self.update_rect = Rect(0, 0, 0, 0)
            return
        self.settings_title_rect = Rect(s(8), panel_top + s(6), width - s(16), s(18))
        self.setting_label_rect = Rect(s(8), panel_top + s(30), width - s(16), s(16))
        chip_gap = s(4)
        chip_w = max(s(36), (width - s(16) - chip_gap * 3) // 4)
        for index in range(4):
            self.setting_chip_rects.append(Rect(
                s(8) + index * (chip_w + chip_gap), panel_top + s(48), chip_w, s(26),
            ))
        # 语言四选一：中文 / English / Français / 日本語
        self.language_label_rect = Rect(s(8), panel_top + s(82), width - s(16), s(16))
        for index in range(4):
            self.language_chip_rects.append(Rect(
                s(8) + index * (chip_w + chip_gap), panel_top + s(100), chip_w, s(26),
            ))
        # 「还原桌面」从主页动作行移到设置页。
        self.restore_rect = Rect(s(8), panel_top + s(134), width - s(16), s(26))
        self.reset_size_rect = Rect(s(8), panel_top + s(166), width - s(16), s(24))
        # 公共桌面开关 + 说明文字（说明需要管理员权限）。
        self.public_toggle_rect = Rect(s(8), panel_top + s(198), width - s(16), s(26))
        self.public_hint_rect = Rect(s(8), panel_top + s(228), width - s(16), s(30))
        # 开机启动勾选（写 HKCU 的 Run 注册项）。
        self.startup_toggle_rect = Rect(s(8), panel_top + s(262), width - s(16), s(26))
        self.uninstall_rect = Rect(s(8), panel_top + s(294), width - s(16), s(24))
        # 「检查更新」：只有用户点它才去 GitHub 查最新版。
        self.update_rect = Rect(s(8), panel_top + s(322), width - s(16), s(26))
        self.settings_hint_rect = Rect(s(8), panel_top + s(354), width - s(16), s(28))
        self.hit_boxes.extend(zip(self.setting_chip_rects, ICON_SIZE_TARGETS))
        self.hit_boxes.extend(zip(self.language_chip_rects, LANGUAGE_TARGETS))
        self.hit_boxes.extend([
            (self.restore_rect, HitTarget.RESTORE),
            (self.reset_size_rect, HitTarget.RESET_SIZE),
            (self.public_toggle_rect, HitTarget.PUBLIC_DESKTOP),
            (self.startup_toggle_rect, HitTarget.STARTUP),
            (self.uninstall_rect, HitTarget.UNINSTALL),
            (self.update_rect, HitTarget.UPDATE),
        ])

    def hit_test(self, x: int, y: int) -> HitTarget:
        """按命中盒顺序返回目标（按钮优先）。"""
        for rect, target in self.hit_boxes:
            if rect.contains(x, y):
                return target
        return HitTarget.NONE

    def intersects(self, zone: str, paint_rect: tuple[int, int, int, int]) -> bool:
        """判断指定绘制区域是否与 WM_PAINT 的裁剪矩形相交。"""
        mapping = {
            "title": self.title_rect,
            "time": self.time_rect,
            "date": self.date_rect,
            "tags": self.tag_row_rect,
            "actions": self.action_row_rect,
            "notice": self.notice_rect,
            "calendar": self.calendar_rect,
            "container": self.container_rect,
            "settings": self.settings_rect,
            "grip": self.grip_rect,
        }
        rect = mapping.get(zone)
        return rect is not None and rect.intersects(paint_rect)