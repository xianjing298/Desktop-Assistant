# -*- coding: utf-8 -*-
"""分层窗口离屏画布：整窗口先画进 32 位 DIB，再用 UpdateLayeredWindow 呈现。

Windows 上带 WS_EX_LAYERED 的窗口如果直接往窗口 DC 贴位图，位图区域会被
整块合成成黑色；改为「先在离屏 DIB 上完成全部绘制，再一次性提交合成」可以
绕开该限制，同时保留整体的半透明观感。
"""

from __future__ import annotations

import ctypes

from . import api as W
from . import types as T

ULW_ALPHA = 0x00000002
BI_RGB = 0
DIB_RGB_COLORS = 0


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", T.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", T.WORD),
        ("biBitCount", T.WORD),
        ("biCompression", T.DWORD),
        ("biSizeImage", T.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", T.DWORD),
        ("biClrImportant", T.DWORD),
    ]


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("bmiHeader", _BitmapInfoHeader), ("bmiColors", T.DWORD * 3)]


class LayeredSurface:
    """持有与窗口同尺寸的 32 位 DIB 及其内存 DC。"""

    def __init__(self) -> None:
        self.width = 0
        self.height = 0
        self.dc = 0
        self.bitmap = 0
        self.resized = False
        self._previous = 0
        self._bits = 0
        self._screen_dc = 0

    def ensure(self, width: int, height: int) -> int:
        """确保离屏 DIB 与请求尺寸一致，返回可绘制的内存 DC。"""
        width = max(1, int(width))
        height = max(1, int(height))
        if self.dc and (self.width, self.height) == (width, height):
            self.resized = False
            return self.dc
        self._release_bitmap()
        if not self.dc:
            self.dc = int(W.CreateCompatibleDC(T.HDC(0)) or 0)
            if not self.dc:
                return 0
        info = _BitmapInfo()
        header = info.bmiHeader
        header.biSize = ctypes.sizeof(_BitmapInfoHeader)
        header.biWidth = width
        # 负高度表示自上而下的行序，与绘制坐标系一致。
        header.biHeight = -height
        header.biPlanes = 1
        header.biBitCount = 32
        header.biCompression = BI_RGB
        bits = ctypes.c_void_p()
        bitmap = W.CreateDIBSection(
            T.HDC(self.dc), ctypes.byref(info), T.UINT(DIB_RGB_COLORS),
            ctypes.byref(bits), T.HANDLE(0), T.DWORD(0),
        )
        if not bitmap or not bits.value:
            return 0
        self.bitmap = int(bitmap)
        self._bits = int(bits.value)
        self._previous = int(W.SelectObject(T.HDC(self.dc), T.HANDLE(bitmap)) or 0)
        self.width = width
        self.height = height
        self.resized = True
        return self.dc

    def clear(self) -> None:
        """把画布清成全透明黑，供下一帧完整重绘。"""
        if not self._bits:
            return
        view = memoryview((ctypes.c_ubyte * self.width * self.height * 4).from_address(self._bits))
        view[:] = bytes(len(view))

    def opaque(self) -> None:
        """把 alpha 通道置为不透明，整体透明度交给 SourceConstantAlpha 控制。"""
        if not self._bits:
            return
        count = self.width * self.height
        view = memoryview((ctypes.c_ubyte * count * 4).from_address(self._bits)).cast("B")
        view[3::4] = b"\xff" * count

    def present(self, hwnd: int, x: int, y: int, alpha: int = 230) -> bool:
        """把整帧提交给系统合成。"""
        if not self.dc or not hwnd:
            return False
        if not self._screen_dc:
            self._screen_dc = int(W.GetDC(T.HWND(0)) or 0)
        W.GdiFlush()
        self.opaque()
        dst = T.POINT(int(x), int(y))
        size = T.SIZE(self.width, self.height)
        src = T.POINT(0, 0)
        blend = T.BLENDFUNCTION(0, 0, max(0, min(255, int(alpha))), T.AC_SRC_ALPHA)
        ok = W.UpdateLayeredWindow(
            T.HWND(int(hwnd)),
            T.HDC(self._screen_dc),
            ctypes.byref(dst),
            ctypes.byref(size),
            T.HDC(self.dc),
            ctypes.byref(src),
            T.DWORD(0),
            ctypes.byref(blend),
            T.DWORD(ULW_ALPHA),
        )
        return bool(ok)

    def _release_bitmap(self) -> None:
        if self.bitmap:
            if self.dc and self._previous:
                W.SelectObject(T.HDC(self.dc), T.HANDLE(self._previous))
            W.DeleteObject(T.HANDLE(self.bitmap))
        self.bitmap = 0
        self._previous = 0
        self._bits = 0
        self.width = 0
        self.height = 0

    def release(self) -> None:
        """释放全部 GDI 资源。"""
        self._release_bitmap()
        if self.dc:
            W.DeleteDC(T.HDC(self.dc))
            self.dc = 0
        if self._screen_dc:
            W.ReleaseDC(T.HWND(0), T.HDC(self._screen_dc))
            self._screen_dc = 0