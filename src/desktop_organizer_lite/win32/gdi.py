# -*- coding: utf-8 -*-
"""GDI 资源缓存与绘制辅助函数，所有句柄在 WM_DESTROY 统一释放。"""

from __future__ import annotations

import ctypes

from . import api as W
from . import types as T
from ..ui import theme


class GdiResources:
    """缓存画刷、字体与画笔，避免每秒创建/泄漏 GDI 对象。"""

    def __init__(self, dpi: int = 96) -> None:
        self.dpi: int = max(96, int(dpi))
        self.brushes: dict[int, int] = {}
        self.fonts: dict[tuple[int, bool, bool], int] = {}
        self.pens: dict[tuple[int, int], int] = {}
        self._alpha_dc: int = 0

    def scale(self, px: int) -> int:
        """逻辑像素转物理像素。"""
        return round(px * self.dpi / 96)

    def brush(self, color: int) -> int:
        """获取或创建纯色画刷。"""
        if color not in self.brushes:
            handle = W.CreateSolidBrush(T.COLORREF(color))
            if not handle:
                raise OSError("CreateSolidBrush 失败")
            self.brushes[color] = int(handle)
        return self.brushes[color]

    def pen(self, color: int, width: int = 1) -> int:
        """获取或创建画笔。"""
        key = (color, width)
        if key not in self.pens:
            handle = W.CreatePen(T.PS_SOLID, self.scale(width), T.COLORREF(color))
            if not handle:
                raise OSError("CreatePen 失败")
            self.pens[key] = int(handle)
        return self.pens[key]

    def font(self, size_px: int, bold: bool = False, mono: bool = False) -> int:
        """获取或创建指定逻辑像素高度的字形。"""
        key = (size_px, bold, mono)
        if key not in self.fonts:
            logfont = T.LOGFONTW()
            logfont.lfHeight = -self.scale(size_px)
            logfont.lfWeight = T.FW_BOLD if bold else T.FW_NORMAL
            logfont.lfCharSet = T.DEFAULT_CHARSET
            logfont.lfOutPrecision = T.OUT_TT_PRECIS
            logfont.lfClipPrecision = T.CLIP_DEFAULT_PRECIS
            logfont.lfQuality = T.CLEARTYPE_QUALITY
            logfont.lfPitchAndFamily = T.DEFAULT_PITCH | T.FF_DONTCARE
            face = theme.MONO_FAMILY if mono else theme.FONT_FAMILY
            logfont.lfFaceName = face
            handle = W.CreateFontIndirectW(ctypes.byref(logfont))
            if not handle:
                raise OSError("CreateFontIndirectW 失败")
            self.fonts[key] = int(handle)
        return self.fonts[key]

    def alpha_dc(self, hdc: int) -> int:
        """返回用于 AlphaBlend 的临时内存 DC（惰性创建，close 时释放）。"""
        if not self._alpha_dc:
            self._alpha_dc = int(W.CreateCompatibleDC(T.HDC(hdc)) or 0)
        return self._alpha_dc

    def close(self) -> None:
        """释放全部缓存的 GDI 对象（WM_DESTROY 调用）。"""
        for handle in self.brushes.values():
            W.DeleteObject(T.HANDLE(handle))
        for handle in self.fonts.values():
            W.DeleteObject(T.HANDLE(handle))
        for handle in self.pens.values():
            W.DeleteObject(T.HANDLE(handle))
        self.brushes.clear()
        self.fonts.clear()
        self.pens.clear()
        if self._alpha_dc:
            W.DeleteDC(T.HDC(self._alpha_dc))
            self._alpha_dc = 0


def fill_rect(hdc: int, rect: tuple[int, int, int, int], color: int, gdi: GdiResources) -> None:
    """用缓存画刷填充矩形。"""
    rc = T.RECT(*rect)
    W.FillRect(T.HDC(hdc), ctypes.byref(rc), T.HBRUSH(gdi.brush(color)))


def round_rect(
    hdc: int, rect: tuple[int, int, int, int], color: int,
    radius_px: int, gdi: GdiResources,
) -> None:
    """绘制圆角实心矩形。"""
    old_brush = W.SelectObject(T.HDC(hdc), T.HANDLE(gdi.brush(color)))
    old_pen = W.SelectObject(T.HDC(hdc), T.HANDLE(gdi.pen(color)))
    try:
        radius = gdi.scale(radius_px)
        W.RoundRect(
            T.HDC(hdc), rect[0], rect[1], rect[2], rect[3],
            radius * 2, radius * 2,
        )
    finally:
        W.SelectObject(T.HDC(hdc), old_pen)
        W.SelectObject(T.HDC(hdc), old_brush)


