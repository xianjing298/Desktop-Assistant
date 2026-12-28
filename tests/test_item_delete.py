# -*- coding: utf-8 -*-
"""容器内删除（右键菜单 / Delete 键）与原生系统右键菜单单测。"""

from __future__ import annotations

import ctypes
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
from desktop_organizer_lite.win32 import keyhook as keyhook_module  # noqa: E402
from desktop_organizer_lite.win32 import shell_menu as shell_menu_module  # noqa: E402
from desktop_organizer_lite.win32 import types as T  # noqa: E402


def _base(test: unittest.TestCase) -> tuple[Organizer, Path, Path, ManifestStore]:
    """临时桌面 + 分类目录，返回 (organizer, desktop, cat_root, manifest)。"""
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


def _fake_recycle(path: Path) -> bool:
    """模拟回收站删除：真的把文件从磁盘去掉。"""
    if not Path(path).exists():
        return False
    Path(path).unlink()
    return True


class TestOrganizerDelete(unittest.TestCase):
    """delete_paths 只动指定项，并同步映射记录。"""

    def test_delete_removes_file_and_record(self) -> None:
        """被删项从磁盘消失，映射记录同步删除，其它项不受影响。"""
        organizer, _desktop, cat_root, manifest = _base(self)
        for name in ("a.txt", "b.txt"):
            (cat_root / "程序" / name).write_text(name, encoding="utf-8")
        manifest.save(Manifest(organized=True, items=[
            MoveRecord("a.txt", "程序", "a.txt"),
            MoveRecord("b.txt", "程序", "b.txt"),
        ]))
        with mock.patch.object(Organizer, "_recycle_one", side_effect=_fake_recycle):
            result = organizer.delete_paths([cat_root / "程序" / "a.txt"])
        self.assertEqual(result.deleted, 1)
        self.assertEqual(result.failed, [])
        self.assertFalse((cat_root / "程序" / "a.txt").exists())
        self.assertTrue((cat_root / "程序" / "b.txt").exists())
        self.assertEqual([record.stored_name for record in manifest.load().items], ["b.txt"])

    def test_delete_missing_file_reports_failure(self) -> None:
        """文件已不存在时记失败，不动清单。"""
        organizer, _desktop, cat_root, manifest = _base(self)
        manifest.save(Manifest(organized=True, items=[MoveRecord("a.txt", "程序", "a.txt")]))
        result = organizer.delete_paths([cat_root / "程序" / "a.txt"])
        self.assertEqual(result.deleted, 0)
        self.assertEqual(len(result.failed), 1)
        self.assertEqual(len(manifest.load().items), 1)

    def test_last_record_clears_manifest(self) -> None:
        """删掉最后一项后清单被清空（organized 变 False）。"""
        organizer, _desktop, cat_root, manifest = _base(self)
        (cat_root / "程序" / "a.txt").write_text("a", encoding="utf-8")
        manifest.save(Manifest(organized=True, items=[MoveRecord("a.txt", "程序", "a.txt")]))
        with mock.patch.object(Organizer, "_recycle_one", side_effect=_fake_recycle):
            organizer.delete_paths([cat_root / "程序" / "a.txt"])
        loaded = manifest.load()
        self.assertEqual(loaded.items, [])
        self.assertFalse(loaded.organized)

    def test_recycle_runs_on_real_file(self) -> None:
        """真实平台下 recycle_path 走 SHFileOperationW，不抛异常。"""
        self.assertIn(W.recycle_path(Path(tempfile.gettempdir()) / "不存在的文件.txt"), (True, False))


