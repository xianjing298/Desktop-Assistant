# -*- coding: utf-8 -*-
"""虚拟桌面：整理/还原/幂等/冲突/占用/排除单测。"""

from __future__ import annotations

import os
import stat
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


class TestOrganizer(unittest.TestCase):
    """Organizer 端到端业务测试（临时目录模拟桌面）。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.desktop = Path(self.tmp.name) / "Desktop"
        self.desktop.mkdir()
        self.category_root = self.desktop / config.CATEGORY_ROOT_NAME
        self.manifest = ManifestStore(Path(self.tmp.name) / "manifest.json")
        self.organizer = Organizer(
            self.desktop, self.category_root, self.manifest,
            Classifier(self.desktop / config.APP_SHORTCUT_NAME),
            dynamic_desktop=False,
        )
        self.organizer.ensure_category_dirs()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _touch(self, name: str, content: str = "x") -> Path:
        path = self.desktop / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_organize_and_restore_idempotent(self) -> None:
        """整理/还原幂等，分类目录保留为空目录。"""
        self._touch("app.lnk")
        self._touch("photo.PNG")
        self._touch("book.pdf")
        self._touch("bundle.zip")
        self._touch("readme.log")
        (self.desktop / "项目资料").mkdir()

        result = self.organizer.organize()
        self.assertEqual(result.moved, 6)
        self.assertEqual(result.failed, [])
        self.assertTrue((self.category_root / "程序" / "app.lnk").exists())
        self.assertTrue((self.category_root / "图片" / "photo.PNG").exists())
        self.assertTrue((self.category_root / "文档" / "book.pdf").exists())
        self.assertTrue((self.category_root / "压缩" / "bundle.zip").exists())
        self.assertTrue((self.category_root / "其它" / "readme.log").exists())
        self.assertTrue((self.category_root / "目录" / "项目资料").exists())

        again = self.organizer.organize()
        self.assertEqual(again.moved, 0)
        self.assertTrue(again.already_clean)

        restored = self.organizer.restore()
        self.assertEqual(restored.moved, 6)
        self.assertTrue((self.desktop / "项目资料").is_dir())
        self.assertEqual(self.manifest.load().items, [])
        for category in config.CATEGORIES:
            self.assertTrue((self.category_root / category).is_dir())

        restore_again = self.organizer.restore()
        self.assertEqual(restore_again.moved, 0)

    def test_unique_target_no_overwrite(self) -> None:
        """同名冲突追加 (1)/(2)，绝不覆盖已有文件。"""
        target_dir = self.category_root / "文档"
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / "report.txt").write_text("existing", encoding="utf-8")
        self.assertEqual(self.organizer.unique_target(target_dir, "report.txt").name, "report (1).txt")
        (target_dir / "report (1).txt").write_text("existing1", encoding="utf-8")
        self.assertEqual(self.organizer.unique_target(target_dir, "report.txt").name, "report (2).txt")
        self.assertEqual((target_dir / "report.txt").read_text(encoding="utf-8"), "existing")

    def test_excluded_items_never_moved(self) -> None:
        """系统文件、分类目录、应用快捷方式绝对不移动。"""
        kept = [
            self._touch("desktop.ini"),
            self._touch("Thumbs.db"),
            self._touch("~$temp.docx"),
            self._touch(config.APP_SHORTCUT_NAME),
            self._touch("桌面助手.lnk"),  # 旧版快捷方式兼容
        ]
        result = self.organizer.organize()
        self.assertEqual(result.moved, 0)
        for path in kept:
            self.assertTrue(path.exists())
        self.assertTrue(self.category_root.exists())

    def test_locked_file_skipped_and_retried(self) -> None:
        """锁定/移动失败项跳过，不影响其余项，下次重试。"""
        locked = self._touch("locked.txt", "keep")
        self._touch("free.txt", "move")
        original_rename = Path.rename

        def fake_rename(self_path: Path, target: Path):
            if self_path == locked:
                raise PermissionError(13, "Permission denied", str(self_path))
            return original_rename(self_path, target)

        with mock.patch.object(Path, "rename", fake_rename):
            result = self.organizer.organize()
        self.assertEqual(result.moved, 1)
        self.assertEqual(len(result.failed), 1)
        self.assertIn("locked.txt", result.failed[0])
        self.assertTrue(locked.exists())
        self.assertTrue((self.category_root / "文档" / "free.txt").exists())

        retry = self.organizer.organize()
        self.assertEqual(retry.moved, 1)
        self.assertFalse(locked.exists())

    def test_restore_conflict_never_overwrites(self) -> None:
        """还原时桌面已有同名文件则追加后缀，不覆盖。"""
        self._touch("note.txt", "organized")
        self.assertEqual(self.organizer.organize().moved, 1)
        (self.category_root / "文档" / "note.txt").write_text("from-folder", encoding="utf-8")
        self._touch("note.txt", "new-on-desktop")
        result = self.organizer.restore()
        self.assertEqual(result.moved, 1)
        self.assertEqual((self.desktop / "note.txt").read_text(encoding="utf-8"), "new-on-desktop")
        self.assertEqual((self.desktop / "note (1).txt").read_text(encoding="utf-8"), "from-folder")

    def test_hidden_system_excluded_on_windows(self) -> None:
        """隐藏/系统属性文件被排除。"""
        if os.name != "nt":
            self.skipTest("Windows 文件属性测试")
        hidden = self._touch("secret.txt")
        ctypes_windll = __import__("ctypes").windll
        ctypes_windll.kernel32.SetFileAttributesW(str(hidden), stat.FILE_ATTRIBUTE_HIDDEN)
        result = self.organizer.organize()
        self.assertEqual(result.moved, 0)
        self.assertTrue(hidden.exists())


if __name__ == "__main__":
    unittest.main()
