# -*- coding: utf-8 -*-
"""光标契约、双击样式与定时器注销静态/运行时测试。"""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "desktop_organizer_lite"
sys.path.insert(0, str(ROOT / "src"))

from desktop_organizer_lite import config  # noqa: E402
from desktop_organizer_lite.win32 import api as W  # noqa: E402
from desktop_organizer_lite.win32 import types as T  # noqa: E402
from desktop_organizer_lite.win32.window import Win32Window  # noqa: E402

# 拆分字面量，避免此处文本本身触发禁用符号扫描。
FORBIDDEN = (
    r"\bAUTO[_]TIMER[_]ID\b",
    r"\bAUTO[_]SCAN[_]INTERVAL[_]MS\b",
    r"\bauto[_]organize\b",
    r"\bAUTO[_]TOGGLE\b",
    r"\bscan[_]and[_]organize[_]new\b",
    r"\bIDC[_]WAIT\b",
)


class TestCursorContract(unittest.TestCase):
    """RC-1/RC-2/RC-3/RC-4 修复的静态与运行时契约。"""

    def test_win32_constants(self) -> None:
        """双击类样式、箭头资源 ID 与滚轮消息常量正确。"""
        self.assertEqual(T.CS_DBLCLKS, 0x0008)
        self.assertEqual(T.IDC_ARROW, 32512)
        self.assertEqual(T.WM_LBUTTONDBLCLK, 0x0203)
        self.assertEqual(T.WM_MOUSEWHEEL, 0x020A)
        self.assertEqual(T.WM_SETCURSOR, 0x0020)
        self.assertEqual(T.SHGFI_ICON, 0x000000100)
        self.assertEqual(T.DT_END_ELLIPSIS, 0x00008000)
        self.assertEqual(T.DI_MASK, 0x00000001)
        self.assertEqual(T.DI_IMAGE, 0x00000002)
        self.assertEqual(T.DI_NORMAL, 0x00000003)
        self.assertEqual(config.CLOCK_TIMER_ID, 1)
        self.assertEqual(config.CLOCK_TIMER_MS, 1000)

    def test_window_source_contract(self) -> None:
        """注册类光标与 CS_DBLCLKS，处理 WM_SETCURSOR 且无硬编码定时器 ID。"""
        code = (SRC / "win32" / "window.py").read_text(encoding="utf-8")
        self.assertIn("wnd_class.style = T.CS_DBLCLKS", code)
        self.assertIn("wnd_class.hCursor = W.load_arrow_cursor()", code)
        self.assertIn("if msg == T.WM_SETCURSOR:", code)
        self.assertIn("W.set_arrow_cursor()", code)
        self.assertIn("return 1", code)
        self.assertIn("if msg == T.WM_LBUTTONDBLCLK:", code)
        self.assertIn("if msg == T.WM_MOUSEWHEEL:", code)
        self.assertIn("for tid in tuple(self._timers):", code)
        self.assertIn("self._timers: set[int] = set()", code)
        self.assertNotIn("kill_timer(1)", code)
        self.assertNotIn("kill_timer(2)", code)

    def test_api_cursor_contract(self) -> None:
        """LoadCursorW 使用 MAKEINTRESOURCE 语义并仅提供箭头光标。"""
        code = (SRC / "win32" / "api.py").read_text(encoding="utf-8")
        self.assertIn('LoadCursorW(None, ctypes.c_void_p(T.IDC_ARROW))', code)
        self.assertIn("SetCursor(T.HANDLE(arrow))", code)
        self.assertNotIn("IDC_" + "WAIT", code)

    def test_no_forbidden_auto_symbols_in_source_and_tests(self) -> None:
        """源码与测试全量静态扫描零命中自动整理与忙光标符号。"""
        files = sorted((ROOT / "src").rglob("*.py")) + sorted((ROOT / "tests").rglob("*.py"))
        compiled = [re.compile(pattern) for pattern in FORBIDDEN]
        for path in files:
            content = path.read_text(encoding="utf-8")
            for pattern in compiled:
                self.assertIsNone(pattern.search(content), f"{path} 命中 {pattern.pattern}")

    def test_runtime_arrow_cursor_and_setcursor_contract(self) -> None:
        """运行时 LoadCursorW 返回系统箭头，WM_SETCURSOR 返回 TRUE 并调用 SetCursor。"""
        arrow = W.load_arrow_cursor()
        self.assertGreater(arrow, 0)
        with mock.patch.object(W, "set_arrow_cursor") as set_arrow:
            window = Win32Window.__new__(Win32Window)
            window.hwnd = 0
            window._destroyed = False
            window._timers = set()
            self.assertEqual(window.on_message(T.WM_SETCURSOR, 0, 0), 1)
            set_arrow.assert_called_once_with()

    def test_draw_icon_ex_real_pixels(self) -> None:
        """真实 Win32 DrawIconEx：DI_NORMAL 必须改变像素，diFlags=0 不改变。"""
        if sys.platform != "win32":
            self.skipTest("Windows GDI 绘制测试")
        import ctypes

        from desktop_organizer_lite.win32 import gdi as G

        g32 = ctypes.WinDLL("gdi32", use_last_error=True)
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        g32.CreateCompatibleDC.argtypes = [T.HDC]
        g32.CreateCompatibleDC.restype = T.HDC
        g32.CreateCompatibleBitmap.argtypes = [T.HDC, ctypes.c_int, ctypes.c_int]
        g32.CreateCompatibleBitmap.restype = ctypes.c_void_p
        g32.DeleteDC.argtypes = [T.HDC]
        g32.DeleteDC.restype = T.BOOL
        g32.GetPixel.argtypes = [T.HDC, ctypes.c_int, ctypes.c_int]
        g32.GetPixel.restype = T.COLORREF
        u32.GetDC.argtypes = [T.HWND]
        u32.GetDC.restype = T.HDC
        u32.ReleaseDC.argtypes = [T.HWND, T.HDC]
        u32.ReleaseDC.restype = ctypes.c_int
        bg = 0x00223344
        size = 24

        def changed_pixels(hicon: int, draw) -> int:
            # 必须基于屏幕 DC 建立彩色兼容位图；CreateCompatibleDC(None) 只有 1bpp。
            screen = u32.GetDC(None)
            hdc = g32.CreateCompatibleDC(T.HDC(screen))
            bmp = g32.CreateCompatibleBitmap(T.HDC(screen), size, size)
            old = W.SelectObject(T.HDC(hdc), T.HANDLE(bmp))
            brush = W.CreateSolidBrush(T.COLORREF(bg))
            try:
                rc = T.RECT(0, 0, size, size)
                W.FillRect(T.HDC(hdc), ctypes.byref(rc), T.HBRUSH(brush))
                draw(int(hdc), hicon)
                return sum(
                    1 for y in range(size) for x in range(size)
                    if int(g32.GetPixel(T.HDC(hdc), x, y)) != bg
                )
            finally:
                W.SelectObject(T.HDC(hdc), old)
                W.DeleteObject(T.HANDLE(bmp))
                W.DeleteObject(T.HANDLE(brush))
                g32.DeleteDC(T.HDC(hdc))
                u32.ReleaseDC(None, T.HDC(screen))

        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "图标验证.txt"
            sample.write_text("x", encoding="utf-8")
            hicon = W.get_file_icon(sample)
            self.assertIsNotNone(hicon)
            try:
                self.assertEqual(T.DI_NORMAL, T.DI_MASK | T.DI_IMAGE)
                zero = changed_pixels(
                    int(hicon or 0),
                    lambda dc, icon: W.DrawIconEx(T.HDC(dc), 0, 0, T.HICON(icon),
                                                  size, size, 0, None, T.UINT(0)),
                )
                normal = changed_pixels(
                    int(hicon or 0),
                    lambda dc, icon: W.DrawIconEx(T.HDC(dc), 0, 0, T.HICON(icon),
                                                  size, size, 0, None, T.UINT(T.DI_NORMAL)),
                )
                # 生产路径：win32/gdi.py::draw_icon 内部使用 T.DI_NORMAL。
                gdi_changed = changed_pixels(
                    int(hicon or 0),
                    lambda dc, icon: G.draw_icon(dc, icon, 0, 0, size, size),
                )
                self.assertEqual(zero, 0, "diFlags=0 不应绘制任何像素（缺陷根因）")
                self.assertGreater(normal, 0, "DI_NORMAL 必须真实绘制图标像素")
                self.assertEqual(gdi_changed, normal)
            finally:
                W.destroy_icon(int(hicon or 0))

    def test_destroy_kills_only_tracked_timers(self) -> None:
        """WM_DESTROY 遍历注销 _timers 中的定时器，无硬编码 ID。"""
        window = Win32Window.__new__(Win32Window)
        window.hwnd = 1
        window._destroyed = False
        window._timers = {7, 42}
        window.on_destroy = lambda: None  # type: ignore[method-assign]
        with mock.patch.object(W, "KillTimer") as kill_timer, \
             mock.patch.object(W, "PostQuitMessage"):
            self.assertEqual(window.on_message(T.WM_DESTROY, 0, 0), 0)
        killed = sorted(
            int(getattr(call.args[1], "value", call.args[1]))
            for call in kill_timer.call_args_list
        )
        self.assertEqual(killed, [7, 42])
        self.assertEqual(window._timers, set())
        self.assertTrue(window._destroyed)


if __name__ == "__main__":
    unittest.main()
