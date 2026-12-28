# -*- coding: utf-8 -*-
"""调用 Windows 原生右键菜单（IContextMenu）。

容器里的图标右键要能看到系统菜单（打开方式、复制、属性、压缩……），
这里按 Explorer 的做法走一遍 shell COM：SHParseDisplayName → 父
IShellFolder::GetUIObjectOf(IContextMenu) → QueryContextMenu →
TrackPopupMenuEx → InvokeCommand。

面板本身是 WS_EX_NOACTIVATE，永远不是前台窗口，而 TrackPopupMenuEx
在非前台窗口上弹出会「点了别处不消失」，因此这里临时建一个可激活的
小窗口做菜单宿主，用完立刻销毁。
"""

from __future__ import annotations

import ctypes

from . import api as W
from . import types as T

_sh = ctypes.WinDLL("shell32", use_last_error=True)

_sh.SHParseDisplayName.argtypes = (
    ctypes.c_wchar_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
    ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
)
_sh.SHParseDisplayName.restype = ctypes.c_long
_sh.SHBindToParent.argtypes = (
    ctypes.c_void_p, ctypes.POINTER(T.GUID),
    ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p),
)
_sh.SHBindToParent.restype = ctypes.c_long


class _MenuItemInfo(ctypes.Structure):
    """GetMenuItemInfoW 只看 fType 判断分隔线。"""

    _fields_ = [
        ("cbSize", T.UINT),
        ("fMask", T.UINT),
        ("fType", T.UINT),
        ("fState", T.UINT),
        ("wID", T.UINT),
        ("hSubMenu", T.HMENU),
        ("hbmpChecked", T.HANDLE),
        ("hbmpUnchecked", T.HANDLE),
        ("dwItemData", ctypes.c_size_t),
        ("dwTypeData", ctypes.c_wchar_p),
        ("cch", T.UINT),
        ("hbmpItem", T.HANDLE),
    ]


class _InvokeInfo(ctypes.Structure):
    """CMINVOKECOMMANDINFO：lpVerb 以 MAKEINTRESOURCE 形式传命令号。"""

    _fields_ = [
        ("cbSize", T.DWORD),
        ("fMask", T.DWORD),
        ("hwnd", T.HWND),
        ("lpVerb", ctypes.c_void_p),
        ("lpParameters", ctypes.c_char_p),
        ("lpDirectory", ctypes.c_char_p),
        ("nShow", ctypes.c_int),
    ]


_TEMP_CLASS = "DesktopOrganizerMenuHost"
_temp_proc_ref: T.WNDPROC | None = None


def _temp_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
    """菜单宿主窗口：纯占位，不画任何东西。"""
    return int(W.DefWindowProcW(T.HWND(hwnd), T.UINT(msg), T.WPARAM(wparam), T.LPARAM(lparam)))


def _create_host(screen_x: int, screen_y: int) -> int:
    """创建一个 1×1 的可激活置顶小窗，用来承载系统菜单。"""
    global _temp_proc_ref
    if _temp_proc_ref is None:
        _temp_proc_ref = T.WNDPROC(_temp_proc)
        wc = T.WNDCLASSW()
        wc.style = 0
        wc.lpfnWndProc = _temp_proc_ref
        wc.cbClsExtra = 0
        wc.cbWndExtra = 0
        wc.hInstance = None
        wc.hIcon = None
        wc.hCursor = W.load_arrow_cursor()
        wc.hbrBackground = None
        wc.lpszMenuName = None
        wc.lpszClassName = _TEMP_CLASS
        W.RegisterClassW(ctypes.byref(wc))
    hwnd = W.CreateWindowExW(
        T.DWORD(T.WS_EX_TOOLWINDOW | T.WS_EX_TOPMOST),
        _TEMP_CLASS, "菜单宿主",
        T.DWORD(T.WS_POPUP),
        screen_x, screen_y, 1, 1,
        None, None, None, None,
    )
    if not hwnd:
        return 0
    W.ShowWindow(T.HWND(hwnd), T.SW_SHOWNA)
    W.set_foreground_window(hwnd)
    return int(hwnd)


