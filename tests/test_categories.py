# -*- coding: utf-8 -*-
"""分类卡片增删测试：命名校验、动态布局、删除时文件回到桌面。"""

from __future__ import annotations

import json
import struct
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
from desktop_organizer_lite.ui import panel as panel_module  # noqa: E402
from desktop_organizer_lite.ui.layout import Layout, tag_index, tag_target  # noqa: E402
from desktop_organizer_lite.ui.panel import FloatingPanel  # noqa: E402
from desktop_organizer_lite.win32 import api as W  # noqa: E402


class CategoryNameTests(unittest.TestCase):
    """分类命名与列表规范化。"""

    def test_valid_name_passes(self) -> None:
        self.assertIsNone(config.category_name_error("视频", config.CATEGORIES))

    def test_empty_name_rejected(self) -> None:
        self.assertIsNotNone(config.category_name_error("   ", config.CATEGORIES))

    def test_too_long_rejected(self) -> None:
        self.assertIsNotNone(
            config.category_name_error("一二三四五六七", config.CATEGORIES)
        )

    def test_invalid_char_rejected(self) -> None:
        self.assertIsNotNone(config.category_name_error("a/b", config.CATEGORIES))

    def test_duplicate_rejected_case_insensitive(self) -> None:
        self.assertIsNotNone(config.category_name_error("图片", config.CATEGORIES))
        self.assertIsNotNone(config.category_name_error("abc", ["ABC"]))

    def test_normalize_keeps_order_and_dedupes(self) -> None:
        self.assertEqual(
            config.normalize_categories(["视频", "视频", "音乐", "图片"]),
            ["视频", "音乐", "图片"],
        )

    def test_normalize_falls_back_when_too_few(self) -> None:
        self.assertEqual(config.normalize_categories(["只有一个"]), list(config.CATEGORIES))
        self.assertEqual(config.normalize_categories("bad"), list(config.CATEGORIES))


