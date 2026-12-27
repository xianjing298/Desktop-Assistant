# -*- coding: utf-8 -*-
"""开机启动开关：以 HKCU\\...\\Run 注册项为唯一事实来源。

写入的值与安装包「开机时自动启动」任务一致：
``"<runtime>\\XianJingDesk.exe" -S -E "<app>\\desktop_organizer_lite\\main.py"``
"""

from __future__ import annotations

import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "先净桌面助手"


def launcher_command() -> str:
    """返回当前进程对应的开机启动命令行（可移植运行同样成立）。"""
    exe = Path(sys.executable).resolve()
    script = Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0] else Path(__file__).resolve()
    return '"{}" -S -E "{}"'.format(exe, script)


def _normalize(text: str) -> str:
    """比较前统一大小写与引号外的空白，避免历史写入的写法差异误判。"""
    return " ".join(str(text or "").split()).lower().replace("/", "\\")


def is_enabled(key: str = RUN_KEY, name: str = VALUE_NAME) -> bool:
    """注册项存在且指向当前程序时为已开启。"""
    try:
        import winreg
    except ImportError:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ) as handle:
            value, _kind = winreg.QueryValueEx(handle, name)
    except OSError:
        return False
    return _normalize(value) == _normalize(launcher_command())


def set_enabled(enabled: bool, key: str = RUN_KEY, name: str = VALUE_NAME) -> bool:
    """开启/关闭开机启动，返回是否成功（失败不抛异常）。"""
    try:
        import winreg
    except ImportError:
        return False
    try:
        if enabled:
            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE
            ) as handle:
                winreg.SetValueEx(handle, name, 0, winreg.REG_SZ, launcher_command())
        else:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE
            ) as handle:
                winreg.DeleteValue(handle, name)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


__all__ = ["RUN_KEY", "VALUE_NAME", "launcher_command", "is_enabled", "set_enabled"]
