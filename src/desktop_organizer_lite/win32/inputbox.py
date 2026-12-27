# -*- coding: utf-8 -*-
"""极简单行文本输入对话框（用于新增分类命名）。

用内存中构造的 DLGTEMPLATE + CreateDialogIndirectParam 实现真正的模态
对话框，因此回车确定、Esc 取消、Tab 切换都由系统对话管理器负责，不需要
自己写消息循环；不依赖任何第三方 GUI 库。
"""

from __future__ import annotations

import ctypes
import struct
from ctypes import wintypes as wt
from typing import Callable

from . import types as T

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_INT_PTR = ctypes.c_ssize_t
_DLGPROC = ctypes.WINFUNCTYPE(_INT_PTR, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

_DialogBoxIndirectParamW = _user32.DialogBoxIndirectParamW
_DialogBoxIndirectParamW.argtypes = (
    wt.HINSTANCE, ctypes.c_void_p, wt.HWND, _DLGPROC, wt.LPARAM,
)
_DialogBoxIndirectParamW.restype = _INT_PTR

_EndDialog = _user32.EndDialog
_EndDialog.argtypes = (wt.HWND, _INT_PTR)
_EndDialog.restype = wt.BOOL

_GetDlgItem = _user32.GetDlgItem
_GetDlgItem.argtypes = (wt.HWND, ctypes.c_int)
_GetDlgItem.restype = wt.HWND

_GetDlgItemTextW = _user32.GetDlgItemTextW
_GetDlgItemTextW.argtypes = (wt.HWND, ctypes.c_int, wt.LPWSTR, ctypes.c_int)
_GetDlgItemTextW.restype = wt.UINT

_SetDlgItemTextW = _user32.SetDlgItemTextW
_SetDlgItemTextW.argtypes = (wt.HWND, ctypes.c_int, wt.LPCWSTR)
_SetDlgItemTextW.restype = wt.BOOL

_SendDlgItemMessageW = _user32.SendDlgItemMessageW
_SendDlgItemMessageW.argtypes = (wt.HWND, ctypes.c_int, wt.UINT, wt.WPARAM, wt.LPARAM)
_SendDlgItemMessageW.restype = wt.LPARAM

_SetForegroundWindow = _user32.SetForegroundWindow
_SetForegroundWindow.argtypes = (wt.HWND,)
_SetForegroundWindow.restype = wt.BOOL

_SetFocus = _user32.SetFocus
_SetFocus.argtypes = (wt.HWND,)
_SetFocus.restype = wt.HWND

_SetWindowLongPtrW = _user32.SetWindowLongPtrW
_SetWindowLongPtrW.argtypes = (wt.HWND, ctypes.c_int, ctypes.c_ssize_t)
_SetWindowLongPtrW.restype = ctypes.c_ssize_t

_GetWindowLongPtrW = _user32.GetWindowLongPtrW
_GetWindowLongPtrW.argtypes = (wt.HWND, ctypes.c_int)
_GetWindowLongPtrW.restype = ctypes.c_ssize_t

_MessageBoxW = _user32.MessageBoxW
_MessageBoxW.argtypes = (wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.UINT)
_MessageBoxW.restype = ctypes.c_int

_GetModuleHandleW = _kernel32.GetModuleHandleW
_GetModuleHandleW.argtypes = (wt.LPCWSTR,)
_GetModuleHandleW.restype = wt.HMODULE

EDIT_ID = 1001
EM_SETSEL = 0x00B1
BS_DEFPUSHBUTTON = 0x00000001
WS_CAPTION = 0x00C00000
WS_SYSMENU = 0x00080000


def _wsz(text: str) -> bytes:
    """UTF-16LE 以 NUL 结尾的字符串。"""
    return text.encode("utf-16-le") + b"\x00\x00"


def _pad4(buffer: bytearray) -> bytes:
    """返回对齐到 DWORD 边界所需的填充字节。"""
    return b"\x00" * ((4 - len(buffer) % 4) % 4)


def _item(style: int, x: int, y: int, cx: int, cy: int, ident: int,
          cls: str, text: str, extra_style: int = 0) -> bytes:
    """构造一个 DLGITEMTEMPLATE。"""
    data = struct.pack(
        "<IIhhhhH", style, extra_style, x, y, cx, cy, ident & 0xFFFF
    )
    data += _wsz(cls) + _wsz(text) + b"\x00\x00"
    return data


def build_template(title: str, prompt: str, initial: str) -> bytes:
    """构造 240x96 对话单位的单行输入对话框模板。"""
    style = (
        T.DS_SETFONT | T.DS_MODALFRAME | T.DS_CENTER
        | T.WS_POPUP | WS_CAPTION | WS_SYSMENU
    )
    buffer = bytearray()
    buffer += struct.pack(
        "<IIhhhhh", style, T.WS_EX_DLGMODALFRAME | T.WS_EX_TOPMOST, 4, 0, 0, 240, 96
    )
    buffer += b"\x00\x00"          # 无菜单资源
    buffer += b"\x00\x00"          # 使用默认窗口类
    buffer += _wsz(title)
    buffer += struct.pack("<h", 9)  # 字号
    buffer += _wsz("Microsoft YaHei UI")

    buffer += _pad4(buffer)
    buffer += _item(T.WS_CHILD | T.WS_VISIBLE, 8, 10, 224, 16, -1, "STATIC", prompt)
    buffer += _pad4(buffer)
    buffer += _item(
        T.WS_CHILD | T.WS_VISIBLE | T.WS_BORDER | T.WS_TABSTOP | T.ES_AUTOHSCROLL,
        8, 34, 224, 16, EDIT_ID, "EDIT", initial,
    )
    buffer += _pad4(buffer)
    buffer += _item(
        T.WS_CHILD | T.WS_VISIBLE | T.WS_TABSTOP | BS_DEFPUSHBUTTON,
        128, 62, 50, 16, T.IDOK, "BUTTON", "确定",
    )
    buffer += _pad4(buffer)
    buffer += _item(
        T.WS_CHILD | T.WS_VISIBLE | T.WS_TABSTOP,
        182, 62, 50, 16, T.IDCANCEL, "BUTTON", "取消",
    )
    return bytes(buffer)


class _TextInputDialog:
    """承载一次输入会话的对话框对象。"""

    def __init__(
        self,
        title: str,
        prompt: str,
        initial: str,
        max_length: int,
        validator: Callable[[str], str | None] | None,
    ) -> None:
        self.title = title
        self.prompt = prompt
        self.initial = initial
        self.max_length = max(1, int(max_length))
        self.validator = validator
        self.result: str | None = None
        self._template = build_template(title, prompt, initial)
        self._proc = _DLGPROC(self._on_message)

    def _on_message(self, hwnd, msg, wparam, lparam) -> int:
        """对话框消息处理：初始化、确定（带校验）与取消。"""
        if msg == T.WM_INITDIALOG:
            _SetWindowLongPtrW(hwnd, T.DWLP_USER, int(lparam))
            _SetDlgItemTextW(hwnd, EDIT_ID, self.initial)
            _SendDlgItemMessageW(hwnd, EDIT_ID, T.EM_SETLIMITTEXT, self.max_length, 0)
            _SendDlgItemMessageW(hwnd, EDIT_ID, EM_SETSEL, 0, -1)
            _SetForegroundWindow(hwnd)
            _SetFocus(_GetDlgItem(hwnd, EDIT_ID))
            return 1
        if msg == T.WM_COMMAND:
            identifier = int(wparam) & 0xFFFF
            if identifier == T.IDOK:
                buffer = ctypes.create_unicode_buffer(self.max_length + 4)
                _GetDlgItemTextW(hwnd, EDIT_ID, buffer, self.max_length + 4)
                value = buffer.value
                error = self.validator(value) if self.validator else None
                if error:
                    _MessageBoxW(hwnd, error, self.title, T.MB_OK | T.MB_ICONWARNING)
                    _SetFocus(_GetDlgItem(hwnd, EDIT_ID))
                    return 1
                self.result = value
                _EndDialog(hwnd, 1)
                return 1
            if identifier == T.IDCANCEL:
                _EndDialog(hwnd, 0)
                return 1
            return 0
        if msg == T.WM_CLOSE:
            _EndDialog(hwnd, 0)
            return 1
        return 0

    def run(self, owner: int = 0) -> str | None:
        """以模态方式运行对话框，返回输入文本或 None。"""
        handle = _GetModuleHandleW(None)
        buffer = ctypes.create_string_buffer(self._template, len(self._template))
        code = _DialogBoxIndirectParamW(
            handle, ctypes.cast(buffer, ctypes.c_void_p), wt.HWND(owner),
            self._proc, 0,
        )
        return self.result if code > 0 else None


def ask_text(
    owner: int,
    title: str,
    prompt: str,
    initial: str = "",
    max_length: int = 6,
    validator: Callable[[str], str | None] | None = None,
) -> str | None:
    """弹出单行输入框；用户取消返回 None。"""
    return _TextInputDialog(title, prompt, initial, max_length, validator).run(owner)


__all__ = ["ask_text", "build_template"]