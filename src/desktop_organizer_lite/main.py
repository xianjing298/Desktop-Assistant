# -*- coding: utf-8 -*-
"""先净桌面助手主入口。

启动顺序：DPI 感知 → COM 初始化 → 单实例检查 → 路径与配置装配 →
悬浮面板创建与消息循环。
"""

from __future__ import annotations

import ctypes
import sys
import traceback
from pathlib import Path

if __package__ in (None, ""):
    # 以 pythonw.exe -S -E "<app>/desktop_organizer_lite/main.py" 启动时，
    # 将父目录加入 sys.path 以支持绝对/相对包导入。
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from desktop_organizer_lite import config
from desktop_organizer_lite.core.manifest import ManifestStore
from desktop_organizer_lite.core.organizer import Organizer
from desktop_organizer_lite.core.settings import SettingsStore
from desktop_organizer_lite.core.single_instance import SingleInstance
from desktop_organizer_lite.ui.panel import FloatingPanel
from desktop_organizer_lite.win32 import api as W
from desktop_organizer_lite.win32 import types as T


def main() -> int:
    """程序主函数，返回进程退出码。"""
    W.set_dpi_awareness()
    hr = W.CoInitializeEx(None, T.COINIT_APARTMENTTHREADED)
    must_uninit = hr == 0
    singleton = SingleInstance()
    try:
        if not singleton.acquire():
            singleton.notify_existing()
            return 0

        desktop = W.get_desktop_path()
        manifest_store = ManifestStore(config.get_manifest_path())
        settings_store = SettingsStore(config.get_settings_path())
        organizer = Organizer(
            desktop=desktop,
            category_root=desktop / config.CATEGORY_ROOT_NAME,
            manifest_store=manifest_store,
        )
        organizer.ensure_category_dirs()

        settings = settings_store.load()
        panel = FloatingPanel(organizer, settings_store, settings)
        panel.start()
        return panel.run_message_loop()
    except Exception as exc:
        try:
            W.message_box(
                config.APP_NAME,
                f"启动失败：{exc}\n{traceback.format_exc(limit=3)}",
            )
        except OSError:
            pass
        return 1
    finally:
        singleton.release()
        if must_uninit:
            W.CoUninitialize()


if __name__ == "__main__":
    raise SystemExit(main())
