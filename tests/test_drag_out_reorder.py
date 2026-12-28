# -*- coding: utf-8 -*-
"""v1.5.0 拖出到桌面 / 容器内拖拽排序 单测。"""

from __future__ import annotations

import ctypes
import os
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
from desktop_organizer_lite.core.settings import (  # noqa: E402
    Settings,
    SettingsStore,
    normalize_icon_order,
)
from desktop_organizer_lite.ui.panel import FloatingPanel  # noqa: E402
from desktop_organizer_lite.win32 import api as W  # noqa: E402
from desktop_organizer_lite.win32 import dragsource  # noqa: E402


class TestDropFilesPayload(unittest.TestCase):
    """CF_HDROP 数据块格式。"""

    def test_header_and_paths(self) -> None:
        """头部 fWide=1、pFiles 指向列表起点，路径以双零结尾。"""
        data = dragsource.hdrop_bytes([r"C:\a.txt", r"C:\b b\c"])
        head = ctypes.string_at(data, ctypes.sizeof(dragsource.DROPFILES))
        parsed = dragsource.DROPFILES.from_buffer_copy(head)
        self.assertEqual(parsed.pFiles, ctypes.sizeof(dragsource.DROPFILES))
        self.assertEqual(parsed.fWide, 1)
        self.assertEqual(parsed.fNC, 0)
        payload = data[ctypes.sizeof(dragsource.DROPFILES):]
        names = payload.decode("utf-16-le").split("\x00")
        self.assertEqual(names[0], r"C:\a.txt")
        self.assertEqual(names[1], r"C:\b b\c")
        self.assertEqual(names[2], "")
        self.assertEqual(names[3], "")

    def test_empty_paths_still_terminated(self) -> None:
        """没有路径时依然给出合法的双零结尾（避免 Shell 读取越界）。"""
        data = dragsource.hdrop_bytes([])
        payload = data[ctypes.sizeof(dragsource.DROPFILES):]
        self.assertEqual(payload, b"\x00\x00\x00\x00")


class TestIconOrderSetting(unittest.TestCase):
    """分类内顺序的设置项读写。"""

    def test_roundtrip(self) -> None:
        """顺序随设置一起持久化。"""
        with tempfile.TemporaryDirectory() as tmp:
            store = SettingsStore(Path(tmp) / "settings.json")
            settings = Settings(icon_order={"程序": ["b.lnk", "a.lnk"]})
            store.save(settings)
            loaded = store.load()
        self.assertEqual(loaded.icon_order, {"程序": ["b.lnk", "a.lnk"]})

    def test_normalize_rejects_bad_shapes(self) -> None:
        """非字典、非列表、非字符串项一律丢弃。"""
        cleaned = normalize_icon_order({
            "程序": ["a.lnk", 3, None, "b.lnk"],
            "图片": "not-a-list",
            7: ["x"],
        })
        self.assertEqual(cleaned, {"程序": ["a.lnk", "b.lnk"]})


class TestForgetMovedOut(unittest.TestCase):
    """拖出后清掉映射记录。"""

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

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_removes_matching_record_only(self) -> None:
        """只删除「分类 + 文件名」都匹配的记录，其它记录保留。"""
        self.manifest.save(Manifest(organized=True, items=[
            MoveRecord("a.lnk", "程序", "a.lnk"),
            MoveRecord("b.png", "图片", "b.png"),
        ]))
        removed = self.organizer.forget_moved_out([self.cat_root / "程序" / "a.lnk"])
        self.assertEqual(removed, 1)
        left = self.manifest.load()
        self.assertEqual([record.stored_name for record in left.items], ["b.png"])
        self.assertTrue(left.organized)

    def test_no_match_keeps_file_untouched(self) -> None:
        """没有匹配记录时不写盘、返回 0。"""
        self.manifest.save(Manifest(organized=True, items=[MoveRecord("a.lnk", "程序", "a.lnk")]))
        removed = self.organizer.forget_moved_out([self.cat_root / "其它" / "a.lnk"])
        self.assertEqual(removed, 0)
        self.assertEqual(len(self.manifest.load().items), 1)


