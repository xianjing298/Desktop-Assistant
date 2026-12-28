# -*- coding: utf-8 -*-
"""系统卸载入口：定位安装包卸载程序并以独立进程延迟启动。

设计要点：
* 只读取自身安装目录与本地「卸载」注册表项，不联网、不改系统设置；
* 卸载程序由独立 VBScript 延迟拉起，确保本进程退出后卸载器才开始删除
  安装目录，避免文件占用导致卸载失败；
* 未安装（U 盘绿色运行）时返回 None，由界面引导用户手动卸载。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from .. import config

UNINSTALLER_NAMES = ("unins000.exe", "unins001.exe", "unins002.exe")
UNINSTALL_REGISTRY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
# DETACHED_PROCESS | CREATE_NO_WINDOW：不弹黑框、不继承控制台。
DETACHED_FLAGS = 0x00000008 | 0x08000000


def candidate_install_roots() -> list[Path]:
    """列举可能的安装根目录：解释器目录、入口脚本目录与默认安装位置。"""
    roots: list[Path] = []
    if sys.executable:
        try:
            exe_dir = Path(sys.executable).resolve().parent
            roots.extend([exe_dir, exe_dir.parent])
        except OSError:
            pass
    argv0 = sys.argv[0] if sys.argv else ""
    if argv0:
        try:
            entry = Path(argv0).resolve().parent
            roots.extend([entry, entry.parent, entry.parent.parent])
        except OSError:
            pass
    roots.append(config.get_install_dir())
    unique: list[Path] = []
    for root in roots:
        if root and root not in unique:
            unique.append(root)
    return unique


def find_uninstaller(roots: list[Path] | None = None) -> Path | None:
    """依次在候选目录与注册表卸载项中查找卸载程序，未找到返回 None。"""
    for root in (roots if roots is not None else candidate_install_roots()):
        for name in UNINSTALLER_NAMES:
            candidate = Path(root) / name
            try:
                if candidate.is_file():
                    return candidate
            except OSError:
                continue
    return _uninstaller_from_registry()


def _uninstaller_from_registry() -> Path | None:
    """读取注册表 UninstallString；winreg 不可用（裁剪运行时）时返回 None。"""
    try:
        import winreg
    except ImportError:
        return None
    views = (
        (getattr(winreg, "HKEY_CURRENT_USER", None), getattr(winreg, "KEY_READ", 0)),
        (getattr(winreg, "HKEY_LOCAL_MACHINE", None),
         getattr(winreg, "KEY_READ", 0) | getattr(winreg, "KEY_WOW64_64KEY", 0)),
        (getattr(winreg, "HKEY_LOCAL_MACHINE", None),
         getattr(winreg, "KEY_READ", 0) | getattr(winreg, "KEY_WOW64_32KEY", 0)),
    )
    for hive, access in views:
        if hive is None:
            continue
        try:
            with winreg.OpenKey(hive, UNINSTALL_REGISTRY_PATH, 0, access) as root:
                count = winreg.QueryInfoKey(root)[0]
                for index in range(count):
                    try:
                        sub_name = winreg.EnumKey(root, index)
                        with winreg.OpenKey(root, sub_name, 0, access) as sub:
                            display = str(winreg.QueryValueEx(sub, "DisplayName")[0])
                            if config.APP_NAME not in display:
                                continue
                            command = str(winreg.QueryValueEx(sub, "UninstallString")[0])
                    except OSError:
                        continue
                    path = _command_to_path(command)
                    if path is not None and path.is_file():
                        return path
        except OSError:
            continue
    return None


def _command_to_path(command: str) -> Path | None:
    """从 UninstallString 中提取可执行文件路径（去掉引号与多余参数）。"""
    text = os.path.expandvars(str(command).strip())
    if not text:
        return None
    if text.startswith('"'):
        end = text.find('"', 1)
        if end <= 0:
            return None
        text = text[1:end]
    else:
        text = text.split(" ", 1)[0]
    return Path(text) if text else None


def build_launcher_script(uninstaller: Path, delay_ms: int = 1500) -> str:
    """生成延迟启动卸载器的 VBScript 文本（保存为 UTF-16 后交给 wscript）。"""
    target = str(uninstaller).replace('"', "")
    quoted = 'Chr(34) & "' + target + '" & Chr(34)'
    return (
        "On Error Resume Next\r\n"
        'Set sh = CreateObject("WScript.Shell")\r\n'
        f"WScript.Sleep {int(delay_ms)}\r\n"
        f"sh.Run {quoted}, 1, False\r\n"
        'Set fso = CreateObject("Scripting.FileSystemObject")\r\n'
        "fso.DeleteFile WScript.ScriptFullName, True\r\n"
    )


def launcher_script_path() -> Path:
    """卸载启动脚本落盘位置（放在应用数据目录，不依赖系统临时目录）。"""
    return Path(config.get_app_data_dir()) / "uninstall_launch.vbs"


def launch_uninstaller(uninstaller: Path, delay_ms: int = 1500) -> bool:
    """延迟启动卸载程序；脚本方式失败时回退为直接 ShellExecute。"""
    script = build_launcher_script(uninstaller, delay_ms)
    script_path = launcher_script_path()
    try:
        script_path.parent.mkdir(parents=True, exist_ok=True)
        with open(script_path, "w", encoding="utf-16", newline="") as handle:
            handle.write(script)
        subprocess.Popen(
            ["wscript.exe", "//B", str(script_path)],
            creationflags=DETACHED_FLAGS,
            close_fds=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except (OSError, ValueError):
        try:
            script_path.unlink()
        except OSError:
            pass
    try:
        from ..win32.api import Win32API

        return Win32API.shell_execute(str(uninstaller), "open")
    except (ImportError, OSError):
        return False


__all__ = [
    "UNINSTALLER_NAMES", "candidate_install_roots", "find_uninstaller",
    "build_launcher_script", "launch_uninstaller", "launcher_script_path",
]