# -*- coding: utf-8 -*-
"""全局低级键盘钩子（WH_KEYBOARD_LL）。

面板是 WS_EX_NOACTIVATE 工具窗，永远拿不到键盘焦点，因此「选中图标按
Delete 删除」只能靠全局钩子：钩子线程里只做「判断按键 + PostMessage」，
绝不做任何阻塞动作，避免超过系统的 LowLevelHooksTimeout 被摘掉。
"""

from __future__ import annotations

import ctypes
from typing import Callable

from . import api as W
from . import types as T


class KeyHook:
    """安装/卸载 WH_KEYBOARD_LL；回调收到按下键的虚拟键码。"""

    def __init__(self, callback: Callable[[int], None]) -> None:
        """callback(vk) 在钩子线程里被调用，必须立刻返回。"""
        self.callback = callback
        self.handle: int = 0
        self._proc_ref: T.HOOKPROC | None = None

    def _proc(self, code: int, wparam: int, lparam: int) -> int:
        """钩子过程：只关心按键按下，其余一律放行。"""
        try:
            if code == T.HC_ACTION and int(wparam) in (T.WM_KEYDOWN, T.WM_SYSKEYDOWN):
                info = ctypes.cast(lparam, ctypes.POINTER(T.KBDLLHOOKSTRUCT)).contents
                self.callback(int(info.vkCode))
        except Exception:  # noqa: BLE001 - 钩子里抛异常会被系统摘钩
            pass
        return int(W.CallNextHookEx(None, code, T.WPARAM(wparam), T.LPARAM(lparam)))

    def install(self) -> bool:
        """安装钩子；重复调用保持幂等，失败返回 False。"""
        if self.handle:
            return True
        if not self._proc_ref:
            self._proc_ref = T.HOOKPROC(self._proc)
        handle = W.SetWindowsHookExW(
            T.WH_KEYBOARD_LL, self._proc_ref, W.get_module_handle(), 0
        )
        self.handle = int(handle or 0)
        return bool(self.handle)

    def uninstall(self) -> None:
        """卸载钩子；未安装时静默返回。"""
        if self.handle:
            W.UnhookWindowsHookEx(T.HANDLE(self.handle))
        self.handle = 0


__all__ = ["KeyHook"]
