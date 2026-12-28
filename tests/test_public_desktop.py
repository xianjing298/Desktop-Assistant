# -*- coding: utf-8 -*-
"""公共桌面整理开关：设置持久化、布局命中、组织器按来源收放。"""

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
from desktop_organizer_lite.core.settings import Settings, SettingsStore
from desktop_organizer_lite.ui.layout import HitTarget, Layout


class TestPublicDesktopToggle(unittest.TestCase):
    """开关本身的持久化与命中。"""

    def test_settings_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = SettingsStore(Path(tmp) / "settings.json")
            self.assertFalse(store.load().organize_public_desktop)
            store.save(Settings(organize_public_desktop=True))
            self.assertTrue(store.load().organize_public_desktop)

    def test_layout_hit_public_toggle(self) -> None:
        layout = Layout(96, True, False, False, True)
        rect = layout.public_toggle_rect
        self.assertGreater(rect.w, 0)
        self.assertEqual(
            layout.hit_test(rect.x + rect.w // 2, rect.y + rect.h // 2),
            HitTarget.PUBLIC_DESKTOP,
        )
        # 提示文字在开关与卸载入口之间，且不遮挡命中
        self.assertGreaterEqual(layout.public_hint_rect.y, rect.y + rect.h)
        self.assertGreaterEqual(layout.uninstall_rect.y, layout.public_hint_rect.y)


class TestOrganizerPublicDesktop(unittest.TestCase):
    """开启开关后公共桌面项目可被收纳，并能按来源还原。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.desktop = base / "Desktop"
        self.public = base / "PublicDesktop"
        self.desktop.mkdir()
        self.public.mkdir()
        (self.public / "公共文档.docx").write_text("x", encoding="utf-8")
        (self.desktop / "我的图片.png").write_text("y", encoding="utf-8")
        self.root = self.desktop / "桌面整理"
        self.store = ManifestStore(base / "manifest.json")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _organizer(self, include: bool, admin: bool) -> Organizer:
        organizer = Organizer(
            desktop=self.desktop,
            category_root=self.root,
            manifest_store=self.store,
            dynamic_desktop=False,
            public_desktop=self.public,
            include_public_desktop=include,
        )
        organizer.is_admin = lambda: admin
        return organizer

    def test_disabled_ignores_public(self) -> None:
        organizer = self._organizer(include=False, admin=True)
        result = organizer.organize()
        self.assertEqual(result.moved, 1)
        self.assertTrue((self.public / "公共文档.docx").exists())

    def test_enabled_without_admin_skips_public(self) -> None:
        organizer = self._organizer(include=True, admin=False)
        result = organizer.organize()
        self.assertEqual(result.moved, 1)
        self.assertTrue((self.public / "公共文档.docx").exists())
        self.assertTrue(any("管理员" in item for item in result.failed))

    def test_enabled_with_admin_moves_and_restores_back(self) -> None:
        organizer = self._organizer(include=True, admin=True)
        result = organizer.organize()
        self.assertEqual(result.moved, 2)
        self.assertFalse((self.public / "公共文档.docx").exists())
        manifest = self.store.load()
        origins = {item.source_name: item.origin for item in manifest.items}
        self.assertEqual(origins["公共文档.docx"], "public")
        self.assertEqual(origins["我的图片.png"], "desktop")

        restored = organizer.restore()
        self.assertEqual(restored.moved, 2)
        self.assertTrue((self.public / "公共文档.docx").exists())
        self.assertTrue((self.desktop / "我的图片.png").exists())
    def test_restore_public_falls_back_without_admin(self) -> None:
        """管理员整理进来的公共桌面图标，普通权限还原时退回用户桌面，而不是留在整理目录。"""
        organizer = self._organizer(include=True, admin=True)
        self.assertEqual(organizer.organize().moved, 2)
        self.assertFalse((self.public / "公共文档.docx").exists())

        organizer.is_admin = lambda: False
        restored = organizer.restore()
        self.assertEqual(restored.moved, 2)
        self.assertTrue((self.desktop / "公共文档.docx").exists())
        self.assertTrue((self.desktop / "我的图片.png").exists())
        self.assertFalse((self.root / "文档" / "公共文档.docx").exists())
        self.assertFalse(self.store.load().items)


if __name__ == "__main__":
    unittest.main()
