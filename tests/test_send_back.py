# -*- coding: utf-8 -*-
"""v1.5.1 右键「发送回桌面」单测。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from desktop_organizer_lite import config  # noqa: E402
from desktop_organizer_lite.core import i18n  # noqa: E402
from desktop_organizer_lite.core.classifier import Classifier  # noqa: E402
from desktop_organizer_lite.core.manifest import Manifest, ManifestStore, MoveRecord  # noqa: E402
from desktop_organizer_lite.core.organizer import Organizer  # noqa: E402
from desktop_organizer_lite.core.settings import Settings, SettingsStore  # noqa: E402
from desktop_organizer_lite.ui import panel as panel_module  # noqa: E402
from desktop_organizer_lite.ui.panel import FloatingPanel  # noqa: E402
from desktop_organizer_lite.win32 import api as W  # noqa: E402
from desktop_organizer_lite.win32 import dragsource  # noqa: E402


def _base(test: unittest.TestCase) -> tuple[Organizer, Path, Path, ManifestStore]:
    """搭一个临时桌面 + 分类目录，返回 (organizer, desktop, cat_root, manifest)。"""
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    desktop = root / "Desktop"
    desktop.mkdir()
    cat_root = desktop / config.CATEGORY_ROOT_NAME
    manifest = ManifestStore(root / "manifest.json")
    organizer = Organizer(
        desktop, cat_root, manifest,
        Classifier(desktop / config.APP_SHORTCUT_NAME), dynamic_desktop=False,
    )
    organizer.ensure_category_dirs()
    return organizer, desktop, cat_root, manifest


class TestRestorePaths(unittest.TestCase):
    """只把指定的那几个文件移回桌面。"""

    def test_moves_only_given_file(self) -> None:
        """目标文件回到桌面，其它分类项原地不动，映射记录同步删除。"""
        organizer, desktop, cat_root, manifest = _base(self)
        for name in ("a.txt", "b.txt"):
            (cat_root / "程序" / name).write_text(name, encoding="utf-8")
        manifest.save(Manifest(organized=True, items=[
            MoveRecord("a.txt", "程序", "a.txt"),
            MoveRecord("b.txt", "程序", "b.txt"),
        ]))
        result = organizer.restore_paths([cat_root / "程序" / "a.txt"])
        self.assertEqual(result.moved, 1)
        self.assertEqual(result.failed, [])
        self.assertTrue((desktop / "a.txt").exists())
        self.assertFalse((cat_root / "程序" / "a.txt").exists())
        self.assertTrue((cat_root / "程序" / "b.txt").exists())
        self.assertEqual([record.stored_name for record in manifest.load().items], ["b.txt"])

    def test_public_origin_falls_back_to_user_desktop(self) -> None:
        """清单标记为公共桌面的项目，非管理员时退回用户桌面而不是失败。"""
        organizer, desktop, cat_root, manifest = _base(self)
        (cat_root / "程序" / "p.lnk").write_text("x", encoding="utf-8")
        manifest.save(Manifest(organized=True, items=[
            MoveRecord("p.lnk", "程序", "p.lnk", "public"),
        ]))
        organizer.public_desktop = desktop / "PublicDesktop"
        organizer.public_desktop.mkdir()
        with mock.patch.object(Organizer, "is_admin", return_value=False):
            result = organizer.restore_paths([cat_root / "程序" / "p.lnk"])
        self.assertEqual(result.moved, 1)
        self.assertEqual(result.failed, [])
        self.assertTrue((desktop / "p.lnk").exists())

    def test_missing_file_reports_failure(self) -> None:
        """源文件已不存在时只记失败，不写盘。"""
        organizer, _desktop, cat_root, manifest = _base(self)
        manifest.save(Manifest(organized=True, items=[MoveRecord("a.txt", "程序", "a.txt")]))
        result = organizer.restore_paths([cat_root / "程序" / "a.txt"])
        self.assertEqual(result.moved, 0)
        self.assertEqual(len(result.failed), 1)
        self.assertEqual(len(manifest.load().items), 1)


class TestPanelSendBack(unittest.TestCase):
    """右键图标弹出菜单并执行「发送回桌面」。"""

    def setUp(self) -> None:
        organizer, self.desktop, self.cat_root, self.manifest = _base(self)
        for name in ("a.txt", "b.txt", "c.txt"):
            (self.cat_root / "程序" / name).write_text(name, encoding="utf-8")
        self.manifest.save(Manifest(organized=True, items=[
            MoveRecord("b.txt", "程序", "b.txt"),
        ]))
        patches = [
            mock.patch.object(FloatingPanel, "register", lambda self: None),
            mock.patch.object(W, "get_work_area", return_value=(0, 0, 1920, 1080)),
            mock.patch.object(W, "register_window_message", return_value=0xC001),
            mock.patch.object(W, "get_cursor_pos", return_value=(500, 500)),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.panel = FloatingPanel(
            organizer, SettingsStore(Path(tempfile.mkdtemp()) / "settings.json"), Settings(),
        )
        self.panel.open_category("程序")

    def tearDown(self) -> None:
        self.panel.icon_cache.clear()

    def _center(self, index: int) -> tuple[int, int]:
        """第 index 个格子的中心坐标。"""
        layout = self.panel.layout
        row, col = divmod(index, max(1, layout.container_cols))
        grid_x, grid_y, pitch_x, pitch_y = self.panel.container_view.grid_geometry(layout)
        s = layout.scale
        return (
            grid_x + col * pitch_x + s(layout.container_cell_w) // 2,
            grid_y + row * pitch_y + s(layout.container_cell_h) // 2,
        )

    def test_menu_choice_sends_item_back(self) -> None:
        """选择「发送回桌面」后文件回到桌面、卡片里消失并给出提示。"""
        names = [item.name for item in self.panel.container_view.items]
        index = names.index("b.txt")
        with mock.patch.object(panel_module, "ContextMenu") as menu_class:
            menu_class.return_value.show_at.return_value = "send_back"
            self.panel.on_rbutton_up(*self._center(index))
        self.assertTrue((self.desktop / "b.txt").exists())
        self.assertFalse((self.cat_root / "程序" / "b.txt").exists())
        self.assertNotIn("b.txt", [item.name for item in self.panel.container_view.items])
        self.assertEqual(self.panel.notice_text, i18n.tr("restored_one", "zh", name="b.txt"))
        self.assertEqual(self.manifest.load().items, [])

    def test_menu_dismissed_changes_nothing(self) -> None:
        """菜单被关掉（未选任何项）时文件保持原样。"""
        names = [item.name for item in self.panel.container_view.items]
        with mock.patch.object(panel_module, "ContextMenu") as menu_class:
            menu_class.return_value.show_at.return_value = None
            self.panel.on_rbutton_up(*self._center(names.index("b.txt")))
        self.assertTrue((self.cat_root / "程序" / "b.txt").exists())
        self.assertEqual(len(self.manifest.load().items), 1)

    def test_right_click_outside_items_ignored(self) -> None:
        """右键卡片空白处不弹「发送回桌面」菜单。"""
        with mock.patch.object(panel_module, "ContextMenu") as menu_class:
            menu_class.return_value.show_at.return_value = "send_back"
            self.panel.on_rbutton_up(2, self.panel.h - 3)
        menu_class.return_value.show_at.assert_not_called()
        self.assertEqual(len(self.panel.container_view.items), 3)


class TestDragOutGate(unittest.TestCase):
    """拖出窗口只在「尚未进入排序」时生效，避免与排序抢动作。"""

    def setUp(self) -> None:
        organizer, self.desktop, self.cat_root, _manifest = _base(self)
        (self.cat_root / "程序" / "a.txt").write_text("a", encoding="utf-8")
        patches = [
            mock.patch.object(FloatingPanel, "register", lambda self: None),
            mock.patch.object(W, "get_work_area", return_value=(0, 0, 1920, 1080)),
            mock.patch.object(W, "register_window_message", return_value=0xC001),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.panel = FloatingPanel(
            organizer, SettingsStore(Path(tempfile.mkdtemp()) / "settings.json"), Settings(),
        )
        self.panel.open_category("程序")

    def tearDown(self) -> None:
        self.panel.icon_cache.clear()

    def _center(self, index: int) -> tuple[int, int]:
        layout = self.panel.layout
        row, col = divmod(index, max(1, layout.container_cols))
        grid_x, grid_y, pitch_x, pitch_y = self.panel.container_view.grid_geometry(layout)
        s = layout.scale
        return (
            grid_x + col * pitch_x + s(layout.container_cell_w) // 2,
            grid_y + row * pitch_y + s(layout.container_cell_h) // 2,
        )

    def test_drag_out_starts_before_reorder(self) -> None:
        """起步就冲出窗口：交给系统拖放。"""
        start = self._center(0)
        with mock.patch.object(dragsource, "do_drag_drop", return_value=0) as caller:
            self.panel.on_lbutton_down(*start)
            self.panel.on_mouse_move(-40, -40)
        self.assertTrue(caller.called)
        self.assertEqual(self.panel._item_drag_mode, "")

    def test_reorder_keeps_priority_after_inside_move(self) -> None:
        """已经在排序状态时再冲出窗口，不会再触发系统拖放。"""
        start = self._center(0)
        with mock.patch.object(dragsource, "do_drag_drop", return_value=0) as caller:
            self.panel.on_lbutton_down(*start)
            self.panel.on_mouse_move(start[0] + 40, start[1])
            self.assertEqual(self.panel._item_drag_mode, "reorder")
            self.panel.on_mouse_move(-40, -40)
        caller.assert_not_called()
        self.assertEqual(self.panel._item_drag_mode, "reorder")
        self.panel.on_lbutton_up(-40, -40)


if __name__ == "__main__":
    unittest.main()
