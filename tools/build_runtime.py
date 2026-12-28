# -*- coding: utf-8 -*-
"""裁剪 Python 3.13 运行时并校验 -S -E 导入闭包（盘符无关）。"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
RUNTIME_DIR = BUILD / "runtime"
APP_DIR = BUILD / "app"

ROOT_FILES = (
    "pythonw.exe",
    "python313.dll",
    "python3.dll",
    "vcruntime140.dll",
    "vcruntime140_1.dll",
)

DLL_FILES = (
    "_ctypes.pyd",
    "libffi-8.dll",
    "_bz2.pyd",
    "_lzma.pyd",
    "_hashlib.pyd",
)

# Python 3.13 中 pathlib/re/sysconfig 已改为包目录；此清单按实测 3.13.12 白名单裁剪。
LIB_FILES = (
    "os.py", "ntpath.py", "genericpath.py", "datetime.py",
    "_pydatetime.py", "_strptime.py", "sre_compile.py",
    "sre_constants.py", "sre_parse.py", "shutil.py", "stat.py", "fnmatch.py",
    "glob.py", "bz2.py", "lzma.py", "_compression.py", "hashlib.py",
    "functools.py", "enum.py", "reprlib.py",
    "textwrap.py", "traceback.py", "linecache.py", "types.py", "io.py",
    "codecs.py", "abc.py", "contextlib.py", "copyreg.py", "operator.py",
    "keyword.py", "bisect.py", "random.py",
    "warnings.py", "weakref.py", "tempfile.py", "subprocess.py",
    "threading.py", "signal.py", "locale.py",
    "__future__.py", "_collections_abc.py", "_sitebuiltins.py",
    "token.py", "heapq.py", "_weakrefset.py", "_threading_local.py",
    "_colorize.py", "_opcode_metadata.py", "_pyio.py", "_py_abc.py",
    "ast.py", "calendar.py", "copy.py", "dataclasses.py", "dis.py",
    "inspect.py", "opcode.py", "posixpath.py", "struct.py", "tokenize.py",
    "typing.py", "uuid.py", "string.py",
)

LIB_PACKAGES = (
    "json", "ctypes", "collections", "importlib", "encodings",
    "pathlib", "re", "sysconfig",
)

SELFTEST_IMPORTS = (
    "import sys; sys.path.insert(0, r'{app}'); "
    "import ctypes, json, datetime, pathlib, shutil, subprocess, traceback, "
    "collections, enum, re, threading, signal, time, locale, sysconfig, "
    "tempfile, bz2, lzma, hashlib, codecs, io; "
    "import desktop_organizer_lite.config, desktop_organizer_lite.core.classifier, "
    "desktop_organizer_lite.core.manifest, desktop_organizer_lite.core.organizer, "
        "desktop_organizer_lite.core.settings, desktop_organizer_lite.core.uninstall, "
        "desktop_organizer_lite.core.update, desktop_organizer_lite.core.startup, "
    "desktop_organizer_lite.core.lunar, "
    "desktop_organizer_lite.core.lunar_data, desktop_organizer_lite.core.single_instance, "
    "desktop_organizer_lite.win32.types, desktop_organizer_lite.win32.api, "
    "desktop_organizer_lite.win32.window, desktop_organizer_lite.win32.gdi, "
    "desktop_organizer_lite.win32.dialogs, desktop_organizer_lite.win32.winhttp, "
    "desktop_organizer_lite.win32.keyhook, desktop_organizer_lite.win32.shell_menu, "
    "desktop_organizer_lite.win32.dragsource, desktop_organizer_lite.win32.dragdrop, "
    "desktop_organizer_lite.win32.inputbox, desktop_organizer_lite.ui.theme, "
    "desktop_organizer_lite.ui.layout, desktop_organizer_lite.ui.calendar_view, "
    "desktop_organizer_lite.ui.panel, "
    "desktop_organizer_lite.ui.context_menu, desktop_organizer_lite.ui.icon_cache, "
    "desktop_organizer_lite.ui.category_container, desktop_organizer_lite.main; "
    "open(r'{marker}', 'w', encoding='utf-8').write('OK')"
)


def _expand_env(text: str) -> str:
    """展开 Windows 环境变量，未定义时保持原样且不依赖固定盘符。"""
    return os.path.expandvars(text)


def _as_source_dir(candidate: Path | str | None) -> Path | None:
    """把用户给出的目录或 python.exe/pythonw.exe 路径归一化为运行时根目录。"""
    if not candidate:
        return None
    path = Path(_expand_env(str(candidate))).expanduser()
    if path.is_file() and path.suffix.lower() == ".exe":
        path = path.parent
    try:
        return path.resolve()
    except OSError:
        return path


def _is_valid_source(path: Path | None) -> bool:
    """校验候选目录是否具备裁剪所需的 Python 3.13 运行时文件。"""
    if path is None or not path.is_dir():
        return False
    return (
        (path / "pythonw.exe").is_file()
        and (path / "python313.dll").is_file()
        and (path / "DLLs" / "_ctypes.pyd").is_file()
        and (path / "Lib" / "os.py").is_file()
    )


def _registry_candidates() -> list[Path]:
    """从 Windows 注册表读取已安装的 Python 3.13 位置（若可用）。"""
    found: list[Path] = []
    if sys.platform != "win32":
        return found
    try:
        import winreg
    except ImportError:
        return found
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for key_name in (r"SOFTWARE\Python\PythonCore\3.13\InstallPath",
                         r"SOFTWARE\Python\PythonCore\3.13-64\InstallPath"):
            try:
                with winreg.OpenKey(hive, key_name) as key:
                    value, _ = winreg.QueryValueEx(key, "")
                if value:
                    found.append(Path(str(value)))
            except OSError:
                continue
    return found


def _common_candidates() -> list[Path]:
    """按盘符无关方式列举常见 Python 3.13 安装位置。"""
    system_drive = os.environ.get("SystemDrive", "C:")
    local_appdata = os.environ.get("LOCALAPPDATA") or _expand_env(r"%USERPROFILE%\AppData\Local")
    user_profile = os.environ.get("USERPROFILE") or _expand_env("%USERPROFILE%")
    program_files = os.environ.get("ProgramFiles") or f"{system_drive}\\Program Files"
    program_files_x86 = os.environ.get("ProgramFiles(x86)") or f"{system_drive}\\Program Files (x86)"

    raw_candidates = [
        str(Path(sys.base_prefix)),
        str(Path(sys.prefix)),
        f"{local_appdata}\\Programs\\Python\\Python313",
        f"{program_files}\\Python313",
        f"{system_drive}\\Python313",
        f"{user_profile}\\.workbuddy\\binaries\\python\\versions\\3.13.12",
    ]
    # 兼容 .workbuddy 托管的其他 3.13.x 补丁版本。
    versions_root = Path(user_profile) / ".workbuddy" / "binaries" / "python" / "versions"
    if versions_root.is_dir():
        raw_candidates.extend(str(p) for p in sorted(versions_root.glob("3.13.*"), reverse=True))
    raw_candidates.extend(str(p) for p in _registry_candidates())
    return [_as_source_dir(item) for item in raw_candidates if item]


def find_source(explicit: str | None = None) -> Path:
    """按优先级探测源 Python 运行时目录。

    优先级：--source > PYTHON_HOME / DESKTOP_ASSISTANT_PYTHON >
    当前 sys.executable 所在目录（含 python313.dll）> PATH 中 python.exe >
    常见安装位置与注册表。
    """
    tried: list[str] = []

    def check(candidate: Path | str | None, label: str) -> Path | None:
        resolved = _as_source_dir(candidate)
        if resolved is not None:
            tried.append(f"{label}: {resolved}")
        if _is_valid_source(resolved):
            assert resolved is not None
            return resolved
        return None

    # 1) 命令行显式指定
    if explicit:
        found = check(explicit, "--source")
        if found:
            return found
        raise FileNotFoundError(
            f"--source 指定的 Python 3.13 运行时不可用（需含 pythonw.exe、python313.dll、"
            f"DLLs/_ctypes.pyd、Lib/os.py）：{_as_source_dir(explicit)}"
        )

    # 2) 环境变量
    for env_name in ("PYTHON_HOME", "DESKTOP_ASSISTANT_PYTHON"):
        value = os.environ.get(env_name)
        if value:
            found = check(value, f"环境变量 {env_name}")
            if found:
                return found

    # 3) 当前解释器所在目录
    found = check(Path(sys.executable).parent, "当前 sys.executable 所在目录")
    if found:
        return found

    # 4) PATH 中的 python.exe / python3.exe
    for exe_name in ("python.exe", "python3.exe"):
        located = shutil.which(exe_name)
        if located:
            found = check(located, f"PATH 中的 {exe_name}")
            if found:
                return found

    # 5) 常见安装位置与注册表
    for candidate in _common_candidates():
        found = check(candidate, "常见安装位置")
        if found:
            return found

    preview = "\n  ".join(tried[:12])
    raise FileNotFoundError(
        "未找到可用的 Python 3.13 运行时（必须包含 pythonw.exe、python313.dll、"
        "DLLs/_ctypes.pyd、Lib/os.py，且需为 64 位 3.13）。\n"
        "已尝试位置：\n  " + preview + "\n"
        "请通过命令行参数 --source \"<Python 3.13 安装目录>\" 指定，"
        "或设置环境变量 PYTHON_HOME / DESKTOP_ASSISTANT_PYTHON 后重试。"
    )


def dir_size(path: Path) -> int:
    """递归统计目录字节数。"""
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def copy_file(src: Path, dst: Path) -> None:
    """复制单个文件，缺失时抛出明确错误。"""
    if not src.is_file():
        raise FileNotFoundError(f"运行时必需文件缺失: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def copy_lib_entry(src_root: Path, dst_root: Path, name: str) -> None:
    """复制标准库文件或整个包（剔除 __pycache__）。"""
    src = src_root / name
    dst = dst_root / name
    if not src.exists():
        raise FileNotFoundError(f"标准库条目缺失: {src}")
    if src.is_dir():
        shutil.copytree(
            src, dst,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
            dirs_exist_ok=True,
        )
    else:
        copy_file(src, dst)


def build_runtime(source: Path) -> None:
    """按白名单裁剪运行时并复制应用源码。"""
    if not source.is_dir():
        raise FileNotFoundError(f"源 Python 运行时不存在: {source}")
    # 覆盖式复制而非整目录删除，避免误删已构建产物与触发批量删除保护。
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    APP_DIR.mkdir(parents=True, exist_ok=True)

    for name in ROOT_FILES:
        copy_file(source / name, RUNTIME_DIR / name)
    for name in DLL_FILES:
        copy_file(source / "DLLs" / name, RUNTIME_DIR / "DLLs" / name)
    for name in LIB_FILES:
        copy_lib_entry(source / "Lib", RUNTIME_DIR / "Lib", name)
    for name in LIB_PACKAGES:
        copy_lib_entry(source / "Lib", RUNTIME_DIR / "Lib", name)

    # 任务管理器里显示的进程名就是可执行文件名：复制一份带品牌名的启动器，
    # pythonw.exe 原文件保留（无控制台窗口由 PE 子系统决定，改名不影响）。
    copy_file(RUNTIME_DIR / "pythonw.exe", RUNTIME_DIR / "XianJingDesk.exe")

    shutil.copytree(
        ROOT / "src" / "desktop_organizer_lite",
        APP_DIR / "desktop_organizer_lite",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
        dirs_exist_ok=True,
    )


def verify_runtime() -> None:
    """以裁剪后的 XianJingDesk.exe -S -E 验证全应用导入闭包。"""
    marker = RUNTIME_DIR / "_selftest.ok"
    if marker.exists():
        marker.unlink()
    code = SELFTEST_IMPORTS.format(marker=str(marker), app=str(APP_DIR))
    proc = subprocess.run(
        [str(RUNTIME_DIR / "XianJingDesk.exe"), "-S", "-E", "-c", code],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0 or not marker.is_file():
        raise RuntimeError(
            f"裁剪运行时 -S -E 导入自检失败: returncode={proc.returncode}, stderr={proc.stderr}"
        )
    marker.unlink()


def main(argv: list[str] | None = None) -> int:
    """生成 build/runtime 与 build/app 并执行启动自检。"""
    parser = argparse.ArgumentParser(description="裁剪 Python 3.13 运行时并校验导入闭包")
    parser.add_argument(
        "--source",
        default=None,
        help="源 Python 3.13 安装目录或 python.exe 路径（省略则自动探测）",
    )
    args = parser.parse_args(argv)
    source = find_source(args.source)
    print(f"源 Python 运行时: {source}")
    build_runtime(source)
    verify_runtime()
    runtime_size = dir_size(RUNTIME_DIR)
    app_size = dir_size(APP_DIR)
    print(f"裁剪运行时生成成功: {RUNTIME_DIR} ({runtime_size / 1048576:.2f} MB)")
    print(f"应用源码复制成功: {APP_DIR} ({app_size / 1048576:.2f} MB)")
    print(f"XianJingDesk.exe -S -E 导入闭包自检通过（应用源码 {sum(1 for _ in (APP_DIR / 'desktop_organizer_lite').rglob('*.py'))} 个 .py）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