class TestPanelItemMenu(unittest.TestCase):
    """右键图标菜单：打开 / 发回 / 删除 / 系统菜单。"""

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
        layout = self.panel.layout
        row, col = divmod(index, max(1, layout.container_cols))
        grid_x, grid_y, pitch_x, pitch_y = self.panel.container_view.grid_geometry(layout)
        s = layout.scale
        return (
            grid_x + col * pitch_x + s(layout.container_cell_w) // 2,
            grid_y + row * pitch_y + s(layout.container_cell_h) // 2,
        )

    def _choose(self, name: str, choice: str | None) -> None:
        index = [item.name for item in self.panel.container_view.items].index(name)
        with mock.patch.object(panel_module, "ContextMenu") as menu_class:
            menu_class.return_value.show_at.return_value = choice
            self.panel.on_rbutton_up(*self._center(index))
        self.menu_items = menu_class.return_value.show_at

    def test_menu_lists_four_entries(self) -> None:
        """菜单依次是 打开 / 发送回桌面 / 删除 / 系统菜单。"""
        index = 0
        with mock.patch.object(panel_module, "ContextMenu") as menu_class:
            menu_class.return_value.show_at.return_value = None
            self.panel.on_rbutton_up(*self._center(index))
        items = menu_class.call_args.args[0]
        self.assertEqual([key for key, _label, _on in items], ["open", "send_back", "delete", "shell"])
        self.assertTrue(all(enabled for _k, _l, enabled in items))

    def test_menu_open_launches_default_app(self) -> None:
        """选「打开」走 ShellExecute。"""
        with mock.patch.object(W, "shell_open") as opener:
            self._choose("b.txt", "open")
        opener.assert_called_once()
        self.assertTrue(str(opener.call_args.args[0]).endswith("b.txt"))

    def test_menu_delete_moves_to_recycle_bin(self) -> None:
        """选「删除」后文件消失、卡片刷新、给出回收站提示。"""
        with mock.patch.object(Organizer, "_recycle_one", side_effect=_fake_recycle):
            self._choose("b.txt", "delete")
        self.assertFalse((self.cat_root / "程序" / "b.txt").exists())
        self.assertNotIn("b.txt", [item.name for item in self.panel.container_view.items])
        self.assertEqual(self.panel.notice_text, i18n.tr("deleted_one", "zh", name="b.txt"))
        self.assertEqual(self.manifest.load().items, [])

    def test_menu_shell_opens_native_menu_and_resyncs(self) -> None:
        """选「系统菜单」调用原生菜单；命令把文件删掉后卡片与清单一起同步。"""
        target = self.cat_root / "程序" / "b.txt"

        def _native(path: str, _x: int, _y: int) -> bool:
            Path(path).unlink()
            return True

        with mock.patch.object(shell_menu_module, "show_shell_menu", side_effect=_native) as native:
            self._choose("b.txt", "shell")
        native.assert_called_once()
        self.assertFalse(target.exists())
        self.assertNotIn("b.txt", [item.name for item in self.panel.container_view.items])
        self.assertEqual(self.manifest.load().items, [])

    def test_menu_dismissed_keeps_item(self) -> None:
        """菜单被关掉时什么都不改。"""
        self._choose("b.txt", None)
        self.assertTrue((self.cat_root / "程序" / "b.txt").exists())


