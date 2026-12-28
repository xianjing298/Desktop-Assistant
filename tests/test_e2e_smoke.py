# -*- coding: utf-8 -*-
"""端到端冒烟：离线静态扫描、裁剪运行时、图标与安装包产物。"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

# 任何情况下都不允许出现的联网手段（WinHTTP 是唯一允许的通道）。
FORBIDDEN_PATTERNS = (
    r"\bsocket\b",
    r"\brequests\b",
    r"\bftplib\b",
    r"\bsmtplib\b",
    r"\burlmon\b",
    r"\bInternetOpen\w*\b",
    r"\bURLDownloadToFile\w*\b",
)

# 只有「检查更新」的两个模块可以碰网络 API，其余源码一律禁止。
NETWORK_ALLOWED = ("win32/winhttp.py", "core/update.py")
NETWORK_PATTERNS = (
    r"\burllib\b",
    r"\bhttp\.client\b",
    r"\bwininet\b",
    r"\bwinhttp\b",
)

# 拆分字面量，避免测试源码自身触发禁用符号扫描。
FORBIDDEN_AUTO_PATTERNS = (
    r"\bAUTO[_]TIMER[_]ID\b",
    r"\bAUTO[_]SCAN[_]INTERVAL[_]MS\b",
    r"\bauto[_]organize\b",
    r"\bAUTO[_]TOGGLE\b",
    r"\bscan[_]and[_]organize[_]new\b",
    r"\bIDC[_]WAIT\b",
    r"\bauto[_]on\b",
)


class TestE2ESmoke(unittest.TestCase):
    """交付产物与零网络红线冒烟测试。"""

    def test_network_symbols_confined_to_update(self) -> None:
        """网络能力只允许出现在检查更新模块，别处一律零命中。"""
        src = ROOT / "src" / "desktop_organizer_lite"
        files = sorted(src.rglob("*.py"))
        self.assertGreaterEqual(len(files), 17)
        always = [re.compile(pattern) for pattern in FORBIDDEN_PATTERNS]
        update_only = [re.compile(pattern) for pattern in NETWORK_PATTERNS]
        for path in files:
            rel = path.relative_to(src).as_posix()
            content = path.read_text(encoding="utf-8")
            for pattern in always:
                self.assertIsNone(pattern.search(content), f"{path} 命中禁用网络符号 {pattern.pattern}")
            if rel in NETWORK_ALLOWED:
                continue
            for pattern in update_only:
                self.assertIsNone(pattern.search(content), f"{path} 命中禁用网络符号 {pattern.pattern}")

    def test_update_module_present_and_manual_only(self) -> None:
        """检查更新模块存在，且只在设置页按钮里被调用（不自动联网）。"""
        src = ROOT / "src" / "desktop_organizer_lite"
        for rel in NETWORK_ALLOWED:
            self.assertTrue((src / rel).is_file(), f"缺少 {rel}")
        panel = (src / "ui" / "panel.py").read_text(encoding="utf-8")
        self.assertIn("request_update_check", panel)
        # 只有点击命中 HitTarget.UPDATE 才发起检查；启动路径不查更新。
        self.assertIn("elif target == HitTarget.UPDATE:", panel)
        main = (src / "main.py").read_text(encoding="utf-8")
        self.assertNotIn("update", main.lower())

    def test_no_legacy_scan_or_wait_cursor_symbols(self) -> None:
        """源码与测试静态扫描零命中自动整理与忙光标符号。"""
        files = sorted((ROOT / "src").rglob("*.py")) + sorted((ROOT / "tests").rglob("*.py"))
        compiled = [re.compile(pattern) for pattern in FORBIDDEN_AUTO_PATTERNS]
        for path in files:
            content = path.read_text(encoding="utf-8")
            for pattern in compiled:
                self.assertIsNone(pattern.search(content), f"{path} 命中禁用符号 {pattern.pattern}")

    def test_version_consistency(self) -> None:
        """包版本、配置版本与安装脚本版本均为 1.3.4。"""
        from desktop_organizer_lite import APP_VERSION
        from desktop_organizer_lite import config

        self.assertEqual(APP_VERSION, "1.5.7")
        self.assertEqual(config.APP_VERSION, "1.5.7")
        self.assertEqual(config.CLOCK_TIMER_ID, 1)
        iss = (ROOT / "installer" / "DesktopAssistantLite.iss").read_text(encoding="utf-8-sig")
        self.assertIn('#define MyAppVersion "1.5.7"', iss)

    def test_no_hardcoded_project_drive(self) -> None:
        """启动器与脚本使用 %~dp0 相对定位，不硬编码项目盘符。"""
        for name in ("启动-先净桌面助手.bat", "重新构建安装包.bat"):
            text = (ROOT / name).read_bytes().decode("utf-8-sig", errors="replace")
            self.assertIn("%~dp0", text)
        src = ROOT / "src" / "desktop_organizer_lite"
        for path in src.rglob("*.py"):
            content = path.read_text(encoding="utf-8")
            self.assertNotIn("H:\\先净桌面助手", content)

    def test_runtime_trimmed(self) -> None:
        """裁剪运行时包含必需文件且不含 site.py/socket.py。"""
        runtime = ROOT / "build" / "runtime"
        if not runtime.is_dir():
            self.skipTest("尚未运行 tools/build_runtime.py")
        for name in (
            "pythonw.exe", "XianJingDesk.exe", "python313.dll", "python3.dll",
            "vcruntime140.dll",
        ):
            self.assertTrue((runtime / name).is_file(), name)
        self.assertTrue((runtime / "DLLs" / "_ctypes.pyd").is_file())
        self.assertTrue((runtime / "Lib" / "ctypes" / "__init__.py").is_file())
        self.assertFalse((runtime / "Lib" / "site.py").exists())
        self.assertFalse((runtime / "Lib" / "socket.py").exists())
        self.assertFalse((runtime / "Lib" / "urllib").exists())
        self.assertTrue((ROOT / "build" / "app" / "desktop_organizer_lite" / "main.py").is_file())
        self.assertTrue((ROOT / "build" / "app" / "desktop_organizer_lite" / "ui" / "icon_cache.py").is_file())
        self.assertTrue((ROOT / "build" / "app" / "desktop_organizer_lite" / "ui" / "category_container.py").is_file())

    def test_icon_valid(self) -> None:
        """icon.ico 具有合法 ICO 头。"""
        icon = ROOT / "installer" / "icon.ico"
        if not icon.is_file():
            self.skipTest("尚未生成 installer/icon.ico")
        data = icon.read_bytes()
        self.assertEqual(data[:4], b"\x00\x00\x01\x00")
        self.assertGreater(len(data), 1000)

    def test_install_script(self) -> None:
        """安装脚本 UTF-8 BOM 与低权限当前用户安装配置。"""
        iss = ROOT / "installer" / "DesktopAssistantLite.iss"
        data = iss.read_bytes()
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        text = data.decode("utf-8-sig")
        self.assertIn("Unicode True", text)
        self.assertIn('AppName={#MyAppName}', text)
        self.assertIn('#define MyAppName "先净桌面助手"', text)
        self.assertIn("PrivilegesRequired=lowest", text)
        self.assertIn("{localappdata}\\Programs\\XianJingDesktopAssistant", text)
        self.assertIn("{autodesktop}\\先净桌面助手", text)
        self.assertNotIn("先净桌面助手.lnk", text.split("[Icons]")[1].split("[Registry]")[0])
        self.assertIn("OutputBaseFilename=先净桌面助手_Setup", text)
        self.assertIn("Tasks: desktopicon", text)
        self.assertIn("Tasks: startupicon", text)
        self.assertIn("-S -E", text)

    def test_installer_output(self) -> None:
        """ISCC 编译产物存在且为有效 PE 可执行文件。"""
        output = ROOT / "build" / "output" / "先净桌面助手_Setup.exe"
        if not output.is_file():
            self.skipTest("尚未运行 tools/build_installer.py")
        self.assertEqual(output.read_bytes()[:2], b"MZ")
        self.assertGreater(output.stat().st_size, 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
