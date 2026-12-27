# -*- coding: utf-8 -*-
"""基于命名互斥体的单实例保障与唤醒。"""

from __future__ import annotations

import ctypes

from ..win32 import api as W
from ..win32 import types as T

SINGLE_INSTANCE_NAME = "Local\\DesktopOrganizerLite_SingleInstance"
ACTIVATE_MESSAGE_NAME = "DesktopOrganizerLite.Activate"


class SingleInstance:
    """确保应用只运行一个实例，并广播消息唤醒已有面板。"""

    def __init__(self, name: str = SINGLE_INSTANCE_NAME) -> None:
        self.name: str = name
        self.handle: int = 0
        self.activate_msg: int = 0

    def acquire(self) -> bool:
        """尝试获取互斥体；返回 True 表示首个实例，False 表示已有实例。"""
        handle = W.CreateMutexW(None, False, self.name)
        if not handle:
            raise OSError(f"CreateMutexW 失败，错误码 {ctypes.get_last_error()}")
        self.handle = int(handle)
        if ctypes.get_last_error() == T.ERROR_ALREADY_EXISTS:
            self.activate_msg = W.register_window_message(ACTIVATE_MESSAGE_NAME)
            return False
        return True

    def notify_existing(self) -> None:
        """广播自定义激活消息，唤醒已有窗口。"""
        if self.activate_msg:
            W.broadcast_message(self.activate_msg)

    def release(self) -> None:
        """释放互斥体句柄。"""
        if self.handle:
            W.CloseHandle(T.HANDLE(self.handle))
            self.handle = 0
