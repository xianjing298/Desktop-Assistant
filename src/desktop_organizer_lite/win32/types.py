# -*- coding: utf-8 -*-
"""Win32 ctypes 类型别名、结构体、常量与消息号。

所有句柄在 64 位下统一使用 ``c_void_p``，WPARAM/LPARAM/LRESULT 使用
``c_size_t`` / ``c_ssize_t``，避免句柄截断导致崩溃。
"""

from __future__ import annotations

import ctypes

HANDLE = ctypes.c_void_p
HWND = ctypes.c_void_p
HDC = ctypes.c_void_p
HBRUSH = ctypes.c_void_p
HFONT = ctypes.c_void_p
HPEN = ctypes.c_void_p
HRGN = ctypes.c_void_p
HMENU = ctypes.c_void_p
HINSTANCE = ctypes.c_void_p
HICON = ctypes.c_void_p
ATOM = ctypes.c_uint16
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
LRESULT = ctypes.c_ssize_t
UINT = ctypes.c_uint
UINT_PTR = ctypes.c_size_t
BOOL = ctypes.c_int
DWORD = ctypes.c_uint32
WORD = ctypes.c_uint16
COLORREF = ctypes.c_uint32
HRESULT = ctypes.c_long
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, HWND, UINT, WPARAM, LPARAM)


class RECT(ctypes.Structure):
    """Win32 RECT 结构体。"""

    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class POINT(ctypes.Structure):
    """Win32 POINT 结构体。"""

    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class SIZE(ctypes.Structure):
    """Win32 SIZE 结构体。"""

    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class MSG(ctypes.Structure):
    """Win32 MSG 结构体。"""

    _fields_ = [
        ("hwnd", HWND),
        ("message", UINT),
        ("wParam", WPARAM),
        ("lParam", LPARAM),
        ("time", DWORD),
        ("pt", POINT),
    ]


class WNDCLASSW(ctypes.Structure):
    """Win32 WNDCLASSW 结构体。"""

    _fields_ = [
        ("style", UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", HINSTANCE),
        ("hIcon", HICON),
        ("hCursor", HANDLE),
        ("hbrBackground", HBRUSH),
        ("lpszMenuName", ctypes.c_wchar_p),
        ("lpszClassName", ctypes.c_wchar_p),
    ]


class PAINTSTRUCT(ctypes.Structure):
    """Win32 PAINTSTRUCT 结构体。"""

    _fields_ = [
        ("hdc", HDC),
        ("fErase", BOOL),
        ("rcPaint", RECT),
        ("fRestore", BOOL),
        ("fIncUpdate", BOOL),
        ("rgbReserved", ctypes.c_ubyte * 32),
    ]


class LOGFONTW(ctypes.Structure):
    """Win32 LOGFONTW 结构体（UTF-16 字体名）。"""

    _fields_ = [
        ("lfHeight", ctypes.c_long),
        ("lfWidth", ctypes.c_long),
        ("lfEscapement", ctypes.c_long),
        ("lfOrientation", ctypes.c_long),
        ("lfWeight", ctypes.c_long),
        ("lfItalic", ctypes.c_ubyte),
        ("lfUnderline", ctypes.c_ubyte),
        ("lfStrikeOut", ctypes.c_ubyte),
        ("lfCharSet", ctypes.c_ubyte),
        ("lfOutPrecision", ctypes.c_ubyte),
        ("lfClipPrecision", ctypes.c_ubyte),
        ("lfQuality", ctypes.c_ubyte),
        ("lfPitchAndFamily", ctypes.c_ubyte),
        ("lfFaceName", ctypes.c_wchar * 32),
    ]


class SHFILEINFOW(ctypes.Structure):
    """Win32 SHFILEINFOW 结构体（SHGetFileInfoW 文件图标查询）。"""

    _fields_ = [
        ("hIcon", HICON),
        ("iIcon", ctypes.c_int),
        ("dwAttributes", DWORD),
        ("szDisplayName", ctypes.c_wchar * 260),
        ("szTypeName", ctypes.c_wchar * 80),
    ]


class GUID(ctypes.Structure):
    """Win32 GUID 结构体。"""

    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class BITMAP(ctypes.Structure):
    """GetObjectW 读取位图信息用的 BITMAP 结构（不含调色板）。"""

    _fields_ = [
        ("bmType", ctypes.c_long),
        ("bmWidth", ctypes.c_long),
        ("bmHeight", ctypes.c_long),
        ("bmWidthBytes", ctypes.c_long),
        ("bmPlanes", WORD),
        ("bmBitsPixel", WORD),
        ("bmBits", HANDLE),
    ]


class ICONINFO(ctypes.Structure):
    """GetIconInfo 返回的图标信息，用于取图标原始位图尺寸。"""

    _fields_ = [
        ("fIcon", BOOL),
        ("xHotspot", DWORD),
        ("yHotspot", DWORD),
        ("hbmMask", HANDLE),
        ("hbmColor", HANDLE),
    ]


class BLENDFUNCTION(ctypes.Structure):
    """AlphaBlend 的混合参数（AC_SRC_OVER + AC_SRC_ALPHA 即按像素 alpha 合成）。"""

    _fields_ = [
        ("BlendOp", ctypes.c_ubyte),
        ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte),
        ("AlphaFormat", ctypes.c_ubyte),
    ]


