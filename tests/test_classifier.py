# -*- coding: utf-8 -*-
"""分类规则优先级与排除策略单测。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from desktop_organizer_lite import config
from desktop_organizer_lite.core.classifier import CategoryRule, Classifier

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))


class TestClassifier(unittest.TestCase):
    """分类规则测试。"""

    def setUp(self) -> None:
        self.root = Path("C:/fake/Desktop")
        self.category_root = self.root / config.CATEGORY_ROOT_NAME
        self.classifier = Classifier(self.root / config.APP_SHORTCUT_NAME)

    def test_extension_mapping(self) -> None:
        """六大类扩展名覆盖与大小写不敏感。"""
        samples = {
            "app.lnk": "程序",
            "setup.EXE": "程序",
            "run.AppRef-MS": "程序",
            "photo.JPG": "图片",
            "design.psd": "图片",
            "report.DOCX": "文档",
            "data.json": "文档",
            "pack.7Z": "压缩",
            "image.ISO": "压缩",
            "notes.log": "其它",
            "noext": "其它",
        }
        for name, expected in samples.items():
            with self.subTest(name=name):
                rule = self.classifier.classify(self.root / name, self.category_root)
                self.assertEqual(rule.value, expected)

    def test_priority(self) -> None:
        """实体文件夹 → .lnk → 扩展名 → 其它。"""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            real_dir = Path(tmp) / "真文件夹.png"
            real_dir.mkdir()
            self.assertEqual(
                self.classifier.classify(real_dir, self.category_root),
                CategoryRule.FOLDER,
            )
        self.assertEqual(
            self.classifier.classify(self.root / "快捷方式.lnk", self.category_root),
            CategoryRule.PROGRAM,
        )
        self.assertEqual(
            self.classifier.classify(self.root / "未知.dat", self.category_root),
            CategoryRule.OTHER,
        )

    def test_excluded_names(self) -> None:
        """系统文件与分类目录排除。"""
        for name in (
            "desktop.ini", "Desktop.INI", "Thumbs.db", "~$report.docx",
            "先净桌面助手.lnk", "桌面助手.lnk",
        ):
            with self.subTest(name=name):
                self.assertTrue(self.classifier.is_excluded(self.root / name, self.category_root))
        self.assertTrue(self.classifier.is_excluded(self.category_root, self.category_root))
        for category in config.CATEGORIES:
            self.assertTrue(
                self.classifier.is_excluded(self.category_root / category, self.category_root)
            )
        self.assertFalse(self.classifier.is_excluded(self.root / "test.txt", self.category_root))

    def test_app_shortcut_custom_name(self) -> None:
        """自定义应用快捷方式名、正式名与旧版入口名都纳入排除。"""
        cls = Classifier(self.root / "MyAssistant.lnk")
        self.assertTrue(cls.is_excluded(self.root / "MyAssistant.lnk", self.category_root))
        self.assertTrue(cls.is_excluded(self.root / "先净桌面助手.lnk", self.category_root))
        self.assertTrue(cls.is_excluded(self.root / "桌面助手.lnk", self.category_root))
        self.assertFalse(cls.is_excluded(self.root / "OtherApp.lnk", self.category_root))


    def test_folder_shortcut_goes_to_folder_category(self) -> None:
        """指向文件夹的快捷方式归「目录」，指向程序的仍归「程序」。"""
        from unittest import mock

        from desktop_organizer_lite.win32 import api as W

        with mock.patch.object(W.Win32API, "target_is_folder", return_value=True):
            self.assertEqual(
                self.classifier.classify(self.root / "文件夹链接.lnk", self.category_root),
                CategoryRule.FOLDER,
            )
        with mock.patch.object(W.Win32API, "target_is_folder", return_value=False):
            self.assertEqual(
                self.classifier.classify(self.root / "微信.lnk", self.category_root),
                CategoryRule.PROGRAM,
            )

    def test_folder_shortcut_lookup_failure_falls_back_to_program(self) -> None:
        """目标解析失败时不得抛异常，按「程序」处理。"""
        from unittest import mock

        from desktop_organizer_lite.win32 import api as W

        with mock.patch.object(W.Win32API, "get_shortcut_info", side_effect=OSError):
            self.assertEqual(
                self.classifier.classify(self.root / "坏链接.lnk", self.category_root),
                CategoryRule.PROGRAM,
            )

    def test_target_is_folder_reads_lnk_target(self) -> None:
        """target_is_folder 依据 .lnk 目标路径判断，目标为空返回 False。"""
        from unittest import mock

        from desktop_organizer_lite.win32 import api as W

        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(
                W.Win32API, "get_shortcut_info", return_value=(tmp, "")
            ):
                self.assertTrue(W.Win32API.target_is_folder(self.root / "任意.lnk"))
        with mock.patch.object(W.Win32API, "get_shortcut_info", return_value=("", "")):
            self.assertFalse(W.Win32API.target_is_folder(self.root / "任意.lnk"))
if __name__ == "__main__":
    unittest.main()
