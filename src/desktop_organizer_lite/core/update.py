# -*- coding: utf-8 -*-
"""检查更新：查 GitHub 最新 Release、下载安装包、拉起升级脚本。

只有用户点设置页的「检查更新」才会联网，程序不在后台自动查询。
网络层见 ``win32/winhttp.py``（只用系统 WinHTTP，不依赖 ssl/urllib）。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from .. import config
from ..win32 import winhttp

REPO = "xianjing298/Desktop-Assistant"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
RELEASE_HOSTS = (
    "github.com",
    "objects.githubusercontent.com",
    "github-releases.githubusercontent.com",
    "release-assets.githubusercontent.com",
)
# DETACHED_PROCESS | CREATE_NO_WINDOW：升级脚本不弹黑框。
DETACHED_FLAGS = 0x00000008 | 0x08000000


class UpdateError(Exception):
    """检查更新过程中的任何可预期失败（网络、格式、平台）。"""


def parse_version(text: object) -> tuple[int, ...]:
    """把 "v1.5.6" / "1.5.6-beta" 解析成可比较的数字元组。"""
    raw = str(text or "").strip().lstrip("vV")
    parts: list[int] = []
    for chunk in raw.replace("-", ".").replace("_", ".").split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    if not parts:
        raise UpdateError(f"版本号无法解析: {text!r}")
    return tuple(parts)


def is_newer(latest: object, current: object) -> bool:
    """latest 是否比 current 新（按数字段逐位比较，缺位补 0）。"""
    try:
        left, right = parse_version(latest), parse_version(current)
    except UpdateError:
        return False
    width = max(len(left), len(right))
    return left + (0,) * (width - len(left)) > right + (0,) * (width - len(right))


def pick_asset(release: dict) -> dict | None:
    """从 Release 资产里挑安装包：优先 Setup.exe，其次任意 .exe。"""
    assets = release.get("assets")
    if not isinstance(assets, list):
        return None
    candidates = [
        asset for asset in assets
        if isinstance(asset, dict) and str(asset.get("name", "")).lower().endswith(".exe")
    ]
    if not candidates:
        return None
    for asset in candidates:
        if "setup" in str(asset.get("name", "")).lower():
            return asset
    return candidates[0]


def release_summary(release: dict, current: object) -> dict | None:
    """把 Release JSON 收敛成界面要用的信息；不比当前新时返回 None。"""
    tag = str(release.get("tag_name") or "").strip()
    if not tag or not is_newer(tag, current):
        return None
    asset = pick_asset(release)
    return {
        "version": tag.lstrip("vV"),
        "tag": tag,
        "url": str((asset or {}).get("browser_download_url", "")),
        "name": str((asset or {}).get("name", "")),
        "size": int((asset or {}).get("size") or 0),
        "notes": str(release.get("body") or ""),
        "page": str(release.get("html_url") or RELEASES_PAGE),
    }


def fetch_latest_release(fetch_text=None) -> dict:
    """读取 GitHub 的 latest release JSON；fetch_text 可注入以便测试。"""
    reader = fetch_text or winhttp.get_text
    try:
        raw = reader(LATEST_URL)
    except winhttp.HttpError as exc:
        raise UpdateError(str(exc)) from exc
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise UpdateError("返回内容不是 JSON") from exc
    if not isinstance(data, dict) or not data.get("tag_name"):
        raise UpdateError("返回内容缺少版本信息")
    return data


def check_for_update(current: object, fetch_text=None) -> dict | None:
    """检查是否有新版本：有则返回 release_summary，否则返回 None。"""
    release = fetch_latest_release(fetch_text)
    return release_summary(release, current)


def update_dir() -> Path:
    """安装包下载目录（应用数据目录下的 update 子目录）。"""
    return Path(config.get_app_data_dir()) / "update"


def download_installer(url: str, asset_name: str, progress=None,
                       downloader=None) -> Path:
    """把安装包下载到本地；返回落盘路径。

    只允许 https 且域名属于 GitHub 的资产地址，防止被改到别处去下载。
    """
    try:
        scheme, host, _path, _port = winhttp.split_url(url)
    except winhttp.HttpError as exc:
        raise UpdateError(str(exc)) from exc
    if scheme != "https" or host.lower() not in RELEASE_HOSTS:
        raise UpdateError(f"下载地址不可信: {url}")
    name = os.path.basename(asset_name or "setup.exe")
    if not name.lower().endswith(".exe"):
        name += ".exe"
    target_dir = update_dir()
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise UpdateError(f"无法创建下载目录: {exc}") from exc
    dest = target_dir / name
    tmp = dest.with_name(dest.name + ".part")
    saver = downloader or winhttp.download_to
    try:
        saver(url, tmp, progress)
    except winhttp.HttpError as exc:
        _silent_unlink(tmp)
        raise UpdateError(str(exc)) from exc
    except OSError as exc:
        _silent_unlink(tmp)
        raise UpdateError(f"写入失败: {exc}") from exc
    try:
        os.replace(tmp, dest)
    except OSError as exc:
        _silent_unlink(tmp)
        raise UpdateError(f"写入失败: {exc}") from exc
    try:
        if dest.stat().st_size <= 0:
            _silent_unlink(dest)
            raise UpdateError("下载内容为空")
    except OSError as exc:
        raise UpdateError(f"写入失败: {exc}") from exc
    return dest


def _silent_unlink(path: Path) -> None:
    """删除临时文件，失败忽略。"""
    try:
        Path(path).unlink()
    except OSError:
        pass


def install_root() -> Path | None:
    """返回安装根目录（含 unins000.exe 的那层）；免安装运行时返回 None。"""
    roots: list[Path] = []
    if sys.executable:
        try:
            exe_dir = Path(sys.executable).resolve().parent
            roots.extend([exe_dir, exe_dir.parent])
        except OSError:
            pass
    roots.append(config.get_install_dir())
    for root in roots:
        try:
            if (root / "unins000.exe").is_file() or (root / "unins000.dat").is_file():
                return root
        except OSError:
            continue
    return None


def build_updater_script(setup: Path, root: Path, delay_ms: int = 1500) -> str:
    """生成升级用 VBScript：等本进程退出 → 静默安装 → 重新启动。"""
    runtime = Path(root) / "runtime" / config.LAUNCHER_NAME
    main_py = Path(root) / "app" / "desktop_organizer_lite" / "main.py"

    def q(path: object) -> str:
        text = str(path).replace('"', "")
        return 'Chr(34) & "' + text + '" & Chr(34)'

    lines = [
        "On Error Resume Next",
        'Set sh = CreateObject("WScript.Shell")',
        f"WScript.Sleep {int(delay_ms)}",
        f'sh.Run "taskkill /f /im {config.LAUNCHER_NAME}", 0, True',
        f"WScript.Sleep {int(delay_ms)}",
        f'sh.Run {q(setup)} & " /VERYSILENT /SUPPRESSMSGBOXES /NORESTART '
        '/CLOSEAPPLICATIONS", 0, True',
        "WScript.Sleep 800",
        f'sh.Run {q(runtime)} & " -S -E " & {q(main_py)}, 1, False',
        'Set fso = CreateObject("Scripting.FileSystemObject")',
        "fso.DeleteFile WScript.ScriptFullName, True",
    ]
    return "\r\n".join(lines) + "\r\n"


def updater_script_path() -> Path:
    """升级脚本落盘位置（应用数据目录）。"""
    return Path(config.get_app_data_dir()) / "update_launch.vbs"


def launch_updater(setup: Path, root: Path, delay_ms: int = 1500) -> bool:
    """写脚本并拉起 wscript；成功返回 True。"""
    script = build_updater_script(setup, root, delay_ms)
    path = updater_script_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-16", newline="") as handle:
            handle.write(script)
        subprocess.Popen(
            ["wscript.exe", "//B", str(path)],
            creationflags=DETACHED_FLAGS,
            close_fds=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except (OSError, ValueError):
        _silent_unlink(path)
        return False


__all__ = [
    "UpdateError", "parse_version", "is_newer", "pick_asset", "release_summary",
    "fetch_latest_release", "check_for_update", "download_installer",
    "install_root", "build_updater_script", "launch_updater",
    "updater_script_path", "update_dir", "RELEASES_PAGE",
]
