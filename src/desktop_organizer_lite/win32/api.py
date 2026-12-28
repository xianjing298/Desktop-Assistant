# -*- coding: utf-8 -*-
"""Win32 API 绑定与高层封装。

所有字符串 API 均使用 W 系列（UTF-16LE），并为每个绑定显式声明
``argtypes`` / ``restype``。仅使用 user32/gdi32/shell32/ole32/kernel32
的本地 API，绝不调用任何网络相关 DLL 或函数。
"""

from __future__ import annotations

import ctypes
import os
from pathlib import Path

from . import types as T

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32", use_last_error=True)
_ole32 = ctypes.WinDLL("ole32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_comctl32 = ctypes.WinDLL("comctl32", use_last_error=True)
_msimg32 = ctypes.WinDLL("msimg32", use_last_error=True)


def _bind(dll: ctypes.WinDLL, name: str, argtypes: tuple, restype) -> ctypes._FuncPtr:
    """绑定一个 Win32 函数并设置显式原型。"""
    func = getattr(dll, name)
    func.argtypes = list(argtypes)
    func.restype = restype
    return func


# ---------- user32 ----------
SetProcessDpiAwarenessContext = _bind(
    _user32, "SetProcessDpiAwarenessContext", (ctypes.c_void_p,), T.BOOL
)
SetProcessDPIAware = _bind(_user32, "SetProcessDPIAware", (), T.BOOL)
GetDpiForWindow = _bind(_user32, "GetDpiForWindow", (T.HWND,), T.UINT)
RegisterClassW = _bind(_user32, "RegisterClassW", (ctypes.POINTER(T.WNDCLASSW),), T.ATOM)
UnregisterClassW = _bind(
    _user32, "UnregisterClassW", (ctypes.c_wchar_p, T.HINSTANCE), T.BOOL
)
CreateWindowExW = _bind(
    _user32, "CreateWindowExW",
    (T.DWORD, ctypes.c_wchar_p, ctypes.c_wchar_p, T.DWORD,
     ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
     T.HWND, T.HMENU, T.HINSTANCE, ctypes.c_void_p),
    T.HWND,
)
DestroyWindow = _bind(_user32, "DestroyWindow", (T.HWND,), T.BOOL)
DefWindowProcW = _bind(
    _user32, "DefWindowProcW", (T.HWND, T.UINT, T.WPARAM, T.LPARAM), T.LRESULT
)
GetMessageW = _bind(
    _user32, "GetMessageW", (ctypes.POINTER(T.MSG), T.HWND, T.UINT, T.UINT), T.BOOL
)
TranslateMessage = _bind(_user32, "TranslateMessage", (ctypes.POINTER(T.MSG),), T.BOOL)
DispatchMessageW = _bind(_user32, "DispatchMessageW", (ctypes.POINTER(T.MSG),), T.LRESULT)
PostQuitMessage = _bind(_user32, "PostQuitMessage", (ctypes.c_int,), None)
PostMessageW = _bind(
    _user32, "PostMessageW", (T.HWND, T.UINT, T.WPARAM, T.LPARAM), T.BOOL
)
ShowWindow = _bind(_user32, "ShowWindow", (T.HWND, ctypes.c_int), T.BOOL)
SetWindowPos = _bind(
    _user32, "SetWindowPos",
    (T.HWND, T.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, T.UINT),
    T.BOOL,
)
InvalidateRect = _bind(
    _user32, "InvalidateRect", (T.HWND, ctypes.POINTER(T.RECT), T.BOOL), T.BOOL
)
SetTimer = _bind(
    _user32, "SetTimer", (T.HWND, T.UINT_PTR, T.UINT, ctypes.c_void_p), T.UINT_PTR
)
KillTimer = _bind(_user32, "KillTimer", (T.HWND, T.UINT_PTR), T.BOOL)
BeginPaint = _bind(_user32, "BeginPaint", (T.HWND, ctypes.POINTER(T.PAINTSTRUCT)), T.HDC)
EndPaint = _bind(_user32, "EndPaint", (T.HWND, ctypes.POINTER(T.PAINTSTRUCT)), T.BOOL)
SetLayeredWindowAttributes = _bind(
    _user32, "SetLayeredWindowAttributes",
    (T.HWND, T.COLORREF, ctypes.c_ubyte, T.DWORD), T.BOOL,
)
SetWindowRgn = _bind(_user32, "SetWindowRgn", (T.HWND, T.HRGN, T.BOOL), ctypes.c_int)
GetClientRect = _bind(_user32, "GetClientRect", (T.HWND, ctypes.POINTER(T.RECT)), T.BOOL)
GetWindowRect = _bind(_user32, "GetWindowRect", (T.HWND, ctypes.POINTER(T.RECT)), T.BOOL)
FindWindowW = _bind(_user32, "FindWindowW", (ctypes.c_wchar_p, ctypes.c_wchar_p), T.HWND)
GetWindow = _bind(_user32, "GetWindow", (T.HWND, T.UINT), T.HWND)
GetClassNameW = _bind(_user32, "GetClassNameW", (T.HWND, ctypes.c_wchar_p, ctypes.c_int),
                       ctypes.c_int)

# GetWindow 的取窗口方向常量
GW_HWNDNEXT = 2   # 下方相邻窗口
GW_HWNDPREV = 3   # 上方相邻窗口
GetSystemMetrics = _bind(_user32, "GetSystemMetrics", (ctypes.c_int,), ctypes.c_int)
MonitorFromWindow = _bind(_user32, "MonitorFromWindow", (T.HWND, T.DWORD), T.HANDLE)
GetMonitorInfoW = _bind(
    _user32, "GetMonitorInfoW", (T.HANDLE, ctypes.POINTER(T.MONITORINFO)), T.BOOL
)
RegisterWindowMessageW = _bind(
    _user32, "RegisterWindowMessageW", (ctypes.c_wchar_p,), T.UINT
)
MessageBoxW = _bind(
    _user32, "MessageBoxW", (T.HWND, ctypes.c_wchar_p, ctypes.c_wchar_p, T.UINT), ctypes.c_int
)
SetCapture = _bind(_user32, "SetCapture", (T.HWND,), T.HWND)
ReleaseCapture = _bind(_user32, "ReleaseCapture", (), T.BOOL)
SetForegroundWindow = _bind(_user32, "SetForegroundWindow", (T.HWND,), T.BOOL)
# 原生右键菜单：弹出菜单与遍历菜单项
CreatePopupMenu = _bind(_user32, "CreatePopupMenu", (), T.HMENU)
DestroyMenu = _bind(_user32, "DestroyMenu", (T.HMENU,), T.BOOL)
TrackPopupMenuEx = _bind(
    _user32, "TrackPopupMenuEx",
    (T.HMENU, T.UINT, ctypes.c_int, ctypes.c_int, T.HWND, ctypes.c_void_p),
    ctypes.c_int,
)
GetMenuItemCount = _bind(_user32, "GetMenuItemCount", (T.HMENU,), ctypes.c_int)
GetMenuItemInfoW = _bind(
    _user32, "GetMenuItemInfoW", (T.HMENU, T.UINT, T.BOOL, ctypes.c_void_p), T.BOOL
)
# 全局低级键盘钩子
SetWindowsHookExW = _bind(
    _user32, "SetWindowsHookExW", (ctypes.c_int, T.HOOKPROC, T.HINSTANCE, T.DWORD), T.HANDLE
)
UnhookWindowsHookEx = _bind(_user32, "UnhookWindowsHookEx", (T.HANDLE,), T.BOOL)
CallNextHookEx = _bind(
    _user32, "CallNextHookEx", (T.HANDLE, ctypes.c_int, T.WPARAM, T.LPARAM), T.LRESULT
)
GetCursorPos = _bind(_user32, "GetCursorPos", (ctypes.POINTER(T.POINT),), T.BOOL)
IsWindow = _bind(_user32, "IsWindow", (T.HWND,), T.BOOL)
FillRect = _bind(_user32, "FillRect", (T.HDC, ctypes.POINTER(T.RECT), T.HBRUSH), ctypes.c_int)
# MAKEINTRESOURCE 语义：IDC_ARROW 等整数资源 ID 必须作为指针值传入，
# 因此第二参数绑定为 c_void_p（c_wchar_p 配合 c_void_p 实参会抛 ArgumentError）。
LoadCursorW = _bind(_user32, "LoadCursorW", (T.HANDLE, ctypes.c_void_p), T.HANDLE)
SetCursor = _bind(_user32, "SetCursor", (T.HANDLE,), T.HANDLE)
ScreenToClient = _bind(
    _user32, "ScreenToClient", (T.HWND, ctypes.POINTER(T.POINT)), T.BOOL
)
DrawIconEx = _bind(
    _user32, "DrawIconEx",
    (T.HDC, ctypes.c_int, ctypes.c_int, T.HICON, ctypes.c_int, ctypes.c_int,
     T.UINT, ctypes.c_void_p, T.UINT), T.BOOL,
)
DrawTextW = _bind(
    _user32, "DrawTextW",
    (T.HDC, ctypes.c_wchar_p, ctypes.c_int, ctypes.POINTER(T.RECT), T.UINT), ctypes.c_int,
)
DestroyIcon = _bind(_user32, "DestroyIcon", (T.HICON,), T.BOOL)

# ---------- gdi32 ----------
CreateSolidBrush = _bind(_gdi32, "CreateSolidBrush", (T.COLORREF,), T.HBRUSH)
CreatePen = _bind(_gdi32, "CreatePen", (ctypes.c_int, ctypes.c_int, T.COLORREF), T.HPEN)
CreateFontIndirectW = _bind(
    _gdi32, "CreateFontIndirectW", (ctypes.POINTER(T.LOGFONTW),), T.HFONT
)
DeleteObject = _bind(_gdi32, "DeleteObject", (T.HANDLE,), T.BOOL)
SelectObject = _bind(_gdi32, "SelectObject", (T.HDC, T.HANDLE), T.HANDLE)
SetBkMode = _bind(_gdi32, "SetBkMode", (T.HDC, ctypes.c_int), ctypes.c_int)
SetTextColor = _bind(_gdi32, "SetTextColor", (T.HDC, T.COLORREF), T.COLORREF)
TextOutW = _bind(
    _gdi32, "TextOutW",
    (T.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p, ctypes.c_int), T.BOOL,
)
GetTextExtentPoint32W = _bind(
    _gdi32, "GetTextExtentPoint32W",
    (T.HDC, ctypes.c_wchar_p, ctypes.c_int, ctypes.POINTER(T.SIZE)), T.BOOL,
)
Ellipse = _bind(
    _gdi32, "Ellipse", (T.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int), T.BOOL
)
Rectangle = _bind(
    _gdi32, "Rectangle", (T.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int), T.BOOL
)
RoundRect = _bind(
    _gdi32, "RoundRect",
    (T.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int),
    T.BOOL,
)
MoveToEx = _bind(
    _gdi32, "MoveToEx", (T.HDC, ctypes.c_int, ctypes.c_int, ctypes.POINTER(T.POINT)), T.BOOL
)
LineTo = _bind(_gdi32, "LineTo", (T.HDC, ctypes.c_int, ctypes.c_int), T.BOOL)
CreateCompatibleDC = _bind(_gdi32, "CreateCompatibleDC", (T.HDC,), T.HDC)
DeleteDC = _bind(_gdi32, "DeleteDC", (T.HDC,), T.BOOL)
BitBlt = _bind(
    _gdi32, "BitBlt",
    (T.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
     T.HDC, ctypes.c_int, ctypes.c_int, T.DWORD), T.BOOL,
)

# ---------- msimg32 ----------
AlphaBlend = _bind(
    _msimg32, "AlphaBlend",
    (T.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
     T.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
     T.BLENDFUNCTION), T.BOOL,
)

CreateRoundRectRgn = _bind(
    _gdi32, "CreateRoundRectRgn",
    (ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int),
    T.HRGN,
)

# ---------- shell32 / ole32 / kernel32 ----------
SHGetKnownFolderPath = _bind(
    _shell32, "SHGetKnownFolderPath",
    (ctypes.POINTER(T.GUID), T.DWORD, T.HANDLE, ctypes.POINTER(ctypes.c_void_p)), T.HRESULT,
)
SHGetFileInfoW = _bind(
    _shell32, "SHGetFileInfoW",
    (ctypes.c_wchar_p, T.DWORD, ctypes.POINTER(T.SHFILEINFOW), T.UINT, T.UINT), T.UINT_PTR,
)
SHGetImageList = _bind(
    _shell32, "SHGetImageList",
    (ctypes.c_int, ctypes.POINTER(T.GUID), ctypes.POINTER(ctypes.c_void_p)), T.HRESULT,
)
SHChangeNotify = _bind(
    _shell32, "SHChangeNotify",
    (ctypes.c_long, T.UINT, ctypes.c_void_p, ctypes.c_void_p), None,
)
SHFileOperationW = _bind(
    _shell32, "SHFileOperationW",
    (ctypes.POINTER(T.SHFILEOPSTRUCTW),), ctypes.c_int,
)
ShellExecuteW = _bind(
    _shell32, "ShellExecuteW",
    (T.HWND, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_wchar_p,
     ctypes.c_wchar_p, ctypes.c_int),
    T.HINSTANCE,
)
ImageList_GetIcon = _bind(
    _comctl32, "ImageList_GetIcon", (T.HANDLE, ctypes.c_int, T.UINT), T.HICON
)
CoTaskMemFree = _bind(_ole32, "CoTaskMemFree", (ctypes.c_void_p,), None)
CoInitializeEx = _bind(_ole32, "CoInitializeEx", (ctypes.c_void_p, T.DWORD), T.HRESULT)
CoUninitialize = _bind(_ole32, "CoUninitialize", (), None)
CoCreateInstance = _bind(
    _ole32, "CoCreateInstance",
    (ctypes.POINTER(T.GUID), ctypes.c_void_p, T.DWORD,
     ctypes.POINTER(T.GUID), ctypes.POINTER(ctypes.c_void_p)),
    T.HRESULT,
)
GetFileAttributesW = _bind(_kernel32, "GetFileAttributesW", (ctypes.c_wchar_p,), T.DWORD)
SetFileAttributesW = _bind(_kernel32, "SetFileAttributesW", (ctypes.c_wchar_p, T.DWORD), T.BOOL)
CreateMutexW = _bind(
    _kernel32, "CreateMutexW", (ctypes.c_void_p, T.BOOL, ctypes.c_wchar_p), T.HANDLE
)
ReleaseMutex = _bind(_kernel32, "ReleaseMutex", (T.HANDLE,), T.BOOL)
CloseHandle = _bind(_kernel32, "CloseHandle", (T.HANDLE,), T.BOOL)
GetModuleHandleW = _bind(_kernel32, "GetModuleHandleW", (ctypes.c_wchar_p,), T.HANDLE)


def GET_X_LPARAM(lparam: int) -> int:
    """从 LPARAM 提取有符号 X 坐标。"""
    value = int(lparam) & 0xFFFF
    return value - 0x10000 if value >= 0x8000 else value


def GET_Y_LPARAM(lparam: int) -> int:
    """从 LPARAM 提取有符号 Y 坐标。"""
    value = (int(lparam) >> 16) & 0xFFFF
    return value - 0x10000 if value >= 0x8000 else value


def _call_com_method(obj: int, index: int, argtypes: tuple, *args) -> int:
    """通过 COM 虚函数表调用指定槽位的方法，返回 HRESULT。"""
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
    method = prototype(vtable[index])
    return int(method(obj, *args))


def _degenerate_jumbo(hicon: int) -> bool:
    """判断 jumbo 图标是否是「16×16 小图贴在 256 画布角落」的坏图。

    某些 ICO/.lnk 的 256 索引项只有一小块内容，直接缩放会缩成一个点，
    此时应改用 48 图标列表。
    """
    from . import gdiplus

    extent = gdiplus.content_extent(hicon)
    if not extent:
        return False
    width, height, canvas = extent
    if not canvas:
        return False
    return max(width, height) < int(canvas * 0.4)

class Win32API:
    """高层 Win32 封装，供业务层与 UI 层调用。"""

    @staticmethod
    def set_dpi_awareness() -> None:
        """启用 Per-Monitor V2 DPI 感知，失败时回退系统 DPI 感知。"""
        if not SetProcessDpiAwarenessContext(ctypes.c_void_p(T.DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)):
            SetProcessDPIAware()

    @staticmethod
    def load_arrow_cursor() -> int:
        """返回系统共享 IDC_ARROW 句柄（禁止 DestroyCursor）。"""
        return int(LoadCursorW(None, ctypes.c_void_p(T.IDC_ARROW)) or 0)

    @staticmethod
    def set_arrow_cursor() -> None:
        """立即把当前光标重置为标准箭头。"""
        arrow = Win32API.load_arrow_cursor()
        if arrow:
            SetCursor(T.HANDLE(arrow))

    @staticmethod
    def load_nwse_cursor() -> int:
        """返回系统共享 IDC_SIZENWSE（右下角缩放）光标句柄。"""
        return int(LoadCursorW(None, ctypes.c_void_p(T.IDC_SIZENWSE)) or 0)

    @staticmethod
    def set_nwse_cursor() -> None:
        """把当前光标切换为右下角缩放光标；资源不可用时回退箭头。"""
        cursor = Win32API.load_nwse_cursor()
        if cursor:
            SetCursor(T.HANDLE(cursor))
        else:
            Win32API.set_arrow_cursor()

    @staticmethod
    def get_cursor_pos() -> tuple[int, int]:
        """返回屏幕坐标下的当前光标位置。"""
        point = T.POINT()
        if GetCursorPos(ctypes.byref(point)):
            return (int(point.x), int(point.y))
        return (0, 0)

    @staticmethod
    def screen_to_client(hwnd: int, x: int, y: int) -> tuple[int, int]:
        """把屏幕坐标换算为客户区坐标；失败时原样返回。"""
        point = T.POINT(int(x), int(y))
        if hwnd and ScreenToClient(T.HWND(hwnd), ctypes.byref(point)):
            return (int(point.x), int(point.y))
        return (int(x), int(y))

    @staticmethod
    def get_desktop_path() -> Path:
        """调用 SHGetKnownFolderPath 获取真实桌面路径。"""
        ptr = ctypes.c_void_p()
        hr = SHGetKnownFolderPath(
            ctypes.byref(T.FOLDERID_DESKTOP), T.KF_FLAG_DEFAULT, None, ctypes.byref(ptr)
        )
        if hr != 0 or not ptr.value:
            raise OSError(f"SHGetKnownFolderPath 失败，HRESULT=0x{hr & 0xFFFFFFFF:08X}")
        try:
            return Path(ctypes.wstring_at(ptr.value))
        finally:
            CoTaskMemFree(ptr)

    @staticmethod
    def get_public_desktop_path() -> Path:
        """获取公共桌面路径（C:\\Users\\Public\\Desktop 等），改动需管理员权限。"""
        ptr = ctypes.c_void_p()
        hr = SHGetKnownFolderPath(
            ctypes.byref(T.FOLDERID_PUBLIC_DESKTOP), T.KF_FLAG_DEFAULT, None, ctypes.byref(ptr)
        )
        if hr != 0 or not ptr.value:
            raise OSError(f"SHGetKnownFolderPath 失败，HRESULT=0x{hr & 0xFFFFFFFF:08X}")
        try:
            return Path(ctypes.wstring_at(ptr.value))
        finally:
            CoTaskMemFree(ptr)

    @staticmethod
    def is_user_admin() -> bool:
        """当前进程是否以管理员身份运行。"""
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except (AttributeError, OSError):
            return False

    @staticmethod
    def get_file_attributes(path: Path | str) -> int:
        """返回 GetFileAttributesW 结果，失败时返回 INVALID_FILE_ATTRIBUTES。"""
        return int(GetFileAttributesW(str(path)))

    @staticmethod
    def add_file_attributes(path: Path | str, attributes: int) -> bool:
        """在现有属性上追加属性位（如隐藏）；已是目标状态时直接返回 True。"""
        try:
            current = int(GetFileAttributesW(str(path)))
            if current == T.INVALID_FILE_ATTRIBUTES:
                return False
            if current & int(attributes) == int(attributes):
                return True
            return bool(SetFileAttributesW(str(path), current | int(attributes)))
        except OSError:
            return False

    @staticmethod
    def get_file_icon(path: Path | str, use_file_attributes: bool = False) -> int | None:
        """SHGetFileInfoW(SHGFI_ICON|SHGFI_LARGEICON) 提取系统大图标。

        返回的 HICON 归调用方所有，须由 DestroyIcon 释放；失败返回 None。
        .lnk 需 use_file_attributes=False 以解析目标程序图标。
        """
        flags = T.SHGFI_ICON | T.SHGFI_LARGEICON
        if use_file_attributes:
            flags |= T.SHGFI_USEFILEATTRIBUTES
        info = T.SHFILEINFOW()
        try:
            ret = SHGetFileInfoW(str(path), 0, ctypes.byref(info), ctypes.sizeof(info), flags)
            if not ret or not info.hIcon:
                return None
            return int(info.hIcon)
        except (OSError, ValueError):
            return None

    @staticmethod
    def get_file_icon_hd(path: Path | str, use_file_attributes: bool = False) -> int | None:
        """通过系统「超大图标」图像列表提取 48×48 图标，供大尺寸渲染使用。

        任何一步不可用（无 COM、无图像列表、索引越界）都回退到
        ``get_file_icon`` 的 32×32 大图标，保证图标永不缺失。
        """
        try:
            info = T.SHFILEINFOW()
            flags = T.SHGFI_SYSICONINDEX
            if use_file_attributes:
                flags |= T.SHGFI_USEFILEATTRIBUTES
            ret = SHGetFileInfoW(
                str(path), 0, ctypes.byref(info), ctypes.sizeof(info), flags
            )
            if ret:
                image_list = ctypes.c_void_p()
                hr = SHGetImageList(
                    T.SHIL_EXTRALARGE,
                    ctypes.byref(T.IID_IIMAGELIST),
                    ctypes.byref(image_list),
                )
                if hr == 0 and image_list.value:
                    hicon = ImageList_GetIcon(
                        T.HANDLE(image_list.value), int(info.iIcon), T.ILD_TRANSPARENT
                    )
                    if hicon:
                        return int(hicon)
        except (OSError, ValueError, AttributeError):
            pass
        try:
            return Win32API.get_file_icon(path, use_file_attributes)
        except (OSError, ValueError):
            return None

    @staticmethod
    def get_file_icon_jumbo(path: Path | str, use_file_attributes: bool = False) -> int | None:
        """优先提取 256×256「超大图标」(SHIL_JUMBO)，逐级回退 48×48 与 32×32。

        高清渲染依赖足够大的源图：256 缩到 18/24/30/38 都平滑，
        而 48 甚至 32 的源在任何非整数倍缩放下都会出现锯齿。
        """
        try:
            info = T.SHFILEINFOW()
            flags = T.SHGFI_SYSICONINDEX
            if use_file_attributes:
                flags |= T.SHGFI_USEFILEATTRIBUTES
            ret = SHGetFileInfoW(
                str(path), 0, ctypes.byref(info), ctypes.sizeof(info), flags
            )
            if ret:
                for shil in (T.SHIL_JUMBO, T.SHIL_EXTRALARGE):
                    image_list = ctypes.c_void_p()
                    hr = SHGetImageList(
                        shil, ctypes.byref(T.IID_IIMAGELIST), ctypes.byref(image_list)
                    )
                    if hr == 0 and image_list.value:
                        hicon = ImageList_GetIcon(
                            T.HANDLE(image_list.value), int(info.iIcon), T.ILD_TRANSPARENT
                        )
                        if hicon:
                            if shil == T.SHIL_JUMBO and _degenerate_jumbo(int(hicon)):
                                # 小图贴在 256 画布角落的坏图：丢弃后回退 48 列表。
                                DestroyIcon(T.HICON(hicon))
                                continue
                            return int(hicon)
        except (OSError, ValueError, AttributeError):
            pass
        try:
            return Win32API.get_file_icon(path, use_file_attributes)
        except (OSError, ValueError):
            return None

    @staticmethod
    def destroy_icon(hicon: int) -> None:
        """释放 SHGetFileInfoW 返回的自有 HICON。"""
        if hicon:
            DestroyIcon(T.HICON(hicon))

    @staticmethod
    def delete_object(handle: int) -> None:
        """释放 GDI 对象（位图/画刷/字体）。"""
        if handle:
            DeleteObject(T.HANDLE(handle))

    @staticmethod
    def draw_bitmap_alpha(
        hdc: int, hbitmap: int, x: int, y: int, cx: int, cy: int, scratch_dc: int,
    ) -> bool:
        """用 AlphaBlend 把 32bpp 预乘 alpha 位图合成到目标 DC。

        相比 DrawIconEx，这条路径在分层窗口上也能正确做逐像素 alpha 合成，
        不会把透明区域画成黑块。
        """
        if not hbitmap or not scratch_dc:
            return False
        old = SelectObject(T.HDC(scratch_dc), T.HANDLE(hbitmap))
        try:
            blend = T.BLENDFUNCTION(T.AC_SRC_OVER, 0, 255, T.AC_SRC_ALPHA)
            ok = AlphaBlend(
                T.HDC(hdc), x, y, cx, cy,
                T.HDC(scratch_dc), 0, 0, cx, cy, blend,
            )
            return bool(ok)
        finally:
            SelectObject(T.HDC(scratch_dc), old)

    @staticmethod
    def draw_bitmap(
        hdc: int, hbitmap: int, x: int, y: int, cx: int, cy: int, scratch_dc: int,
    ) -> bool:
        """用 BitBlt(SRCCOPY) 把不透明位图贴到目标 DC。"""
        if not hbitmap or not scratch_dc:
            return False
        old = SelectObject(T.HDC(scratch_dc), T.HANDLE(hbitmap))
        try:
            return bool(BitBlt(
                T.HDC(hdc), x, y, cx, cy, T.HDC(scratch_dc), 0, 0, T.SRCCOPY,
            ))
        finally:
            SelectObject(T.HDC(scratch_dc), old)

    @staticmethod
    def draw_icon(hdc: int, hicon: int, x: int, y: int, cx: int, cy: int) -> None:
        """DrawIconEx 缩放绘制 HICON；hicon 为 0 时静默跳过。"""
        if hicon:
            DrawIconEx(T.HDC(hdc), x, y, T.HICON(hicon), cx, cy, 0, None, T.DI_NORMAL)

    @staticmethod
    def draw_text_ellipsis(
        hdc: int, rect: tuple[int, int, int, int], text: str, color: int,
        size_px: int = 10, bold: bool = False, align: int = T.DT_CENTER,
    ) -> None:
        """使用 DrawTextW 单行绘制省略文本（调用方需自行选中字体）。"""
        if not text:
            return
        rc = T.RECT(*rect)
        flags = T.DT_SINGLELINE | T.DT_END_ELLIPSIS | T.DT_VCENTER | T.DT_NOPREFIX | align
        W.SetBkMode(T.HDC(hdc), T.TRANSPARENT)
        W.SetTextColor(T.HDC(hdc), T.COLORREF(color))
        DrawTextW(T.HDC(hdc), text, len(text), ctypes.byref(rc), T.UINT(flags))

    @staticmethod
    def shell_open(path: Path | str) -> bool:
        """使用 ShellExecuteW 打开目录或文件。"""
        return Win32API.shell_execute(str(path), "open")

    @staticmethod
    def shell_execute(file: str, verb: str = "open") -> bool:
        """执行 ShellExecuteW；返回值大于 32 表示成功。"""
        handle = ShellExecuteW(None, verb, file, None, None, T.SW_SHOWNORMAL)
        return int(handle or 0) > 32

    @staticmethod
    def set_window_topmost(hwnd: int, on: bool) -> None:
        """切换窗口置顶状态，不激活窗口、不改变窗口位置。"""
        flag = T.SWP_NOACTIVATE | T.SWP_NOMOVE | T.SWP_NOSIZE
        insert_after = T.HWND(-1) if on else T.HWND(-2)  # HWND_TOPMOST / HWND_NOTOPMOST
        SetWindowPos(T.HWND(hwnd), insert_after, 0, 0, 0, 0, flag)

    @staticmethod
    def set_window_top(hwnd: int) -> None:
        """把窗口移到普通窗口最上层（不激活、不改尺寸）。"""
        if not hwnd:
            return
        flag = T.SWP_NOACTIVATE | T.SWP_NOMOVE | T.SWP_NOSIZE
        SetWindowPos(T.HWND(hwnd), T.HWND(0), 0, 0, 0, 0, flag)

    @staticmethod
    def set_window_bottom(hwnd: int) -> None:
        """把窗口沉到普通窗口最下层（不激活、不改尺寸）。"""
        if not hwnd:
            return
        flag = T.SWP_NOACTIVATE | T.SWP_NOMOVE | T.SWP_NOSIZE
        SetWindowPos(T.HWND(hwnd), T.HWND(1), 0, 0, 0, 0, flag)

    @staticmethod
    def set_window_above_desktop(hwnd: int) -> bool:
        """把窗口放在桌面窗口正上方：低于所有普通窗口，但不会被桌面盖住。

        直接 SetWindowPos(HWND_BOTTOM) 会把窗口压到 Progman 之下，全屏程序退出、
        桌面重排之后就再也看不见，必须等外壳自己把桌面沉下去才重新露出来。
        这里改为插到「桌面窗口上方最近的一个窗口」之下，位置稳定。
        """
        if not hwnd:
            return False
        desktop = int(FindWindowW("Progman", None) or 0)
        if not desktop:
            desktop = int(FindWindowW("WorkerW", None) or 0)
        if not desktop:
            Win32API.set_window_bottom(hwnd)
            return False
        above = int(GetWindow(T.HWND(desktop), GW_HWNDPREV) or 0)
        if above == int(hwnd):
            return True
        flag = T.SWP_NOACTIVATE | T.SWP_NOMOVE | T.SWP_NOSIZE
        # 桌面之上没有别的窗口时退回「沉到最底」，此时面板本来就在桌面正上方。
        insert_after = T.HWND(above) if above else T.HWND(1)
        SetWindowPos(T.HWND(hwnd), insert_after, 0, 0, 0, 0, flag)
        return True

    @staticmethod
    def window_below_is_desktop(hwnd: int) -> bool:
        """窗口下方紧邻的是否就是桌面窗口（用来判断「贴着桌面」的位置是否还对）。"""
        if not hwnd:
            return False
        below = int(GetWindow(T.HWND(hwnd), GW_HWNDNEXT) or 0)
        if not below:
            return False
        name = ctypes.create_unicode_buffer(64)
        if not GetClassNameW(T.HWND(below), name, 64):
            return False
        return name.value in ("Progman", "WorkerW")

    @staticmethod
    def get_foreground_window() -> int:
        """当前前台窗口句柄；用来判断「用户切走了 / 切回桌面了」。"""
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.GetForegroundWindow.restype = ctypes.c_void_p
            return int(user32.GetForegroundWindow() or 0)
        except Exception:
            return 0

    @staticmethod
    def notify_directory_changed(path: Path | str) -> None:
        """通知 Explorer 目录内容已变更，刷新桌面图标缓存。"""
        text = ctypes.c_wchar_p(str(path))
        SHChangeNotify(
            T.SHCNE_UPDATEDIR,
            T.SHCNF_PATHW,
            ctypes.cast(text, ctypes.c_void_p),
            None,
        )

    @staticmethod
    def message_box(title: str, text: str) -> int:
        """显示阻断式错误消息框（仅限启动致命错误）。"""
        return int(MessageBoxW(None, text, title, T.MB_OK | T.MB_ICONERROR))

    @staticmethod
    def message_box_ex(text: str, title: str, flags: int, hwnd: int = 0) -> int:
        """带按钮组合与所属窗口的消息框，返回用户点击的按钮 ID。"""
        owner = T.HWND(hwnd) if hwnd else None
        return int(MessageBoxW(owner, text, title, T.UINT(flags)))

    @staticmethod
    def register_window_message(name: str) -> int:
        """注册系统范围自定义消息号。"""
        return int(RegisterWindowMessageW(name))

    @staticmethod
    def broadcast_message(msg: int) -> None:
        """广播消息以唤醒已有单实例。"""
        PostMessageW(T.HWND_BROADCAST, T.UINT(msg), 0, 0)

    @staticmethod
    def get_work_area() -> tuple[int, int, int, int]:
        """返回主显示器工作区 (left, top, right, bottom) 物理像素。"""
        monitor = MonitorFromWindow(None, T.MONITOR_DEFAULTTOPRIMARY)
        info = T.MONITORINFO()
        info.cbSize = ctypes.sizeof(T.MONITORINFO)
        if monitor and GetMonitorInfoW(monitor, ctypes.byref(info)):
            rc = info.rcWork
            return (rc.left, rc.top, rc.right, rc.bottom)
        return (0, 0, GetSystemMetrics(T.SM_CXSCREEN), GetSystemMetrics(T.SM_CYSCREEN))

    @staticmethod
    def target_is_folder(path: Path | str) -> bool:
        """判断快捷方式目标是否为文件夹：走 IShellLinkW 解析目标路径再判断。"""
        target, _arguments = Win32API.get_shortcut_info(path)
        if not target:
            return False
        try:
            return Path(os.path.expandvars(target)).is_dir()
        except OSError:
            return False

    @staticmethod
    def get_shortcut_info(path: Path | str) -> tuple[str, str]:
        """通过 IShellLinkW/IPersistFile 读取 .lnk 的目标路径与参数。

        失败返回空二元组，不影响分类流程。
        """
        hr = CoInitializeEx(None, T.COINIT_APARTMENTTHREADED)
        must_uninit = hr == 0
        shell_link = ctypes.c_void_p()
        persist_file = ctypes.c_void_p()
        try:
            hr = CoCreateInstance(
                ctypes.byref(T.CLSID_SHELL_LINK), None, T.CLSCTX_INPROC_SERVER,
                ctypes.byref(T.IID_ISHELLLINKW), ctypes.byref(shell_link),
            )
            if hr != 0 or not shell_link.value:
                return ("", "")
            hr = _call_com_method(
                shell_link.value, 0,
                (ctypes.POINTER(T.GUID), ctypes.POINTER(ctypes.c_void_p)),
                ctypes.byref(T.IID_IPERSISTFILE), ctypes.byref(persist_file),
            )
            if hr != 0 or not persist_file.value:
                return ("", "")
            hr = _call_com_method(
                persist_file.value, 5, (ctypes.c_wchar_p, T.DWORD), str(path), 0
            )
            if hr != 0:
                return ("", "")
            target_buf = ctypes.create_unicode_buffer(T.MAX_PATH * 2)
            hr = _call_com_method(
                shell_link.value, 3,
                (ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p),
                target_buf, len(target_buf), None,
            )
            args_buf = ctypes.create_unicode_buffer(T.MAX_PATH * 2)
            hr_args = _call_com_method(
                shell_link.value, 10,
                (ctypes.c_wchar_p, ctypes.c_int),
                args_buf, len(args_buf),
            )
            return (
                target_buf.value if hr == 0 else "",
                args_buf.value if hr_args == 0 else "",
            )
        except (OSError, ValueError, IndexError):
            return ("", "")
        finally:
            if persist_file.value:
                try:
                    _call_com_method(persist_file.value, 2, ())
                except (OSError, ValueError, IndexError):
                    pass
            if shell_link.value:
                try:
                    _call_com_method(shell_link.value, 2, ())
                except (OSError, ValueError, IndexError):
                    pass
            if must_uninit:
                CoUninitialize()


    @staticmethod
    def get_module_handle() -> int:
        """当前进程的模块句柄（安装 WH_KEYBOARD_LL 时必需）。"""
        return int(GetModuleHandleW(None) or 0)

    @staticmethod
    def set_foreground_window(hwnd: int) -> bool:
        """把窗口设为前台（原生菜单宿主窗口用，保证点别处能关掉菜单）。"""
        if not hwnd:
            return False
        return bool(SetForegroundWindow(T.HWND(hwnd)))

    @staticmethod
    def recycle_path(path: Path | str) -> bool:
        """把单个文件/文件夹移进回收站（可恢复），不弹系统确认框。

        走 SHFileOperationW + FOF_ALLOWUNDO：删除后仍能在回收站里找回来，
        比 os.remove 安全。返回 True 表示系统已接受该操作。
        """
        target = str(path)
        if not target:
            return False
        # pFrom 必须是「\0 分隔、以额外 \0 结尾」的双零结尾字符串。
        buffer = ctypes.create_unicode_buffer(target, len(target) + 2)
        op = T.SHFILEOPSTRUCTW()
        op.hwnd = None
        op.wFunc = T.FO_DELETE
        op.pFrom = ctypes.cast(buffer, ctypes.c_void_p)
        op.pTo = None
        op.fFlags = (
            T.FOF_ALLOWUNDO | T.FOF_NOCONFIRMATION | T.FOF_SILENT
            | T.FOF_NOERRORUI | T.FOF_NOCONFIRMMKDIR
        )
        op.fAnyOperationsAborted = 0
        op.hNameMappings = None
        op.lpszProgressTitle = None
        try:
            code = int(SHFileOperationW(ctypes.byref(op)))
        except OSError:
            return False
        return code == 0 and not int(op.fAnyOperationsAborted)

set_dpi_awareness = Win32API.set_dpi_awareness
load_arrow_cursor = Win32API.load_arrow_cursor
set_arrow_cursor = Win32API.set_arrow_cursor
load_nwse_cursor = Win32API.load_nwse_cursor
set_nwse_cursor = Win32API.set_nwse_cursor
get_cursor_pos = Win32API.get_cursor_pos
screen_to_client = Win32API.screen_to_client
get_desktop_path = Win32API.get_desktop_path
get_public_desktop_path = Win32API.get_public_desktop_path
is_user_admin = Win32API.is_user_admin
get_file_attributes = Win32API.get_file_attributes
add_file_attributes = Win32API.add_file_attributes
get_file_icon = Win32API.get_file_icon
get_file_icon_hd = Win32API.get_file_icon_hd
get_file_icon_jumbo = Win32API.get_file_icon_jumbo
destroy_icon = Win32API.destroy_icon
draw_icon = Win32API.draw_icon
draw_bitmap_alpha = Win32API.draw_bitmap_alpha
draw_bitmap = Win32API.draw_bitmap
delete_object = Win32API.delete_object
draw_text_ellipsis = Win32API.draw_text_ellipsis
shell_open = Win32API.shell_open
shell_execute = Win32API.shell_execute
set_window_topmost = Win32API.set_window_topmost
set_window_top = Win32API.set_window_top
set_window_bottom = Win32API.set_window_bottom
set_window_above_desktop = Win32API.set_window_above_desktop
window_below_is_desktop = Win32API.window_below_is_desktop
get_foreground_window = Win32API.get_foreground_window
notify_directory_changed = Win32API.notify_directory_changed
message_box = Win32API.message_box
message_box_ex = Win32API.message_box_ex
register_window_message = Win32API.register_window_message
get_module_handle = Win32API.get_module_handle
set_foreground_window = Win32API.set_foreground_window
recycle_path = Win32API.recycle_path
broadcast_message = Win32API.broadcast_message
get_work_area = Win32API.get_work_area
get_shortcut_info = Win32API.get_shortcut_info
GetIconInfo = _bind(_user32, "GetIconInfo", (T.HICON, ctypes.POINTER(T.ICONINFO)), T.BOOL)
GetObjectW = _bind(_gdi32, "GetObjectW", (T.HANDLE, ctypes.c_int, ctypes.c_void_p), ctypes.c_int)


def icon_natural_size(hicon: int) -> tuple[int, int]:
    """读取 HICON 内位图的实际像素尺寸；失败返回 (0, 0)。"""
    if not hicon:
        return (0, 0)
    info = T.ICONINFO()
    try:
        if not GetIconInfo(T.HICON(int(hicon)), ctypes.byref(info)):
            return (0, 0)
        width = height = 0
        if info.hbmColor:
            bitmap = T.BITMAP()
            if GetObjectW(info.hbmColor, ctypes.sizeof(bitmap), ctypes.byref(bitmap)):
                width, height = int(bitmap.bmWidth), int(bitmap.bmHeight)
        if not width and info.hbmMask:
            bitmap = T.BITMAP()
            if GetObjectW(info.hbmMask, ctypes.sizeof(bitmap), ctypes.byref(bitmap)):
                width, height = int(bitmap.bmWidth), int(bitmap.bmHeight)
        return (width, height)
    except (OSError, ValueError):
        return (0, 0)
    finally:
        for handle in (info.hbmColor, info.hbmMask):
            if handle:
                DeleteObject(T.HANDLE(handle))


def force_dib_opaque(bits_address: int, width: int, height: int) -> None:
    """把 32 位 DIB 的 alpha 通道整片置为不透明（GDI 填充不会写 alpha）。"""
    if not bits_address or width <= 0 or height <= 0:
        return
    count = int(width) * int(height)
    try:
        view = memoryview(
            (ctypes.c_ubyte * count * 4).from_address(int(bits_address))
        ).cast("B")
        view[3::4] = b"\xff" * count
    except (ValueError, TypeError):
        return


def flatten_icon(hicon: int, canvas: int, background: int) -> tuple[int, int, int]:
    """把图标按原始尺寸画到 canvas×canvas 的 32 位 DIB 上（底色填 background）。

    返回 (hbitmap, hdc, bits_address)；调用方负责 DeleteObject/DeleteDC。
    """
    from .layered import _BitmapInfo  # 复用同一套 BITMAPINFO 定义

    side = max(1, int(canvas))
    info = _BitmapInfo()
    header = info.bmiHeader
    header.biSize = ctypes.sizeof(header)
    header.biWidth = side
    header.biHeight = -side
    header.biPlanes = 1
    header.biBitCount = 32
    header.biCompression = 0
    bits = ctypes.c_void_p()
    dc = int(CreateCompatibleDC(T.HDC(0)) or 0)
    if not dc:
        return (0, 0, 0)
    bitmap = int(
        CreateDIBSection(T.HDC(dc), ctypes.byref(info), T.UINT(0), ctypes.byref(bits), T.HANDLE(0), T.DWORD(0)) or 0
    )
    if not bitmap or not bits.value:
        DeleteDC(T.HDC(dc))
        return (0, 0, 0)
    SelectObject(T.HDC(dc), T.HANDLE(bitmap))
    # 直接铺底色：GDI 的 FillRect 不写 alpha，改用像素写入，颜色与 alpha 一起就位。
    color = int(background) & 0xFFFFFFFF
    pixel = bytes((color & 0xFF, (color >> 8) & 0xFF, (color >> 16) & 0xFF, 0xFF))
    try:
        view = memoryview(
            (ctypes.c_ubyte * side * side * 4).from_address(int(bits.value))
        ).cast("B")
        view[:] = pixel * (side * side)
    except (ValueError, TypeError):
        pass
    return (bitmap, dc, int(bits.value))


# --- 分层窗口离屏呈现所需的补充绑定（GDI 位图 / 屏幕合成） ---
GetDC = _bind(_user32, "GetDC", (T.HWND,), T.HDC)
ReleaseDC = _bind(_user32, "ReleaseDC", (T.HWND, T.HDC), ctypes.c_int)
GdiFlush = _bind(_gdi32, "GdiFlush", (), T.BOOL)
CreateDIBSection = _bind(
    _gdi32,
    "CreateDIBSection",
    (T.HDC, ctypes.c_void_p, T.UINT, ctypes.POINTER(ctypes.c_void_p), T.HANDLE, T.DWORD),
    T.HANDLE,
)
UpdateLayeredWindow = _bind(
    _user32,
    "UpdateLayeredWindow",
    (
        T.HWND,
        T.HDC,
        ctypes.POINTER(T.POINT),
        ctypes.POINTER(T.SIZE),
        T.HDC,
        ctypes.POINTER(T.POINT),
        T.DWORD,
        ctypes.POINTER(T.BLENDFUNCTION),
        T.DWORD,
    ),
    T.BOOL,
)