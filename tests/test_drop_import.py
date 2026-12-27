# -*- coding: utf-8 -*-
"""拖放归档测试：桌面图标拖入分类卡片的移动、映射与面板落点判定。"""

from __future__ import annotations

import sys
import tempfile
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
from desktop_organizer_lite.win32.dragdrop import DROPEFFECT_MOVE, DROPEFFECT_NONE  # noqa: E402
from desktop_organizer_lite.ui.panel import FloatingPanel  # noqa: E402
from desktop_organizer_lite.win32 import api as W  # noqa: E402


class OrganizerImportTests(unittest.TestCase):
    """Organizer.import_paths 的移动、跳过与映射清单行为。"""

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

    def make_desktop_file(self, name: str) -> Path:
        path = self.desktop / name
        path.write_text("x", encoding="utf-8")
        return path

    def test_import_desktop_file_records_manifest(self) -> None:
        src = self.make_desktop_file("a.png")
        result = self.organizer.import_paths([str(src)], "图片")
        self.assertEqual(result.moved, 1)
        self.assertEqual(result.failed, [])
        self.assertFalse(src.exists())
        self.assertTrue((self.cat_root / "图片" / "a.png").exists())
        manifest = self.manifest.load()
        self.assertTrue(manifest.organized)
        self.assertEqual(len(manifest.items), 1)
        self.assertEqual(manifest.items[0].source_name, "a.png")
        self.assertEqual(manifest.items[0].category, "图片")

    def test_restore_after_import_returns_file_to_desktop(self) -> None:
        src = self.make_desktop_file("b.docx")
        self.organizer.import_paths([str(src)], "文档")
        restored = self.organizer.restore()
        self.assertEqual(restored.moved, 1)
        self.assertTrue((self.desktop / "b.docx").exists())
        self.assertFalse(self.manifest.load().items)

    def test_import_non_desktop_file_not_recorded(self) -> None:
        other = Path(self.tmp.name) / "elsewhere"
        other.mkdir()
        src = other / "c.zip"
        src.write_text("x", encoding="utf-8")
        result = self.organizer.import_paths([str(src)], "压缩")
        self.assertEqual(result.moved, 1)
        self.assertTrue((self.cat_root / "压缩" / "c.zip").exists())
        self.assertFalse(self.manifest.load().items)

    def test_import_name_conflict_renames(self) -> None:
        self.make_desktop_file("d.txt")
        (self.cat_root / "文档" / "d.txt").write_text("old", encoding="utf-8")
        src = self.make_desktop_file("d.txt")
        self.organizer.import_paths([str(src)], "文档")
        self.assertTrue((self.cat_root / "文档" / "d (1).txt").exists())
        self.assertEqual(
            (self.cat_root / "文档" / "d.txt").read_text(encoding="utf-8"), "old"
        )

    def test_import_inside_category_skipped(self) -> None:
        inner = self.cat_root / "图片" / "e.png"
        inner.write_text("x", encoding="utf-8")
        result = self.organizer.import_paths([str(inner), str(self.cat_root)], "图片")
        self.assertEqual(result.moved, 0)
        self.assertEqual(result.skipped, 2)
        self.assertTrue(inner.exists())

    def test_import_missing_path_failed(self) -> None:
        result = self.organizer.import_paths([str(self.desktop / "nope.txt")], "其它")
        self.assertEqual(result.moved, 0)
        self.assertEqual(len(result.failed), 1)

    def test_import_invalid_category_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.organizer.import_paths([], "不存在")

    def test_import_folder_moves_with_contents(self) -> None:
        folder = self.desktop / "proj"
        folder.mkdir()
        (folder / "f.txt").write_text("x", encoding="utf-8")
        result = self.organizer.import_paths([str(folder)], "目录")
        self.assertEqual(result.moved, 1)
        self.assertTrue((self.cat_root / "目录" / "proj" / "f.txt").exists())

    def test_import_multiple_paths(self) -> None:
        first = self.make_desktop_file("m1.png")
        second = self.make_desktop_file("m2.png")
        result = self.organizer.import_paths([str(first), str(second)], "图片")
        self.assertEqual(result.moved, 2)
        self.assertTrue((self.cat_root / "图片" / "m1.png").exists())
        self.assertTrue((self.cat_root / "图片" / "m2.png").exists())


