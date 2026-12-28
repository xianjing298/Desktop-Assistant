# -*- coding: utf-8 -*-
"""缩放、图标尺寸设置、卸载流程与整理/还原回归测试（mock Win32）。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from desktop_organizer_lite import config  # noqa: E402
from desktop_organizer_lite.core import uninstall as uninstall_module  # noqa: E402
from desktop_organizer_lite.core.classifier import Classifier  # noqa: E402
from desktop_organizer_lite.core.manifest import ManifestStore  # noqa: E402
from desktop_organizer_lite.core.organizer import Organizer  # noqa: E402
from desktop_organizer_lite.core.settings import Settings, SettingsStore  # noqa: E402
from desktop_organizer_lite.ui.layout import HitTarget  # noqa: E402
from desktop_organizer_lite.ui.panel import FloatingPanel  # noqa: E402
from desktop_organizer_lite.win32 import api as W  # noqa: E402
from desktop_organizer_lite.win32 import types as T  # noqa: E402


class PanelFixture(unittest.TestCase):
    """构造带真实临时桌面的面板，Win32 全部替换为 mock。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.desktop = root / "Desktop"
        self.desktop.mkdir()
        self.cat_root = self.desktop / config.CATEGORY_ROOT_NAME
        self.manifest_path = root / "manifest.json"
        self.manifest = ManifestStore(self.manifest_path)
        self.organizer = Organizer(
            self.desktop, self.cat_root, self.manifest,
            Classifier(self.desktop / config.APP_SHORTCUT_NAME), dynamic_desktop=False,
        )
        self.organizer.ensure_category_dirs()
        self.settings_path = root / "settings.json"
        self.settings_store = SettingsStore(self.settings_path)
        patches = [
            mock.patch.object(FloatingPanel, "register", lambda self: None),
            mock.patch.object(W, "get_work_area", return_value=(0, 0, 1920, 1080)),
            mock.patch.object(W, "register_window_message", return_value=0xC001),
            mock.patch.object(W, "SetCapture", return_value=1),
            mock.patch.object(W, "ReleaseCapture", return_value=1),
            mock.patch.object(W, "SetWindowPos", return_value=1),
            mock.patch.object(W, "InvalidateRect", return_value=1),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.panel = FloatingPanel(self.organizer, self.settings_store, Settings())
        self.panel.x, self.panel.y = 100, 100
        self.panel._apply_layout()

    def tearDown(self) -> None:
        self.panel.icon_cache.clear()
        self.tmp.cleanup()

    def click(self, target: HitTarget) -> None:
        """按命中盒中心模拟一次完整点击。"""
        rect = next(rect for rect, candidate in self.panel.layout.hit_boxes if candidate == target)
        x, y = rect.x + rect.w // 2, rect.y + rect.h // 2
        self.panel.on_lbutton_down(x, y)
        self.panel.on_lbutton_up(x, y)

    def drag_grip(self, dx: int, dy: int) -> None:
        """从右下角手柄拖动 (dx, dy) 像素后松开。"""
        grip = self.panel.layout.grip_rect
        start_x, start_y = grip.x + grip.w // 2, grip.y + grip.h // 2
        self.panel.on_lbutton_down(start_x, start_y)
        self.panel.on_mouse_move(start_x + dx, start_y + dy)
        self.panel.on_lbutton_up(start_x + dx, start_y + dy)

    def saved_settings(self) -> dict:
        """读取落盘的 settings.json。"""
        return json.loads(self.settings_path.read_text(encoding="utf-8"))


class TestPanelResize(PanelFixture):
    """右下角拖拽缩放：宽度/内容区高度实时生效并持久化。"""

    def test_drag_grip_widens_and_tallens(self) -> None:
        """展开分类后右下角拖动同时改变宽度与内容区高度。"""
        self.click(HitTarget.TAG_IMAGE)
        self.assertTrue(self.panel.layout.container_open)
        self.assertEqual(self.panel.layout.window_size(), (260, 440))
        self.drag_grip(100, 100)
        self.assertEqual(self.panel.settings.panel_width, 360)
        self.assertEqual(self.panel.settings.bottom_height, 300)
        self.assertEqual(self.panel.layout.window_size(), (360, 540))
        self.assertTrue(self.panel.layout.container_open)
        # 网格随宽度重算，命中盒仍落在容器内
        self.assertGreaterEqual(self.panel.layout.container_cols, 5)
        self.assertEqual(self.saved_settings()["panel_width"], 360)
        self.assertEqual(self.saved_settings()["bottom_height"], 300)

    def test_drag_grip_width_only_without_bottom_panel(self) -> None:
        """无下方面板时只改变宽度，高度保持 240。"""
        self.drag_grip(80, 0)
        self.assertEqual(self.panel.settings.panel_width, 340)
        self.assertEqual(self.panel.settings.bottom_height, config.BOTTOM_HEIGHT_DEFAULT)
        self.assertEqual(self.panel.layout.window_size(), (340, 240))

    def test_vertical_drag_opens_last_category(self) -> None:
        """内容区未展开时向下拉会自动展开最近使用的分类。"""
        # 点击标签只打开不收起，这里直接构造「有最近分类但容器未展开」的状态。
        self.panel.last_category = "文档"
        self.assertFalse(self.panel.layout.container_open)
        self.drag_grip(0, 60)
        self.assertTrue(self.panel.layout.container_open)
        self.assertEqual(self.panel.active_tag, "文档")
        self.assertEqual(self.panel.layout.window_size()[0], 260)
        self.assertGreater(self.panel.layout.window_size()[1], 240)

    def test_resize_respects_min_and_work_area(self) -> None:
        """向左上拖动不会小于最小宽度，向下拖动不越出工作区。"""
        self.click(HitTarget.TAG_PROGRAM)
        self.drag_grip(-400, -400)
        self.assertEqual(self.panel.settings.panel_width, config.PANEL_WIDTH_MIN)
        self.assertEqual(self.panel.settings.bottom_height, config.BOTTOM_HEIGHT_MIN)
        self.drag_grip(0, 900)
        height = self.panel.layout.window_size()[1]
        self.assertLessEqual(self.panel.y + height, 1080)

    def test_resize_cursor_follows_grip(self) -> None:
        """指针位于手柄时切换缩放光标，离开时恢复箭头。"""
        grip = self.panel.layout.grip_rect
        self.panel.hwnd = 0
        with mock.patch.object(W, "set_arrow_cursor") as arrow, \
             mock.patch.object(W, "set_nwse_cursor") as nwse:
            self.assertEqual(self.panel.on_message(T.WM_SETCURSOR, 0, T.HTCLIENT), 1)
        nwse.assert_not_called()
        arrow.assert_called_once()
        self.panel.hwnd = 1
        with mock.patch.object(W, "get_cursor_pos", return_value=(grip.x + 4, grip.y + 4)), \
             mock.patch.object(W, "screen_to_client", return_value=(grip.x + 4, grip.y + 4)), \
             mock.patch.object(W, "set_nwse_cursor") as nwse:
            self.assertEqual(self.panel.on_message(T.WM_SETCURSOR, 0, T.HTCLIENT), 1)
        nwse.assert_called_once()
        with mock.patch.object(W, "get_cursor_pos", return_value=(10, 10)), \
             mock.patch.object(W, "screen_to_client", return_value=(10, 10)), \
             mock.patch.object(W, "set_arrow_cursor") as arrow, \
             mock.patch.object(W, "set_nwse_cursor") as nwse:
            self.panel.on_message(T.WM_SETCURSOR, 0, T.HTCLIENT)
        nwse.assert_not_called()
        arrow.assert_called_once()


class TestIconSizeSetting(PanelFixture):
    """设置面板中的图标大小档位。"""

    def test_icon_size_applies_and_persists(self) -> None:
        """点击「特大」后容器单元变大、列数减少且写入 settings.json。"""
        self.click(HitTarget.SETTINGS)
        self.assertTrue(self.panel.layout.settings_open)
        self.click(HitTarget.ICON_XLARGE)
        expected = config.ICON_SIZE_CHOICES[3][1]
        self.assertEqual(self.panel.settings.icon_size, expected)
        self.assertEqual(self.saved_settings()["icon_size"], expected)
        self.click(HitTarget.TAG_IMAGE)
        self.assertEqual(self.panel.layout.icon_px, expected)
        self.assertEqual(
            self.panel.layout.container_cell_w, expected + 36,
        )
        self.assertLess(self.panel.layout.container_cols, 4)

    def test_settings_exclusive_with_calendar_and_container(self) -> None:
        """设置面板与日历、分类容器互斥。"""
        self.click(HitTarget.TAG_OTHER)
        self.click(HitTarget.SETTINGS)
        self.assertFalse(self.panel.layout.container_open)
        self.assertTrue(self.panel.layout.settings_open)
        self.assertEqual(self.panel.active_tag, "")
        self.click(HitTarget.DATE_ROW)
        self.assertFalse(self.panel.layout.settings_open)
        self.assertTrue(self.panel.layout.calendar_open)

    def test_reset_window_size(self) -> None:
        """「恢复默认窗口尺寸」把宽度与内容区高度改回默认值。"""
        self.panel.settings.panel_width = 420
        self.panel.settings.bottom_height = 320
        self.panel._apply_layout(False, False, True)
        self.assertEqual(self.panel.layout.window_size(), (420, 612))
        self.click(HitTarget.RESET_SIZE)
        self.assertEqual(self.panel.settings.panel_width, config.PANEL_WIDTH_DEFAULT)
        self.assertEqual(self.panel.settings.bottom_height, config.BOTTOM_HEIGHT_DEFAULT)
        # 设置面板打开时内容区至少 372，因此窗口高度为 240 + 372
        self.assertEqual(self.panel.layout.window_size(), (260, 612))
        self.assertEqual(self.saved_settings()["panel_width"], config.PANEL_WIDTH_DEFAULT)


class TestUninstallFlow(PanelFixture):
    """卸载入口：未安装引导、重定向到系统应用列表、启动卸载器。"""

    def test_no_uninstaller_opens_settings_apps(self) -> None:
        """免安装运行时提示并打开系统「应用」页面。"""
        self.click(HitTarget.SETTINGS)
        with mock.patch("desktop_organizer_lite.ui.panel.find_uninstaller", return_value=None), \
             mock.patch.object(W, "message_box_ex", return_value=T.IDYES) as box, \
             mock.patch.object(W, "shell_execute") as shell:
            self.click(HitTarget.UNINSTALL)
        box.assert_called_once()
        shell.assert_called_once_with("ms-settings:appsfeatures", "open")

    def test_uninstall_cancelled_does_nothing(self) -> None:
        """确认框选择「否」时既不启动卸载器也不退出。"""
        self.click(HitTarget.SETTINGS)
        with mock.patch(
            "desktop_organizer_lite.ui.panel.find_uninstaller",
            return_value=Path("C:/Fake/unins000.exe"),
        ), mock.patch.object(W, "message_box_ex", return_value=T.IDNO), \
             mock.patch("desktop_organizer_lite.ui.panel.launch_uninstaller") as launch, \
             mock.patch.object(FloatingPanel, "destroy") as destroy:
            self.click(HitTarget.UNINSTALL)
        launch.assert_not_called()
        destroy.assert_not_called()

    def test_uninstall_launches_uninstaller_and_closes(self) -> None:
        """确认后启动卸载程序并关闭窗口，先落盘设置。"""
        self.click(HitTarget.SETTINGS)
        with mock.patch(
            "desktop_organizer_lite.ui.panel.find_uninstaller",
            return_value=Path("C:/Fake/unins000.exe"),
        ) as finder, mock.patch.object(W, "message_box_ex", return_value=T.IDYES), \
             mock.patch("desktop_organizer_lite.ui.panel.launch_uninstaller",
                        return_value=True) as launch, \
             mock.patch.object(FloatingPanel, "destroy") as destroy:
            self.click(HitTarget.UNINSTALL)
        finder.assert_called_once()
        launch.assert_called_once_with(Path("C:/Fake/unins000.exe"))
        destroy.assert_called_once()
        self.assertTrue(self.settings_path.is_file())

    def test_uninstall_restores_desktop_first_when_organized(self) -> None:
        """整理状态下选择「先还原」：先还原桌面再卸载。"""
        (self.desktop / "报告.docx").write_text("x", encoding="utf-8")
        self.panel._handle_organize_or_restore(HitTarget.ORGANIZE)
        self.assertTrue(self.panel.organized)
        self.click(HitTarget.SETTINGS)
        with mock.patch(
            "desktop_organizer_lite.ui.panel.find_uninstaller",
            return_value=Path("C:/Fake/unins000.exe"),
        ), mock.patch.object(W, "message_box_ex", side_effect=[T.IDYES, T.IDYES]), \
             mock.patch("desktop_organizer_lite.ui.panel.launch_uninstaller",
                        return_value=True), \
             mock.patch.object(FloatingPanel, "destroy"):
            self.click(HitTarget.UNINSTALL)
        self.assertFalse(self.panel.organized)
        self.assertTrue((self.desktop / "报告.docx").is_file())


class TestUninstallHelpers(unittest.TestCase):
    """卸载器定位与延迟启动脚本。"""

    def test_find_uninstaller_prefers_first_candidate(self) -> None:
        """按目录顺序返回第一个存在的卸载程序。"""
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a"
            second = Path(tmp) / "b"
            first.mkdir()
            second.mkdir()
            target = second / "unins001.exe"
            target.write_text("x", encoding="utf-8")
            self.assertEqual(uninstall_module.find_uninstaller([first, second]), target)
            (first / "unins000.exe").write_text("x", encoding="utf-8")
            self.assertEqual(
                uninstall_module.find_uninstaller([first, second]), first / "unins000.exe",
            )

    def test_find_uninstaller_returns_none_for_missing_dirs(self) -> None:
        """目录均不存在时返回 None（不会抛异常）。"""
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(uninstall_module, "_uninstaller_from_registry", return_value=None):
            self.assertIsNone(uninstall_module.find_uninstaller([Path(tmp) / "nope"]))

    def test_launcher_script_quotes_path_and_delays(self) -> None:
        """脚本延迟启动并自删除，路径以 Chr(34) 包裹避免空格问题。"""
        script = uninstall_module.build_launcher_script(Path(r"C:\My App\unins000.exe"), 2000)
        self.assertIn("WScript.Sleep 2000", script)
        self.assertIn('Chr(34) & "C:\\My App\\unins000.exe" & Chr(34)', script)
        self.assertIn("DeleteFile WScript.ScriptFullName", script)
        self.assertIn('CreateObject("WScript.Shell")', script)
    def test_launch_uninstaller_writes_script_in_app_data_dir(self) -> None:
        """启动脚本落在应用数据目录，不依赖 tempfile（裁剪运行时没有 string 模块）。"""
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(config, "get_app_data_dir", return_value=tmp), \
             mock.patch.object(uninstall_module.subprocess, "Popen") as popen:
            ok = uninstall_module.launch_uninstaller(Path(r"C:\App\unins000.exe"), 10)
            self.assertTrue(ok)
            script = Path(tmp) / "uninstall_launch.vbs"
            self.assertTrue(script.is_file())
            self.assertIn("WScript.Sleep 10", script.read_text(encoding="utf-16"))
            popen.assert_called_once()
            self.assertEqual(popen.call_args.args[0][0], "wscript.exe")


class TestOrganizerRegression(PanelFixture):
    """整理/还原映射簿记回归：还原后新建同名文件仍能被整理。"""

    def test_new_file_with_restored_name_is_organized_again(self) -> None:
        """先整理、还原，再创建同名新文件，仍应被移动到分类目录。"""
        source = self.desktop / "同名.docx"
        source.write_text("v1", encoding="utf-8")
        first = self.organizer.organize()
        self.assertEqual(first.moved, 1)
        self.assertFalse(source.exists())
        restored = self.organizer.restore()
        self.assertEqual(restored.moved, 1)
        self.assertTrue(source.exists())
        self.assertFalse(self.manifest.load().organized)
        source.write_text("v2", encoding="utf-8")
        second = self.organizer.organize()
        self.assertEqual(second.moved, 1)
        stored = self.cat_root / "文档" / "同名.docx"
        self.assertEqual(stored.read_text(encoding="utf-8"), "v2")

    def test_restore_with_conflict_clears_manifest(self) -> None:
        """还原时遇到同名文件会重命名，且不再残留失效映射。"""
        source = self.desktop / "照片.jpg"
        source.write_text("old", encoding="utf-8")
        self.organizer.organize()
        source.write_text("new", encoding="utf-8")
        result = self.organizer.restore()
        self.assertEqual(result.moved, 1)
        self.assertTrue((self.desktop / "照片 (1).jpg").is_file())
        self.assertFalse(self.manifest.load().organized)
        self.assertEqual(self.manifest.load().items, [])


if __name__ == "__main__":
    unittest.main()