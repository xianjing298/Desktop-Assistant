# -*- coding: utf-8 -*-
"""检查更新：版本比较、资产挑选、下载校验、升级脚本与面板状态机。"""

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
from desktop_organizer_lite.core import update as updater  # noqa: E402
from desktop_organizer_lite.win32 import winhttp  # noqa: E402


class TestVersion(unittest.TestCase):
    """版本号解析与比较。"""

    def test_parse(self) -> None:
        self.assertEqual(updater.parse_version("v1.5.6"), (1, 5, 6))
        self.assertEqual(updater.parse_version("1.5.7"), (1, 5, 7))
        self.assertEqual(updater.parse_version("v1.6.0-rc1"), (1, 6, 0, 1))
        with self.assertRaises(updater.UpdateError):
            updater.parse_version("latest")

    def test_newer(self) -> None:
        self.assertTrue(updater.is_newer("v1.5.7", "1.5.6"))
        self.assertTrue(updater.is_newer("1.6", "1.5.9"))
        self.assertTrue(updater.is_newer("1.10.0", "1.9.9"))
        self.assertFalse(updater.is_newer("v1.5.6", "1.5.6"))
        self.assertFalse(updater.is_newer("1.5", "1.5.6"))
        self.assertFalse(updater.is_newer("v1.5.6", "1.5.7"))
        self.assertFalse(updater.is_newer("garbage", "1.5.6"))


class TestAssetAndSummary(unittest.TestCase):
    """从 Release JSON 里挑安装包并判定是否更新。"""

    def release(self, tag="v1.5.7", assets=None):
        return {
            "tag_name": tag,
            "html_url": "https://github.com/xianjing298/Desktop-Assistant/releases/tag/" + tag,
            "body": "notes",
            "assets": assets if assets is not None else [
                {"name": "checksums.txt", "browser_download_url": "https://github.com/a/b", "size": 10},
                {"name": "XianJingDeskAssistant_Setup_1.5.7.exe",
                 "browser_download_url": "https://github.com/a/setup.exe", "size": 123},
            ],
        }

    def test_prefers_setup_exe(self) -> None:
        asset = updater.pick_asset(self.release())
        self.assertEqual(asset["name"], "XianJingDeskAssistant_Setup_1.5.7.exe")

    def test_falls_back_to_any_exe(self) -> None:
        release = self.release(assets=[{"name": "other.EXE", "browser_download_url": "https://github.com/a/o"}])
        self.assertEqual(updater.pick_asset(release)["name"], "other.EXE")

    def test_no_asset(self) -> None:
        self.assertIsNone(updater.pick_asset(self.release(assets=[])))
        self.assertIsNone(updater.pick_asset({"tag_name": "v2.0.0", "assets": "bad"}))

    def test_summary_newer(self) -> None:
        info = updater.release_summary(self.release(), "1.5.6")
        self.assertEqual(info["version"], "1.5.7")
        self.assertEqual(info["tag"], "v1.5.7")
        self.assertEqual(info["size"], 123)
        self.assertTrue(info["url"].endswith("setup.exe"))
        self.assertIn("releases/tag", info["page"])

    def test_summary_not_newer(self) -> None:
        self.assertIsNone(updater.release_summary(self.release(), "1.5.7"))
        self.assertIsNone(updater.release_summary({"tag_name": ""}, "1.5.6"))

    def test_check_for_update(self) -> None:
        payload = json.dumps(self.release())
        info = updater.check_for_update("1.5.6", fetch_text=lambda url: payload)
        self.assertEqual(info["version"], "1.5.7")
        self.assertIsNone(updater.check_for_update("1.5.7", fetch_text=lambda url: payload))

    def test_fetch_errors(self) -> None:
        with self.assertRaises(updater.UpdateError):
            updater.check_for_update("1.5.6", fetch_text=lambda url: "not json")
        with self.assertRaises(updater.UpdateError):
            updater.check_for_update("1.5.6", fetch_text=lambda url: '{"assets": []}')

        def boom(url):
            raise winhttp.HttpError("连接失败")
        with self.assertRaises(updater.UpdateError):
            updater.check_for_update("1.5.6", fetch_text=boom)