class TestDeleteKey(unittest.TestCase):
    """选中图标后按 Delete：钩子投递消息，面板删除选中项。"""

    def setUp(self) -> None:
        organizer, self.desktop, self.cat_root, self.manifest = _base(self)
        for name in ("a.txt", "b.txt"):
            (self.cat_root / "程序" / name).write_text(name, encoding="utf-8")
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
        self.panel.hwnd = 0x1234
        self.panel.w, self.panel.h = self.panel.layout.window_size()
        self.panel.open_category("程序")
        self.panel.container_view.set_selected(0)

    def tearDown(self) -> None:
        self.panel.icon_cache.clear()

    def test_delete_key_posts_message_when_pointer_inside(self) -> None:
        """指针在面板内且有选中项时，Delete 键转成自定义消息。"""
        with mock.patch.object(W, "screen_to_client", return_value=(20, 20)), \
                mock.patch.object(W, "PostMessageW") as poster:
            self.panel._on_global_key(T.VK_DELETE)
        poster.assert_called_once()
        # 投递的是面板自定义的删除消息，不是别的消息号。
        message = poster.call_args.args[1]
        self.assertEqual(getattr(message, "value", message), self.panel.delete_msg)

    def test_other_keys_and_outside_pointer_ignored(self) -> None:
        """其它按键、指针在面板外、没有选中项时都不投递消息。"""
        with mock.patch.object(W, "screen_to_client", return_value=(20, 20)), \
                mock.patch.object(W, "PostMessageW") as poster:
            self.panel._on_global_key(ord("A"))
        poster.assert_not_called()
        with mock.patch.object(W, "screen_to_client", return_value=(5000, 5000)), \
                mock.patch.object(W, "PostMessageW") as poster:
            self.panel._on_global_key(T.VK_DELETE)
        poster.assert_not_called()
        self.panel.container_view.set_selected(0)
        self.panel.container_view.selected_index = None
        with mock.patch.object(W, "screen_to_client", return_value=(20, 20)), \
                mock.patch.object(W, "PostMessageW") as poster:
            self.panel._on_global_key(T.VK_DELETE)
        poster.assert_not_called()

    def test_delete_message_deletes_selected_item(self) -> None:
        """收到自定义消息后删除当前选中项，并刷新卡片。"""
        index = self.panel.container_view.selected_index
        name = self.panel.container_view.items[index].name
        with mock.patch.object(Organizer, "_recycle_one", side_effect=_fake_recycle):
            self.panel.on_message(self.panel.delete_msg, 0, 0)
        self.assertFalse((self.cat_root / "程序" / name).exists())
        self.assertNotIn(name, [item.name for item in self.panel.container_view.items])


class TestKeyHook(unittest.TestCase):
    """全局钩子安装/卸载与回调过滤。"""

    def test_install_calls_set_windows_hook(self) -> None:
        """install() 带 WH_KEYBOARD_LL 安装钩子；uninstall() 释放。"""
        calls = []

        def _hook(kind, _proc, _module, thread):
            calls.append((kind, thread))
            return 0x77

        with mock.patch.object(W, "SetWindowsHookExW", side_effect=_hook), \
                mock.patch.object(W, "get_module_handle", return_value=0x99), \
                mock.patch.object(W, "UnhookWindowsHookEx") as unhook:
            hook = keyhook_module.KeyHook(lambda vk: None)
            self.assertTrue(hook.install())
            self.assertTrue(hook.install())
            unhook.assert_not_called()
            hook.uninstall()
            unhook.assert_called_once()
        self.assertEqual(calls[0][0], T.WH_KEYBOARD_LL)

    def test_callback_only_for_key_down(self) -> None:
        """只在按下时回调，抬起与其它消息一律放行。"""
        seen: list[int] = []
        hook = keyhook_module.KeyHook(seen.append)
        info = T.KBDLLHOOKSTRUCT()
        info.vkCode = T.VK_DELETE
        address = ctypes.addressof(info)
        with mock.patch.object(W, "CallNextHookEx", return_value=0):
            hook._proc(T.HC_ACTION, T.WM_KEYDOWN, address)
            hook._proc(T.HC_ACTION, T.WM_KEYUP, address)
            hook._proc(1, T.WM_KEYDOWN, address)
        self.assertEqual(seen, [T.VK_DELETE])


class TestDeleteStrings(unittest.TestCase):
    """新增文案四种语言齐全。"""

    def test_all_languages_present(self) -> None:
        for key in ("menu_open", "menu_delete", "menu_shell", "deleted_one", "delete_failed"):
            for code in i18n.LANGUAGE_CODES:
                self.assertTrue(i18n.STRINGS[key].get(code), f"{key} 缺 {code}")


if __name__ == "__main__":
    unittest.main()
