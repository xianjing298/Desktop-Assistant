# -*- coding: utf-8 -*-
"""OLE 文件拖出（IDataObject + IDropSource）。

用途：让用户把分类卡片里的图标拖到桌面或资源管理器，由系统完成移动，
从而真正把文件从分类目录搬回桌面（也能拖到任意文件夹）。

实现要点：

* 用 ctypes 手工搭建 ``IDataObject`` 与 ``IDropSource`` 虚表，回调全部包在
  try/except 内，异常绝不跨 COM 边界抛出；
* ``IDataObject`` 只提供 ``CF_HDROP``（``DROPFILES`` + UTF-16 双零结尾列表），
  ``GetData`` 每次调用都新分配 ``HGLOBAL``，由系统 ``ReleaseStgMedium`` 释放；
* ``IDropSource`` 用默认拖拽光标：左/右键都松开即投放，按 Esc 取消；
* 拖出后文件是否真的被搬走，由调用方检查源路径是否还存在来判断。
"""

from __future__ import annotations

import ctypes
from typing import Callable, Sequence

from . import types as T

_ole32 = ctypes.WinDLL("ole32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

CF_HDROP = 15
DVASPECT_CONTENT = 1
TYMED_HGLOBAL = 1
DROPEFFECT_NONE = 0
DROPEFFECT_COPY = 1
DROPEFFECT_MOVE = 2

S_OK = 0
E_NOINTERFACE = -2147467262      # 0x80004002
E_POINTER = -2147467261          # 0x80004003
E_NOTIMPL = -2147467263          # 0x80004001
DV_E_FORMATETC = -2147221404     # 0x80040064
OLE_E_ADVISENOTSUPPORTED = -2147221501

DRAGDROP_S_DROP = 0x00040100
DRAGDROP_S_CANCEL = 0x00040101
DRAGDROP_S_USEDEFAULTCURSORS = 0x00040102

MK_LBUTTON = 0x0001
MK_RBUTTON = 0x0002
MK_MBUTTON = 0x0010

GMEM_MOVEABLE = 0x0002
GMEM_ZEROINIT = 0x0040

_HRESULT = ctypes.c_long
_ULONG = ctypes.c_ulong


def _bind(lib: ctypes.WinDLL, name: str, argtypes: tuple, restype) -> Callable:
    """按签名绑定 DLL 导出函数。"""
    func = getattr(lib, name)
    func.argtypes = argtypes
    func.restype = restype
    return func


class _ComObject(ctypes.Structure):
    """COM 对象的首字段必须是虚表指针。"""

    _fields_ = [("lpVtbl", ctypes.POINTER(ctypes.c_void_p))]


class POINT(ctypes.Structure):
    """DROPFILES 里的 pt 字段。"""

    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class DROPFILES(ctypes.Structure):
    """CF_HDROP 的固定头：pFiles 之后紧跟文件列表。"""

    _fields_ = [
        ("pFiles", ctypes.c_ulong),
        ("pt", POINT),
        ("fNC", ctypes.c_int),
        ("fWide", ctypes.c_int),
    ]


class FORMATETC(ctypes.Structure):
    """IDataObject::GetData 的格式描述。"""

    _fields_ = [
        ("cfFormat", ctypes.c_ushort),
        ("ptd", ctypes.c_void_p),
        ("dwAspect", ctypes.c_ulong),
        ("lindex", ctypes.c_long),
        ("tymed", ctypes.c_ulong),
    ]


class STGMEDIUM(ctypes.Structure):
    """GetData 返回的介质；仅使用 TYMED_HGLOBAL 分支。"""

    _fields_ = [
        ("tymed", ctypes.c_ulong),
        ("hGlobal", ctypes.c_void_p),
        ("pUnkForRelease", ctypes.c_void_p),
    ]


# ---- 回调签名 ----
_QI = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.POINTER(T.GUID),
                         ctypes.POINTER(ctypes.c_void_p))
_REF = ctypes.WINFUNCTYPE(_ULONG, ctypes.c_void_p)
_GET_DATA = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.POINTER(FORMATETC),
                               ctypes.POINTER(STGMEDIUM))
_GET_DATA_HERE = _GET_DATA
_QUERY_GET_DATA = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.POINTER(FORMATETC))
_CANONICAL = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.POINTER(FORMATETC),
                                ctypes.POINTER(FORMATETC))
_SET_DATA = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.POINTER(FORMATETC),
                               ctypes.POINTER(STGMEDIUM), ctypes.c_int)
_ENUM_FORMAT = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.c_ulong,
                                  ctypes.POINTER(ctypes.c_void_p))
_DADVISE = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.POINTER(FORMATETC),
                              ctypes.c_ulong, ctypes.c_void_p,
                              ctypes.POINTER(ctypes.c_ulong))