class TestDownload(unittest.TestCase):
    """下载只允许 https + GitHub 资产域，先写 .part 再落盘。"""

    GOOD = "https://github.com/xianjing298/Desktop-Assistant/releases/download/v1.5.7/a.exe"

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        patcher = mock.patch.object(updater, "update_dir", return_value=self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_rejects_http_or_foreign_host(self) -> None:
        for url in (
            "http://github.com/a.exe",
            "https://evil.example.com/a.exe",
            "https://github.com.evil.com/a.exe",
            "ftp://github.com/a.exe",
        ):
            with self.assertRaises(updater.UpdateError):
                updater.download_installer(url, "a.exe", downloader=lambda u, d, p: None)

    def test_writes_atomically(self) -> None:
        def fake(url, dest, progress):
            Path(dest).write_bytes(b"x" * 10)
            if progress:
                progress(10)

        path = updater.download_installer(self.GOOD, "Setup.exe", downloader=fake)
        self.assertEqual(path.name, "Setup.exe")
        self.assertEqual(path.read_bytes(), b"x" * 10)
        self.assertFalse((self.dir / "Setup.exe.part").exists())

    def test_failure_leaves_no_part(self) -> None:
        def broken(url, dest, progress):
            Path(dest).write_bytes(b"partial")
            raise winhttp.HttpError("断开")

        with self.assertRaises(updater.UpdateError):
            updater.download_installer(self.GOOD, "Setup.exe", downloader=broken)
        self.assertFalse((self.dir / "Setup.exe.part").exists())
        self.assertFalse((self.dir / "Setup.exe").exists())

    def test_empty_download_rejected(self) -> None:
        with self.assertRaises(updater.UpdateError):
            updater.download_installer(
                self.GOOD, "Setup.exe", downloader=lambda u, d, p: Path(d).write_bytes(b""),
            )


class TestUpdaterScript(unittest.TestCase):
    """升级脚本：等退出 → 静默安装 → 重新启动 → 自删。"""

    def setUp(self) -> None:
        self.root = Path(r"C:\Users\Administrator\AppData\Local\Programs\XianJingDesktopAssistant")
        self.setup = Path(r"C:\Temp\Setup_1.5.7.exe")

    def test_script_content(self) -> None:
        script = updater.build_updater_script(self.setup, self.root)
        self.assertIn("WScript.Sleep", script)
        self.assertIn("taskkill /f /im " + config.LAUNCHER_NAME, script)
        self.assertIn("/VERYSILENT", script)
        self.assertIn("/CLOSEAPPLICATIONS", script)
        self.assertIn("Setup_1.5.7.exe", script)
        self.assertIn("runtime", script)
        self.assertIn(config.LAUNCHER_NAME, script)
        self.assertIn("main.py", script)
        self.assertIn("fso.DeleteFile WScript.ScriptFullName", script)
        self.assertIn("XianJingDesktopAssistant", script)
        # 路径用双引号包住，避免空格导致安装失败。
        self.assertIn('Chr(34) & "', script)

    def test_script_uses_windows_line_endings(self) -> None:
        self.assertIn("\r\n", updater.build_updater_script(self.setup, self.root))


class TestInstallRoot(unittest.TestCase):
    """安装根目录靠 unins000.exe 识别，免安装运行时返回 None。"""

    def test_found(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "unins000.exe").write_bytes(b"")
        with mock.patch.object(config, "get_install_dir", return_value=root):
            self.assertEqual(updater.install_root(), root)

    def test_portable(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(config, "get_install_dir", return_value=Path(tmp.name)):
            self.assertIsNone(updater.install_root())


if __name__ == "__main__":
    unittest.main()