class PanelDropTests(unittest.TestCase):
    """面板落点判定与松手归档（Win32 全部 mock）。"""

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
        patches = [
            mock.patch.object(FloatingPanel, "register", lambda self: None),
            mock.patch.object(W, "get_work_area", return_value=(0, 0, 1920, 1080)),
            mock.patch.object(W, "register_window_message", return_value=0xC001),
            mock.patch.object(W, "SetWindowPos", return_value=1),
            mock.patch.object(W, "InvalidateRect", return_value=1),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.panel = FloatingPanel(self.organizer, SettingsStore(root / "settings.json"), Settings())
        self.panel.x, self.panel.y = 100, 100
        self.panel._apply_layout()

    def tearDown(self) -> None:
        self.panel.icon_cache.clear()
        self.tmp.cleanup()

    def center(self, rect) -> tuple[int, int]:
        return rect.x + rect.w // 2, rect.y + rect.h // 2

    def test_drop_category_tag_rect(self) -> None:
        for rect, category in zip(self.panel.layout.tag_rects, config.CATEGORIES):
            self.assertEqual(self.panel.drop_category_at(*self.center(rect)), category)

    def test_drop_category_container_rect(self) -> None:
        self.panel.open_category("图片")
        rect = self.panel.layout.container_rect
        self.assertEqual(self.panel.drop_category_at(*self.center(rect)), "图片")

    def test_drop_category_outside_is_empty(self) -> None:
        self.assertEqual(self.panel.drop_category_at(1, 1), "")
        self.assertEqual(self.panel.drop_category_at(self.panel.layout.w - 2, 2), "")

    def test_drop_moves_desktop_file(self) -> None:
        src = self.desktop / "shot.png"
        src.write_text("x", encoding="utf-8")
        rect = self.panel.layout.tag_rects[1]
        point = self.center(rect)
        with mock.patch.object(self.panel, "_screen_to_client", return_value=point):
            effect = self.panel.on_files_drop(0, 0, [str(src)])
        self.assertEqual(effect, DROPEFFECT_MOVE)
        self.assertTrue((self.cat_root / "图片" / "shot.png").exists())
        self.assertFalse(src.exists())
        self.assertTrue(self.panel.organized)

    def test_drop_on_unrelated_area_does_nothing(self) -> None:
        src = self.desktop / "keep.png"
        src.write_text("x", encoding="utf-8")
        with mock.patch.object(self.panel, "_screen_to_client", return_value=(1, 1)):
            effect = self.panel.on_files_drop(0, 0, [str(src)])
        self.assertEqual(effect, DROPEFFECT_NONE)
        self.assertTrue(src.exists())

    def test_drag_over_sets_and_clears_highlight(self) -> None:
        rect = self.panel.layout.tag_rects[3]
        with mock.patch.object(self.panel, "_screen_to_client", return_value=self.center(rect)):
            effect = self.panel.on_files_drag_over(0, 0)
        self.assertEqual(effect, DROPEFFECT_MOVE)
        self.assertEqual(self.panel.drop_category, "压缩")
        self.panel.on_files_drag_leave()
        self.assertEqual(self.panel.drop_category, "")

    def test_drag_over_outside_returns_none(self) -> None:
        with mock.patch.object(self.panel, "_screen_to_client", return_value=(1, 1)):
            effect = self.panel.on_files_drag_over(0, 0)
        self.assertEqual(effect, DROPEFFECT_NONE)
        self.assertEqual(self.panel.drop_category, "")

    def test_drag_enter_requires_paths(self) -> None:
        self.panel.drop_target = mock.Mock()
        self.assertEqual(self.panel.on_files_drag_enter(0, 0, []), DROPEFFECT_NONE)


if __name__ == "__main__":
    unittest.main()