# -*- coding: utf-8 -*-
"""自绘右键弹出菜单（分类卡片增删用）。

面板是 WS_EX_NOACTIVATE 置顶工具窗，系统 TrackPopupMenu 在非前台窗口上
容易不响应外部点击，因此这里用一个独立的小弹窗自己画菜单：点击外部、
按 Esc 或窗口失焦都会关闭，返回被选中的项键名。
"""

from __future__ import annotations

import ctypes

from ..win32 import api as W
from ..win32 import gdi as G
from ..win32 import types as T
from . import theme

ITEM_HEIGHT = 26
PADDING_X = 12
PADDING_Y = 6
CLASS_NAME = "DesktopOrganizerContextMenu"

_proc_ref: T.WNDPROC | None = None
_registry: dict[int, "ContextMenu"] = {}


def _text_width(label: str) -> int:
    """粗估文本像素宽度：中文按 12px、其它按 7px 计。"""
    width = 0
    for char in label:
        width += 12 if ord(char) > 0x2E80 else 7
    return width


def _global_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
    """全局窗口过程，按 HWND 分发到菜单实例。"""
    menu = _registry.get(int(hwnd))
    if menu is None:
        return int(W.DefWindowProcW(T.HWND(hwnd), T.UINT(msg), T.WPARAM(wparam), T.LPARAM(lparam)))
    try:
        return int(menu.on_message(msg, wparam, lparam))
    except Exception:  # noqa: BLE001 - 菜单异常不得终止消息循环
        return int(W.DefWindowProcW(T.HWND(hwnd), T.UINT(msg), T.WPARAM(wparam), T.LPARAM(lparam)))