_DUNADVISE = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.c_ulong)
_ENUM_ADVISE = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
_QUERY_CONTINUE = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.c_int, ctypes.c_ulong)
_GIVE_FEEDBACK = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.c_ulong)

_GlobalAlloc = _bind(_kernel32, "GlobalAlloc", (ctypes.c_uint, ctypes.c_size_t), ctypes.c_void_p)
_GlobalLock = _bind(_kernel32, "GlobalLock", (ctypes.c_void_p,), ctypes.c_void_p)
_GlobalUnlock = _bind(_kernel32, "GlobalUnlock", (ctypes.c_void_p,), ctypes.c_int)
_GlobalFree = _bind(_kernel32, "GlobalFree", (ctypes.c_void_p,), ctypes.c_void_p)
_DoDragDrop = _bind(
    _ole32, "DoDragDrop",
    (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)),
    _HRESULT,
)

_IID_IUNKNOWN = ctypes.string_at(ctypes.byref(T.IID_IUNKNOWN), ctypes.sizeof(T.GUID))
_IID_IDATAOBJECT = ctypes.string_at(ctypes.byref(T.IID_IDATAOBJECT), ctypes.sizeof(T.GUID))
_IID_IDROPSOURCE = ctypes.string_at(ctypes.byref(T.IID_IDROPSOURCE), ctypes.sizeof(T.GUID))


def hdrop_bytes(paths: Sequence[str]) -> bytes:
    """构造 CF_HDROP 的 HGLOBAL 内容：DROPFILES 头 + UTF-16 双零结尾路径列表。"""
    head = DROPFILES()
    head.pFiles = ctypes.sizeof(DROPFILES)
    head.fNC = 0
    head.fWide = 1
    payload = b"".join(
        (str(path) + "\0").encode("utf-16-le") for path in paths if str(path)
    ) + "\0\0".encode("utf-16-le")
    return bytes(ctypes.string_at(ctypes.byref(head), ctypes.sizeof(DROPFILES))) + payload


def _hglobal_from_bytes(data: bytes) -> int:
    """把字节写入可移动 HGLOBAL，返回句柄（失败返回 0）。"""
    handle = _GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(data))
    if not handle:
        return 0
    pointer = _GlobalLock(handle)
    if not pointer:
        _GlobalFree(handle)
        return 0
    try:
        ctypes.memmove(pointer, data, len(data))
    finally:
        _GlobalUnlock(handle)
    return int(handle)


def _matches(fmt: FORMATETC) -> bool:
    """只接受 CF_HDROP + DVASPECT_CONTENT + TYMED_HGLOBAL。"""
    if not fmt:
        return False
    return (
        int(fmt.contents.cfFormat) == CF_HDROP
        and int(fmt.contents.dwAspect) in (DVASPECT_CONTENT,)
        and bool(int(fmt.contents.tymed) & TYMED_HGLOBAL)
    )


class FileDataObject:
    """只提供 CF_HDROP 的 IDataObject 实现（供 DoDragDrop 当数据源）。"""

    def __init__(self, paths: Sequence[str]) -> None:
        self.paths: list[str] = [str(path) for path in paths]
        self._refs = 1
        self._functions = [
            _QI(self._query_interface),
            _REF(self._add_ref),
            _REF(self._release),
            _GET_DATA(self._get_data),
            _GET_DATA_HERE(self._get_data_here),
            _QUERY_GET_DATA(self._query_get_data),
            _CANONICAL(self._canonical),
            _SET_DATA(self._set_data),
            _ENUM_FORMAT(self._enum_format),
            _DADVISE(self._d_advise),
            _DUNADVISE(self._d_unadvise),
            _ENUM_ADVISE(self._enum_advise),
        ]
        self._vtable = (ctypes.c_void_p * len(self._functions))(
            *(ctypes.cast(func, ctypes.c_void_p) for func in self._functions)
        )
        self._object = _ComObject(
            ctypes.cast(self._vtable, ctypes.POINTER(ctypes.c_void_p))
        )
        self.pointer = ctypes.cast(ctypes.pointer(self._object), ctypes.c_void_p)

    # ---------- IUnknown ----------
    def _query_interface(self, this, riid, ppv) -> int:
        if not ppv:
            return E_POINTER
        if ctypes.string_at(riid, ctypes.sizeof(T.GUID)) in (_IID_IUNKNOWN, _IID_IDATAOBJECT):
            ppv[0] = self.pointer
            self._refs += 1
            return S_OK
        ppv[0] = None
        return E_NOINTERFACE

    def _add_ref(self, this) -> int:
        self._refs += 1
        return self._refs

    def _release(self, this) -> int:
        self._refs = max(0, self._refs - 1)
        return self._refs

    # ---------- IDataObject ----------
    def _get_data(self, this, fmt, medium) -> int:
        if not medium:
            return E_POINTER
        medium.contents.tymed = 0
        medium.contents.hGlobal = None
        medium.contents.pUnkForRelease = None
        try:
            if not _matches(fmt):
                return DV_E_FORMATETC
            handle = _hglobal_from_bytes(hdrop_bytes(self.paths))
            if not handle:
                return E_NOTIMPL
            medium.contents.tymed = TYMED_HGLOBAL
            medium.contents.hGlobal = ctypes.c_void_p(handle)
            return S_OK
        except Exception:  # noqa: BLE001 - 不得跨 COM 边界抛异常
            return E_NOTIMPL

    def _get_data_here(self, this, fmt, medium) -> int:
        return E_NOTIMPL

    def _query_get_data(self, this, fmt) -> int:
        try:
            return S_OK if _matches(fmt) else DV_E_FORMATETC
        except Exception:  # noqa: BLE001
            return DV_E_FORMATETC

    def _canonical(self, this, fmt_in, fmt_out) -> int:
        return E_NOTIMPL

    def _set_data(self, this, fmt, medium, release) -> int:
        return E_NOTIMPL

    def _enum_format(self, this, direction, ppenum) -> int:
        return E_NOTIMPL

    def _d_advise(self, this, fmt, flags, sink, connection) -> int:
        return OLE_E_ADVISENOTSUPPORTED

    def _d_unadvise(self, this, connection) -> int:
        return OLE_E_ADVISENOTSUPPORTED

    def _enum_advise(self, this, ppenum) -> int:
        return OLE_E_ADVISENOTSUPPORTED


