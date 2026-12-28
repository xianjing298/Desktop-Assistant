# -*- coding: utf-8 -*-
"""设置页「检查更新」：命中、状态机与线程投递（mock Win32）。"""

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
from desktop_organizer_lite.core import update as updater  # noqa: E402
from desktop_organizer_lite.ui.layout import HitTarget  # noqa: E402
from desktop_organizer_lite.ui.panel import FloatingPanel  # noqa: E402
from desktop_organizer_lite.win32 import api as W  # noqa: E402


class PanelFixture(unittest.TestCase):
    """带真实临时桌面的面板，Win32 全部 mock。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.desktop = root / "Desktop"
        self.desktop.mkdir()
        self.organizer = Organizer(
            self.desktop, self.desktop / config.CATEGORY_ROOT_NAME,
            ManifestStore(root / "manifest.json"),
            Classifier(self.desktop / config.APP_SHORTCUT_NAME), dynamic_desktop=False,
        )
        self.organizer.ensure_category_dirs()
        self.settings_store = SettingsStore(root / "settings.json")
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
        self.panel = FloatingPanel(self.organizer, self.settings_store, Settings())
        self.panel.x, self.panel.y = 100, 100
        self.panel._apply_layout()
        self.panel.toggle_settings()
        self.panel.layout = self.panel.layout

    def tearDown(self) -> None:
        self.panel.icon_cache.clear()
        self.tmp.cleanup()

    def click(self, target: HitTarget) -> None:
        rect = next(r for r, candidate in self.panel.layout.hit_boxes if candidate == target)
        x, y = rect.x + rect.w // 2, rect.y + rect.h // 2
        self.panel.on_lbutton_down(x, y)
        self.panel.on_lbutton_up(x, y)


class TestUpdateButton(PanelFixture):
    """按钮命中与点击分发。"""

    def test_button_hit(self) -> None:
        rect = self.panel.layout.update_rect
        self.assertGreater(rect.h, 0)
        self.assertEqual(
            self.panel.layout.hit_test(rect.x + rect.w // 2, rect.y + rect.h // 2),
            HitTarget.UPDATE,
        )
        # 与卸载按钮、提示文字互不重叠
        self.assertFalse(rect.as_tuple() == self.panel.layout.uninstall_rect.as_tuple())
        self.assertLessEqual(
            rect.y + rect.h, self.panel.layout.settings_hint_rect.y,
        )

    def test_click_dispatches(self) -> None:
        with mock.patch.object(self.panel, "request_update_check") as spy:
            self.click(HitTarget.UPDATE)
        spy.assert_called_once()


class TestUpdateStateMachine(PanelFixture):
    """后台事件 → 主线程状态转移。"""

    def test_checking_starts_once(self) -> None:
        with mock.patch("threading.Thread") as thread_cls:
            self.panel.request_update_check()
            self.panel.request_update_check()  # 重复点击不重复联网
        self.assertEqual(thread_cls.call_count, 1)
        self.assertEqual(self.panel.update_state, "checking")

    def test_latest_notice(self) -> None:
        self.panel.update_state = "checking"
        self.panel._update_events = [("latest", None)]
        self.panel._on_update_message()
        self.assertEqual(self.panel.update_state, "")
        self.assertIn(config.APP_VERSION, self.panel.notice_text)

    def test_check_failed_notice(self) -> None:
        self.panel.update_state = "checking"
        self.panel._update_events = [("check_failed", None)]
        self.panel._on_update_message()
        self.assertEqual(self.panel.update_state, "")
        self.assertTrue(self.panel.notice_text)

    def test_available_starts_download(self) -> None:
        info = {"version": "1.5.7", "url": "https://github.com/a/setup.exe",
                "name": "Setup.exe", "size": 100}
        self.panel.update_state = "checking"
        self.panel._update_events = [("available", info)]
        with mock.patch.object(self.panel, "_start_update_download") as spy:
            self.panel._on_update_message()
        spy.assert_called_once()
        self.assertEqual(self.panel.update_info["version"], "1.5.7")

    def test_no_asset_notice(self) -> None:
        self.panel.update_state = "downloading"
        self.panel.update_info = {"version": "1.5.7", "url": "", "name": ""}
        self.panel._start_update_download()
        self.assertEqual(self.panel.update_state, "")
        self.assertTrue(self.panel.notice_text)

    def test_download_progress_clamped(self) -> None:
        self.panel.update_info = {"size": 200}
        self.panel._on_download_progress(100)
        self.assertEqual(self.panel._update_percent_value, 50)
        self.panel._on_download_progress(9999)
        self.assertEqual(self.panel._update_percent_value, 100)
        self.panel.update_info = {}
        self.panel._on_download_progress(7)
        self.assertEqual(self.panel._update_percent_value, 100)

    def test_download_failed_notice(self) -> None:
        self.panel.update_state = "downloading"
        self.panel._update_events = [("download_failed", None)]
        self.panel._on_update_message()
        self.assertEqual(self.panel.update_state, "")
        self.assertTrue(self.panel.notice_text)

    def test_install_on_portable(self) -> None:
        self.panel.update_state = "downloading"
        with mock.patch.object(updater, "install_root", return_value=None):
            self.panel._install_downloaded(r"C:\Temp\Setup.exe")
        self.assertEqual(self.panel.update_state, "")
        self.assertTrue(self.panel.notice_text)

    def test_install_launch_failure(self) -> None:
        self.panel.update_state = "downloading"
        root = Path(tempfile.gettempdir())
        with mock.patch.object(updater, "install_root", return_value=root), \
                mock.patch.object(updater, "launch_updater", return_value=False):
            self.panel._install_downloaded(r"C:\Temp\Setup.exe")
        self.assertEqual(self.panel.update_state, "")
        self.assertTrue(self.panel.notice_text)

    def test_install_success_destroys_panel(self) -> None:
        self.panel.update_state = "downloading"
        root = Path(tempfile.gettempdir())
        with mock.patch.object(updater, "install_root", return_value=root), \
                mock.patch.object(updater, "launch_updater", return_value=True), \
                mock.patch.object(self.panel, "destroy") as spy:
            self.panel._install_downloaded(r"C:\Temp\Setup.exe")
        spy.assert_called_once()
        self.assertEqual(self.panel.update_state, "installing")

    def test_event_message_consumed(self) -> None:
        self.panel.update_state = "checking"
        self.panel._post_update_event("latest", None)
        self.assertEqual(len(self.panel._update_events), 1)
        self.panel._on_update_message()
        self.assertEqual(self.panel._update_events, [])


if __name__ == "__main__":
    unittest.main()
