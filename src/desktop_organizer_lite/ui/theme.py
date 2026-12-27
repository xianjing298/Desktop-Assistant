# -*- coding: utf-8 -*-
"""深色悬浮卡片主题：颜色、字体、圆角与间距常量。"""

from __future__ import annotations


def _rgb(red: int, green: int, blue: int) -> int:
    """将 RGB 转为 Win32 COLORREF（0x00BBGGRR）。"""
    return (blue << 16) | (green << 8) | red


BG_COLOR = _rgb(24, 28, 38)              # 主卡片底色
CARD_COLOR = _rgb(34, 40, 54)            # 标题栏/按钮底色
CARD_HOVER = _rgb(48, 56, 74)
BORDER_COLOR = _rgb(58, 68, 88)
DIVIDER_COLOR = _rgb(52, 60, 78)
TEXT_MAIN = _rgb(240, 244, 250)
TEXT_SUB = _rgb(158, 170, 190)
ACCENT = _rgb(235, 156, 84)              # 暖琥珀强调色
ACCENT_BG = _rgb(66, 52, 40)
SUCCESS = _rgb(104, 198, 148)
DIAL_COLOR = _rgb(235, 156, 84)
DIAL_FACE = _rgb(44, 52, 68)
CAL_BG = _rgb(28, 33, 45)
CAL_TODAY_BG = _rgb(66, 52, 40)
SCROLLBAR_COLOR = _rgb(96, 110, 136)     # 容器滚动指示条滑块
EMPTY_HINT_COLOR = _rgb(120, 132, 152)   # 空分类占位提示
DANGER = _rgb(232, 116, 108)             # 卸载等危险动作文字色
DANGER_BG = _rgb(62, 42, 46)             # 危险动作按钮底色
GRIP_COLOR = _rgb(96, 108, 132)          # 右下角缩放手柄

FONT_FAMILY = "Microsoft YaHei UI"
MONO_FAMILY = "Consolas"
CORNER_RADIUS_PX = 8
PADDING_PX = 10
