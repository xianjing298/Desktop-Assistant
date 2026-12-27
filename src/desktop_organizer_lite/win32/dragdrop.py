# -*- coding: utf-8 -*-
"""OLE 文件拖放接收端（IDropTarget）。

用途：把从桌面或资源管理器拖到助手面板上的文件/文件夹交给面板归档到
指定分类卡片。实现要点：

* 用 ctypes 手工搭建 ``IDropTarget`` 的 COM 虚表（IUnknown 3 项 + 4 项），
  回调全部包在 try/except 内，异常绝不跨 COM 边界抛出；
* ``DragEnter`` 时一次性用 ``GetData(CF_HDROP)`` 取出路径列表并释放
  ``STGMEDIUM``，``DragOver`` 只报效果，保证拖拽过程零文件系统开销；
* 回调用屏幕坐标上报，由面板换算为客户端坐标后判断落在哪个卡片上；
* 注册需要线程已初始化 OLE（STA），失败时静默降级，不影响其余功能。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes as wt
from typing import Callable

from . import types as T

_ole32 = ctypes.WinDLL("ole32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32", use_last_error=True)

CF_HDROP = 15
DVASPECT_CONTENT = 1
TYMED_HGLOBAL = 1
DROPEFFECT_NONE = 0
DROPEFFECT_COPY = 1
DROPEFFECT_MOVE = 2
S_OK = 0
S_FALSE = 1
E_NOINTERFACE = -2147467262      # 0x80004002
E_POINTER = -2147467261          # 0x80004003
MAX_DROP_PATH = 32768


def _bind(lib: ctypes.WinDLL, name: str, argtypes: tuple, restype) -> Callable:
    """按签名绑定 DLL 导出函数。"""
    func = getattr(lib, name)
    func.argtypes = argtypes
    func.restype = restype
    return func


class POINTL(ctypes.Structure):
    """Win32 POINTL（长整型坐标，OLE 拖放回调使用）。"""

    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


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


class _DropTargetObject(ctypes.Structure):
    """COM 对象的首字段必须是虚表指针。"""

    _fields_ = [("lpVtbl", ctypes.POINTER(ctypes.c_void_p))]


_HRESULT = ctypes.c_long
_ULONG = ctypes.c_ulong
_QI = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.POINTER(T.GUID),
                         ctypes.POINTER(ctypes.c_void_p))
_REF = ctypes.WINFUNCTYPE(_ULONG, ctypes.c_void_p)
_DRAG_ENTER = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong,
                                 POINTL, ctypes.POINTER(ctypes.c_ulong))
_DRAG_OVER = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.c_ulong,
                                POINTL, ctypes.POINTER(ctypes.c_ulong))
_DRAG_LEAVE = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p)
_DROP = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong,
                           POINTL, ctypes.POINTER(ctypes.c_ulong))
_GET_DATA = ctypes.WINFUNCTYPE(_HRESULT, ctypes.c_void_p, ctypes.POINTER(FORMATETC),
                               ctypes.POINTER(STGMEDIUM))

_OleInitialize = _bind(_ole32, "OleInitialize", (ctypes.c_void_p,), _HRESULT)
_RegisterDragDrop = _bind(_ole32, "RegisterDragDrop", (wt.HWND, ctypes.c_void_p), _HRESULT)
_RevokeDragDrop = _bind(_ole32, "RevokeDragDrop", (wt.HWND,), _HRESULT)
_ReleaseStgMedium = _bind(_ole32, "ReleaseStgMedium", (ctypes.POINTER(STGMEDIUM),), None)
_DragQueryFileW = _bind(
    _shell32, "DragQueryFileW",
    (wt.HANDLE, wt.UINT, ctypes.POINTER(ctypes.c_wchar), wt.UINT), wt.UINT,
)

_IID_IUNKNOWN = ctypes.string_at(ctypes.byref(T.IID_IUNKNOWN), ctypes.sizeof(T.GUID))
_IID_IDROPTARGET = ctypes.string_at(ctypes.byref(T.IID_IDROPTARGET), ctypes.sizeof(T.GUID))

_ole_ready = False


def ensure_ole() -> bool:
    """确保当前线程已初始化 OLE（STA），重复调用幂等。"""
    global _ole_ready
    if _ole_ready:
        return True
    try:
        result = _OleInitialize(None)
    except OSError:
        return False
    if result in (S_OK, S_FALSE):
        _ole_ready = True
    return _ole_ready


def _guid_bytes(guid_pointer) -> bytes:
    """把 GUID 指针转成可比较的字节串（ctypes Structure 不支持按值比较）。"""
    if not guid_pointer:
        return b""
    return ctypes.string_at(guid_pointer, ctypes.sizeof(T.GUID))


def data_object_paths(data_object: int) -> list[str]:
    """从 IDataObject 提取 CF_HDROP 文件路径列表（失败返回空列表）。"""
    if not data_object:
        return []
    try:
        vtable = ctypes.cast(
            ctypes.c_void_p(data_object), ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
        ).contents
        get_data = _GET_DATA(vtable[3])  # IUnknown 3 项之后即 GetData
        fmt = FORMATETC(CF_HDROP, None, DVASPECT_CONTENT, -1, TYMED_HGLOBAL)
        medium = STGMEDIUM()
        if get_data(ctypes.c_void_p(data_object), ctypes.byref(fmt), ctypes.byref(medium)) != 0:
            return []
        try:
            if not medium.hGlobal:
                return []
            count = int(_DragQueryFileW(medium.hGlobal, 0xFFFFFFFF, None, 0))
            paths: list[str] = []
            for index in range(min(count, 1024)):
                buffer = ctypes.create_unicode_buffer(MAX_DROP_PATH)
                if _DragQueryFileW(medium.hGlobal, index, buffer, MAX_DROP_PATH):
                    if buffer.value:
                        paths.append(buffer.value)
            return paths
        finally:
            _ReleaseStgMedium(ctypes.byref(medium))
    except (OSError, ValueError, AttributeError):
        return []


class FileDropTarget:
    """注册到窗口句柄的文件拖放目标。

    回调均以**屏幕坐标**调用：
      ``on_enter(sx, sy, paths) -> 效果`` / ``on_over(sx, sy) -> 效果``
      ``on_leave()`` / ``on_drop(sx, sy, paths) -> 效果``
    """

    def __init__(
        self,
        on_enter: Callable[[int, int, list[str]], int],
        on_over: Callable[[int, int], int],
        on_leave: Callable[[], None],
        on_drop: Callable[[int, int, list[str]], int],
    ) -> None:
        self._on_enter = on_enter
        self._on_over = on_over
        self._on_leave = on_leave
        self._on_drop = on_drop
        self._paths: list[str] = []
        self._refs = 1
        self._functions = [
            _QI(self._query_interface),
            _REF(self._add_ref),
            _REF(self._release),
            _DRAG_ENTER(self._drag_enter),
            _DRAG_OVER(self._drag_over),
            _DRAG_LEAVE(self._drag_leave),
            _DROP(self._drop),
        ]
        self._vtable_pointers = (ctypes.c_void_p * len(self._functions))(
            *(ctypes.cast(func, ctypes.c_void_p) for func in self._functions)
        )
        self._object = _DropTargetObject(
            ctypes.cast(self._vtable_pointers, ctypes.POINTER(ctypes.c_void_p))
        )
        self._pointer = ctypes.cast(ctypes.pointer(self._object), ctypes.c_void_p)
        self.hwnd = 0
        self.registered = False

    # ---------- IUnknown ----------
    def _query_interface(self, this, riid, ppv) -> int:
        if not ppv:
            return E_POINTER
        guid = _guid_bytes(riid)
        if guid in (_IID_IUNKNOWN, _IID_IDROPTARGET):
            ppv[0] = ctypes.cast(self._pointer, ctypes.c_void_p)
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

    # ---------- IDropTarget ----------
    def _drag_enter(self, this, data_object, key_state, point, effect) -> int:
        self._paths = data_object_paths(data_object)
        if not self._paths:
            return self._report(effect, DROPEFFECT_NONE)
        try:
            result = int(self._on_enter(point.x, point.y, list(self._paths)))
        except Exception:  # noqa: BLE001 - 不得跨 COM 边界抛异常
            result = DROPEFFECT_NONE
        return self._report(effect, result)

    def _drag_over(self, this, key_state, point, effect) -> int:
        try:
            result = int(self._on_over(point.x, point.y))
        except Exception:  # noqa: BLE001
            result = DROPEFFECT_NONE
        return self._report(effect, result)

    def _drag_leave(self, this) -> int:
        self._paths = []
        try:
            self._on_leave()
        except Exception:  # noqa: BLE001
            pass
        return S_OK

    def _drop(self, this, data_object, key_state, point, effect) -> int:
        paths = list(self._paths) or data_object_paths(data_object)
        self._paths = []
        try:
            result = int(self._on_drop(point.x, point.y, paths))
        except Exception:  # noqa: BLE001
            result = DROPEFFECT_NONE
        return self._report(effect, result)

    @staticmethod
    def _report(effect, value: int) -> int:
        """写回允许的拖放效果并返回 S_OK。"""
        if effect:
            effect[0] = ctypes.c_ulong(int(value))
        return S_OK

    # ---------- 注册/注销 ----------
    def register(self, hwnd: int) -> bool:
        """把 HWND 注册为拖放目标；OLE 未就绪或注册失败返回 False。"""
        if not hwnd:
            return False
        if not ensure_ole():
            return False
        try:
            result = _RegisterDragDrop(wt.HWND(hwnd), self._pointer)
        except OSError:
            return False
        if result != 0:
            return False
        self.hwnd = int(hwnd)
        self.registered = True
        return True

    def revoke(self) -> None:
        """注销拖放目标（销毁窗口前调用）。"""
        if not self.registered or not self.hwnd:
            return
        try:
            _RevokeDragDrop(wt.HWND(self.hwnd))
        except OSError:
            pass
        self.registered = False
        self.hwnd = 0


__all__ = [
    "DROPEFFECT_NONE", "DROPEFFECT_COPY", "DROPEFFECT_MOVE",
    "FileDropTarget", "ensure_ole", "data_object_paths",
]