class DragSource:
    """IDropSource 实现：使用系统默认拖拽光标。"""

    def __init__(self) -> None:
        self._refs = 1
        self._functions = [
            _QI(self._query_interface),
            _REF(self._add_ref),
            _REF(self._release),
            _QUERY_CONTINUE(self._query_continue_drag),
            _GIVE_FEEDBACK(self._give_feedback),
        ]
        self._vtable = (ctypes.c_void_p * len(self._functions))(
            *(ctypes.cast(func, ctypes.c_void_p) for func in self._functions)
        )
        self._object = _ComObject(
            ctypes.cast(self._vtable, ctypes.POINTER(ctypes.c_void_p))
        )
        self.pointer = ctypes.cast(ctypes.pointer(self._object), ctypes.c_void_p)

    def _query_interface(self, this, riid, ppv) -> int:
        if not ppv:
            return E_POINTER
        if ctypes.string_at(riid, ctypes.sizeof(T.GUID)) in (_IID_IUNKNOWN, _IID_IDROPSOURCE):
            ppv[0] = self.pointer
            self._refs += 1
            return S_OK
        ppv[0] = None
        return E_NOINTERFACE

    def _add_ref(self, this) -> int:
        self._refs += 1
        return self._refs

    def _release(self, this) -> int:
        self._refs = max(0, self._refs - 1)
        return self._refs

    def _query_continue_drag(self, this, escape_pressed, key_state) -> int:
        """Esc 取消；左右键都松开即投放。"""
        if escape_pressed:
            return DRAGDROP_S_CANCEL
        if not int(key_state) & (MK_LBUTTON | MK_RBUTTON):
            return DRAGDROP_S_DROP
        return S_OK

    def _give_feedback(self, this, effect) -> int:
        return DRAGDROP_S_USEDEFAULTCURSORS


def do_drag_drop(
    hwnd: int,
    paths: Sequence[str],
    effects: int = DROPEFFECT_MOVE | DROPEFFECT_COPY,
) -> int:
    """发起一次 OLE 拖放，返回系统实际执行的效果（0 表示取消/失败）。

    必须在已初始化 OLE 的 STA 线程上调用；线程未初始化时静默返回 0。
    """
    paths = [str(path) for path in paths if str(path)]
    if not paths:
        return DROPEFFECT_NONE
    try:
        from .dragdrop import ensure_ole
    except ImportError:
        return DROPEFFECT_NONE
    if not ensure_ole():
        return DROPEFFECT_NONE
    data = FileDataObject(paths)
    source = DragSource()
    effect = ctypes.c_ulong(DROPEFFECT_NONE)
    try:
        result = _DoDragDrop(
            data.pointer, source.pointer, ctypes.c_ulong(int(effects)), ctypes.byref(effect)
        )
    except OSError:
        return DROPEFFECT_NONE
    if int(result) != S_OK:
        return DROPEFFECT_NONE
    return int(effect.value)


__all__ = [
    "DROPEFFECT_COPY", "DROPEFFECT_MOVE", "DROPEFFECT_NONE",
    "DragSource", "FileDataObject", "do_drag_drop", "hdrop_bytes",
]
