# -*- coding: utf-8 -*-
"""布局命中测试、四态尺寸、互斥与 DPI 缩放单测。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from desktop_organizer_lite import config  # noqa: E402
from desktop_organizer_lite.ui.layout import (  # noqa: E402
    ICON_SIZE_TARGETS, LANGUAGE_TARGETS, HitTarget, Layout,
)


class TestLayout(unittest.TestCase):
    """Layout 几何与命中测试。"""

    def test_window_sizes(self) -> None:
        """展开 260×210（容器紧贴标签、动作行在最底），折叠 260×40，按 DPI 缩放。"""
        self.assertEqual(Layout(96, True, False).window_size(), (260, 210))
        self.assertEqual(Layout(96, False, False).window_size(), (260, 40))
        self.assertEqual(Layout(96, True, True).window_size(), (260, 410))
        self.assertEqual(Layout(96, True, False, True).window_size(), (260, 410))
        self.assertEqual(Layout(192, True, False).window_size(), (520, 420))
        self.assertEqual(Layout(192, False, False).window_size(), (520, 80))
        self.assertEqual(Layout(192, True, True).window_size(), (520, 820))
        self.assertEqual(Layout(192, True, False, True).window_size(), (520, 820))
        self.assertEqual(Layout(144, True, False, True).window_size(), (390, 615))

    def test_mutual_exclusion(self) -> None:
        """日历与分类容器不可同时为真，折叠态二者均不可用。"""
        both = Layout(96, True, True, True)
        self.assertFalse(both.calendar_open)
        self.assertFalse(both.container_open)
        self.assertEqual(both.window_size(), (260, 210))
        collapsed = Layout(96, False, True, True)
        self.assertFalse(collapsed.calendar_open)
        self.assertFalse(collapsed.container_open)
        container = Layout(96, True, False, True)
        self.assertFalse(container.calendar_open)
        self.assertTrue(container.container_open)

    def test_action_row_buttons(self) -> None:
        """动作行在最底部（整理/还原 + 计算器），设置在标题栏（≡）。"""
        layout = Layout(96, True, False)
        width, height = layout.window_size()
        self.assertEqual(layout.action_row_rect.h, 26)
        for rect in (layout.organize_rect, layout.calc_rect):
            self.assertEqual(rect.h, 26)
        # 动作行贴着窗口底部，提示行在其上方。
        self.assertEqual(layout.action_row_rect.y + layout.action_row_rect.h, height - 6)
        self.assertLess(layout.notice_rect.y, layout.action_row_rect.y)
        # 设置入口在标题栏，与折叠/关闭同一行，宽度 24。
        self.assertEqual(layout.settings_button_rect.h, 24)
        self.assertEqual(layout.settings_button_rect.w, 24)
        self.assertEqual(
            layout.settings_button_rect.y + layout.settings_button_rect.h,
            layout.collapse_rect.y + layout.collapse_rect.h,
        )
        self.assertEqual(
            layout.settings_button_rect.x, layout.collapse_rect.x - layout.scale(28)
        )
        # 内容区紧贴标签行：容器顶部只比标签底部低 8px。
        container = Layout(96, True, False, True)
        tag_bottom = container.tag_row_rect.y + container.tag_row_rect.h
        self.assertEqual(container.container_rect.y - tag_bottom, 8)
        self.assertFalse(hasattr(layout, "auto_rect"))
        self.assertNotIn(HitTarget.ORGANIZE + 2, list(HitTarget))
        for rect, target in layout.hit_boxes:
            self.assertNotEqual(target, 14)

    def test_resize_grip(self) -> None:
        """右下角缩放手柄在展开/折叠态均存在且始终位于窗口内。"""
        for expanded in (True, False):
            layout = Layout(96, expanded)
            grip = layout.grip_rect
            width, height = layout.window_size()
            self.assertEqual(grip.w, 16)
            self.assertEqual(grip.x + grip.w, width)
            self.assertEqual(grip.y + grip.h, height)
            self.assertEqual(
                layout.hit_test(grip.x + 2, grip.y + 2), HitTarget.RESIZE,
            )
        self.assertEqual(Layout(192, True).grip_rect.w, 32)

    def test_resizable_width_and_bottom_height(self) -> None:
        """宽度与内容区高度可调，窗口尺寸随设置变化并影响网格列数/行数。"""
        narrow = Layout(96, True, False, True, False, width=220)
        wide = Layout(96, True, False, True, False, width=520)
        self.assertEqual(narrow.window_size()[0], 220)
        self.assertEqual(wide.window_size()[0], 520)
        self.assertGreater(wide.container_cols, narrow.container_cols)
        tall = Layout(96, True, False, True, False, bottom_height=420)
        short = Layout(96, True, False, True, False, bottom_height=140)
        self.assertGreater(tall.window_size()[1], short.window_size()[1])
        self.assertGreater(tall.container_rows, short.container_rows)
        # 越界值被夹取到合法区间
        clamped_low = Layout(96, True, False, False, False, width=10, bottom_height=10)
        self.assertEqual(clamped_low.width_px, config.PANEL_WIDTH_MIN)
        self.assertEqual(clamped_low.bottom_px, config.BOTTOM_HEIGHT_MIN)
        clamped_high = Layout(96, True, False, False, False, width=9999, bottom_height=9999)
        self.assertEqual(clamped_high.width_px, config.PANEL_WIDTH_MAX)
        self.assertEqual(clamped_high.bottom_px, config.BOTTOM_HEIGHT_MAX)
        self.assertEqual(clamped_high.window_size()[0], config.PANEL_WIDTH_MAX)

    def test_icon_size_drives_grid(self) -> None:
        """图标尺寸档位改变单元尺寸与每屏可见数量，且默认保持 4 列 3 行。"""
        default = Layout(96, True, False, True)
        self.assertEqual(default.container_cols, 4)
        self.assertEqual(default.container_rows, 3)
        self.assertEqual(default.container_cell_w, 60)
        self.assertEqual(default.container_cell_h, 54)
        small = Layout(96, True, False, True, False, icon_size=18)
        large = Layout(96, True, False, True, False, icon_size=38)
        self.assertLess(small.container_cell_w, large.container_cell_w)
        self.assertGreaterEqual(small.container_cols * small.container_rows,
                               large.container_cols * large.container_rows)
        self.assertEqual(small.container_rect.y, 152)

    def test_settings_panel(self) -> None:
        """设置面板：四档图标按钮、恢复尺寸与卸载入口命中准确。"""
        layout = Layout(96, True, False, False, True)
        self.assertTrue(layout.settings_open)
        self.assertFalse(layout.calendar_open)
        self.assertFalse(layout.container_open)
        # 设置面板内容变多（语言、还原、公共桌面、开机启动），打开时内容区至少 404
        self.assertEqual(layout.window_size(), (260, 614))
        self.assertEqual(len(layout.setting_chip_rects), 4)
        for rect, target in zip(layout.setting_chip_rects, ICON_SIZE_TARGETS):
            self.assertEqual(layout.hit_test(rect.x + rect.w // 2, rect.y + rect.h // 2), target)
        for rect, target in (
            (layout.restore_rect, HitTarget.RESTORE),
            (layout.reset_size_rect, HitTarget.RESET_SIZE),
            (layout.public_toggle_rect, HitTarget.PUBLIC_DESKTOP),
            (layout.startup_toggle_rect, HitTarget.STARTUP),
            (layout.uninstall_rect, HitTarget.UNINSTALL),
        ):
            self.assertEqual(layout.hit_test(rect.x + rect.w // 2, rect.y + rect.h // 2), target)
        self.assertEqual(len(layout.language_chip_rects), 4)
        for rect, target in zip(layout.language_chip_rects, LANGUAGE_TARGETS):
            self.assertEqual(layout.hit_test(rect.x + rect.w // 2, rect.y + rect.h // 2), target)
        self.assertTrue(layout.intersects("settings", (0, 240, 260, 440)))
        self.assertFalse(layout.intersects("container", (0, 240, 260, 440)))
        # 三个下方面板互斥
        triple = Layout(96, True, True, True, True)
        self.assertFalse(triple.calendar_open or triple.container_open or triple.settings_open)
        self.assertEqual(triple.window_size(), (260, 210))

    def test_expanded_hit_targets(self) -> None:
        """展开态各按钮命中准确，按钮优先于拖拽区。"""
        layout = Layout(96, True, False)
        for rect, expected in layout.hit_boxes:
            center = (rect.x + rect.w // 2, rect.y + rect.h // 2)
            self.assertEqual(layout.hit_test(*center), expected, f"目标 {expected} @ {center}")
        self.assertEqual(layout.hit_test(130, 60), HitTarget.TITLE_BAR)
        self.assertEqual(layout.hit_test(5, 235), HitTarget.NONE)

    def test_collapsed_hit_targets(self) -> None:
        """折叠态仅显示时间、展开与关闭。"""
        layout = Layout(96, False, False)
        self.assertEqual(layout.hit_test(120, 20), HitTarget.TITLE_BAR)
        self.assertEqual(layout.hit_test(layout.collapse_rect.x + 10, 20), HitTarget.EXPAND)
        self.assertEqual(layout.hit_test(layout.close_rect.x + 10, 20), HitTarget.CLOSE)
        self.assertEqual(layout.hit_test(100, 100), HitTarget.NONE)

    def test_calendar_state(self) -> None:
        """日历展开后翻月按钮命中且尺寸增大。"""
        layout = Layout(96, True, True)
        self.assertEqual(layout.hit_test(layout.cal_prev_rect.x + 10, layout.cal_prev_rect.y + 10), HitTarget.CAL_PREV)
        self.assertEqual(layout.hit_test(layout.cal_next_rect.x + 10, layout.cal_next_rect.y + 10), HitTarget.CAL_NEXT)
        self.assertEqual(layout.hit_test(layout.cal_today_rect.x + 10, layout.cal_today_rect.y + 10), HitTarget.CAL_TODAY)
        self.assertEqual(layout.hit_test(130, 300), HitTarget.NONE)

    def test_intersects(self) -> None:
        """局部重绘裁剪区求交正确。"""
        layout = Layout(96, True, False)
        time_rect = layout.time_rect.as_tuple()
        self.assertTrue(layout.intersects("time", time_rect))
        self.assertFalse(layout.intersects("date", time_rect))
        self.assertFalse(layout.intersects("calendar", (0, 0, 260, 440)))
        self.assertFalse(layout.intersects("container", (0, 0, 260, 440)))
        cal_layout = Layout(96, True, True)
        self.assertTrue(cal_layout.intersects("calendar", (0, 240, 260, 440)))
        self.assertFalse(cal_layout.intersects("container", (0, 240, 260, 440)))
        cont_layout = Layout(96, True, False, True)
        self.assertTrue(cont_layout.intersects("container", (0, 240, 260, 440)))
        self.assertFalse(cont_layout.intersects("calendar", (0, 240, 260, 440)))

    def test_dpi_scaling(self) -> None:
        """100%/150%/200% DPI 下所有矩形按比例缩放且互不越界。"""
        for dpi in (96, 144, 192):
            for expanded in (True, False):
                for calendar_open, container_open in (
                    (False, False), (True, False), (False, True),
                ):
                    if not expanded and (calendar_open or container_open):
                        continue
                    layout = Layout(dpi, expanded, calendar_open, container_open)
                    width, height = layout.window_size()
                    for rect, _ in layout.hit_boxes:
                        self.assertGreaterEqual(rect.x, 0)
                        self.assertGreaterEqual(rect.y, 0)
                        self.assertLessEqual(rect.x + rect.w, width)
                        self.assertLessEqual(rect.y + rect.h, height)
                    for rect in (
                        layout.container_rect,
                        layout.calendar_rect,
                        layout.organize_rect,
                        layout.calc_rect,
                        layout.notice_rect,
                    ):
                        self.assertGreaterEqual(rect.x, 0)
                        self.assertGreaterEqual(rect.y, 0)
                        self.assertLessEqual(rect.x + rect.w, width)
                        self.assertLessEqual(rect.y + rect.h, height)
        self.assertEqual(Layout(192, True, True).scale(8), 16)


if __name__ == "__main__":
    unittest.main()