class SettingsCategoriesTests(unittest.TestCase):
    """分类列表随设置持久化。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "settings.json"
        self.store = SettingsStore(self.path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_default_categories(self) -> None:
        self.assertEqual(self.store.load().categories, list(config.CATEGORIES))

    def test_roundtrip_custom_categories(self) -> None:
        settings = Settings(categories=["工作", "娱乐", "其它"])
        self.store.save(settings)
        self.assertEqual(self.store.load().categories, ["工作", "娱乐", "其它"])

    def test_invalid_stored_categories_fall_back(self) -> None:
        self.path.write_text(json.dumps({"categories": ["只有一个"]}), encoding="utf-8")
        self.assertEqual(self.store.load().categories, list(config.CATEGORIES))


class CategoryLayoutTests(unittest.TestCase):
    """标签行随分类数量换行，命中目标与序号一致。"""

    def test_default_single_row_geometry(self) -> None:
        layout = Layout(96, True)
        self.assertEqual(len(layout.tag_rects), 6)
        self.assertEqual(layout.tag_rows, 1)
        self.assertEqual(layout.window_size(), (260, 240))

    def test_two_rows_grow_window(self) -> None:
        layout = Layout(96, True, container_open=True, categories=list("abcdefgh"))
        self.assertEqual(layout.tag_rows, 2)
        self.assertEqual(len(layout.tag_rects), 8)
        self.assertEqual(layout.window_size(), (260, 470))
        self.assertEqual(layout.container_rect.y, 270)
        # 第二行标签必须在第一行下方且不重叠
        self.assertGreater(layout.tag_rects[6].y, layout.tag_rects[0].y)
        self.assertGreater(layout.action_row_rect.y, layout.tag_rects[6].y)

    def test_tag_target_roundtrip(self) -> None:
        for index in range(config.CATEGORY_MAX_COUNT):
            self.assertEqual(tag_index(tag_target(index)), index)

    def test_tag_rects_hit_targets_match_count(self) -> None:
        layout = Layout(96, True, categories=[f"c{i}" for i in range(12)])
        self.assertEqual(len(layout.tag_rects), 12)
        tag_boxes = [
            target for _rect, target in layout.hit_boxes if tag_index(target) >= 0
        ]
        self.assertEqual(len(tag_boxes), 12)


class OrganizerCategoryTests(unittest.TestCase):
    """分类增删对组织器行为的影响。"""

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

    def test_set_categories_creates_dirs(self) -> None:
        self.organizer.set_categories(["工作", "娱乐"])
        self.assertTrue((self.cat_root / "工作").is_dir())
        self.assertTrue((self.cat_root / "娱乐").is_dir())

    def test_resolve_category_falls_back_to_other(self) -> None:
        self.organizer.set_categories(["工作", "其它"])
        self.assertEqual(self.organizer.resolve_category("图片"), "其它")
        self.assertEqual(self.organizer.resolve_category("工作"), "工作")

    def test_resolve_category_falls_back_to_last_without_other(self) -> None:
        self.organizer.set_categories(["工作", "娱乐"])
        self.assertEqual(self.organizer.resolve_category("图片"), "娱乐")

    def test_organize_uses_fallback_for_removed_category(self) -> None:
        self.organizer.set_categories(["工作", "其它"])
        (self.desktop / "a.png").write_text("x", encoding="utf-8")
        result = self.organizer.organize()
        self.assertEqual(result.moved, 1)
        self.assertTrue((self.cat_root / "其它" / "a.png").exists())

    def test_restore_category_moves_files_back(self) -> None:
        (self.cat_root / "图片" / "a.png").write_text("x", encoding="utf-8")
        (self.cat_root / "图片" / "sub").mkdir()
        result = self.organizer.restore_category("图片")
        self.assertEqual(result.moved, 2)
        self.assertTrue((self.desktop / "a.png").exists())
        self.assertTrue((self.desktop / "sub").is_dir())
        self.assertFalse((self.cat_root / "图片").exists())

    def test_restore_category_moves_back_with_duplicate_name(self) -> None:
        (self.desktop / "b.png").write_text("desktop", encoding="utf-8")
        (self.cat_root / "图片" / "b.png").write_text("stored", encoding="utf-8")
        self.organizer.restore_category("图片")
        self.assertEqual((self.desktop / "b.png").read_text(encoding="utf-8"), "desktop")
        self.assertEqual((self.desktop / "b (1).png").read_text(encoding="utf-8"), "stored")

    def test_restore_category_drops_only_its_records(self) -> None:
        (self.cat_root / "图片" / "a.png").write_text("x", encoding="utf-8")
        (self.cat_root / "文档" / "a.docx").write_text("x", encoding="utf-8")
        self.organizer.import_paths([], "图片")
        manifest = self.manifest.load()
        from desktop_organizer_lite.core.manifest import MoveRecord
        manifest.items = [MoveRecord("a.png", "图片", "a.png"), MoveRecord("a.docx", "文档", "a.docx")]
        manifest.organized = True
        self.manifest.save(manifest)
        self.organizer.restore_category("图片")
        remaining = self.manifest.load().items
        self.assertEqual([item.category for item in remaining], ["文档"])


class PanelCategoryTests(unittest.TestCase):
    """面板上的分类增删流程（Win32 全部 mock）。"""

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
        self.panel = FloatingPanel(
            self.organizer, SettingsStore(root / "settings.json"), Settings()
        )
        self.panel.x, self.panel.y = 100, 100
        self.panel._apply_layout()

    def tearDown(self) -> None:
        self.panel.icon_cache.clear()
        self.tmp.cleanup()

    def test_apply_categories_rebuilds_tags(self) -> None:
        self.panel.apply_categories(["工作", "娱乐", "其它"])
        self.assertEqual(len(self.panel.layout.tag_rects), 3)
        self.assertEqual(self.panel.layout.window_size(), (260, 240))
        self.assertEqual(self.panel.settings.categories, ["工作", "娱乐", "其它"])
        self.assertEqual(self.organizer.categories, ["工作", "娱乐", "其它"])
        self.assertTrue((self.cat_root / "工作").is_dir())

    def test_apply_categories_closes_container_of_removed_category(self) -> None:
        self.panel.open_category("图片")
        self.panel.apply_categories(["工作", "娱乐"])
        self.assertEqual(self.panel.active_tag, "")
        self.assertFalse(self.panel.layout.container_open)

    def test_add_category_via_dialog(self) -> None:
        with mock.patch.object(panel_module, "ask_text", return_value="视频") as ask:
            self.panel.request_add_category()
        ask.assert_called_once()
        self.assertIn("视频", self.panel.categories)
        self.assertTrue((self.cat_root / "视频").is_dir())
        self.assertEqual(self.panel.settings_store.load().categories, self.panel.categories)

    def test_add_category_cancelled(self) -> None:
        before = list(self.panel.categories)
        with mock.patch.object(panel_module, "ask_text", return_value=None):
            self.panel.request_add_category()
        self.assertEqual(self.panel.categories, before)

    def test_add_category_rejected_at_limit(self) -> None:
        self.panel.apply_categories([f"c{i}" for i in range(config.CATEGORY_MAX_COUNT)])
        with mock.patch.object(panel_module, "ask_text") as ask:
            self.panel.request_add_category()
        ask.assert_not_called()

    def test_remove_category_restores_files(self) -> None:
        (self.cat_root / "图片" / "a.png").write_text("x", encoding="utf-8")
        with mock.patch.object(W, "message_box_ex", return_value=6):  # IDYES
            self.panel.request_remove_category("图片")
        self.assertNotIn("图片", self.panel.categories)
        self.assertTrue((self.desktop / "a.png").exists())
        self.assertFalse((self.cat_root / "图片").exists())

    def test_remove_category_cancelled(self) -> None:
        (self.cat_root / "图片" / "a.png").write_text("x", encoding="utf-8")
        with mock.patch.object(W, "message_box_ex", return_value=7):  # IDNO
            self.panel.request_remove_category("图片")
        self.assertIn("图片", self.panel.categories)
        self.assertTrue((self.cat_root / "图片" / "a.png").exists())

    def test_remove_category_keeps_category_when_move_fails(self) -> None:
        (self.cat_root / "图片" / "a.png").write_text("x", encoding="utf-8")
        with mock.patch.object(W, "message_box_ex", return_value=6), \
                mock.patch.object(
                    self.organizer, "restore_category",
                    return_value=type("R", (), {"moved": 0, "failed": ["a.png: 5"]})(),
                ):
            self.panel.request_remove_category("图片")
        self.assertIn("图片", self.panel.categories)

    def test_remove_last_pair_rejected(self) -> None:
        self.panel.apply_categories(["工作", "娱乐"])
        with mock.patch.object(W, "message_box_ex") as box:
            self.panel.request_remove_category("工作")
        box.assert_not_called()
        self.assertIn("工作", self.panel.categories)

    def test_right_click_menu_remove_flow(self) -> None:
        rect = self.panel.layout.tag_rects[1]
        x, y = rect.x + rect.w // 2, rect.y + rect.h // 2
        with mock.patch.object(panel_module, "ContextMenu") as menu_cls, \
                mock.patch.object(W, "get_cursor_pos", return_value=(500, 500)), \
                mock.patch.object(self.panel, "request_remove_category") as remove:
            menu_cls.return_value.show_at.return_value = "remove"
            self.panel.on_rbutton_up(x, y)
        remove.assert_called_once_with("图片")

    def test_right_click_reports_selected_category(self) -> None:
        rect = self.panel.layout.tag_rects[2]
        self.assertEqual(
            self.panel.category_at(rect.x + 2, rect.y + 2), "文档"
        )
        self.assertEqual(self.panel.category_at(1, 1), "")

    def test_right_click_outside_tags_is_ignored(self) -> None:
        with mock.patch.object(panel_module, "ContextMenu") as menu_cls:
            self.panel.on_rbutton_up(1, 1)
        menu_cls.assert_not_called()

    def test_drop_into_custom_category(self) -> None:
        self.panel.apply_categories(["工作", "娱乐", "其它"])
        src = self.desktop / "note.txt"
        src.write_text("x", encoding="utf-8")
        rect = self.panel.layout.tag_rects[0]
        point = (rect.x + rect.w // 2, rect.y + rect.h // 2)
        with mock.patch.object(self.panel, "_screen_to_client", return_value=point):
            self.panel.on_files_drop(0, 0, [str(src)])
        self.assertTrue((self.cat_root / "工作" / "note.txt").exists())


if __name__ == "__main__":
    unittest.main()

class ContextMenuResultTests(unittest.TestCase):
    """右键菜单关闭后不得被后续激活消息覆盖结果。"""

    def test_result_survives_trailing_activate(self) -> None:
        from desktop_organizer_lite.ui.context_menu import ContextMenu

        menu = ContextMenu([("add", "新建分类…", True), ("remove", "删除分类「X」", True)])
        menu._close("remove")
        after = menu.on_message(0x0006, 0, 0)  # WM_ACTIVATE / WA_INACTIVE
        self.assertEqual(menu.result, "remove")
        self.assertEqual(after, 0)

    def test_close_is_idempotent(self) -> None:
        from desktop_organizer_lite.ui.context_menu import ContextMenu

        menu = ContextMenu([("add", "新建分类…", True)])
        menu._close("add")
        menu._close(None)
        self.assertEqual(menu.result, "add")


class InputDialogTemplateTests(unittest.TestCase):
    """输入框模板必须带 WS_EX_TOPMOST，避免被其它窗口遮挡。"""

    def test_template_is_topmost(self) -> None:
        from desktop_organizer_lite.win32 import inputbox

        template = inputbox.build_template("新建分类", "请输入分类名称", "")
        style, ex_style = struct.unpack("<II", template[:8])
        self.assertTrue(ex_style & 0x00000008)
        self.assertTrue(style & 0x00000040)  # DS_SETFONT