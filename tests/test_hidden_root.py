# -*- coding: utf-8 -*-
"""分类根目录默认隐藏：创建后自动带上隐藏属性（Windows 专有行为）。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from desktop_organizer_lite.core.manifest import ManifestStore
from desktop_organizer_lite.core.organizer import Organizer
from desktop_organizer_lite.win32 import api as W
from desktop_organizer_lite.win32 import types as T
from desktop_organizer_lite.win32.api import SetFileAttributesW


@unittest.skipUnless(sys.platform == "win32", "隐藏属性是 Windows 专有行为")
class TestHiddenCategoryRoot(unittest.TestCase):
    """ensure_category_dirs 必须把「桌面整理」设为隐藏。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.desktop = base / "Desktop"
        self.desktop.mkdir()
        self.root = self.desktop / "桌面整理"
        self.organizer = Organizer(
            desktop=self.desktop,
            category_root=self.root,
            manifest_store=ManifestStore(base / "manifest.json"),
            dynamic_desktop=False,
        )

    def tearDown(self) -> None:
        # 去掉隐藏属性，避免临时目录清理被拒
        if self.root.exists():
            SetFileAttributesW(str(self.root), T.FILE_ATTRIBUTE_DIRECTORY)
        self.tmp.cleanup()

    def test_ensure_category_dirs_hides_root(self) -> None:
        self.organizer.ensure_category_dirs()
        self.assertTrue(self.root.is_dir())
        attributes = W.get_file_attributes(self.root)
        self.assertNotEqual(attributes, T.INVALID_FILE_ATTRIBUTES)
        self.assertTrue(attributes & T.FILE_ATTRIBUTE_HIDDEN)

    def test_idempotent(self) -> None:
        self.organizer.ensure_category_dirs()
        first = W.get_file_attributes(self.root)
        self.organizer.ensure_category_dirs()
        self.assertEqual(W.get_file_attributes(self.root), first)

    def test_import_keeps_hidden(self) -> None:
        self.organizer.ensure_category_dirs()
        sample = self.desktop / "被拖入.txt"
        sample.write_text("x", encoding="utf-8")
        self.organizer.import_paths([str(sample)], self.organizer.categories[0])
        self.assertTrue(W.get_file_attributes(self.root) & T.FILE_ATTRIBUTE_HIDDEN)


if __name__ == "__main__":
    unittest.main()
