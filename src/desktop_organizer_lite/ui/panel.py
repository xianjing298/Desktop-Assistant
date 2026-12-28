# -*- coding: utf-8 -*-
"""悬浮面板主窗口：GDI 自绘、命中交互、右下角缩放与业务动作。"""

from __future__ import annotations

import datetime
import math
import time
import threading
import traceback

from .. import config
from ..core import i18n, startup
from ..core import update as updater
from ..core.lunar import LunarCalendar
from ..core.organizer import OrganizeResult, Organizer
from ..core.settings import Settings, SettingsStore
from ..core.uninstall import find_uninstaller, launch_uninstaller
from ..win32 import api as W
from ..win32 import gdi as G
from ..win32 import types as T
from ..win32 import dragsource
from ..win32 import keyhook
from ..win32 import shell_menu
from ..win32.dragdrop import DROPEFFECT_MOVE, DROPEFFECT_NONE, FileDropTarget
from ..win32.window import Win32Window
from . import theme
from .calendar_view import CalendarView
from .category_container import CategoryContainerView
from .icon_cache import IconCache
from .context_menu import ContextMenu
from .layout import ICON_SIZE_TARGETS, LANGUAGE_TARGETS, HitTarget, Layout, tag_index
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
LANGUAGE_TARGET_TO_CODE = dict(
    zip(LANGUAGE_TARGETS, [code for code, _label in i18n.LANGUAGES])
)
LANGUAGE_CHIP_LABELS = [label for _code, label in i18n.LANGUAGES]
ICON_LABEL_KEYS = ("icon_small", "icon_medium", "icon_large", "icon_xlarge")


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
        # 界面语言随设置持久化；非中文只显示公历日期。
        self.lang: str = i18n.normalize_language(self.settings.language)
        self.date_text: str = self._compose_date_text(datetime.date.today())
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
        # 容器内图标拖拽："" 空闲 / "pending" 按下待定 / "reorder" 正在排序。
        self._item_drag_mode: str = ""
        self._press_item: int = -1
        self.activate_msg: int = W.register_window_message("DesktopOrganizerLite.Activate")
        # 容器里选中图标后按 Delete 删除：面板永远拿不到键盘焦点，
        # 只能靠全局低级键盘钩子把按键转成这条自定义消息。
        self.delete_msg: int = T.WM_APP + 11
        self.key_hook: keyhook.KeyHook | None = None
        # 拖放归档：drop_category 为当前拖拽悬停的分类，"" 表示无有效落点。
        self.drop_category: str = ""
        self.drop_target: FileDropTarget | None = None
        # Z 序策略：默认沉在所有普通窗口之下，点击面板后临时浮到最上层。
        self._raise_until: float = 0.0
        self._z_at_bottom: bool = False
        # 分层窗口的位图画布可能因为被全屏程序覆盖而失效，定时兜底重绘一次。
        self._last_repaint: float = 0.0
        # 记住上一次的前台窗口，切换前台时重画一次画面。
        self._last_foreground: int = 0
        # 检查更新：只有用户点按钮才联网，后台线程把结果投递回主线程。
        # 状态机 "" 空闲 → "checking" 查询中 → "downloading" 下载中 → "installing"。
        self.update_state: str = ""
        self.update_info: dict = {}
        self._update_percent_value: int = 0
        self._update_events: list = []
        self.update_msg: int = T.WM_APP + 12

    def _install_key_hook(self) -> None:
        """安装全局键盘钩子（Delete 键删除容器内选中项）。"""
        if self.key_hook is not None:
            return
        try:
            self.key_hook = keyhook.KeyHook(self._on_global_key)
            self.key_hook.install()
        except (OSError, ValueError):
            self.key_hook = None

    def _on_global_key(self, vk: int) -> None:
        """钩子线程回调：只做粗筛并投递消息，绝不在钩子里做耗时动作。"""
        if int(vk) != T.VK_DELETE or not self.hwnd:
            return
        if not self.layout.container_open or self.container_view.selected_index is None:
            return
        if self._item_drag_mode or self.resizing or self.dragging:
            return
        try:
            screen_x, screen_y = W.get_cursor_pos()
            x, y = W.screen_to_client(self.hwnd, screen_x, screen_y)
        except OSError:
            return
        if not (0 <= x < self.w and 0 <= y < self.h):
            return
        W.PostMessageW(T.HWND(self.hwnd), T.UINT(self.delete_msg), 0, 0)

    @staticmethod
    def _query_dpi() -> int:
        """读取当前屏幕 DPI（窗口创建前调用回退 96）。"""
        return 96

    def tr(self, key: str, **kwargs: object) -> str:
        """按当前语言取界面文案。"""
        return i18n.tr(key, self.lang, **kwargs)

    def _compose_date_text(self, date: datetime.date) -> str:
        """日期行：中文用「公历 + 农历」，其余语言只显示公历。"""
        lunar_text = self.lunar.format_date_line(date) if i18n.shows_lunar(self.lang) else ""
        return i18n.date_line(date, self.lang, lunar_text)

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
            W.set_window_above_desktop(self.hwnd)
            self._z_at_bottom = True
        self.container_view.language = self.lang
        self.set_timer(config.CLOCK_TIMER_ID, config.CLOCK_TIMER_MS)
        self._register_drop_target()
        self._install_key_hook()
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
            G.draw_text(
                hdc, s(10), s(6), self.tr("app_title"), theme.TEXT_MAIN, self.gdi, 14, True,
            )
            collapse = self.layout.collapse_rect
            cx = collapse.x + collapse.w // 2
            cy = collapse.y + collapse.h // 2
            G.draw_line(hdc, cx - s(6), cy + s(2), cx + s(6), cy + s(2), theme.TEXT_SUB, self.gdi)
            close = self.layout.close_rect
            cx = close.x + close.w // 2
            cy = close.y + close.h // 2
            G.draw_line(hdc, cx - s(5), cy - s(5), cx + s(5), cy + s(5), theme.TEXT_SUB, self.gdi)
            G.draw_line(hdc, cx - s(5), cy + s(5), cx + s(5), cy - s(5), theme.TEXT_SUB, self.gdi)
            self._draw_settings_glyph(hdc)
        else:
            expand = self.layout.collapse_rect
            cx = expand.x + expand.w // 2
            cy = expand.y + expand.h // 2
            G.draw_line(hdc, cx - s(5), cy - s(3), cx + s(5), cy - s(3), theme.TEXT_SUB, self.gdi)
            G.draw_line(hdc, cx - s(5), cy + s(3), cx + s(5), cy + s(3), theme.TEXT_SUB, self.gdi)
            self._draw_settings_glyph(hdc)
            close = self.layout.close_rect
            cx = close.x + close.w // 2
            cy = close.y + close.h // 2
            G.draw_line(hdc, cx - s(5), cy - s(5), cx + s(5), cy + s(5), theme.TEXT_SUB, self.gdi)
            G.draw_line(hdc, cx - s(5), cy + s(5), cx + s(5), cy - s(5), theme.TEXT_SUB, self.gdi)

    def _draw_settings_glyph(self, hdc: int) -> None:
        """在标题栏画设置入口「≡」；设置打开时底色高亮。"""
        s = self.layout.scale
        rect = self.layout.settings_button_rect
        if rect.w <= 0 or rect.h <= 0:
            return
        if self.layout.settings_open:
            G.round_rect(hdc, rect.as_tuple(), theme.ACCENT_BG, theme.CORNER_RADIUS_PX, self.gdi)
        color = theme.ACCENT if self.layout.settings_open else theme.TEXT_SUB
        cx = rect.x + rect.w // 2
        cy = rect.y + rect.h // 2
        for offset in (-s(4), 0, s(4)):
            G.draw_line(hdc, cx - s(5), cy + offset, cx + s(5), cy + offset, color, self.gdi)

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
            label = i18n.display_category(category, self.lang)
            # 外语标签较长时自动降字号，避免相邻标签文字粘连。
            font_size = 12
            tw, th = G.text_size(hdc, label, self.gdi, font_size, active)
            while font_size > 9 and tw > rect.w - s(4):
                font_size -= 1
                tw, th = G.text_size(hdc, label, self.gdi, font_size, active)
            tx = rect.x + max(0, (rect.w - tw) // 2)
            ty = rect.y + max(0, (rect.h - th) // 2) - s(1)
            highlight = active or self.drop_category == category
            G.draw_text(
                hdc, tx, ty, label,
                theme.ACCENT if highlight else theme.TEXT_SUB, self.gdi, font_size, highlight,
            )

    def draw_actions(self, hdc: int, clip: tuple[int, int, int, int]) -> None:
        """绘制窗口最下的一行按钮：整理桌面（或还原）与计算器。"""
        s = self.layout.scale
        primary = self.layout.organize_rect
        G.round_rect(hdc, primary.as_tuple(), theme.CARD_COLOR, theme.CORNER_RADIUS_PX, self.gdi)
        label = self.tr("organize")
        tw, th = G.text_size(hdc, label, self.gdi, 13, True)
        G.draw_text(
            hdc, primary.x + (primary.w - tw) // 2,
            primary.y + (primary.h - th) // 2 - s(1),
            label, theme.ACCENT, self.gdi, 13, True,
        )

        calc = self.layout.calc_rect
        G.round_rect(hdc, calc.as_tuple(), theme.CARD_COLOR, theme.CORNER_RADIUS_PX, self.gdi)
        G.draw_text_ellipsis(
            hdc, calc.as_tuple(), self.tr("calculator"), theme.TEXT_MAIN, self.gdi, 11,
        )



    def draw_calendar(self, hdc: int, clip: tuple[int, int, int, int]) -> None:
        """绘制月历浮层：翻月/今天、星期表头与公历农历双行格。"""
        s = self.layout.scale
        rect = self.layout.calendar_rect
        if rect.w <= 0 or rect.h <= 0:
            return
        G.fill_rect(hdc, rect.as_tuple(), theme.CAL_BG, self.gdi)
        G.draw_line(hdc, 0, rect.y, self.layout.w, rect.y, theme.DIVIDER_COLOR, self.gdi)
        header = self.calendar.header_text(self.lang)
        hw, _ = G.text_size(hdc, header, self.gdi, 13, True)
        G.draw_text(
            hdc, rect.x + max(0, (rect.w - hw) // 2), rect.y + s(6),
            header, theme.TEXT_MAIN, self.gdi, 13, True,
        )
        G.draw_text(hdc, self.layout.cal_prev_rect.x + s(5), self.layout.cal_prev_rect.y, "‹", theme.ACCENT, self.gdi, 16, True)
        G.draw_text(hdc, self.layout.cal_next_rect.x + s(5), self.layout.cal_next_rect.y, "›", theme.ACCENT, self.gdi, 16, True)
        G.draw_text(
            hdc, self.layout.cal_today_rect.x + s(8), self.layout.cal_today_rect.y + s(3),
            self.tr("today"), theme.TEXT_SUB, self.gdi, 11,
        )

        week_y = rect.y + s(32)
        grid = self.layout.calendar_grid_rect
        col_w = grid.w // 7
        for index, label in enumerate(i18n.weekday_header(self.lang)):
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
                if i18n.shows_lunar(self.lang):
                    G.draw_text(
                        hdc, cx + s(4), cy + s(17), cell.label(), sub_color, self.gdi, 9,
                    )

    def draw_settings(self, hdc: int, clip: tuple[int, int, int, int]) -> None:
        """绘制设置面板：图标尺寸、语言、还原、公共桌面、开机启动、卸载与版本号。"""
        s = self.layout.scale
        rect = self.layout.settings_rect
        if rect.w <= 0 or rect.h <= 0:
            return
        G.fill_rect(hdc, rect.as_tuple(), theme.CAL_BG, self.gdi)
        G.draw_line(hdc, 0, rect.y, self.layout.w, rect.y, theme.DIVIDER_COLOR, self.gdi)
        G.draw_text(
            hdc, s(8), rect.y + s(5), self.tr("settings"), theme.TEXT_MAIN, self.gdi, 11, True,
        )
        # 右对齐显示版本号，方便确认当前装的是哪一版。
        version = "v" + config.APP_VERSION
        vw, _vh = G.text_size(hdc, version, self.gdi, 10)
        G.draw_text(
            hdc, rect.w - s(8) - vw, rect.y + s(8), version,
            theme.EMPTY_HINT_COLOR, self.gdi, 10,
        )
        G.draw_text(hdc, s(8), rect.y + s(29), self.tr("icon_size"), theme.TEXT_SUB, self.gdi, 10)
        for index, (_label, size) in enumerate(config.ICON_SIZE_CHOICES):
            if index >= len(self.layout.setting_chip_rects):
                break
            chip = self.layout.setting_chip_rects[index]
            active = self.settings.icon_size == size
            G.round_rect(
                hdc, chip.as_tuple(),
                theme.ACCENT_BG if active else theme.CARD_COLOR, 4, self.gdi,
            )
            G.draw_text_ellipsis(
                hdc, chip.as_tuple(), self.tr(ICON_LABEL_KEYS[index]),
                theme.ACCENT if active else theme.TEXT_MAIN, self.gdi, 11, active,
            )
        # 语言四选一；非中文不显示农历。
        G.draw_text(
            hdc, s(8), self.layout.language_label_rect.y, self.tr("language"),
            theme.TEXT_SUB, self.gdi, 10,
        )
        for index, (code, label) in enumerate(i18n.LANGUAGES):
            if index >= len(self.layout.language_chip_rects):
                break
            chip = self.layout.language_chip_rects[index]
            active = self.lang == code
            G.round_rect(
                hdc, chip.as_tuple(),
                theme.ACCENT_BG if active else theme.CARD_COLOR, 4, self.gdi,
            )
            G.draw_text_ellipsis(
                hdc, chip.as_tuple(), label,
                theme.ACCENT if active else theme.TEXT_MAIN, self.gdi, 10, active,
            )
        # 还原桌面：把整理进分类的文件全部放回桌面。
        restore = self.layout.restore_rect
        G.round_rect(hdc, restore.as_tuple(), theme.CARD_COLOR, 4, self.gdi)
        G.draw_text_ellipsis(
            hdc, restore.as_tuple(), self.tr("restore"), theme.TEXT_MAIN, self.gdi, 11,
        )
        reset = self.layout.reset_size_rect
        G.round_rect(hdc, reset.as_tuple(), theme.CARD_COLOR, 4, self.gdi)
        G.draw_text_ellipsis(
            hdc, reset.as_tuple(), self.tr("reset_window"), theme.TEXT_MAIN, self.gdi, 11,
        )
        self._draw_checkbox_row(
            hdc, self.layout.public_toggle_rect, self.tr("public_label"),
            bool(self.settings.organize_public_desktop),
        )
        hint = self.layout.public_hint_rect
        admin = W.is_user_admin()
        public_on = bool(self.settings.organize_public_desktop)
        G.draw_text(
            hdc, hint.x, hint.y, self.tr("public_hint_admin"),
            theme.TEXT_SUB, self.gdi, 9,
        )
        status_text = (
            self.tr("public_status_on_admin")
            if public_on and admin else
            self.tr("public_status_on_noadmin")
            if public_on else
            self.tr("public_status_off")
        )
        G.draw_text(
            hdc, hint.x, hint.y + s(14), status_text,
            theme.DANGER if (public_on and not admin) else theme.EMPTY_HINT_COLOR,
            self.gdi, 9,
        )
        # 开机启动：勾选即写入 HKCU 的 Run 注册项，取消即删除。
        self._draw_checkbox_row(
            hdc, self.layout.startup_toggle_rect, self.tr("startup"),
            startup.is_enabled(),
        )
        uninstall = self.layout.uninstall_rect
        G.round_rect(hdc, uninstall.as_tuple(), theme.DANGER_BG, 4, self.gdi)
        G.draw_text_ellipsis(
            hdc, uninstall.as_tuple(), self.tr("uninstall"), theme.DANGER, self.gdi, 11, True,
        )
        G.draw_text_ellipsis(
            hdc, self.layout.settings_hint_rect.as_tuple(),
            self.tr("uninstall_hint"), theme.EMPTY_HINT_COLOR, self.gdi, 9,
        )
        # 检查更新：点一下才去 GitHub 查最新版（程序不自动查询）。
        upd = self.layout.update_rect
        busy = bool(self.update_state)
        if self.update_state == "checking":
            label = self.tr("update_checking")
        elif self.update_state == "downloading":
            label = self.tr("update_downloading").format(
                pct=self._update_percent_value,
            )
        elif self.update_state == "installing":
            label = self.tr("update_installing")
        else:
            label = self.tr("update_check")
        G.round_rect(
            hdc, upd.as_tuple(),
            theme.ACCENT_BG if busy else theme.CARD_COLOR, 4, self.gdi,
        )
        G.draw_text_ellipsis(
            hdc, upd.as_tuple(), label,
            theme.ACCENT if busy else theme.TEXT_MAIN, self.gdi, 11, busy,
        )

    def _draw_checkbox_row(self, hdc: int, rect, label: str, checked: bool) -> None:
        """绘制一行「方框 + 文字 + 已开/已关」的勾选项。"""
        s = self.layout.scale
        G.round_rect(
            hdc, rect.as_tuple(),
            theme.ACCENT_BG if checked else theme.CARD_COLOR, 4, self.gdi,
        )
        box = s(12)
        box_x = rect.x + s(8)
        box_y = rect.y + (rect.h - box) // 2
        G.round_rect(
            hdc, (box_x, box_y, box_x + box, box_y + box),
            theme.ACCENT if checked else theme.DIVIDER_COLOR, 3, self.gdi,
        )
        if checked:
            G.draw_text(
                hdc, box_x + s(2), box_y - s(2), "√", theme.CAL_BG, self.gdi, 10, True,
            )
        G.draw_text(
            hdc, box_x + box + s(8), rect.y + s(5), label,
            theme.ACCENT if checked else theme.TEXT_MAIN, self.gdi, 11, checked,
        )
        G.draw_text(
            hdc, rect.x + rect.w - s(34), rect.y + s(5),
            self.tr("on") if checked else self.tr("off"),
            theme.ACCENT if checked else theme.TEXT_SUB, self.gdi, 10,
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
                self.tr("drop_hint", cat=i18n.display_category(self.drop_category, self.lang)),
                theme.ACCENT, self.gdi, 11, True,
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
        new_date = self._compose_date_text(now.date())
        if new_date != self.date_text:
            self.date_text = new_date
            self.invalidate(self.layout.date_rect.as_tuple())
        if self.notice_text and time.monotonic() >= self.notice_until:
            self.notice_text = ""
            self.invalidate(self.layout.notice_rect.as_tuple())
        if self.update_state == "downloading" and self.layout.settings_open:
            self.invalidate(self.layout.update_rect.as_tuple())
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
        if self.layout.container_open and not self.resizing and not self.dragging:
            index = self.container_view.hit_index(x, y, self.layout)
            if index >= 0:
                # 按住图标：小位移算点击，窗口内拖＝排序，拖出窗口＝搬到桌面。
                self._press_item = index
                self._item_drag_mode = "pending"
                if self.hwnd:
                    W.SetCapture(T.HWND(self.hwnd))

    def on_mouse_move(self, x: int, y: int) -> None:
        """缩放窗口、拖拽窗口、拖拽图标或更新容器悬停高亮。"""
        self._touch_raise()
        if self._item_drag_mode:
            self._on_item_drag_move(x, y)
            return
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
            self._apply_container_order()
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
            self._apply_container_order()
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
        if self._item_drag_mode:
            mode = self._item_drag_mode
            self._item_drag_mode = ""
            if self.hwnd:
                W.ReleaseCapture()
            if mode == "reorder":
                source_index = self._press_item
                slot = self.container_view.drop_slot
                self._press_item = -1
                self.container_view.drop_slot = None
                if slot is not None and source_index >= 0:
                    self.container_view.move_item(source_index, slot)
                    self._save_container_order()
                self.invalidate(self.layout.container_rect.as_tuple())
                self._pressed_target = HitTarget.NONE
                return
            self._press_item = -1
            self.container_view.drop_slot = None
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
                # 主页按钮固定整理；还原入口在设置页，各按自身语义执行。
                self._handle_organize_or_restore(target)
            elif target in LANGUAGE_TARGET_TO_CODE:
                self.apply_language(LANGUAGE_TARGET_TO_CODE[target])
            elif target == HitTarget.STARTUP:
                self.toggle_startup()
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
            elif target == HitTarget.UPDATE:
                self.request_update_check()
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
            self._log_exception(target)
            self.show_notice(self.tr("op_failed_retry"))
        except Exception:  # noqa: BLE001 - 任何异常都不得终止消息循环
            self._log_exception(target)
            self.show_notice(self.tr("op_failed_log"))

    # ---------------- 检查更新（手动触发） ----------------

    def request_update_check(self) -> None:
        """点击「检查更新」：后台查 GitHub 最新 Release，只有此刻才联网。"""
        if self.update_state:
            return
        self.update_state = "checking"
        self.update_info = {}
        self._update_percent_value = 0
        self.invalidate(self.layout.update_rect.as_tuple())
        threading.Thread(
            target=self._check_update_worker, name="update-check", daemon=True,
        ).start()

    def _check_update_worker(self) -> None:
        """后台线程：只做网络与解析，界面动作全部投递回主线程。"""
        try:
            info = updater.check_for_update(config.APP_VERSION)
        except Exception:  # noqa: BLE001 - 任何网络异常都转成界面提示
            Organizer._log_event("UI FAIL update-check: " + traceback.format_exc())
            self._post_update_event("check_failed", None)
            return
        self._post_update_event("available" if info else "latest", info)

    def _post_update_event(self, kind: str, payload: object) -> None:
        """线程安全的投递：入队 + 一条自定义消息唤醒主线程。"""
        self._update_events.append((kind, payload))
        if self.hwnd:
            W.PostMessageW(T.HWND(self.hwnd), T.UINT(self.update_msg), 0, 0)

    def _on_update_message(self) -> None:
        """主线程消费后台结果（线程里不碰窗口和 GDI）。"""
        while self._update_events:
            kind, payload = self._update_events.pop(0)
            if kind == "check_failed":
                self._finish_update(self.tr("update_failed"))
            elif kind == "latest":
                self._finish_update(
                    self.tr("update_latest").format(v=config.APP_VERSION)
                )
            elif kind == "available":
                self.update_info = dict(payload or {})
                self._start_update_download()
            elif kind == "download_failed":
                self._finish_update(self.tr("update_download_failed"))
            elif kind == "downloaded":
                self._install_downloaded(str(payload or ""))

    def _finish_update(self, notice: str) -> None:
        """结束流程：复位按钮并给一条提示。"""
        self.update_state = ""
        self._update_percent_value = 0
        if notice:
            try:
                self.show_notice(notice)
            except Exception:  # noqa: BLE001 - 提示失败不影响主流程
                pass
        self.invalidate(self.layout.update_rect.as_tuple())

    def _start_update_download(self) -> None:
        """有新版本：开始下载安装包。"""
        info = self.update_info
        if not info.get("url") or not info.get("name"):
            self._finish_update(self.tr("update_no_asset"))
            return
        self.update_state = "downloading"
        self._update_percent_value = 0
        self.show_notice(
            self.tr("update_available").format(v=info.get("version", ""))
        )
        self.invalidate(self.layout.update_rect.as_tuple())
        threading.Thread(
            target=self._download_update_worker, name="update-download", daemon=True,
        ).start()

    def _download_update_worker(self) -> None:
        info = self.update_info
        try:
            path = updater.download_installer(
                str(info.get("url", "")),
                str(info.get("name", "")),
                self._on_download_progress,
            )
        except Exception:  # noqa: BLE001 - 网络/磁盘异常都收敛成提示
            Organizer._log_event("UI FAIL update-download: " + traceback.format_exc())
            self._post_update_event("download_failed", None)
            return
        self._post_update_event("downloaded", str(path))

    def _on_download_progress(self, done: int) -> None:
        """下载线程回调：只更新百分比数字，重绘交给计时器。"""
        size = int(self.update_info.get("size") or 0)
        percent = 100 if size <= 0 else int(int(done) * 100 / size)
        self._update_percent_value = max(0, min(100, percent))

    def _install_downloaded(self, setup_path: str) -> None:
        """安装包就绪：写升级脚本、拉起 wscript，然后本进程退出。"""
        if not setup_path:
            self._finish_update(self.tr("update_download_failed"))
            return
        root = updater.install_root()
        if root is None:
            # 免安装（U 盘）运行时没有卸载器，只能提示去发布页手动下载。
            self._finish_update(self.tr("update_portable"))
            return
        self.update_state = "installing"
        self.invalidate(self.layout.update_rect.as_tuple())
        if not updater.launch_updater(setup_path, root):
            self._finish_update(self.tr("update_download_failed"))
            return
        self.show_notice(self.tr("update_installing"))
        # 升级脚本先等本进程退出再静默安装，所以这里主动收尾。
        self.destroy()

    def _log_exception(self, target: HitTarget) -> None:
        """把界面动作的异常堆栈写进 app.log，提示语才有据可查。"""
        try:
            Organizer._log_event(
                "UI FAIL {}: {}".format(target.name, traceback.format_exc())
            )
        except Exception:  # noqa: BLE001 - 写日志失败不得再抛
            pass

    # ---------- 分类卡片增删 ----------
    def category_at(self, x: int, y: int) -> str:
        """返回客户端坐标所在的分类标签名；不在标签上返回空串。"""
        for rect, category in zip(self.layout.tag_rects, self.categories):
            if rect.contains(x, y):
                return category
        return ""

    def on_rbutton_up(self, x: int, y: int) -> None:
        """右键图标＝「打开/发送回桌面/删除/系统菜单」；右键分类标签＝增删分类。"""
        if self.layout.container_open:
            index = self.container_view.hit_index(x, y, self.layout)
            if index >= 0:
                self.show_item_menu(index)
                return
        category = self.category_at(x, y)
        if not category:
            return
        self._raise_panel()
        can_remove = len(self.categories) > config.CATEGORY_MIN_COUNT
        can_add = len(self.categories) < config.CATEGORY_MAX_COUNT
        items = [
            ("add", self.tr("add_category"), can_add),
            (
                "remove",
                self.tr("delete_category", cat=i18n.display_category(category, self.lang)),
                can_remove,
            ),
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

    def show_item_menu(self, index: int) -> None:
        """容器里右键图标：打开 / 发送回桌面 / 删除 / 系统右键菜单。"""
        items = self.container_view.items
        if not (0 <= index < len(items)):
            return
        self.container_view.set_selected(index)
        self._raise_panel()
        self.invalidate(self.layout.container_rect.as_tuple())
        try:
            screen_x, screen_y = W.get_cursor_pos()
        except OSError:
            screen_x, screen_y = 0, 0
        choice = ContextMenu([
            ("open", self.tr("menu_open"), True),
            ("send_back", self.tr("menu_send_back"), True),
            ("delete", self.tr("menu_delete"), True),
            ("shell", self.tr("menu_shell"), True),
        ]).show_at(screen_x, screen_y)
        if choice == "open":
            self.open_item(index)
        elif choice == "send_back":
            self.send_item_back(index)
        elif choice == "delete":
            self.delete_item(index)
        elif choice == "shell":
            self.show_item_shell_menu(index)

    def open_item(self, index: int) -> None:
        """用系统默认程序打开容器里的一项。"""
        items = self.container_view.items
        if 0 <= index < len(items):
            W.shell_open(items[index].path)

    def send_item_back(self, index: int) -> None:
        """把该图标移回桌面并清掉映射记录。"""
        items = self.container_view.items
        if not (0 <= index < len(items)):
            return
        item = items[index]
        self.container_view.set_selected(index)
        try:
            result = self.organizer.restore_paths([item.path])
        except OSError:
            self.show_notice(self.tr("op_failed_retry"))
            return
        if result.failed:
            self.show_notice(self.tr("op_failed_retry"))
            return
        self.show_notice(self.tr("restored_one", name=item.display_name))
        self._refresh_container()

    def delete_item(self, index: int) -> None:
        """把容器里的一项删到回收站，并同步卡片与映射记录。"""
        items = self.container_view.items
        if not (0 <= index < len(items)):
            return
        item = items[index]
        try:
            result = self.organizer.delete_paths([item.path])
        except OSError:
            self._log_exception(HitTarget.NONE)
            self.show_notice(self.tr("op_failed_retry"))
            return
        if result.deleted <= 0:
            for line in result.failed:
                Organizer._log_event(f"FAIL delete-item {line}")
            self.show_notice(self.tr("delete_failed"))
            self._refresh_container()
            return
        self.show_notice(self.tr("deleted_one", name=item.display_name))
        self._refresh_container()

    def delete_selected_item(self) -> None:
        """按 Delete 删除容器里选中的那一项（没有选中就什么都不做）。"""
        if not self.layout.container_open:
            return
        index = self.container_view.selected_index
        if index is None:
            return
        self.delete_item(index)

    def show_item_shell_menu(self, index: int) -> None:
        """弹出 Windows 原生右键菜单（打开方式、复制、属性、压缩……）。"""
        items = self.container_view.items
        if not (0 <= index < len(items)):
            return
        item = items[index]
        self.container_view.set_selected(index)
        self.invalidate(self.layout.container_rect.as_tuple())
        try:
            screen_x, screen_y = W.get_cursor_pos()
        except OSError:
            return
        try:
            shell_menu.show_shell_menu(str(item.path), screen_x, screen_y)
        except Exception:  # noqa: BLE001 - 系统菜单异常不得终止消息循环
            self._log_exception(HitTarget.NONE)
            self.show_notice(self.tr("op_failed_log"))
        self._sync_after_shell_command()

    def _sync_after_shell_command(self) -> None:
        """系统菜单可能改名/移动/删除文件：刷新卡片并清掉失效的映射记录。"""
        if not self.layout.container_open:
            return
        before = [item.path for item in self.container_view.items]
        self.container_view.refresh(self.layout)
        missing = [path for path in before if not path.exists()]
        if missing:
            try:
                self.organizer.forget_moved_out(missing)
            except OSError:
                pass
        self._apply_container_order()
        self.invalidate(self.layout.container_rect.as_tuple())

    def _refresh_container(self) -> None:
        """容器打开时刷新列表、按保存的顺序重排并重绘。"""
        if not self.layout.container_open:
            return
        self.container_view.refresh(self.layout)
        self._apply_container_order()
        self.invalidate(self.layout.container_rect.as_tuple())

    def request_add_category(self) -> None:
        """弹输入框新增分类卡片；校验重名与非法字符。"""
        if len(self.categories) >= config.CATEGORY_MAX_COUNT:
            self.show_notice(self.tr("max_categories", n=config.CATEGORY_MAX_COUNT))
            return
        name = ask_text(
            self.hwnd,
            self.tr("new_category_title"),
            self.tr("new_category_prompt"),
            "",
            config.CATEGORY_NAME_MAX_LEN,
            lambda text: config.category_name_error(text, self.categories),
        )
        if name is None:
            return
        self.apply_categories(self.categories + [config.clean_category_name(name)])
        self.show_notice(self.tr(
            "category_added", cat=i18n.display_category(self.categories[-1], self.lang),
        ))

    def request_remove_category(self, category: str) -> None:
        """确认后删除分类卡片，并把其中文件全部移回桌面。"""
        if len(self.categories) <= config.CATEGORY_MIN_COUNT:
            self.show_notice(self.tr("min_categories", n=config.CATEGORY_MIN_COUNT))
            return
        answer = W.message_box_ex(
            self.tr("delete_confirm", cat=i18n.display_category(category, self.lang)),
            config.APP_NAME, T.MB_YESNO | T.MB_ICONWARNING, self.hwnd,
        )
        if answer != T.IDYES:
            return
        try:
            result = self.organizer.restore_category(category)
        except OSError:
            self.show_notice(self.tr("delete_failed"))
            return
        if result.failed:
            self.show_notice(self.tr("delete_partial", n=len(result.failed)))
            return
        remaining = [item for item in self.categories if item != category]
        self.apply_categories(remaining)
        self.organized = self.organizer.manifest_store.load().organized
        message = self.tr("deleted", cat=i18n.display_category(category, self.lang))
        if result.moved:
            message += self.tr("deleted_moved_suffix", n=result.moved)
        self.show_notice(message)

    def apply_categories(self, categories: list[str]) -> None:
        """应用新的分类列表：更新组织器、布局、活动标签并持久化。"""
        normalized = config.normalize_categories(categories)
        if len(categories) >= config.CATEGORY_MIN_COUNT and len(normalized) != len(categories):
            # normalize 会在少于下限时整体回退，这里只接受长度一致的合法结果。
            self.show_notice(self.tr("category_invalid"))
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
            message = (
                self.tr("organized", n=result.moved) if result.moved
                else self.tr("already_clean")
            )
        else:
            result = self.organizer.restore()
            message = (
                self.tr("restored", n=result.moved) if result.moved
                else self.tr("nothing_to_restore")
            )
        if result.failed:
            message += self.tr("skipped_suffix", n=len(result.failed))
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

    # ---------- 容器内图标拖拽 ----------
    def _inside_client(self, x: int, y: int) -> bool:
        """判断客户端坐标是否仍落在面板窗口内。"""
        return 0 <= x < self.w and 0 <= y < self.h

    def _inside_client_with_margin(self, x: int, y: int) -> bool:
        """判断坐标是否仍算「在面板内」；留出边距吸收手抖式的轻微溢出。"""
        margin = self.s(6)
        return -margin <= x < self.w + margin and -margin <= y < self.h + margin

    def _on_item_drag_move(self, x: int, y: int) -> None:
        """按住图标移动：窗口内＝排序（显示插入线），拖出窗口＝交给系统拖放。"""
        if self._item_drag_mode == "pending":
            dx = abs(x - self._press_point[0])
            dy = abs(y - self._press_point[1])
            if max(dx, dy) < self.s(4):
                return
            if not self._inside_client_with_margin(x, y):
                index = self._press_item
                self._item_drag_mode = ""
                self._press_item = -1
                self.container_view.drop_slot = None
                if self.hwnd:
                    W.ReleaseCapture()
                self._start_drag_out(index)
                return
            self._item_drag_mode = "reorder"
            self.container_view.drop_slot = self.container_view.slot_at(x, y, self.layout)
            self.invalidate(self.layout.container_rect.as_tuple())
            return
        slot = self.container_view.slot_at(x, y, self.layout)
        if slot != self.container_view.drop_slot:
            self.container_view.drop_slot = slot
            self.invalidate(self.layout.container_rect.as_tuple())

    def _start_drag_out(self, index: int) -> None:
        """把第 index 个图标交给系统拖放：拖到桌面或资源管理器即被搬走。"""
        items = self.container_view.items
        if not (0 <= index < len(items)):
            return
        item = items[index]
        effect = dragsource.DROPEFFECT_NONE
        try:
            effect = dragsource.do_drag_drop(int(self.hwnd or 0), [str(item.path)])
        except OSError:
            self._log_exception(HitTarget.NONE)
        self._after_drag_out(item, effect)

    def _after_drag_out(self, item, effect: int) -> None:
        """拖放结束：文件真被搬走就清掉映射记录并刷新容器。"""
        if item.path.exists():
            if self.layout.container_open:
                self.invalidate(self.layout.container_rect.as_tuple())
            return
        try:
            self.organizer.forget_moved_out([item.path])
        except OSError:
            self._log_exception(HitTarget.NONE)
        if self.layout.container_open:
            self.container_view.refresh(self.layout)
            self._apply_container_order()
            self.invalidate(self.layout.container_rect.as_tuple())
        self.show_notice(self.tr("drag_out_done", name=item.display_name))

    def _apply_container_order(self) -> None:
        """按设置里保存的顺序重排当前分类（新出现的文件追加在后）。"""
        category = self.container_view.category
        if not category:
            return
        self.container_view.apply_order(self.settings.icon_order.get(category, []))

    def _save_container_order(self) -> None:
        """把当前分类的图标顺序写入设置，下次打开保持一致。"""
        category = self.container_view.category
        if not category:
            return
        names = [item.name for item in self.container_view.items]
        if self.settings.icon_order.get(category) == names:
            return
        self.settings.icon_order[category] = names
        self.settings_store.save(self.settings)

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
        self._apply_container_order()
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
            self.show_notice(self.tr("public_disabled_notice"))
        elif W.is_user_admin():
            self.show_notice(self.tr("public_enabled_notice"))
        else:
            self.show_notice(self.tr("public_enabled_noadmin_notice"))

    def apply_language(self, code: str) -> None:
        """切换界面语言：立即刷新文案、日期行与分类容器标题并持久化。"""
        code = i18n.normalize_language(code)
        if code == self.lang:
            return
        self.lang = code
        self.settings.language = code
        self.container_view.language = code
        self.date_text = self._compose_date_text(datetime.date.today())
        self.save_position()
        self._apply_layout(
            self.layout.calendar_open, self.layout.container_open, self.layout.settings_open
        )
        self.show_notice(self.tr("lang_updated"))

    def toggle_startup(self) -> None:
        """切换开机启动：写/删 HKCU 的 Run 注册项，界面即时反映结果。"""
        enabled = not startup.is_enabled()
        ok = startup.set_enabled(enabled)
        if not ok:
            self.show_notice(self.tr("startup_failed_notice"))
        elif enabled:
            self.show_notice(self.tr("startup_on_notice"))
        else:
            self.show_notice(self.tr("startup_off_notice"))
        self.invalidate(self.layout.settings_rect.as_tuple())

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
        self.show_notice(self.tr("icon_size_updated"))

    def reset_window_size(self) -> None:
        """把窗口宽度与内容区高度恢复为出厂默认值。"""
        self.settings.panel_width = config.PANEL_WIDTH_DEFAULT
        self.settings.bottom_height = config.BOTTOM_HEIGHT_DEFAULT
        self._apply_layout(
            self.layout.calendar_open, self.layout.container_open, self.layout.settings_open
        )
        self.save_position()
        self.show_notice(self.tr("window_size_reset"))

    def request_uninstall(self) -> None:
        """确认并启动系统卸载程序；未安装时引导使用系统「应用」列表。"""
        uninstaller = find_uninstaller()
        if uninstaller is None:
            answer = W.message_box_ex(
                self.tr("uninstall_not_installed"),
                self.tr("app_title"), T.MB_YESNO | T.MB_ICONQUESTION, self.hwnd,
            )
            if answer == T.IDYES:
                W.shell_execute("ms-settings:appsfeatures", "open")
            return
        if self.organized:
            answer = W.message_box_ex(
                self.tr("uninstall_organized"),
                self.tr("app_title"), T.MB_YESNOCANCEL | T.MB_ICONQUESTION, self.hwnd,
            )
            if answer == T.IDCANCEL:
                return
            if answer == T.IDYES:
                self._handle_organize_or_restore(HitTarget.RESTORE)
        answer = W.message_box_ex(
            self.tr(
                "uninstall_confirm",
                app=self.tr("app_title"),
                dir=config.get_app_data_dir(),
            ),
            self.tr("app_title"), T.MB_YESNO | T.MB_ICONWARNING, self.hwnd,
        )
        if answer != T.IDYES:
            return
        self.save_position()
        try:
            launched = launch_uninstaller(uninstaller)
        except Exception as exc:  # noqa: BLE001 - 任何异常都要提示用户
            Organizer._log_event(f"UI FAIL UNINSTALL: {exc!r}")
            launched = False
        if not launched:
            self.show_notice(self.tr("uninstall_launch_failed"))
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
            self.show_notice(self.tr("drop_failed"))
            return DROPEFFECT_NONE
        if result.moved:
            self.organized = self.organizer.manifest_store.load().organized
            self.invalidate(self.layout.action_row_rect.as_tuple())
            if self.layout.container_open:
                self.container_view.refresh(self.layout)
                self._apply_container_order()
                self.invalidate(self.layout.container_rect.as_tuple())
            suffix = self.tr("skipped_suffix", n=len(result.failed)) if result.failed else ""
            self.show_notice(self.tr(
                "drop_done",
                cat=i18n.display_category(category, self.lang),
                n=result.moved,
                suffix=suffix,
            ))
            return DROPEFFECT_MOVE
        if result.failed:
            self.show_notice(self.tr("drop_failed_count", n=len(result.failed)))
        else:
            self.show_notice(self.tr("already_in_category"))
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
        if self.key_hook is not None:
            self.key_hook.uninstall()
            self.key_hook = None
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
        """静置超过时限后把面板沉回普通窗口之下，避免遮挡其他软件。

        面板的正确位置是「桌面窗口正上方」：全屏程序退出、桌面重排之后，这个位置
        可能被外壳打乱（表现为面板突然消失、过几秒才自己冒出来），因此每次定时器
        都顺手校一次，一秒内回到该在的地方。
        """
        if not self.hwnd:
            return
        foreground = W.get_foreground_window()
        if foreground != self._last_foreground:
            # 前台变了（例如 Win+D 回到桌面、全屏程序退出），分层窗口的旧画面
            # 可能已经被系统丢掉，立刻重画一次，否则会空白几秒才自己出来。
            self._last_foreground = foreground
            self.invalidate()
        if self.always_on_top:
            return
        if self.resizing or self.dragging:
            return
        if self._z_at_bottom:
            if not W.window_below_is_desktop(self.hwnd):
                W.set_window_above_desktop(self.hwnd)
                self.invalidate()
            # 被全屏程序覆盖过之后，分层窗口的旧画面可能已经是空白，定期重画一次。
            if time.monotonic() - self._last_repaint >= config.ZORDER_REPAINT_SECONDS:
                self._last_repaint = time.monotonic()
                self.invalidate()
            return
        if time.monotonic() < self._raise_until:
            return
        W.set_window_above_desktop(self.hwnd)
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
        if self.delete_msg and msg == self.delete_msg:
            # 全局钩子转发来的 Delete 键：在这里做真正的删除动作。
            self.delete_selected_item()
            return 0
        if self.update_msg and msg == self.update_msg:
            self._on_update_message()
            return 0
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