def draw_text(
    hdc: int, x: int, y: int, text: str, color: int,
    gdi: GdiResources, size_px: int = 14, bold: bool = False, mono: bool = False,
) -> None:
    """以透明背景绘制文本，结束后恢复原字体。"""
    if not text:
        return
    old_font = W.SelectObject(T.HDC(hdc), T.HANDLE(gdi.font(size_px, bold, mono)))
    try:
        W.SetBkMode(T.HDC(hdc), T.TRANSPARENT)
        W.SetTextColor(T.HDC(hdc), T.COLORREF(color))
        W.TextOutW(T.HDC(hdc), x, y, text, len(text))
    finally:
        W.SelectObject(T.HDC(hdc), old_font)


def draw_text_ellipsis(
    hdc: int, rect: tuple[int, int, int, int], text: str, color: int,
    gdi: GdiResources, size_px: int = 10, bold: bool = False,
    align: int = T.DT_CENTER,
) -> None:
    """在 rect 内单行绘制文本，超长自动省略号；绘制完恢复原字体与 BkMode。"""
    if not text:
        return
    rc = T.RECT(*rect)
    flags = T.DT_SINGLELINE | T.DT_END_ELLIPSIS | T.DT_VCENTER | T.DT_NOPREFIX | align
    old_font = W.SelectObject(T.HDC(hdc), T.HANDLE(gdi.font(size_px, bold)))
    try:
        W.SetBkMode(T.HDC(hdc), T.TRANSPARENT)
        W.SetTextColor(T.HDC(hdc), T.COLORREF(color))
        W.DrawTextW(T.HDC(hdc), text, len(text), ctypes.byref(rc), T.UINT(flags))
    finally:
        W.SelectObject(T.HDC(hdc), old_font)


def draw_icon(hdc: int, hicon: int, x: int, y: int, cx: int, cy: int) -> None:
    """DrawIconEx 缩放绘制 HICON；hicon 为 0 时静默跳过。"""
    if hicon:
        W.DrawIconEx(T.HDC(hdc), x, y, T.HICON(hicon), cx, cy, 0, None, T.DI_NORMAL)


def draw_bitmap(hdc: int, hbitmap: int, x: int, y: int, cx: int, cy: int, gdi: GdiResources) -> bool:
    """贴不透明位图（图标已按底色预合成）。"""
    if not hbitmap:
        return False
    return W.draw_bitmap(hdc, hbitmap, x, y, cx, cy, gdi.alpha_dc(hdc))


def draw_bitmap_alpha(
    hdc: int, hbitmap: int, x: int, y: int, cx: int, cy: int, gdi: GdiResources,
) -> bool:
    """用 AlphaBlend 合成 32bpp 图标位图（分层窗口下也不会出现黑底）。"""
    if not hbitmap:
        return False
    return W.draw_bitmap_alpha(hdc, hbitmap, x, y, cx, cy, gdi.alpha_dc(hdc))


def text_size(hdc: int, text: str, gdi: GdiResources, size_px: int, bold: bool = False, mono: bool = False) -> tuple[int, int]:
    """测量文本物理尺寸。"""
    size = T.SIZE()
    old_font = W.SelectObject(T.HDC(hdc), T.HANDLE(gdi.font(size_px, bold, mono)))
    try:
        W.GetTextExtentPoint32W(T.HDC(hdc), text, len(text), ctypes.byref(size))
        return (int(size.cx), int(size.cy))
    finally:
        W.SelectObject(T.HDC(hdc), old_font)


def draw_circle(
    hdc: int, cx: int, cy: int, radius: int,
    fill_color: int, border_color: int, gdi: GdiResources,
) -> None:
    """绘制带边框的实心圆。"""
    old_brush = W.SelectObject(T.HDC(hdc), T.HANDLE(gdi.brush(fill_color)))
    old_pen = W.SelectObject(T.HDC(hdc), T.HANDLE(gdi.pen(border_color)))
    try:
        W.Ellipse(T.HDC(hdc), cx - radius, cy - radius, cx + radius, cy + radius)
    finally:
        W.SelectObject(T.HDC(hdc), old_pen)
        W.SelectObject(T.HDC(hdc), old_brush)


def draw_line(
    hdc: int, x1: int, y1: int, x2: int, y2: int,
    color: int, gdi: GdiResources, width: int = 1,
) -> None:
    """绘制线段并恢复原画笔。"""
    old_pen = W.SelectObject(T.HDC(hdc), T.HANDLE(gdi.pen(color, width)))
    try:
        W.MoveToEx(T.HDC(hdc), x1, y1, None)
        W.LineTo(T.HDC(hdc), x2, y2)
    finally:
        W.SelectObject(T.HDC(hdc), old_pen)
