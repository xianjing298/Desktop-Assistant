# -*- coding: utf-8 -*-
"""悬浮面板主窗口：GDI 自绘、命中交互、右下角缩放与业务动作。"""

from __future__ import annotations

import datetime
import math
import time

from .. import config
from ..core.lunar import LunarCalendar
from ..core.organizer import OrganizeResult, Organizer
from ..core.settings import Settings, SettingsStore
from ..core.uninstall import find_uninstaller, launch_uninstaller
from ..win32 import api as W
from ..win32 import gdi as G
from ..win32 import types as T
from ..win32.dragdrop import DROPEFFECT_MOVE, DROPEFFECT_NONE, FileDropTarget
from ..win32.window import Win32Window
from . import theme
from .calendar_view import CalendarView
from .category_container import CategoryContainerView
from .icon_cache import IconCache
from .context_menu import ContextMenu
from .layout import ICON_SIZE_TARGETS, HitTarget, Layout, tag_index
from ..win32.inputbox import ask_text

WEEKDAY_LABELS = ("一", "二", "三", "四", "五", "六", "日")
TAG_TO_CATEGORY = {
    HitTarget.TAG_PROGRAM: "程序",
    HitTarget.TAG_IMAGE: "图片",
    HitTarget.TAG_DOCUMENT: "文档",
    HitTarget.TAG_ARCHIVE: "压缩",
    HitTarget.TAG_FOLDER: "目录",
    HitTarget.TAG_OTHER: "其它",
}
ICON_TARGET_TO_SIZE = {
    target: size for target, (_label, size) in zip(ICON_SIZE_TARGETS, config.ICON_SIZE_CHOICES)
}