def show_shell_menu(path: str, screen_x: int, screen_y: int) -> bool:
    """在该路径上弹出系统右键菜单；用户选了命令就执行，返回是否有动作。"""
    hr = W.CoInitializeEx(None, T.COINIT_APARTMENTTHREADED)
    must_uninit = hr == 0
    pidl = ctypes.c_void_p()
    parent = ctypes.c_void_p()
    child = ctypes.c_void_p()
    menu = ctypes.c_void_p()
    hmenu = 0
    host = 0
    invoked = False
    try:
        hr = _sh.SHParseDisplayName(
            ctypes.c_wchar_p(str(path)), None, ctypes.byref(pidl), 0, None,
        )
        if hr != 0 or not pidl.value:
            return False
        hr = _sh.SHBindToParent(
            pidl, ctypes.byref(T.IID_ISHELLFOLDER),
            ctypes.byref(parent), ctypes.byref(child),
        )
        if hr != 0 or not parent.value:
            return False
        child_array = (ctypes.c_void_p * 1)(child.value)
        hr = _call(parent.value, 10, (
            T.HWND, T.UINT, ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(T.GUID), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
        ), None, 1, child_array, ctypes.byref(T.IID_ICONTEXTMENU), None,
            ctypes.byref(menu))
        if hr != 0 or not menu.value:
            return False
        hmenu = int(W.CreatePopupMenu() or 0)
        if not hmenu:
            return False
        hr = _call(menu.value, 3, (T.HMENU, T.UINT, T.UINT, T.UINT, T.UINT),
                   hmenu, 0, 1, 0x7FFF, 0)
        if hr < 0:
            return False
        if not _has_commands(hmenu):
            return False
        host = _create_host(screen_x, screen_y)
        flags = T.TPM_RETURNCMD | T.TPM_RIGHTBUTTON
        command = int(W.TrackPopupMenuEx(
            T.HMENU(hmenu), T.UINT(flags), screen_x, screen_y,
            T.HWND(host) if host else None, None,
        ))
        if not command:
            return False
        info = _InvokeInfo()
        info.cbSize = ctypes.sizeof(_InvokeInfo)
        info.fMask = 0
        info.hwnd = T.HWND(host) if host else None
        info.lpVerb = ctypes.c_void_p(command - 1)  # MAKEINTRESOURCE(command - 1)
        info.lpParameters = None
        info.lpDirectory = None
        info.nShow = T.SW_SHOWNORMAL
        hr = _call(menu.value, 4, (ctypes.POINTER(_InvokeInfo),), ctypes.byref(info))
        invoked = hr >= 0
        return invoked
    except (OSError, ValueError, AttributeError):
        return False
    finally:
        if host:
            W.DestroyWindow(T.HWND(host))
        if hmenu:
            W.DestroyMenu(T.HMENU(hmenu))
        if menu.value:
            try:
                _call(menu.value, 2, ())
            except (OSError, ValueError, AttributeError):
                pass
        if parent.value:
            try:
                _call(parent.value, 2, ())
            except (OSError, ValueError, AttributeError):
                pass
        if pidl.value:
            W.CoTaskMemFree(pidl)
        if must_uninit:
            W.CoUninitialize()


def _call(obj: int, index: int, argtypes: tuple, *args) -> int:
    """按虚函数表槽位调用 COM 方法，返回 HRESULT。"""
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
    method = prototype(vtable[index])
    return int(method(obj, *args))


def _has_commands(hmenu: int) -> bool:
    """菜单里是否真有可用项（避免弹出一个空菜单）。"""
    info = _MenuItemInfo()
    info.cbSize = ctypes.sizeof(_MenuItemInfo)
    info.fMask = T.MIIM_FTYPE
    count = int(W.GetMenuItemCount(T.HMENU(hmenu)))
    for index in range(max(count, 0)):
        if W.GetMenuItemInfoW(T.HMENU(hmenu), T.UINT(index), T.BOOL(1), ctypes.byref(info)):
            if not (int(info.fType) & T.MFT_SEPARATOR):
                return True
    return False


__all__ = ["show_shell_menu"]
