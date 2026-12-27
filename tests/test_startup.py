# -*- coding: utf-8 -*-
"""开机启动开关单测：注册项读写、命令行形态、面板勾选行为。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from desktop_organizer_lite.core import i18n, startup  # noqa: E402
from desktop_organizer_lite.ui.layout import Layout  # noqa: E402
from desktop_organizer_lite.ui.panel import FloatingPanel  # noqa: E402

TEST_KEY = r"Software\DesktopOrganizerLiteTest\Run"
TEST_NAME = "启动测试项"


class TestLauncherCommand(unittest.TestCase):
    """开机启动命令行格式。"""

    def test_command_quotes_exe_and_script(self) -> None:
        """命令行包含引号包裹的解释器与脚本路径，且带 -S -E。"""
        command = startup.launcher_command()
        self.assertIn('" -S -E "', command)
        self.assertTrue(command.startswith('"'))
        self.assertTrue(command.endswith('"'))

    def test_normalize_ignores_case_slashes_and_spaces(self) -> None:
        """比较时忽略大小写、斜杠方向与多余空格。"""
        self.assertEqual(
            startup._normalize('"C:\\A\\B.exe"  -S'),
            startup._normalize('"c:/a/b.exe" -s'),
        )


class TestRegistry(unittest.TestCase):
    """HKCU Run 注册项读写（使用测试子键，结束后清理）。"""

    def tearDown(self) -> None:
        startup.set_enabled(False, key=TEST_KEY, name=TEST_NAME)
        try:
            import winreg

            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, TEST_KEY)
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\DesktopOrganizerLiteTest")
        except OSError:
            pass

    def test_enable_then_disable(self) -> None:
        """开启后 is_enabled 为真，关闭后为假，重复关闭也不报错。"""
        self.assertFalse(startup.is_enabled(key=TEST_KEY, name=TEST_NAME))
        self.assertTrue(startup.set_enabled(True, key=TEST_KEY, name=TEST_NAME))
        self.assertTrue(startup.is_enabled(key=TEST_KEY, name=TEST_NAME))
        self.assertTrue(startup.set_enabled(False, key=TEST_KEY, name=TEST_NAME))
        self.assertFalse(startup.is_enabled(key=TEST_KEY, name=TEST_NAME))
        self.assertTrue(startup.set_enabled(False, key=TEST_KEY, name=TEST_NAME))

    def test_stale_path_counts_as_disabled(self) -> None:
        """注册项指向别的路径时视为未开启（避免误显示已开）。"""
        import winreg

        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, TEST_KEY, 0, winreg.KEY_SET_VALUE
        ) as handle:
            winreg.SetValueEx(handle, TEST_NAME, 0, winreg.REG_SZ, '"C:\\old\\pythonw.exe" -S')
        self.assertFalse(startup.is_enabled(key=TEST_KEY, name=TEST_NAME))


class TestPanelToggle(unittest.TestCase):
    """面板勾选开机启动后的提示与重绘。"""

    def _panel(self) -> FloatingPanel:
        panel = FloatingPanel.__new__(FloatingPanel)
        panel.lang = "zh"
        panel.hwnd = 0
        panel.notice_text = ""
        panel.notice_until = 0.0
        panel.settings = mock.Mock()
        panel.layout = Layout(96, True, False, False, True)
        return panel

    def test_toggle_on_shows_notice(self) -> None:
        """未开启时点击 → 写注册项并提示已开启。"""
        panel = self._panel()
        with mock.patch.object(startup, "is_enabled", return_value=False), \
             mock.patch.object(startup, "set_enabled", return_value=True) as setter, \
             mock.patch.object(panel, "invalidate"):
            panel.toggle_startup()
        setter.assert_called_once_with(True)
        self.assertEqual(panel.notice_text, i18n.tr("startup_on_notice", "zh"))

    def test_toggle_off_shows_notice(self) -> None:
        """已开启时点击 → 删除注册项并提示已关闭。"""
        panel = self._panel()
        with mock.patch.object(startup, "is_enabled", return_value=True), \
             mock.patch.object(startup, "set_enabled", return_value=True) as setter, \
             mock.patch.object(panel, "invalidate"):
            panel.toggle_startup()
        setter.assert_called_once_with(False)
        self.assertEqual(panel.notice_text, i18n.tr("startup_off_notice", "zh"))

    def test_toggle_failure_shows_error(self) -> None:
        """写注册项失败时提示失败，不误报成功。"""
        panel = self._panel()
        with mock.patch.object(startup, "is_enabled", return_value=False), \
             mock.patch.object(startup, "set_enabled", return_value=False), \
             mock.patch.object(panel, "invalidate"):
            panel.toggle_startup()
        self.assertEqual(panel.notice_text, i18n.tr("startup_failed_notice", "zh"))


if __name__ == "__main__":
    unittest.main()