class ContextMenu:
    """一次性的弹出菜单：show_at() 阻塞运行，返回选中项键名或 None。"""

    def __init__(self, items: list[tuple[str, str, bool]]) -> None:
        """items 为 (键名, 显示文本, 是否可用) 列表。"""
        self.items = list(items)
        self.hwnd: int = 0
        self.hover: int = -1
        self.result: str | None = None
        self._closed: bool = False
        width = max([_text_width(label) for _key, label, _on in self.items] + [80])
        self.w: int = width + PADDING_X * 2
        self.h: int = PADDING_Y * 2 + ITEM_HEIGHT * len(self.items)

    def _register(self) -> None:
        """注册菜单窗口类（仅一次，保活 WNDPROC）。"""
        global _proc_ref
        if _proc_ref is not None:
            return
        _proc_ref = T.WNDPROC(_global_proc)
        wnd_class = T.WNDCLASSW()
        wnd_class.style = 0
        wnd_class.lpfnWndProc = _proc_ref
        wnd_class.cbClsExtra = 0
        wnd_class.cbWndExtra = 0
        wnd_class.hInstance = None
        wnd_class.hIcon = None
        wnd_class.hCursor = W.load_arrow_cursor()
        wnd_class.hbrBackground = None
        wnd_class.lpszMenuName = None
        wnd_class.lpszClassName = CLASS_NAME
        W.RegisterClassW(ctypes.byref(wnd_class))

    def show_at(self, screen_x: int, screen_y: int) -> str | None:
        """在屏幕坐标处弹出菜单并运行局部消息循环，返回选中项键名。"""
        self._register()
        left, top, right, bottom = W.get_work_area()
        x = min(max(screen_x, left), max(left, right - self.w))
        y = min(max(screen_y, top), max(top, bottom - self.h))
        hwnd = W.CreateWindowExW(
            T.DWORD(T.WS_EX_TOOLWINDOW | T.WS_EX_TOPMOST),
            CLASS_NAME, "菜单",
            T.DWORD(T.WS_POPUP | T.WS_VISIBLE),
            x, y, self.w, self.h,
            None, None, None, None,
        )
        if not hwnd:
            return None
        self.hwnd = int(hwnd)
        _registry[self.hwnd] = self
        self.gdi = G.GdiResources(96)
        W.ShowWindow(T.HWND(self.hwnd), T.SW_SHOW)
        W.InvalidateRect(T.HWND(self.hwnd), None, False)
        self._pump()
        self.gdi.close()
        _registry.pop(self.hwnd, None)
        return self.result

    def _pump(self) -> None:
        """局部消息循环：菜单关闭前持续分发线程消息（面板照常重绘）。"""
        msg = T.MSG()
        while not self._closed:
            result = W.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if result <= 0:
                break
            W.TranslateMessage(ctypes.byref(msg))
            W.DispatchMessageW(ctypes.byref(msg))

    def _close(self, key: str | None) -> None:
        """记录结果并销毁菜单窗口（重复调用只保留第一次结果）。"""
        if self._closed:
            return
        self.result = key
        self._closed = True
        if self.hwnd:
            W.DestroyWindow(T.HWND(self.hwnd))

    def _item_at(self, x: int, y: int) -> int:
        """返回坐标所在菜单项序号，越界返回 -1。"""
        if not (0 <= y < PADDING_Y + ITEM_HEIGHT * len(self.items)):
            return -1
        index = (y - PADDING_Y) // ITEM_HEIGHT
        return index if 0 <= index < len(self.items) else -1

    def on_message(self, msg: int, wparam: int, lparam: int) -> int:
        """处理绘制、悬停、点击与失焦关闭。"""
        if self._closed:
            return 0
        if msg == T.WM_PAINT:
            self._paint()
            return 0
        if msg == T.WM_ERASEBKGND:
            return 1
        if msg == T.WM_MOUSEMOVE:
            index = self._item_at(W.GET_X_LPARAM(lparam), W.GET_Y_LPARAM(lparam))
            if index != self.hover:
                self.hover = index
                W.InvalidateRect(T.HWND(self.hwnd), None, False)
            return 0
        if msg in (T.WM_LBUTTONDOWN, T.WM_LBUTTONUP):
            x, y = W.GET_X_LPARAM(lparam), W.GET_Y_LPARAM(lparam)
            index = self._item_at(x, y)
            if msg == T.WM_LBUTTONUP and index >= 0:
                key, _label, enabled = self.items[index]
                if enabled:
                    self._close(key)
            return 0
        if msg == T.WM_KEYDOWN and int(wparam) == T.VK_ESCAPE:
            self._close(None)
            return 0
        if msg == T.WM_ACTIVATE and (int(wparam) & 0xFFFF) == T.WA_INACTIVE:
            self._close(None)
            return 0
        if msg == T.WM_KILLFOCUS:
            self._close(None)
            return 0
        return int(W.DefWindowProcW(T.HWND(self.hwnd), T.UINT(msg), T.WPARAM(wparam), T.LPARAM(lparam)))

    def _paint(self) -> None:
        """绘制背景、分隔线与各项文本（禁用项灰显）。"""
        ps = T.PAINTSTRUCT()
        hdc = W.BeginPaint(T.HWND(self.hwnd), ctypes.byref(ps))
        try:
            G.fill_rect(hdc, (0, 0, self.w, self.h), theme.CARD_COLOR, self.gdi)
            for index, (_key, label, enabled) in enumerate(self.items):
                top = PADDING_Y + index * ITEM_HEIGHT
                if index == self.hover and enabled:
                    G.fill_rect(
                        hdc, (2, top, self.w - 2, top + ITEM_HEIGHT),
                        theme.ACCENT_BG, self.gdi,
                    )
                color = theme.TEXT_MAIN if enabled else theme.TEXT_SUB
                G.draw_text(
                    hdc, PADDING_X, top + 6, label, color, self.gdi, 12,
                    index == self.hover and enabled,
                )
        finally:
            W.EndPaint(T.HWND(self.hwnd), ctypes.byref(ps))


__all__ = ["ContextMenu"]