# -*- coding: utf-8 -*-
"""启动阶段致命错误的 MessageBoxW 封装。"""

from __future__ import annotations

from .api import Win32API


def show_fatal_error(message: str, title: str = "先净桌面助手") -> int:
    """显示阻断式错误消息框，返回用户点击结果。"""
    return Win32API.message_box(title, message)
