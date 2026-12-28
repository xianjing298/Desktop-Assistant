# -*- coding: utf-8 -*-
"""悬浮面板分类容器、互斥、刷新与定时器状态机单测（mock Win32）。"""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from desktop_organizer_lite import config  # noqa: E402
from desktop_organizer_lite.core.classifier import Classifier  # noqa: E402
from desktop_organizer_lite.core.manifest import ManifestStore  # noqa: E402
from desktop_organizer_lite.core.organizer import Organizer  # noqa: E402
from desktop_organizer_lite.core.settings import Settings, SettingsStore  # noqa: E402
from desktop_organizer_lite.ui.icon_cache import IconCache  # noqa: E402
from desktop_organizer_lite.ui.layout import HitTarget  # noqa: E402
from desktop_organizer_lite.ui.panel import TAG_TO_CATEGORY, FloatingPanel  # noqa: E402
from desktop_organizer_lite.win32 import api as W  # noqa: E402


class TestPanelInteraction(unittest.TestCase):
    """面板交互状态机（无真实桌面文件变更）。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.desktop = root / "Desktop"
        self.desktop.mkdir()
        self.cat_root = self.desktop / config.CATEGORY_ROOT_NAME
        self.manifest = ManifestStore(root / "manifest.json")
        self.organizer = Organizer(
            self.desktop, self.cat_root, self.manifest,
            Classifier(self.desktop / config.APP_SHORTCUT_NAME), dynamic_desktop=False,
        )
        self.organizer.ensure_category_dirs()
        self.settings_path = root / "settings.json"
        self.settings_store = SettingsStore(self.settings_path)
        patches = [
            mock.patch.object(FloatingPanel, "register", lambda self: None),
            mock.patch.object(W, "get_work_area", return_value=(0, 0, 1920, 1080)),
            mock.patch.object(W, "register_window_message", return_value=0xC001),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.panel = FloatingPanel(
            self.organizer, self.settings_store, SettingsStore(self.settings_path).load()
        )

    def tearDown(self) -> None:
        self.panel.icon_cache.clear()
        self.tmp.cleanup()

    def _click_target(self, target: HitTarget) -> None:
        """模拟一次完整按下/释放以触发命中按钮动作。"""
        rect = next(rect for rect, candidate in self.panel.layout.hit_boxes if candidate == target)
        x, y = rect.x + rect.w // 2, rect.y + rect.h // 2
        self.panel.on_lbutton_down(x, y)
        self.panel.on_lbutton_up(x, y)

    def test_start_registers_only_clock_timer(self) -> None:
        """启动时仅注册时钟定时器，无自动整理定时器。"""
        with mock.patch.object(FloatingPanel, "create", lambda self: setattr(self, "hwnd", 1)), \
             mock.patch.object(W, "GetDpiForWindow", return_value=96), \
             mock.patch.object(W, "SetWindowPos"), \
             mock.patch.object(W, "InvalidateRect"), \
             mock.patch.object(W, "set_window_topmost") as topmost, \
             mock.patch.object(W, "set_window_above_desktop") as bottom, \
             mock.patch.object(W, "SetTimer") as set_timer:
            self.panel.start()
        self.assertEqual(self.panel._timers, {config.CLOCK_TIMER_ID})
        set_timer.assert_called_once()
        timer_id = set_timer.call_args.args[1]
        timer_ms = set_timer.call_args.args[2]
        self.assertEqual(int(getattr(timer_id, "value", timer_id)), config.CLOCK_TIMER_ID)
        self.assertEqual(int(getattr(timer_ms, "value", timer_ms)), config.CLOCK_TIMER_MS)
        topmost.assert_not_called()
        bottom.assert_called_once()
        self.panel.on_timer(999)
        self.assertEqual(self.panel._timers, {config.CLOCK_TIMER_ID})

    def test_tag_click_opens_container_without_explorer(self) -> None:
        """点击分类标签直接打开/切换容器，重复点击保持打开，绝不打开 Explorer。"""
        self.assertEqual(self.panel.active_tag, "")
        self.assertFalse(self.panel.layout.container_open)
        self.assertEqual(self.panel.layout.window_size(), (260, 240))
        with mock.patch.object(W, "shell_open") as shell_open:
            for target, category in TAG_TO_CATEGORY.items():
                self._click_target(target)
                self.assertEqual(self.panel.active_tag, category)
                self.assertTrue(self.panel.layout.container_open)
                self.assertEqual(self.panel.container_view.category, category)
                # 再次点击同一标签：保持展开，不再收起。
                self._click_target(target)
                self.assertEqual(self.panel.active_tag, category)
                self.assertTrue(self.panel.layout.container_open)
                self.assertEqual(self.panel.container_view.category, category)
            shell_open.assert_not_called()

    def test_tag_click_switches_between_categories(self) -> None:
        """已展开某分类时点其它标签，直接切换到新分类并强制重绘。"""
        self.panel.open_category("程序")
        self.assertEqual(self.panel.container_view.category, "程序")
        with mock.patch.object(self.panel, "invalidate") as invalidate:
            self._click_target(HitTarget.TAG_IMAGE)
        self.assertEqual(self.panel.active_tag, "图片")
        self.assertEqual(self.panel.container_view.category, "图片")
        self.assertTrue(self.panel.layout.container_open)
        invalidate.assert_called()

    def test_double_click_item_opens_path_and_keeps_container(self) -> None:
        """双击容器项打开完整路径且容器保持展开；双击标签本身无动作。"""
        image = self.cat_root / "图片" / "风景.jpg"
        image.write_text("x", encoding="utf-8")
        self.panel.open_category("图片")
        rect = self.panel.layout.container_rect
        x, y = rect.x + 38, rect.y + 22 + 27
        self.assertEqual(self.panel.container_view.hit_index(x, y, self.panel.layout), 0)
        with mock.patch.object(W, "shell_open") as shell_open:
            self.panel.on_lbutton_dblclk(x, y)
            shell_open.assert_called_once_with(image)
        self.assertTrue(self.panel.layout.container_open)
        tag_rect = self.panel.layout.tag_rects[1]
        with mock.patch.object(W, "shell_open") as shell_open:
            self.panel.on_lbutton_dblclk(tag_rect.x + 10, tag_rect.y + 10)
            shell_open.assert_not_called()

    def test_calendar_and_container_mutually_exclusive(self) -> None:
        """日历与容器互斥，切换时清理分类高亮与视图状态。"""
        (self.cat_root / "图片" / "a.png").write_text("x", encoding="utf-8")
        self.panel.open_category("图片")
        self.assertEqual(len(self.panel.container_view.items), 1)
        self._click_target(HitTarget.DATE_ROW)
        self.assertTrue(self.panel.layout.calendar_open)
        self.assertFalse(self.panel.layout.container_open)
        self.assertEqual(self.panel.active_tag, "")
        self.assertEqual(self.panel.container_view.items, [])
        self.assertEqual(self.panel.layout.window_size(), (260, 440))
        self.panel.open_category("程序")
        self.assertFalse(self.panel.layout.calendar_open)
        self.assertTrue(self.panel.layout.container_open)
        self.assertEqual(self.panel.active_tag, "程序")

    def test_organize_and_restore_refresh_container(self) -> None:
        """整理与还原后，展开态容器与磁盘内容保持一致。"""
        (self.desktop / "photo.png").write_text("x", encoding="utf-8")
        (self.desktop / "readme.txt").write_text("x", encoding="utf-8")
        self.panel.open_category("图片")
        self.assertEqual(self.panel.container_view.items, [])
        self._click_target(HitTarget.ORGANIZE)
        self.assertEqual([i.name for i in self.panel.container_view.items], ["photo.png"])
        self.panel.active_tag = "文档"
        self.panel.container_view.open("文档", self.panel.layout)
        self.assertEqual([i.name for i in self.panel.container_view.items], ["readme.txt"])
        self.assertTrue(self.panel.organized)
        # 主页按钮固定执行整理；还原入口已移到设置页（HitTarget.RESTORE）。
        self._click_target(HitTarget.ORGANIZE)
        self.assertTrue(self.panel.organized)
        self.panel.toggle_settings()
        self._click_target(HitTarget.RESTORE)
        self.assertFalse(self.panel.organized)
        self.assertEqual(self.panel.container_view.items, [])
        self.assertEqual(self.panel.container_view.max_scroll_row(self.panel.layout), 0)

    def test_activate_message_refreshes_container(self) -> None:
        """单实例唤醒且容器展开时重新扫描当前分类。"""
        self.panel.open_category("图片")
        with mock.patch.object(W, "set_window_topmost"), \
             mock.patch.object(W, "ShowWindow"):
            self.panel.on_message(self.panel.activate_msg, 0, 0)
        self.assertEqual(self.panel.container_view.items, [])
        (self.cat_root / "图片" / "new.png").write_text("x", encoding="utf-8")
        with mock.patch.object(W, "set_window_topmost"), \
             mock.patch.object(W, "ShowWindow"):
            self.panel.on_message(self.panel.activate_msg, 0, 0)
        self.assertEqual([i.name for i in self.panel.container_view.items], ["new.png"])

    def test_panel_starts_at_bottom_and_raises_on_click(self) -> None:
        """默认沉到普通窗口之下；点击面板后浮到最上层。"""
        panel = self.panel
        panel.hwnd = 1
        panel._z_at_bottom = True
        with mock.patch.object(W, "set_window_top") as top, \
             mock.patch.object(W, "set_window_bottom") as bottom:
            panel.on_lbutton_down(*self._center(HitTarget.TITLE_BAR))
            top.assert_called_once()
            self.assertFalse(panel._z_at_bottom)
            self.assertGreater(panel._raise_until, 0.0)
            panel.on_lbutton_up(*self._center(HitTarget.TITLE_BAR))
            # 浮起时限内不会被下沉。
            panel._settle_z_order()
            bottom.assert_not_called()

    def test_settle_z_order_sinks_after_idle(self) -> None:
        """静置超过时限后贴回桌面正上方；位置没问题时不重复调用。"""
        panel = self.panel
        panel.hwnd = 1
        panel._z_at_bottom = False
        panel._raise_until = 0.0
        with mock.patch.object(W, "set_window_above_desktop") as bottom, \
             mock.patch.object(W, "window_below_is_desktop", return_value=True):
            panel._settle_z_order()
            bottom.assert_called_once()
            self.assertTrue(panel._z_at_bottom)
            # 位置仍然正确时不重复调用。
            panel._settle_z_order()
            bottom.assert_called_once()

    def test_settle_z_order_repairs_drift(self) -> None:
        """位置被外壳打乱（下方不再是桌面窗口）时，一秒内自动复位。"""
        panel = self.panel
        panel.hwnd = 1
        panel._z_at_bottom = True
        with mock.patch.object(W, "set_window_above_desktop") as bottom, \
             mock.patch.object(W, "window_below_is_desktop", return_value=False):
            panel._settle_z_order()
        bottom.assert_called_once()
        self.assertTrue(panel._z_at_bottom)

    def test_settle_z_order_repaints_on_foreground_change(self) -> None:
        """前台窗口换了（切回桌面、全屏程序退出）就立刻重画，不用等定时兜底。"""
        panel = self.panel
        panel.hwnd = 1
        panel._z_at_bottom = True
        panel._last_foreground = 0
        panel._last_repaint = time.monotonic()
        with mock.patch.object(W, "window_below_is_desktop", return_value=True), \
             mock.patch.object(W, "get_foreground_window", return_value=4242), \
             mock.patch.object(panel, "invalidate") as repaint:
            panel._settle_z_order()
            repaint.assert_called_once()
            self.assertEqual(panel._last_foreground, 4242)
            repaint.reset_mock()
            panel._settle_z_order()  # 前台没变，不再重画
            repaint.assert_not_called()

    def test_settle_z_order_repaints_periodically(self) -> None:
        """贴底时定期重绘面板，避免被全屏程序覆盖后留下空白画面。"""
        panel = self.panel
        panel.hwnd = 1
        panel._z_at_bottom = True
        panel._last_repaint = 1000.0
        panel._last_foreground = 77
        with mock.patch.object(W, "window_below_is_desktop", return_value=True), \
             mock.patch.object(W, "get_foreground_window", return_value=77), \
             mock.patch.object(panel, "invalidate") as repaint, \
             mock.patch("time.monotonic",
                        return_value=1000.0 + config.ZORDER_REPAINT_SECONDS + 0.1):
            panel._settle_z_order()
            repaint.assert_called_once()
            repaint.reset_mock()
        with mock.patch.object(W, "window_below_is_desktop", return_value=True), \
             mock.patch.object(W, "get_foreground_window", return_value=77), \
             mock.patch.object(panel, "invalidate") as repaint, \
             mock.patch("time.monotonic", return_value=1001.0):
            panel._settle_z_order()
            repaint.assert_not_called()

    def test_settle_z_order_skipped_when_pinned_topmost(self) -> None:
        """开启「始终置顶」时不参与沉底与复位。"""
        panel = self.panel
        panel.hwnd = 1
        panel.always_on_top = True
        panel._z_at_bottom = False
        with mock.patch.object(W, "set_window_above_desktop") as bottom:
            panel._settle_z_order()
        bottom.assert_not_called()

    def test_hover_extends_raise_window(self) -> None:
        """鼠标在面板上移动会延长浮起时限。"""
        self.panel._raise_until = 1005.0
        with mock.patch("time.monotonic", return_value=1000.0):
            self.panel._touch_raise()
            self.assertEqual(
                self.panel._raise_until, 1000.0 + config.ZORDER_FLOAT_SECONDS
            )
            self.panel._raise_until = 100.0  # 已过期则不再延长
            self.panel._touch_raise()
            self.assertEqual(self.panel._raise_until, 100.0)

    def _center(self, target: HitTarget) -> tuple[int, int]:
        """返回命中盒中心坐标。"""
        rect = next(rect for rect, candidate in self.panel.layout.hit_boxes if candidate == target)
        return rect.x + rect.w // 2, rect.y + rect.h // 2

    def test_work_area_clamp_on_expand(self) -> None:
        """容器展开后夹取位置，不遮挡任务栏、不越出屏幕。"""
        self.panel.x, self.panel.y = 1700, 900
        self.panel.open_category("图片")
        self.assertLessEqual(self.panel.x + self.panel.w, 1920)
        self.assertLessEqual(self.panel.y + self.panel.h, 1080)
        self.assertGreaterEqual(self.panel.x, 0)
        self.assertGreaterEqual(self.panel.y, 0)

    def test_collapse_closes_container_and_on_destroy_releases_icons(self) -> None:
        """折叠收起容器；销毁时释放全部 HICON 与 GDI 资源。"""
        fake_destroyed: list[int] = []
        self.panel.icon_cache = IconCache(
            max_size=256,
            provider=lambda path, use_attr: 5000 + len(fake_destroyed),
            destroyer=fake_destroyed.append,
        )
        self.panel.container_view.icon_cache = self.panel.icon_cache
        (self.cat_root / "图片" / "a.png").write_text("x", encoding="utf-8")
        self.panel.open_category("图片")
        self._click_target(HitTarget.COLLAPSE)
        self.assertFalse(self.panel.settings.expanded)
        self.assertFalse(self.panel.layout.container_open)
        self.assertEqual(self.panel.active_tag, "")
        self.assertEqual(self.panel.layout.window_size(), (260, 40))
        self.panel.settings.expanded = True
        self.panel.open_category("图片")
        self.assertGreater(len(self.panel.container_view.items), 0)
        # 惰性取图标：模拟一次可视格绘制时的图标提取。
        self.panel.icon_cache.get(self.panel.container_view.items[0])
        self.assertGreater(self.panel.icon_cache.total_handles(), 0)
        self.panel.on_destroy()
        self.assertEqual(self.panel.icon_cache.size(), 0)
        self.assertEqual(self.panel.icon_cache.total_handles(), 0)
        self.assertGreater(len(fake_destroyed), 0)
        self.assertNotIn("auto_" + "organize", self.settings_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