class TestContainerReorder(unittest.TestCase):
    """容器视图的插入位置、移动与顺序应用。"""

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
        for name in ("a.txt", "b.txt", "c.txt"):
            (self.cat_root / "程序" / name).write_text(name, encoding="utf-8")
        self.panel = self._panel()

    def tearDown(self) -> None:
        self.panel.icon_cache.clear()
        self.tmp.cleanup()

    def _panel(self) -> FloatingPanel:
        settings_path = Path(self.tmp.name) / "settings.json"
        store = SettingsStore(settings_path)
        patches = [
            mock.patch.object(FloatingPanel, "register", lambda self: None),
            mock.patch.object(W, "get_work_area", return_value=(0, 0, 1920, 1080)),
            mock.patch.object(W, "register_window_message", return_value=0xC001),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return FloatingPanel(self.organizer, store, Settings())

    def _cell_center(self, index: int) -> tuple[int, int]:
        """返回第 index 个图标格子的中心坐标。"""
        layout = self.panel.layout
        cols = max(1, layout.container_cols)
        row, col = divmod(index, cols)
        grid_x, grid_y, pitch_x, pitch_y = self.panel.container_view.grid_geometry(layout)
        s = layout.scale
        return (
            grid_x + col * pitch_x + s(layout.container_cell_w) // 2,
            grid_y + row * pitch_y + s(layout.container_cell_h) // 2,
        )

    def test_apply_order_keeps_unknown_items(self) -> None:
        """已保存顺序生效，未登记的新文件保持原相对顺序追加在末尾。"""
        view = self.panel.container_view
        self.panel.open_category("程序")
        self.assertEqual([item.name for item in view.items], ["a.txt", "b.txt", "c.txt"])
        self.assertTrue(view.apply_order(["c.txt", "a.txt"]))
        self.assertEqual([item.name for item in view.items], ["c.txt", "a.txt", "b.txt"])

    def test_move_item_returns_new_index(self) -> None:
        """把首项拖到末尾时下标随之变化。"""
        view = self.panel.container_view
        self.panel.open_category("程序")
        self.assertEqual(view.move_item(0, 3), 2)
        self.assertEqual([item.name for item in view.items], ["b.txt", "c.txt", "a.txt"])

    def test_slot_at_maps_pointer_to_insertion_point(self) -> None:
        """格子中心落在该项之前，右半边落在该项之后。"""
        view = self.panel.container_view
        self.panel.open_category("程序")
        layout = self.panel.layout
        first = self._cell_center(0)
        self.assertIn(view.slot_at(*first, layout), (0, 1))
        s = layout.scale
        grid_x, grid_y, pitch_x, _pitch_y = view.grid_geometry(layout)
        right_edge = grid_x + pitch_x - s(4)
        self.assertEqual(view.slot_at(right_edge, first[1], layout), 1)

    def test_drag_inside_container_reorders_and_persists(self) -> None:
        """窗口内拖拽只排序，不移动文件，并把顺序写进设置。"""
        panel = self.panel
        panel.open_category("程序")
        layout_before = [item.name for item in panel.container_view.items]
        start = self._cell_center(0)
        end = self._cell_center(2)
        panel.on_lbutton_down(*start)
        panel.on_mouse_move(end[0], end[1])
        self.assertEqual(panel._item_drag_mode, "reorder")
        panel.on_lbutton_up(end[0], end[1])
        names = [item.name for item in panel.container_view.items]
        self.assertNotEqual(names, layout_before)
        self.assertEqual(panel.settings.icon_order["程序"], names)
        self.assertEqual(
            (self.cat_root / "程序" / names[0]).exists(), True,
        )
        self.assertEqual(panel.container_view.selected_index, names.index(names[names.index("a.txt")]))

    def test_drag_out_moves_file_and_drops_manifest(self) -> None:
        """拖出窗口 → 交给系统拖放；文件被搬走则清掉映射记录并提示。"""
        panel = self.panel
        panel.open_category("程序")
        self.manifest.save(Manifest(organized=True, items=[MoveRecord("a.txt", "程序", "a.txt")]))
        item = next(entry for entry in panel.container_view.items if entry.name == "a.txt")
        start = self._cell_center([e.name for e in panel.container_view.items].index("a.txt"))

        def fake_drag(_hwnd, paths, *args, **kwargs):
            os.remove(paths[0])
            return dragsource.DROPEFFECT_MOVE

        with mock.patch.object(dragsource, "do_drag_drop", side_effect=fake_drag) as caller:
            panel.on_lbutton_down(*start)
            panel.on_mouse_move(-40, -40)
        self.assertTrue(caller.called)
        self.assertEqual([e.name for e in panel.container_view.items].count("a.txt"), 0)
        self.assertEqual(self.manifest.load().items, [])
        self.assertEqual(
            panel.notice_text, i18n.tr("drag_out_done", "zh", name=item.display_name),
        )

    def test_drag_out_cancelled_keeps_everything(self) -> None:
        """拖放取消（文件仍在）时不改清单、不刷新列表。"""
        panel = self.panel
        panel.open_category("程序")
        self.manifest.save(Manifest(organized=True, items=[MoveRecord("a.txt", "程序", "a.txt")]))
        start = self._cell_center(0)
        with mock.patch.object(dragsource, "do_drag_drop", return_value=0):
            panel.on_lbutton_down(*start)
            panel.on_mouse_move(-40, -40)
        self.assertEqual(len(panel.container_view.items), 3)
        self.assertEqual(len(self.manifest.load().items), 1)

    def test_slight_overshoot_keeps_reordering(self) -> None:
        """指针轻微溢出窗口（边距内）仍算排序，避免手抖误触拖出。"""
        panel = self.panel
        panel.open_category("程序")
        start = self._cell_center(0)
        with mock.patch.object(dragsource, "do_drag_drop") as caller:
            panel.on_lbutton_down(*start)
            panel.on_mouse_move(panel.w + 2, start[1])
        caller.assert_not_called()
        self.assertEqual(panel._item_drag_mode, "reorder")
        panel.on_lbutton_up(panel.w + 2, start[1])

    def test_click_without_move_only_selects(self) -> None:
        """按下即松开不触发排序或拖出，只做选中。"""
        panel = self.panel
        panel.open_category("程序")
        center = self._cell_center(0)
        with mock.patch.object(dragsource, "do_drag_drop") as caller:
            panel.on_lbutton_down(*center)
            panel.on_lbutton_up(*center)
        caller.assert_not_called()
        self.assertEqual(panel._item_drag_mode, "")
        self.assertEqual(panel.container_view.selected_index, 0)


if __name__ == "__main__":
    unittest.main()