class MONITORINFO(ctypes.Structure):
    """Win32 MONITORINFO 结构体。"""

    _fields_ = [
        ("cbSize", DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", DWORD),
    ]


def make_guid(text: str) -> GUID:
    """从标准 GUID 字符串构造 GUID 结构体。"""
    import uuid

    parsed = uuid.UUID(text)
    data4 = (ctypes.c_ubyte * 8)(*parsed.bytes[8:16])
    return GUID(parsed.time_low, parsed.time_mid, parsed.time_hi_version, data4)


# ---------- 窗口消息 ----------
WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_MOVE = 0x0003
WM_CLOSE = 0x0010
WM_QUIT = 0x0012
WM_ERASEBKGND = 0x0014
WM_PAINT = 0x000F
WM_SETCURSOR = 0x0020
WM_GETMINMAXINFO = 0x0024
WM_NCHITTEST = 0x0084
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_MOUSEWHEEL = 0x020A
WM_TIMER = 0x0113
WM_DPICHANGED = 0x02E0
WM_APP = 0x8000

# ---------- 窗口样式与光标 ----------
CS_DBLCLKS = 0x0008
IDC_ARROW = 32512
IDC_SIZENWSE = 32644
HTCLIENT = 1

WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TOPMOST = 0x00000008
WS_EX_NOACTIVATE = 0x08000000
WS_EX_LAYERED = 0x00080000

SW_HIDE = 0
SW_SHOWNORMAL = 1
SW_SHOW = 5
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_SHOWWINDOW = 0x0040
LWA_ALPHA = 0x00000002

# ---------- Shell / COM ----------
FOLDERID_DESKTOP = make_guid("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}")
# 公共桌面（所有用户共用，改动需要管理员权限）
FOLDERID_PUBLIC_DESKTOP = make_guid("{C4AA340D-F20F-4863-AFEF-F87EF2E6BA25}")
CLSID_SHELL_LINK = make_guid("{00021401-0000-0000-C000-000000000046}")
IID_ISHELLLINKW = make_guid("{000214F9-0000-0000-C000-000000000046}")
IID_IUNKNOWN = make_guid("{00000000-0000-0000-C000-000000000046}")
IID_IPERSISTFILE = make_guid("{0000010B-0000-0000-C000-000000000046}")
IID_IDROPTARGET = make_guid("{00000122-0000-0000-C000-000000000046}")
# 拖出数据源（IDataObject）与其拖放源（IDropSource）
IID_IDATAOBJECT = make_guid("{0000010E-0000-0000-C000-000000000046}")
IID_IDROPSOURCE = make_guid("{00000121-0000-0000-C000-000000000046}")
IID_IIMAGELIST = make_guid("{46EB5926-582E-4017-9FDF-E8998DAA0950}")

KF_FLAG_DEFAULT = 0x00000000
SHCNE_UPDATEDIR = 0x00001000
SHCNF_PATHW = 0x0005
COINIT_APARTMENTTHREADED = 0x00000002
CLSCTX_INPROC_SERVER = 0x00000001
RPC_E_CHANGED_MODE = -2147417850

SHGFI_ICON = 0x000000100
SHGFI_LARGEICON = 0x000000000
SHGFI_USEFILEATTRIBUTES = 0x000000010
SHGFI_ATTRIBUTES = 0x000000800   # 取目标对象属性（.lnk 会解析到目标）
FILE_ATTRIBUTE_DIRECTORY = 0x00000010
SHGFI_SYSICONINDEX = 0x000004000
SHIL_LARGE = 0
SHIL_EXTRALARGE = 2
SHIL_JUMBO = 4        # 256×256 图标列表（Vista+），高清渲染的首选源
ILD_TRANSPARENT = 0x00000001

# ---------- GDI 文本与图标 ----------
DT_LEFT = 0x00000000
DT_CENTER = 0x00000001
DT_VCENTER = 0x00000004
DT_SINGLELINE = 0x00000020
DT_NOPREFIX = 0x00000080
DT_END_ELLIPSIS = 0x00008000
DI_MASK = 0x00000001
DI_IMAGE = 0x00000002
DI_NORMAL = DI_MASK | DI_IMAGE  # 0x00000003
AC_SRC_OVER = 0
AC_SRC_ALPHA = 1
SRCCOPY = 0x00CC0020

# ---------- 系统度量与 GDI ----------
SM_CXSCREEN = 0
SM_CYSCREEN = 1
MONITOR_DEFAULTTOPRIMARY = 0x00000001
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4

ERROR_ALREADY_EXISTS = 183
FILE_ATTRIBUTE_HIDDEN = 0x00000002
FILE_ATTRIBUTE_SYSTEM = 0x00000004
INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF
MAX_PATH = 260

TRANSPARENT = 1
OPAQUE = 2
DEFAULT_CHARSET = 1
OUT_TT_PRECIS = 4
CLIP_DEFAULT_PRECIS = 0
CLEARTYPE_QUALITY = 5
DEFAULT_PITCH = 0
FF_DONTCARE = 0x00
FW_NORMAL = 400
FW_BOLD = 700
PS_SOLID = 0
MB_OK = 0x00000000
MB_YESNOCANCEL = 0x00000003
MB_YESNO = 0x00000004
MB_ICONERROR = 0x00000010
MB_ICONQUESTION = 0x00000020
MB_ICONWARNING = 0x00000030
IDCANCEL = 2
IDNO = 7
IDYES = 6
IDOK = 1

# ---- 右键菜单 / 文本输入对话框相关常量 ----
WM_COMMAND = 0x0111
WM_RBUTTONUP = 0x0205
WM_KEYDOWN = 0x0100
WM_ACTIVATE = 0x0006
WM_KILLFOCUS = 0x0008
WM_INITDIALOG = 0x0110
WM_SETFONT = 0x0030
WA_INACTIVE = 0
VK_ESCAPE = 0x1B
VK_RETURN = 0x0D
WS_CHILD = 0x40000000
WS_BORDER = 0x00800000
WS_TABSTOP = 0x00010000
WS_EX_DLGMODALFRAME = 0x00000001
WS_EX_CONTROLPARENT = 0x00010000
ES_AUTOHSCROLL = 0x0080
EM_SETLIMITTEXT = 0x00C5
DS_SETFONT = 0x00000040
DS_MODALFRAME = 0x00000080
DS_CENTER = 0x00000800
DWLP_USER = -12
DEFAULT_GUI_FONT = 17
HWND_BROADCAST = HWND(0xFFFF)

# ---- 删除到回收站 / 全局键盘钩子 / 系统右键菜单 ----
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
VK_DELETE = 0x2E
WH_KEYBOARD_LL = 13
HC_ACTION = 0

FO_DELETE = 0x0003
FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040
FOF_NOCONFIRMMKDIR = 0x0200
FOF_NOERRORUI = 0x0400

SW_SHOWNA = 8
TPM_RETURNCMD = 0x0100
TPM_RIGHTBUTTON = 0x0002
MIIM_FTYPE = 0x00000100
MFT_SEPARATOR = 0x00000800

IID_ISHELLFOLDER = make_guid("{000214E6-0000-0000-C000-000000000046}")
IID_ICONTEXTMENU = make_guid("{000214E4-0000-0000-C000-000000000046}")


class KBDLLHOOKSTRUCT(ctypes.Structure):
    """WH_KEYBOARD_LL 钩子过程收到的按键信息。"""

    _fields_ = [
        ("vkCode", DWORD),
        ("scanCode", DWORD),
        ("flags", DWORD),
        ("time", DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class SHFILEOPSTRUCTW(ctypes.Structure):
    """SHFileOperationW 的入参结构（删除到回收站用）。"""

    _fields_ = [
        ("hwnd", HWND),
        ("wFunc", UINT),
        ("pFrom", ctypes.c_void_p),
        ("pTo", ctypes.c_void_p),
        ("fFlags", ctypes.c_uint16),
        ("fAnyOperationsAborted", BOOL),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", ctypes.c_wchar_p),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, WPARAM, LPARAM)

