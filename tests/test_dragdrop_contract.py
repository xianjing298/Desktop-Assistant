# -*- coding: utf-8 -*-
"""OLE 拖放接收端契约测试：注册/注销、QueryInterface、回调与异常隔离。"""

from __future__ import annotations

import ctypes
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from desktop_organizer_lite.win32 import dragdrop as D  # noqa: E402
from desktop_organizer_lite.win32 import types as T  # noqa: E402


def make_target(record: list) -> D.FileDropTarget:
    """构造记录全部回调调用的拖放目标。"""
    return D.FileDropTarget(
        lambda sx, sy, paths: record.append(("enter", sx, sy, paths)) or D.DROPEFFECT_MOVE,
        lambda sx, sy: record.append(("over", sx, sy)) or D.DROPEFFECT_MOVE,
        lambda: record.append(("leave",)),
        lambda sx, sy, paths: record.append(("drop", sx, sy, paths)) or D.DROPEFFECT_MOVE,
    )


class DropTargetContractTests(unittest.TestCase):
    """COM 虚表与注册流程的最小契约。"""

    def test_ensure_ole_succeeds(self) -> None:
        self.assertTrue(D.ensure_ole())
        self.assertTrue(D.ensure_ole())  # 幂等

    def test_register_and_revoke(self) -> None:
        record: list = []
        target = make_target(record)
        with mock.patch.object(D, "_RegisterDragDrop", return_value=0) as register, \
                mock.patch.object(D, "_RevokeDragDrop", return_value=0) as revoke:
            self.assertTrue(target.register(1001))
            self.assertTrue(target.registered)
            self.assertEqual(target.hwnd, 1001)
            target.revoke()
            self.assertFalse(target.registered)
            register.assert_called_once()
            revoke.assert_called_once()

    def test_register_failure_returns_false(self) -> None:
        target = make_target([])
        with mock.patch.object(D, "_RegisterDragDrop", return_value=-2147024809):
            self.assertFalse(target.register(2002))
            self.assertFalse(target.registered)

    def test_register_without_hwnd_returns_false(self) -> None:
        target = make_target([])
        self.assertFalse(target.register(0))

    def test_query_interface_accepts_drop_target(self) -> None:
        target = make_target([])
        pointer = (ctypes.c_void_p * 1)(None)
        result = target._query_interface(None, ctypes.pointer(T.IID_IDROPTARGET), pointer)
        self.assertEqual(result, 0)
        self.assertTrue(pointer[0])
        result = target._query_interface(None, ctypes.pointer(T.IID_IUNKNOWN), pointer)
        self.assertEqual(result, 0)

    def test_query_interface_rejects_unknown(self) -> None:
        target = make_target([])
        other = T.make_guid("{12345678-1234-1234-1234-1234567890AB}")
        pointer = (ctypes.c_void_p * 1)(None)
        result = target._query_interface(None, ctypes.pointer(other), pointer)
        self.assertEqual(result, D.E_NOINTERFACE)
        self.assertFalse(pointer[0])

    def test_add_ref_and_release(self) -> None:
        target = make_target([])
        self.assertEqual(target._add_ref(None), 2)
        self.assertEqual(target._release(None), 1)
        self.assertEqual(target._release(None), 0)
        self.assertEqual(target._release(None), 0)

    def test_drag_enter_without_data_object_reports_none(self) -> None:
        record: list = []
        target = make_target(record)
        effect = (ctypes.c_ulong * 1)(D.DROPEFFECT_COPY)
        result = target._drag_enter(None, None, 0, D.POINTL(10, 20), effect)
        self.assertEqual(result, 0)
        self.assertEqual(effect[0], D.DROPEFFECT_NONE)
        self.assertEqual(record, [])

    def test_drop_uses_screen_coordinates_and_cached_paths(self) -> None:
        record: list = []
        target = make_target(record)
        target._paths = ["C:\\Users\\a\\Desktop\\x.png"]
        effect = (ctypes.c_ulong * 1)(D.DROPEFFECT_COPY)
        result = target._drop(None, None, 0, D.POINTL(640, 480), effect)
        self.assertEqual(result, 0)
        self.assertEqual(effect[0], D.DROPEFFECT_MOVE)
        self.assertEqual(record, [("drop", 640, 480, ["C:\\Users\\a\\Desktop\\x.png"])])
        self.assertEqual(target._paths, [])

    def test_drag_over_and_leave(self) -> None:
        record: list = []
        target = make_target(record)
        effect = (ctypes.c_ulong * 1)(0)
        target._drag_over(None, 0, D.POINTL(5, 6), effect)
        target._drag_leave(None)
        self.assertEqual(record, [("over", 5, 6), ("leave",)])

    def test_callback_exception_is_swallowed(self) -> None:
        target = D.FileDropTarget(
            lambda *a: (_ for _ in ()).throw(RuntimeError("boom")),
            lambda *a: (_ for _ in ()).throw(RuntimeError("boom")),
            lambda: (_ for _ in ()).throw(RuntimeError("boom")),
            lambda *a: (_ for _ in ()).throw(RuntimeError("boom")),
        )
        effect = (ctypes.c_ulong * 1)(0)
        target._paths = ["C:\\x.txt"]
        self.assertEqual(target._drag_enter(None, None, 0, D.POINTL(1, 1), effect), 0)
        self.assertEqual(target._drag_over(None, 0, D.POINTL(1, 1), effect), 0)
        self.assertEqual(target._drag_leave(None), 0)
        self.assertEqual(target._drop(None, None, 0, D.POINTL(1, 1), effect), 0)
        self.assertEqual(effect[0], D.DROPEFFECT_NONE)

    def test_data_object_paths_none_returns_empty(self) -> None:
        self.assertEqual(D.data_object_paths(None), [])

    def test_data_object_paths_handles_empty_data_object(self) -> None:
        # 只有真实 IDataObject 才能取到 CF_HDROP；空指针必须安全返回空列表。
        self.assertEqual(D.data_object_paths(0), [])


if __name__ == "__main__":
    unittest.main()