class FloatingPanel(Win32Window):
    """始终置顶、不抢焦点的深色圆角悬浮工具窗。"""

    def __init__(
        self,
        organizer: Organizer,
        settings: Settings | SettingsStore | None = None,
        settings_store: SettingsStore | Settings | None = None,
    ) -> None:
        # 兼容两种调用方式：(organizer, settings) 与 (organizer, store, settings)。
        if isinstance(settings, SettingsStore):
            store = settings
            provided = settings_store if isinstance(settings_store, Settings) else None
            self.settings_store = store
            self.settings = provided if provided is not None else store.load()
        else:
            self.settings = settings if settings is not None else Settings()
            self.settings_store = (
                settings_store if isinstance(settings_store, SettingsStore) else SettingsStore()
            )
        self.organizer: Organizer = organizer
        self.lunar: LunarCalendar = LunarCalendar()
        # 分类卡片（顺序即标签顺序），随设置持久化，可右键增删。
        self.categories: list[str] = list(self.settings.categories) or list(config.CATEGORIES)
        self.organizer.set_categories(self.categories)
        # 公共桌面整理开关随设置生效（移动公共桌面项目需要管理员权限）。
        self.organizer.include_public_desktop = bool(self.settings.organize_public_desktop)

        self.dpi: int = self._query_dpi()
        self.layout: Layout = self._build_layout()
        self.gdi: G.GdiResources = G.GdiResources(self.dpi)
        self.icon_cache: IconCache = IconCache(max_size=256, provider=W.get_file_icon_jumbo)
        self.container_view: CategoryContainerView = CategoryContainerView(
            organizer, self.icon_cache
        )
        width, height = self.layout.window_size()
        left, top, right, bottom = W.get_work_area()
        if self.settings.pos_x >= 0 and self.settings.pos_y >= 0:
            x = min(max(self.settings.pos_x, left), max(left, right - width))
            y = min(max(self.settings.pos_y, top), max(top, bottom - height))
        else:
            x = max(left, right - width - self.layout.scale(config.DEFAULT_MARGIN_PX))
            y = max(top, bottom - height - self.layout.scale(config.DEFAULT_MARGIN_PX))

        super().__init__(
            class_name="DesktopOrganizerLitePanel",
            title=config.APP_NAME,
            x=x, y=y, w=width, h=height,
        )
        self.dpi = self._query_dpi() if self.hwnd else 96
        self.layout = self._build_layout()
        self.gdi.close()
        self.gdi = G.GdiResources(self.dpi)
        self.x, self.y, self.w, self.h = (
            x, y, *self.layout.window_size()
        )
        self.time_text: str = datetime.datetime.now().strftime("%H:%M:%S")
        self.date_text: str = self.lunar.format_date_line(datetime.date.today())
        self.active_tag: str = ""
        self.last_category: str = self.categories[min(1, len(self.categories) - 1)]
        self.notice_text: str = ""
        self.notice_until: float = 0.0
        self.view_year: int = datetime.date.today().year
        self.view_month: int = datetime.date.today().month
        self.calendar: CalendarView = CalendarView(self.view_year, self.view_month)
        self.organized: bool = self.organizer.manifest_store.load().organized
        self.always_on_top: bool = self.settings.always_on_top
        self.dragging: bool = False
        self.resizing: bool = False
        self._drag_offset_x: int = 0
        self._drag_offset_y: int = 0
        self._resize_anchor: tuple[int, int] = (0, 0)
        self._resize_base: tuple[int, int] = (
            self.settings.panel_width, self.settings.bottom_height
        )
        self._pressed_target: HitTarget = HitTarget.NONE
        self._press_point: tuple[int, int] = (0, 0)
        self._moved_distance: int = 0
        self.activate_msg: int = W.register_window_message("DesktopOrganizerLite.Activate")
        # 拖放归档：drop_category 为当前拖拽悬停的分类，"" 表示无有效落点。
        self.drop_category: str = ""
        self.drop_target: FileDropTarget | None = None
        # Z 序策略：默认沉在所有普通窗口之下，点击面板后临时浮到最上层。
        self._raise_until: float = 0.0
        self._z_at_bottom: bool = False

    @staticmethod
    def _query_dpi() -> int:
        """读取当前屏幕 DPI（窗口创建前调用回退 96）。"""
        return 96

    def _build_layout(
        self,
        calendar_open: bool = False,
        container_open: bool = False,
        settings_open: bool = False,
    ) -> Layout:
        """按当前设置（宽度/内容区高度/图标尺寸）构造布局。"""
        return Layout(
            self.dpi,
            self.settings.expanded,
            calendar_open,
            container_open,
            settings_open,
            width=self.settings.panel_width,
            bottom_height=self.settings.bottom_height,
            icon_size=self.settings.icon_size,
            categories=self.categories,
        )

    def start(self) -> None:
        """创建窗口、设置置顶与时钟定时器，开始常驻。"""
        self.create()
        self.dpi = int(W.GetDpiForWindow(T.HWND(self.hwnd)) or self.dpi)
        self.gdi.close()
        self.gdi = G.GdiResources(self.dpi)
        self._apply_layout()
        if self.always_on_top:
            W.set_window_topmost(self.hwnd, True)
        else:
            W.set_window_bottom(self.hwnd)
            self._z_at_bottom = True
        self.set_timer(config.CLOCK_TIMER_ID, config.CLOCK_TIMER_MS)
        self._register_drop_target()
        self.invalidate()

    # ---------- 布局 ----------
    def _apply_layout(
        self,
        calendar_open: bool = False,
        container_open: bool = False,
        settings_open: bool = False,
    ) -> None:
        """重建 Layout、夹取至工作区、调整窗口尺寸并触发全量重绘。"""
        self.layout = self._build_layout(calendar_open, container_open, settings_open)
        width, height = self.layout.window_size()
        left, top, right, bottom = W.get_work_area()
        x = min(max(self.x, left), max(left, right - width))
        y = min(max(self.y, top), max(top, bottom - height))
        self.set_pos(x, y, width, height)
        self.invalidate()

    # ---------- 绘制 ----------
    def on_paint(self, hdc: int, paint_rect: tuple[int, int, int, int]) -> None:
        """仅绘制与裁剪区相交的区域，避免每秒全窗口重绘。"""
        G.fill_rect(hdc, paint_rect, theme.BG_COLOR, self.gdi)
        if self.layout.intersects("title", paint_rect):
            self.draw_title(hdc, paint_rect)
        if self.layout.intersects("time", paint_rect):
            self.draw_time(hdc, paint_rect)
        if self.layout.intersects("date", paint_rect):
            self.draw_date(hdc, paint_rect)
        if self.layout.intersects("tags", paint_rect):
            self.draw_tags(hdc, paint_rect)
        if self.layout.intersects("actions", paint_rect):
            self.draw_actions(hdc, paint_rect)
        if self.layout.intersects("notice", paint_rect):
            self.draw_notice(hdc, paint_rect)
        if self.layout.intersects("calendar", paint_rect):
            self.draw_calendar(hdc, paint_rect)
        if self.layout.intersects("settings", paint_rect):
            self.draw_settings(hdc, paint_rect)
        if self.layout.intersects("container", paint_rect):
            self.container_view.draw(hdc, self.layout, self.gdi)
        if self.layout.intersects("grip", paint_rect):
            self.draw_grip(hdc, paint_rect)

    def draw_title(self, hdc: int, clip: tuple[int, int, int, int]) -> None:
        """绘制顶栏标题与折叠/关闭图标。"""
        s = self.layout.scale
        G.fill_rect(hdc, self.layout.title_rect.as_tuple(), theme.CARD_COLOR, self.gdi)
        if self.layout.expanded:
            G.draw_text(hdc, s(10), s(6), config.APP_NAME, theme.TEXT_MAIN, self.gdi, 14, True)
            collapse = self.layout.collapse_rect
            cx = collapse.x + collapse.w // 2
            cy = collapse.y + collapse.h // 2
            G.draw_line(hdc, cx - s(6), cy + s(2), cx + s(6), cy + s(2), theme.TEXT_SUB, self.gdi)
            close = self.layout.close_rect
            cx = close.x + close.w // 2
            cy = close.y + close.h // 2
            G.draw_line(hdc, cx - s(5), cy - s(5), cx + s(5), cy + s(5), theme.TEXT_SUB, self.gdi)
            G.draw_line(hdc, cx - s(5), cy + s(5), cx + s(5), cy - s(5), theme.TEXT_SUB, self.gdi)
        else:
            expand = self.layout.collapse_rect
            cx = expand.x + expand.w // 2
            cy = expand.y + expand.h // 2
            G.draw_line(hdc, cx - s(5), cy - s(3), cx + s(5), cy - s(3), theme.TEXT_SUB, self.gdi)
            G.draw_line(hdc, cx - s(5), cy + s(3), cx + s(5), cy + s(3), theme.TEXT_SUB, self.gdi)
            close = self.layout.close_rect
            cx = close.x + close.w // 2
            cy = close.y + close.h // 2
            G.draw_line(hdc, cx - s(5), cy - s(5), cx + s(5), cy + s(5), theme.TEXT_SUB, self.gdi)
            G.draw_line(hdc, cx - s(5), cy + s(5), cx + s(5), cy - s(5), theme.TEXT_SUB, self.gdi)

    def draw_time(self, hdc: int, clip: tuple[int, int, int, int]) -> None:
        """绘制大号等宽时间与右侧圆形日晷（每秒仅此区域重绘）。"""
        s = self.layout.scale
        font_size = 26 if not self.layout.expanded else 42
        text_y = s(4) if not self.layout.expanded else s(36)
        G.draw_text(hdc, s(12), text_y, self.time_text, theme.TEXT_MAIN, self.gdi, font_size, True, True)
        if not self.layout.expanded:
            return
        cx = self.layout.w - s(40)
        cy = s(59)
        radius = s(20)
        G.draw_circle(hdc, cx, cy, radius, theme.DIAL_FACE, theme.BORDER_COLOR, self.gdi)
        for tick in range(12):
            angle = tick * math.pi / 6 - math.pi / 2
            inner = radius - s(4 if tick % 3 == 0 else 2)
            x1 = cx + int(inner * math.cos(angle))
            y1 = cy + int(inner * math.sin(angle))
            x2 = cx + int((radius - 1) * math.cos(angle))
            y2 = cy + int((radius - 1) * math.sin(angle))
            G.draw_line(hdc, x1, y1, x2, y2, theme.TEXT_SUB, self.gdi)
        now = datetime.datetime.now()
        hour_angle = ((now.hour % 12) + now.minute / 60.0) * math.pi / 6 - math.pi / 2
        minute_angle = (now.minute + now.second / 60.0) * math.pi / 30 - math.pi / 2
        second_angle = now.second * math.pi / 30 - math.pi / 2
        G.draw_line(
            hdc, cx, cy,
            cx + int(radius * 0.5 * math.cos(hour_angle)),
            cy + int(radius * 0.5 * math.sin(hour_angle)),
            theme.TEXT_MAIN, self.gdi, 2,
        )
        G.draw_line(
            hdc, cx, cy,
            cx + int(radius * 0.72 * math.cos(minute_angle)),
            cy + int(radius * 0.72 * math.sin(minute_angle)),
            theme.TEXT_MAIN, self.gdi, 1,
        )
        G.draw_line(
            hdc, cx, cy,
            cx + int(radius * 0.82 * math.cos(second_angle)),
            cy + int(radius * 0.82 * math.sin(second_angle)),
            theme.DIAL_COLOR, self.gdi, 1,
        )

    def draw_date(self, hdc: int, clip: tuple[int, int, int, int]) -> None:
        """绘制可点击的公历+农历日期行。"""
        s = self.layout.scale
        rect = self.layout.date_rect
        G.draw_text(hdc, rect.x + s(4), rect.y + s(2), self.date_text, theme.TEXT_SUB, self.gdi, 13)
        arrow = "▴" if self.layout.calendar_open else "▾"
        G.draw_text(hdc, rect.x + rect.w - s(20), rect.y + s(2), arrow, theme.ACCENT, self.gdi, 12)
        divider_y = s(112)
        G.draw_line(hdc, s(8), divider_y, self.layout.w - s(8), divider_y, theme.DIVIDER_COLOR, self.gdi)

    def draw_tags(self, hdc: int, clip: tuple[int, int, int, int]) -> None:
        """绘制 6 个分类标签，仅容器展开时高亮当前分类。"""
        s = self.layout.scale
        for rect, category in zip(self.layout.tag_rects, self.categories):
            active = self.layout.container_open and category == self.active_tag
            if self.drop_category == category and not active:
                G.round_rect(hdc, rect.as_tuple(), theme.ACCENT_BG, theme.CORNER_RADIUS_PX, self.gdi)
            if active:
                G.round_rect(hdc, rect.as_tuple(), theme.ACCENT_BG, theme.CORNER_RADIUS_PX, self.gdi)
            tw, th = G.text_size(hdc, category, self.gdi, 12, active)
            tx = rect.x + max(0, (rect.w - tw) // 2)
            ty = rect.y + max(0, (rect.h - th) // 2) - s(1)
            highlight = active or self.drop_category == category
            G.draw_text(
                hdc, tx, ty, category,
                theme.ACCENT if highlight else theme.TEXT_SUB, self.gdi, 12, highlight,
            )

    def draw_actions(self, hdc: int, clip: tuple[int, int, int, int]) -> None:
        """绘制整理/还原、计算器与设置三个按钮。"""
        s = self.layout.scale
        primary = self.layout.organize_rect
        G.round_rect(hdc, primary.as_tuple(), theme.CARD_COLOR, theme.CORNER_RADIUS_PX, self.gdi)
        label = "还原桌面" if self.organized else "桌面整理"
        tw, th = G.text_size(hdc, label, self.gdi, 13, True)
        G.draw_text(
            hdc, primary.x + (primary.w - tw) // 2,
            primary.y + (primary.h - th) // 2 - s(1),
            label, theme.ACCENT, self.gdi, 13, True,
        )

        calc = self.layout.calc_rect
        G.round_rect(hdc, calc.as_tuple(), theme.CARD_COLOR, theme.CORNER_RADIUS_PX, self.gdi)
        G.draw_text_ellipsis(hdc, calc.as_tuple(), "计算器", theme.TEXT_MAIN, self.gdi, 11)

        gear = self.layout.settings_button_rect
        gear_active = self.layout.settings_open
        G.round_rect(
            hdc, gear.as_tuple(),
            theme.ACCENT_BG if gear_active else theme.CARD_COLOR,
            theme.CORNER_RADIUS_PX, self.gdi,
        )
        G.draw_text_ellipsis(
            hdc, gear.as_tuple(), "设置",
            theme.ACCENT if gear_active else theme.TEXT_MAIN, self.gdi, 11, gear_active,
        )

    def draw_calendar(self, hdc: int, clip: tuple[int, int, int, int]) -> None:
        """绘制月历浮层：翻月/今天、星期表头与公历农历双行格。"""
        s = self.layout.scale
        rect = self.layout.calendar_rect
        if rect.w <= 0 or rect.h <= 0:
            return
        G.fill_rect(hdc, rect.as_tuple(), theme.CAL_BG, self.gdi)
        G.draw_line(hdc, 0, rect.y, self.layout.w, rect.y, theme.DIVIDER_COLOR, self.gdi)
        header = self.calendar.header_text()
        hw, _ = G.text_size(hdc, header, self.gdi, 13, True)
        G.draw_text(
            hdc, rect.x + max(0, (rect.w - hw) // 2), rect.y + s(6),
            header, theme.TEXT_MAIN, self.gdi, 13, True,
        )
        G.draw_text(hdc, self.layout.cal_prev_rect.x + s(5), self.layout.cal_prev_rect.y, "‹", theme.ACCENT, self.gdi, 16, True)
        G.draw_text(hdc, self.layout.cal_next_rect.x + s(5), self.layout.cal_next_rect.y, "›", theme.ACCENT, self.gdi, 16, True)
        G.draw_text(hdc, self.layout.cal_today_rect.x + s(8), self.layout.cal_today_rect.y + s(3), "今天", theme.TEXT_SUB, self.gdi, 11)

        week_y = rect.y + s(32)
        grid = self.layout.calendar_grid_rect
        col_w = grid.w // 7
        for index, label in enumerate(WEEKDAY_LABELS):
            G.draw_text(
                hdc, grid.x + index * col_w + s(6), week_y,
                label, theme.TEXT_SUB, self.gdi, 11,
            )
        today = datetime.date.today()
        row_h = grid.h // 6
        for week_index, week in enumerate(self.calendar.weeks()[:6]):
            for col_index, cell in enumerate(week[:7]):
                cx = grid.x + col_index * col_w
                cy = grid.y + week_index * row_h
                cell_rect = (cx + s(1), cy + s(1), cx + col_w - s(1), cy + row_h - s(1))
                is_today = cell.date == today
                if is_today:
                    G.round_rect(hdc, cell_rect, theme.CAL_TODAY_BG, 4, self.gdi)
                main_color = theme.ACCENT if is_today else (theme.TEXT_MAIN if cell.in_month else theme.TEXT_SUB)
                sub_color = theme.TEXT_SUB
                G.draw_text(hdc, cx + s(5), cy + s(2), str(cell.date.day), main_color, self.gdi, 12, is_today)
                G.draw_text(hdc, cx + s(4), cy + s(17), cell.label(), sub_color, self.gdi, 9)

    def draw_settings(self, hdc: int, clip: tuple[int, int, int, int]) -> None:
        """绘制设置面板：图标大小四档、恢复默认尺寸与卸载入口。"""
        s = self.layout.scale
        rect = self.layout.settings_rect
        if rect.w <= 0 or rect.h <= 0:
            return
        G.fill_rect(hdc, rect.as_tuple(), theme.CAL_BG, self.gdi)
        G.draw_line(hdc, 0, rect.y, self.layout.w, rect.y, theme.DIVIDER_COLOR, self.gdi)
        G.draw_text(hdc, s(8), rect.y + s(5), "设置", theme.TEXT_MAIN, self.gdi, 11, True)
        G.draw_text(hdc, s(8), rect.y + s(29), "图标大小", theme.TEXT_SUB, self.gdi, 10)
        for index, (label, size) in enumerate(config.ICON_SIZE_CHOICES):
            if index >= len(self.layout.setting_chip_rects):
                break
            chip = self.layout.setting_chip_rects[index]
            active = self.settings.icon_size == size
            G.round_rect(
                hdc, chip.as_tuple(),
                theme.ACCENT_BG if active else theme.CARD_COLOR, 4, self.gdi,
            )
            G.draw_text_ellipsis(
                hdc, chip.as_tuple(), label,
                theme.ACCENT if active else theme.TEXT_MAIN, self.gdi, 11, active,
            )
        reset = self.layout.reset_size_rect
        G.round_rect(hdc, reset.as_tuple(), theme.CARD_COLOR, 4, self.gdi)
        G.draw_text_ellipsis(
            hdc, reset.as_tuple(), "恢复默认窗口尺寸", theme.TEXT_MAIN, self.gdi, 11,
        )
        toggle = self.layout.public_toggle_rect
        public_on = bool(self.settings.organize_public_desktop)
        G.round_rect(
            hdc, toggle.as_tuple(),
            theme.ACCENT_BG if public_on else theme.CARD_COLOR, 4, self.gdi,
        )
        box = s(12)
        box_x = toggle.x + s(8)
        box_y = toggle.y + (toggle.h - box) // 2
        G.round_rect(
            hdc, (box_x, box_y, box_x + box, box_y + box),
            theme.ACCENT if public_on else theme.DIVIDER_COLOR, 3, self.gdi,
        )
        if public_on:
            G.draw_text(
                hdc, box_x + s(2), box_y - s(2), "√", theme.CAL_BG, self.gdi, 10, True,
            )
        G.draw_text(
            hdc, box_x + box + s(8), toggle.y + s(5),
            "整理公共桌面图标",
            theme.ACCENT if public_on else theme.TEXT_MAIN, self.gdi, 11, public_on,
        )
        admin = W.is_user_admin()
        G.draw_text(
            hdc, toggle.x + toggle.w - s(34), toggle.y + s(5),
            "已开" if public_on else "已关",
            theme.ACCENT if public_on else theme.TEXT_SUB, self.gdi, 10,
        )
        hint = self.layout.public_hint_rect
        G.draw_text(
            hdc, hint.x, hint.y, "移动公共桌面图标需要管理员权限",
            theme.TEXT_SUB, self.gdi, 9,
        )
        status_text = (
            "已开启：整理时一并收纳公共桌面"
            if public_on and admin else
            "未以管理员身份运行，公共桌面图标将被跳过"
            if public_on else
            "开启后会把所有用户共用的桌面图标一并整理"
        )
        G.draw_text(
            hdc, hint.x, hint.y + s(14), status_text,
            theme.DANGER if (public_on and not admin) else theme.EMPTY_HINT_COLOR,
            self.gdi, 9,
        )
        uninstall = self.layout.uninstall_rect
        G.round_rect(hdc, uninstall.as_tuple(), theme.DANGER_BG, 4, self.gdi)
        G.draw_text_ellipsis(
            hdc, uninstall.as_tuple(), "卸载本软件", theme.DANGER, self.gdi, 11, True,
        )
        G.draw_text_ellipsis(
            hdc, self.layout.settings_hint_rect.as_tuple(),
            "卸载不会删除桌面文件与整理记录", theme.EMPTY_HINT_COLOR, self.gdi, 9,
        )

    def draw_grip(self, hdc: int, clip: tuple[int, int, int, int]) -> None:
        """绘制右下角缩放手柄（三道斜线），提示此处可拖拽改变窗口大小。"""
        s = self.layout.scale
        rect = self.layout.grip_rect
        if rect.w <= 0 or rect.h <= 0:
            return
        x2 = rect.x + rect.w - s(4)
        y2 = rect.y + rect.h - s(4)
        for index in range(3):
            length = s(4) * (index + 1)
            G.draw_line(
                hdc, x2 - length, y2, x2, y2 - length, theme.GRIP_COLOR, self.gdi,
            )

    def draw_notice(self, hdc: int, clip: tuple[int, int, int, int]) -> None:
        """绘制操作提示文本；拖拽经过时优先显示落点提示。"""
        s = self.layout.scale
        rect = self.layout.notice_rect
        if self.drop_category:
            G.draw_text(
                hdc, rect.x + s(4), rect.y + s(2),
                f"松手放入「{self.drop_category}」", theme.ACCENT, self.gdi, 11, True,
            )
            return
        if self.notice_text and time.monotonic() < self.notice_until:
            G.draw_text(hdc, rect.x + s(4), rect.y + s(2), self.notice_text, theme.SUCCESS, self.gdi, 11)

    def s(self, px: int) -> int:
        """DPI 缩放快捷方法。"""
        return self.layout.scale(px)

    # ---------- 定时器与交互 ----------
    def on_timer(self, timer_id: int) -> None:
        """WM_TIMER：仅处理 1 秒时钟，局部重绘时间区域。"""
        if timer_id != config.CLOCK_TIMER_ID:
            return
        now = datetime.datetime.now()
        new_time = now.strftime("%H:%M:%S")
        if new_time != self.time_text:
            self.time_text = new_time
            self.invalidate(self.layout.time_rect.as_tuple())
        new_date = self.lunar.format_date_line(now.date())
        if new_date != self.date_text:
            self.date_text = new_date
            self.invalidate(self.layout.date_rect.as_tuple())
        if self.notice_text and time.monotonic() >= self.notice_until:
            self.notice_text = ""
            self.invalidate(self.layout.notice_rect.as_tuple())
        self._settle_z_order()

    def on_lbutton_down(self, x: int, y: int) -> None:
        """记录按下目标，必要时启动拖拽窗口或右下角缩放。"""
        self._raise_panel()
        target = self.layout.hit_test(x, y)
        self._pressed_target = target
        self._press_point = (x, y)
        self._moved_distance = 0
        if target == HitTarget.RESIZE:
            self.resizing = True
            self._resize_anchor = (x, y)
            self._resize_base = (self.settings.panel_width, self.settings.bottom_height)
            W.SetCapture(T.HWND(self.hwnd))
        elif target == HitTarget.TITLE_BAR:
            self.dragging = True
            self._drag_offset_x = x
            self._drag_offset_y = y
            W.SetCapture(T.HWND(self.hwnd))

    def on_mouse_move(self, x: int, y: int) -> None:
        """缩放窗口、拖拽窗口或更新容器悬停高亮。"""
        self._touch_raise()
        if self.resizing:
            self._apply_resize(x, y)
            return
        if self.dragging:
            self._moved_distance = max(
                self._moved_distance,
                abs(x - self._press_point[0]) + abs(y - self._press_point[1]),
            )
            left, top, right, bottom = W.get_work_area()
            new_x = min(max(self.x + x - self._drag_offset_x, left), max(left, right - self.w))
            new_y = min(max(self.y + y - self._drag_offset_y, top), max(top, bottom - self.h))
            if new_x != self.x or new_y != self.y:
                self.set_pos(new_x, new_y, self.w, self.h)
            return
        if self.layout.container_open and self.container_view.set_hover(x, y, self.layout):
            self.invalidate(self.layout.container_rect.as_tuple())

    def _apply_resize(self, x: int, y: int) -> None:
        """按右下角拖拽位移换算逻辑尺寸，实时改变面板宽度与内容区高度。"""
        factor = self.dpi / 96.0
        anchor_x, anchor_y = self._resize_anchor
        base_width, base_height = self._resize_base
        left, top, right, bottom = W.get_work_area()
        delta_w = (x - anchor_x) / factor
        delta_h = (y - anchor_y) / factor
        limit_w = (right - self.x) / factor
        new_width = config.clamp_int(
            base_width + delta_w,
            config.PANEL_WIDTH_MIN,
            max(config.PANEL_WIDTH_MIN, min(config.PANEL_WIDTH_MAX, limit_w)),
        )
        changed = new_width != self.settings.panel_width
        self.settings.panel_width = new_width

        if self.layout.has_bottom_panel():
            limit_total = (bottom - self.y) / factor
            limit_bottom = max(
                config.BOTTOM_HEIGHT_MIN,
                min(config.BOTTOM_HEIGHT_MAX, limit_total - Layout.EXPANDED_HEIGHT),
            )
            new_bottom = config.clamp_int(
                base_height + delta_h, config.BOTTOM_HEIGHT_MIN, limit_bottom
            )
            if new_bottom != self.settings.bottom_height:
                self.settings.bottom_height = new_bottom
                changed = True
        elif delta_h > 4:
            # 内容区未展开时向下拉：自动展开最近使用的分类，让「拉长」立刻可见。
            category = self.last_category or self.categories[0]
            self.active_tag = category
            self._apply_layout(False, True, False)
            self.container_view.open(category, self.layout)
            self._resize_anchor = (x, y)
            self._resize_base = (self.settings.panel_width, self.settings.bottom_height)
            return

        if not changed:
            return
        self._apply_layout(
            self.layout.calendar_open, self.layout.container_open, self.layout.settings_open
        )
        if self.layout.container_open:
            self.container_view.refresh(self.layout)
        self._resize_anchor = (x, y)
        self._resize_base = (new_width, self.settings.bottom_height)

    def on_mouse_wheel(self, delta: int, x: int, y: int) -> None:
        """容器展开且指针位于容器区时按行滚动。"""
        if not self.layout.container_open:
            return
        if not self.layout.container_rect.contains(x, y):
            return
        if self.container_view.on_wheel(delta, self.layout):
            self.invalidate(self.layout.container_rect.as_tuple())

    def on_lbutton_up(self, x: int, y: int) -> None:
        """结束缩放/拖拽，选中容器项或执行命中按钮的业务动作。"""
        if self.resizing:
            self.resizing = False
            W.ReleaseCapture()
            self._pressed_target = HitTarget.NONE
            self.save_position()
            return
        if self.dragging:
            self.dragging = False
            W.ReleaseCapture()
            if self._moved_distance >= 4:
                self.save_position()
                self._pressed_target = HitTarget.NONE
                return
        if self.layout.container_open:
            index = self.container_view.hit_index(x, y, self.layout)
            if index >= 0:
                self.container_view.set_selected(index)
                self.invalidate(self.layout.container_rect.as_tuple())
                self._pressed_target = HitTarget.NONE
                return
        target = self.layout.hit_test(x, y)
        pressed = self._pressed_target
        self._pressed_target = HitTarget.NONE
        if target != pressed or target == HitTarget.NONE:
            return
        self._dispatch_action(target)

    def on_lbutton_dblclk(self, x: int, y: int) -> None:
        """双击容器项按系统默认方式打开；容器保持展开。"""
        if not self.layout.container_open:
            return
        index = self.container_view.hit_index(x, y, self.layout)
        if index < 0:
            return
        item = self.container_view.items[index]
        W.shell_open(item.path)

    def _dispatch_action(self, target: HitTarget) -> None:
        """分发面板按钮动作，业务异常不得终止消息循环。"""
        try:
            if target in (HitTarget.COLLAPSE, HitTarget.EXPAND):
                self.settings.expanded = target == HitTarget.EXPAND
                self.container_view.close()
                self.active_tag = ""
                self._apply_layout(False, False, False)
                self.save_position()
            elif target == HitTarget.CLOSE:
                self.destroy()
            elif target == HitTarget.DATE_ROW:
                self.toggle_calendar()
            elif tag_index(target) >= 0:
                index = tag_index(target)
                if index < len(self.categories):
                    self.open_category(self.categories[index])
            elif target in (HitTarget.ORGANIZE, HitTarget.RESTORE):
                # 单一按钮按当前整理态在「桌面整理」与「还原桌面」之间切换。
                action = HitTarget.RESTORE if self.organized else HitTarget.ORGANIZE
                self._handle_organize_or_restore(action)
            elif target == HitTarget.CALC:
                self.launch_calculator()
            elif target == HitTarget.SETTINGS:
                self.toggle_settings()
            elif target in ICON_TARGET_TO_SIZE:
                self.apply_icon_size(ICON_TARGET_TO_SIZE[target])
            elif target == HitTarget.RESET_SIZE:
                self.reset_window_size()
            elif target == HitTarget.PUBLIC_DESKTOP:
                self.toggle_public_desktop()
            elif target == HitTarget.UNINSTALL:
                self.request_uninstall()
            elif target == HitTarget.CAL_PREV:
                self.calendar.prev_month()
                self.view_year, self.view_month = self.calendar.year, self.calendar.month
                self.invalidate(self.layout.calendar_rect.as_tuple())
            elif target == HitTarget.CAL_NEXT:
                self.calendar.next_month()
                self.view_year, self.view_month = self.calendar.year, self.calendar.month
                self.invalidate(self.layout.calendar_rect.as_tuple())
            elif target == HitTarget.CAL_TODAY:
                self.calendar.today()
                self.view_year, self.view_month = self.calendar.year, self.calendar.month
                self.invalidate(self.layout.calendar_rect.as_tuple())
        except OSError:
            self.show_notice("操作失败，请重试")
        except Exception:  # noqa: BLE001 - 任何异常都不得终止消息循环
            self.show_notice("操作失败，请查看日志")

    # ---------- 分类卡片增删 ----------
    def category_at(self, x: int, y: int) -> str:
        """返回客户端坐标所在的分类标签名；不在标签上返回空串。"""
        for rect, category in zip(self.layout.tag_rects, self.categories):
            if rect.contains(x, y):
                return category
        return ""

    def on_rbutton_up(self, x: int, y: int) -> None:
        """右键分类标签：弹出「新建/删除分类」菜单。"""
        category = self.category_at(x, y)
        if not category:
            return
        self._raise_panel()
        can_remove = len(self.categories) > config.CATEGORY_MIN_COUNT
        can_add = len(self.categories) < config.CATEGORY_MAX_COUNT
        items = [
            ("add", "新建分类…", can_add),
            ("remove", f"删除分类「{category}」", can_remove),
        ]
        try:
            screen_x, screen_y = W.get_cursor_pos()
        except OSError:
            return
        choice = ContextMenu(items).show_at(screen_x, screen_y)
        if choice == "add":
            self.request_add_category()
        elif choice == "remove":
            self.request_remove_category(category)

    def request_add_category(self) -> None:
        """弹输入框新增分类卡片；校验重名与非法字符。"""
        if len(self.categories) >= config.CATEGORY_MAX_COUNT:
            self.show_notice(f"最多 {config.CATEGORY_MAX_COUNT} 个分类")
            return
        name = ask_text(
            self.hwnd,
            "新建分类",
            "请输入分类名称（最多 6 个字）",
            "",
            config.CATEGORY_NAME_MAX_LEN,
            lambda text: config.category_name_error(text, self.categories),
        )
        if name is None:
            return
        self.apply_categories(self.categories + [config.clean_category_name(name)])
        self.show_notice(f"已新增分类「{self.categories[-1]}」")

    def request_remove_category(self, category: str) -> None:
        """确认后删除分类卡片，并把其中文件全部移回桌面。"""
        if len(self.categories) <= config.CATEGORY_MIN_COUNT:
            self.show_notice(f"至少保留 {config.CATEGORY_MIN_COUNT} 个分类")
            return
        answer = W.message_box_ex(
            f"删除分类卡片「{category}」？\n\n"
            "其中的文件会全部移回桌面，不会被删除。",
            config.APP_NAME, T.MB_YESNO | T.MB_ICONWARNING, self.hwnd,
        )
        if answer != T.IDYES:
            return
        try:
            result = self.organizer.restore_category(category)
        except OSError:
            self.show_notice("删除失败，请查看日志")
            return
        if result.failed:
            self.show_notice(f"{len(result.failed)} 项未能移回桌面，分类已保留")
            return
        remaining = [item for item in self.categories if item != category]
        self.apply_categories(remaining)
        self.organized = self.organizer.manifest_store.load().organized
        message = f"已删除「{category}」" + (f"，{result.moved} 项已移回桌面" if result.moved else "")
        self.show_notice(message)

    def apply_categories(self, categories: list[str]) -> None:
        """应用新的分类列表：更新组织器、布局、活动标签并持久化。"""
        normalized = config.normalize_categories(categories)
        if len(categories) >= config.CATEGORY_MIN_COUNT and len(normalized) != len(categories):
            # normalize 会在少于下限时整体回退，这里只接受长度一致的合法结果。
            self.show_notice("分类名称不合法")
            return
        self.categories = normalized
        self.settings.categories = list(normalized)
        self.organizer.set_categories(normalized)
        if self.active_tag not in normalized:
            self.container_view.close()
            self.active_tag = ""
            self._apply_layout(False, False, self.layout.settings_open)
        else:
            self._apply_layout(
                self.layout.calendar_open, self.layout.container_open, self.layout.settings_open
            )
        if self.layout.container_open:
            self.container_view.refresh(self.layout)
        if self.last_category not in normalized:
            self.last_category = normalized[0]
        self.save_position()

    def _handle_organize_or_restore(self, target: HitTarget) -> None:
        """执行桌面整理或还原、提示结果并按需刷新展开的容器。"""
        result: OrganizeResult
        if target == HitTarget.ORGANIZE:
            result = self.organizer.organize()
            message = f"已整理 {result.moved} 项" if result.moved else "桌面已整理"
        else:
            result = self.organizer.restore()
            message = f"已还原 {result.moved} 项" if result.moved else "无需还原"
        if result.failed:
            message += f"，跳过 {len(result.failed)} 项"
        self.organized = self.organizer.manifest_store.load().organized
        self.show_notice(message)
        if self.layout.container_open:
            self.container_view.refresh(self.layout)
            self.invalidate(self.layout.container_rect.as_tuple())

    def toggle_calendar(self) -> None:
        """展开/收起日历浮层并与分类容器、设置面板互斥。"""
        open_calendar = not self.layout.calendar_open
        if open_calendar:
            self.container_view.close()
            self.active_tag = ""
            today = datetime.date.today()
            self.view_year, self.view_month = today.year, today.month
            self.calendar = CalendarView(self.view_year, self.view_month)
        self._apply_layout(open_calendar, False, False)

    def open_category(self, category: str) -> None:
        """点击分类标签直接打开（或切换）该分类容器；重复点击保持打开，不做收起。"""
        switching = self.layout.container_open and self.active_tag != category
        self.active_tag = category
        self.last_category = category
        self._apply_layout(False, True, False)
        if switching:
            # 切换分类时先清空旧列表，避免旧图标在新内容刷新前被复用。
            self.container_view.close()
        self.container_view.open(category, self.layout)
        # 尺寸没变时窗口不会自动重绘，这里强制整窗重绘，保证切换立刻可见。
        self.invalidate()

    # 兼容旧调用名：语义已改为「只打开不收起」。
    toggle_category = open_category

    def toggle_settings(self) -> None:
        """展开/收起设置面板，并与日历、分类容器互斥。"""
        open_settings = not self.layout.settings_open
        if open_settings:
            self.container_view.close()
            self.active_tag = ""
        self._apply_layout(False, False, open_settings)

    def toggle_public_desktop(self) -> None:
        """切换「整理公共桌面图标」：开启后整理会一并收纳公共桌面项目。

        公共桌面目录属于所有用户，移动其中的项目需要管理员权限；
        非管理员运行时会在整理过程中跳过并记入日志。
        """
        self.settings.organize_public_desktop = not self.settings.organize_public_desktop
        enabled = bool(self.settings.organize_public_desktop)
        self.organizer.include_public_desktop = enabled
        self.save_position()
        self.invalidate(self.layout.settings_rect.as_tuple())
        if not enabled:
            self.show_notice("已关闭公共桌面整理")
        elif W.is_user_admin():
            self.show_notice("已开启公共桌面整理")
        else:
            self.show_notice("已开启，但需以管理员身份运行才会生效")

    def apply_icon_size(self, size: int) -> None:
        """应用图标尺寸档位：立即重建网格并持久化。"""
        size = config.clamp_int(size, config.ICON_SIZE_MIN, config.ICON_SIZE_MAX)
        if size == self.settings.icon_size:
            return
        self.settings.icon_size = size
        self.save_position()
        self._apply_layout(
            self.layout.calendar_open, self.layout.container_open, self.layout.settings_open
        )
        if self.layout.container_open:
            self.container_view.refresh(self.layout)
        self.show_notice("图标大小已更新")

    def reset_window_size(self) -> None:
        """把窗口宽度与内容区高度恢复为出厂默认值。"""
        self.settings.panel_width = config.PANEL_WIDTH_DEFAULT
        self.settings.bottom_height = config.BOTTOM_HEIGHT_DEFAULT
        self._apply_layout(
            self.layout.calendar_open, self.layout.container_open, self.layout.settings_open
        )
        self.save_position()
        self.show_notice("已恢复默认窗口尺寸")

    def request_uninstall(self) -> None:
        """确认并启动系统卸载程序；未安装时引导使用系统「应用」列表。"""
        uninstaller = find_uninstaller()
        if uninstaller is None:
            answer = W.message_box_ex(
                "当前为免安装（U 盘）运行，未找到卸载程序。\n\n"
                "是否打开 Windows「设置 - 应用」手动卸载？\n"
                "也可以先退出本程序，再直接删除安装目录。",
                config.APP_NAME, T.MB_YESNO | T.MB_ICONQUESTION, self.hwnd,
            )
            if answer == T.IDYES:
                W.shell_execute("ms-settings:appsfeatures", "open")
            return
        if self.organized:
            answer = W.message_box_ex(
                "桌面文件目前仍处于整理状态。\n\n"
                "「是」先还原桌面再卸载；\n"
                "「否」直接卸载（文件保留在「桌面整理」文件夹）；\n"
                "「取消」暂不卸载。",
                config.APP_NAME, T.MB_YESNOCANCEL | T.MB_ICONQUESTION, self.hwnd,
            )
            if answer == T.IDCANCEL:
                return
            if answer == T.IDYES:
                self._handle_organize_or_restore(HitTarget.RESTORE)
        answer = W.message_box_ex(
            f"确定要卸载「{config.APP_NAME}」吗？\n\n"
            "· 程序本体与安装目录将被移除\n"
            "· 桌面文件与「桌面整理」目录不会被删除\n"
            f"· 设置与整理记录保留在 {config.get_app_data_dir()}",
            config.APP_NAME, T.MB_YESNO | T.MB_ICONWARNING, self.hwnd,
        )
        if answer != T.IDYES:
            return
        self.save_position()
        if not launch_uninstaller(uninstaller):
            self.show_notice("无法启动卸载程序，请到系统「应用」中卸载")
            return
        self.destroy()

    # ---------- 拖放归档 ----------
    def _register_drop_target(self) -> None:
        """把面板注册为 OLE 文件拖放目标，支持拖入即归档。"""
        if not self.hwnd:
            return
        target = FileDropTarget(
            self.on_files_drag_enter,
            self.on_files_drag_over,
            self.on_files_drag_leave,
            self.on_files_drop,
        )
        if target.register(self.hwnd):
            self.drop_target = target

    def drop_category_at(self, x: int, y: int) -> str:
        """返回客户端坐标对应的归档分类：分类标签或已展开的卡片区域。"""
        for rect, category in zip(self.layout.tag_rects, self.categories):
            if rect.contains(x, y):
                return category
        if self.layout.container_open and self.layout.container_rect.contains(x, y):
            return self.active_tag
        return ""

    def _set_drop_category(self, category: str) -> None:
        """更新拖拽悬停分类并重绘标签行与提示行。"""
        if category == self.drop_category:
            return
        self.drop_category = category
        if not self.hwnd:
            return
        self.invalidate(self.layout.tag_row_rect.as_tuple())
        self.invalidate(self.layout.notice_rect.as_tuple())

    def _screen_to_client(self, screen_x: int, screen_y: int) -> tuple[int, int] | None:
        """屏幕坐标转客户端坐标（高 DPI 下必须换算）。"""
        if not self.hwnd:
            return None
        try:
            return W.screen_to_client(self.hwnd, screen_x, screen_y)
        except OSError:
            return None

    def on_files_drag_enter(self, screen_x: int, screen_y: int, paths: list[str]) -> int:
        """拖入面板：有文件且落点有效才接受（移动语义）。"""
        if not paths or not self.drop_target:
            return DROPEFFECT_NONE
        return self.on_files_drag_over(screen_x, screen_y)

    def on_files_drag_over(self, screen_x: int, screen_y: int) -> int:
        """拖拽移动中：实时高亮目标分类卡片。"""
        point = self._screen_to_client(screen_x, screen_y)
        if point is None:
            return DROPEFFECT_NONE
        category = self.drop_category_at(*point)
        self._raise_panel()
        self._set_drop_category(category)
        return DROPEFFECT_MOVE if category else DROPEFFECT_NONE

    def on_files_drag_leave(self) -> None:
        """拖拽离开面板：清除高亮。"""
        self._set_drop_category("")

    def on_files_drop(self, screen_x: int, screen_y: int, paths: list[str]) -> int:
        """松手：把拖入项移动到落点分类目录，支持多选与重名改名。"""
        self._set_drop_category("")
        point = self._screen_to_client(screen_x, screen_y)
        if point is None or not paths:
            return DROPEFFECT_NONE
        category = self.drop_category_at(*point)
        if not category:
            return DROPEFFECT_NONE
        try:
            result = self.organizer.import_paths(paths, category)
        except (OSError, ValueError):
            self.show_notice("拖入失败，请查看日志")
            return DROPEFFECT_NONE
        if result.moved:
            self.organized = self.organizer.manifest_store.load().organized
            self.invalidate(self.layout.action_row_rect.as_tuple())
            if self.layout.container_open:
                self.container_view.refresh(self.layout)
                self.invalidate(self.layout.container_rect.as_tuple())
            suffix = f"，跳过 {len(result.failed)} 项" if result.failed else ""
            self.show_notice(f"已放入「{category}」{result.moved} 项{suffix}")
            return DROPEFFECT_MOVE
        if result.failed:
            self.show_notice(f"拖入失败 {len(result.failed)} 项，请查看日志")
        else:
            self.show_notice("该文件已在对应分类中")
        return DROPEFFECT_NONE

    def launch_calculator(self) -> None:
        """调用系统计算器 calc.exe，不内置任何计算器实现。"""
        W.shell_execute("calc.exe", "open")

    def show_notice(self, text: str) -> None:
        """显示操作反馈文本，3 秒后自动清除。"""
        self.notice_text = text
        self.notice_until = time.monotonic() + 3.0
        self.invalidate(self.layout.notice_rect.as_tuple())

    def save_position(self) -> None:
        """持久化窗口位置、尺寸、图标大小与开关状态。"""
        self.settings.pos_x = self.x
        self.settings.pos_y = self.y
        self.settings.expanded = self.layout.expanded
        self.settings.always_on_top = self.always_on_top
        self.settings_store.save(self.settings)

    def on_dpi_changed(self, dpi: int) -> None:
        """响应 WM_DPICHANGED 重建布局与 GDI 缓存并夹取工作区。"""
        self.dpi = max(96, int(dpi))
        self.gdi.close()
        self.gdi = G.GdiResources(self.dpi)
        self.apply_round_region(theme.CORNER_RADIUS_PX)
        self._apply_layout(
            self.layout.calendar_open, self.layout.container_open, self.layout.settings_open
        )

    def on_destroy(self) -> None:
        """注销拖放目标、释放容器与全部 HICON/GDI 句柄，并保存位置。"""
        if self.drop_target is not None:
            self.drop_target.revoke()
            self.drop_target = None
        self.container_view.close()
        self.container_view.release_icons()
        self.icon_cache.clear()
        self.save_position()
        self.gdi.close()

    # ---------- Z 序 ----------
    def _raise_panel(self) -> None:
        """用户操作面板时把它浮到最上层（不抢焦点），并延长浮起时限。"""
        self._raise_until = time.monotonic() + config.ZORDER_FLOAT_SECONDS
        if not self.hwnd or self.always_on_top:
            return
        if self._z_at_bottom:
            W.set_window_top(self.hwnd)
            self._z_at_bottom = False

    def _touch_raise(self) -> None:
        """鼠标在面板上移动时延长浮起时限，避免操作中被下沉。"""
        if time.monotonic() < self._raise_until:
            self._raise_until = time.monotonic() + config.ZORDER_FLOAT_SECONDS

    def _settle_z_order(self) -> None:
        """静置超过时限后把面板沉回普通窗口之下，避免遮挡其他软件。"""
        if not self.hwnd or self.always_on_top or self._z_at_bottom:
            return
        if self.resizing or self.dragging:
            return
        if time.monotonic() < self._raise_until:
            return
        W.set_window_bottom(self.hwnd)
        self._z_at_bottom = True

    def _pointer_on_grip(self) -> bool:
        """判断当前鼠标是否位于右下角缩放手柄上。"""
        if not self.hwnd:
            return False
        try:
            screen_x, screen_y = W.get_cursor_pos()
            x, y = W.screen_to_client(self.hwnd, screen_x, screen_y)
        except OSError:
            return False
        return self.layout.grip_rect.contains(x, y)

    def on_message(self, msg: int, wparam: int, lparam: int) -> int:
        """处理缩放手柄光标、单实例唤醒，其余交给基类分发。"""
        if msg == T.WM_SETCURSOR:
            if self.resizing or (
                (int(lparam) & 0xFFFF) == T.HTCLIENT and self._pointer_on_grip()
            ):
                W.set_nwse_cursor()
                return 1
        if self.activate_msg and msg == self.activate_msg:
            if self.always_on_top:
                W.set_window_topmost(self.hwnd, True)
            else:
                self._raise_panel()
            self.show()
            if self.layout.container_open:
                self.container_view.refresh(self.layout)
            self.invalidate()
            return 0
        return super().on_message(msg, wparam, lparam)