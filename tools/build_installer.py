# -*- coding: utf-8 -*-
"""调用 Inno Setup 编译器生成单文件安装程序并校验产物（盘符无关）。"""

from __future__ import annotations

import argparse
import os
import struct
import subprocess
import sys
from pathlib import Path
from shutil import which

ROOT = Path(__file__).resolve().parents[1]
ISS = ROOT / "installer" / "DesktopAssistantLite.iss"
ICON = ROOT / "installer" / "icon.ico"
OUTPUT = ROOT / "build" / "output" / "先净桌面助手_Setup.exe"


def _iscc_candidates() -> list[Path]:
    """按盘符无关方式列举 Inno Setup 编译器常见位置。"""
    system_drive = os.environ.get("SystemDrive", "C:")
    program_files = os.environ.get("ProgramFiles") or f"{system_drive}\\Program Files"
    program_files_x86 = os.environ.get("ProgramFiles(x86)") or f"{system_drive}\\Program Files (x86)"
    local_appdata = os.environ.get("LOCALAPPDATA") or os.path.expandvars(r"%USERPROFILE%\AppData\Local")
    # 本机已验证的 D:\InnoSetup6 优先，保证与既有 QA 基线产物字节一致；
    # 其他电脑上不存在 D 盘时会自动跳过并继续后续候选。
    raw = (
        "D:\\InnoSetup6\\ISCC.exe",
        f"{program_files_x86}\\Inno Setup 7\\ISCC.exe",
        f"{program_files}\\Inno Setup 7\\ISCC.exe",
        f"{program_files_x86}\\Inno Setup 6\\ISCC.exe",
        f"{program_files}\\Inno Setup 6\\ISCC.exe",
        f"{system_drive}\\InnoSetup6\\ISCC.exe",
        f"{local_appdata}\\Programs\\Inno Setup 6\\ISCC.exe",
    )
    return [Path(os.path.expandvars(item)) for item in raw]


def ensure_icon() -> None:
    """用标准库生成合法 32×32 32bpp ICO 图标（若不存在）。"""
    if ICON.is_file() and ICON.stat().st_size > 100:
        return
    size = 32
    pixels = bytearray(size * size * 4)
    for y in range(size):
        for x in range(size):
            # 深蓝圆角卡片 + 暖琥珀表盘与指针。
            dx = max(0, abs(x - 15.5) - 10.0)
            dy = max(0, abs(y - 15.5) - 10.0)
            inside = dx * dx + dy * dy <= 25.0
            if not inside:
                r, g, b, a = 0, 0, 0, 0
            else:
                cx, cy = 15.5, 15.5
                dist = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
                if dist <= 9.5:
                    r, g, b, a = 44, 52, 68, 255
                    if 8.0 <= dist <= 9.5:
                        r, g, b = 235, 156, 84
                    # 时针（指向 10 点）与分针（指向 2 点）。
                    if (abs(x - cx) <= 0.7 and y < cy and y >= cy - 6) or (
                        abs((y - cy) - 0.58 * (x - cx)) <= 0.7 and x >= cx and x <= cx + 6
                    ):
                        r, g, b = 240, 244, 250
                else:
                    r, g, b, a = 24, 28, 38, 255
            idx = ((size - 1 - y) * size + x) * 4
            pixels[idx:idx + 4] = bytes((b, g, r, a))

    header = struct.pack("<HHH", 0, 1, 1)
    image = struct.pack(
        "<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(pixels) + size * 4,
        0, 0, 0, 0,
    ) + bytes(pixels) + bytes(size * 4)
    entry = struct.pack(
        "<BBBBHHII", size, size, 0, 0, 1, 32, len(image), 22
    )
    ICON.parent.mkdir(parents=True, exist_ok=True)
    ICON.write_bytes(header + entry + image)


def _normalize_iscc(candidate: Path | str | None) -> Path | None:
    """把用户给出的 ISCC.exe 路径或所在目录归一化为可执行文件路径。"""
    if not candidate:
        return None
    path = Path(os.path.expandvars(str(candidate))).expanduser()
    if path.is_dir():
        path = path / "ISCC.exe"
    return path.resolve()


def find_iscc(explicit: str | None = None) -> Path:
    """按优先级定位 Inno Setup 编译器。"""
    tried: list[str] = []

    def check(candidate: Path | str | None, label: str) -> Path | None:
        resolved = _normalize_iscc(candidate)
        if resolved is not None:
            tried.append(f"{label}: {resolved}")
        if resolved is not None and resolved.is_file():
            return resolved
        return None

    # 1) 命令行显式指定
    if explicit:
        found = check(explicit, "--iscc")
        if found:
            return found
        raise FileNotFoundError(f"--iscc 指定的 Inno Setup 编译器不存在：{_normalize_iscc(explicit)}")

    # 2) 环境变量
    env_value = os.environ.get("ISCC_EXE")
    if env_value:
        found = check(env_value, "环境变量 ISCC_EXE")
        if found:
            return found

    # 3) 常见安装位置（允许在其他电脑上不存在 D 盘）
    for candidate in _iscc_candidates():
        found = check(candidate, "常见安装位置")
        if found:
            return found

    # 4) PATH 中的 ISCC.exe / iscc
    for exe_name in ("ISCC.exe", "iscc"):
        located = which(exe_name)
        if located:
            found = check(located, f"PATH 中的 {exe_name}")
            if found:
                return found

    preview = "\n  ".join(tried)
    raise FileNotFoundError(
        "未找到 Inno Setup 编译器 ISCC.exe。\n"
        "已尝试位置：\n  " + preview + "\n"
        "请通过命令行参数 --iscc \"<ISCC.exe 路径>\" 指定，"
        "或设置环境变量 ISCC_EXE，或将 ISCC.exe 加入 PATH 后重试。"
    )


def main(argv: list[str] | None = None) -> int:
    """编译安装包并校验 PE 头与大小。"""
    parser = argparse.ArgumentParser(description="调用 Inno Setup 编译单文件安装包")
    parser.add_argument(
        "--iscc",
        default=None,
        help="ISCC.exe 或其所在目录路径（省略则自动探测）",
    )
    args = parser.parse_args(argv)
    ensure_icon()
    if not ISS.is_file():
        raise FileNotFoundError(f"缺少 Inno Setup 脚本: {ISS}")
    raw = ISS.read_bytes()
    if not raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError("DesktopAssistantLite.iss 必须为 UTF-8 with BOM")
    iscc = find_iscc(args.iscc)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    if OUTPUT.exists():
        OUTPUT.unlink()
    proc = subprocess.run(
        [str(iscc), "/Qp", str(ISS)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr)
        raise RuntimeError(f"ISCC.exe 编译失败，退出码 {proc.returncode}")
    if not OUTPUT.is_file():
        raise FileNotFoundError(f"未生成安装程序: {OUTPUT}")
    data_head = OUTPUT.read_bytes()[:2]
    if data_head != b"MZ":
        raise ValueError("安装程序缺少 PE 头 MZ")
    size = OUTPUT.stat().st_size
    print(f"Inno Setup 编译器: {iscc}")
    print(f"安装程序绝对路径: {OUTPUT}")
    print(f"安装程序大小: {size} 字节 ({size / 1048576:.2f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
