# -*- coding: utf-8 -*-
"""月历视图状态（翻月、回到今天、生成公历+农历格）。"""

from __future__ import annotations

import datetime

from .. import config
from ..core import i18n
from ..core.lunar import CalendarCell, LunarCalendar


class CalendarView:
    """管理当前展示的年月与数据边界。"""

    def __init__(self, year: int, month: int) -> None:
        self.lunar: LunarCalendar = LunarCalendar()
        self.min_date: datetime.date = config.MIN_LUNAR_DATE
        self.max_date: datetime.date = config.MAX_LUNAR_DATE
        self.year: int = year
        self.month: int = month
        self._clamp()

    def _clamp(self) -> None:
        """将年月夹取到支持范围内。"""
        first = datetime.date(self.year, self.month, 1)
        min_first = datetime.date(self.min_date.year, self.min_date.month, 1)
        max_first = datetime.date(self.max_date.year, self.max_date.month, 1)
        if first < min_first:
            self.year, self.month = min_first.year, min_first.month
        elif first > max_first:
            self.year, self.month = max_first.year, max_first.month

    def prev_month(self) -> None:
        """切换到上一月。"""
        if self.month == 1:
            self.year -= 1
            self.month = 12
        else:
            self.month -= 1
        self._clamp()

    def next_month(self) -> None:
        """切换到下一月。"""
        if self.month == 12:
            self.year += 1
            self.month = 1
        else:
            self.month += 1
        self._clamp()

    def today(self) -> None:
        """回到今天所在月份。"""
        current = datetime.date.today()
        self.year, self.month = current.year, current.month
        self._clamp()

    def set_bounds(self, min_date: datetime.date, max_date: datetime.date) -> None:
        """设置可浏览的日期边界。"""
        self.min_date = min_date
        self.max_date = max_date
        self._clamp()

    def header_text(self, lang: str = "zh") -> str:
        """返回顶部标题：中文「2026年12月 丙午·马」，其它语言只给公历年月。"""
        first = datetime.date(self.year, self.month, 1)
        if first < self.min_date:
            first = self.min_date
        lunar = self.lunar.lunar_from_date(first)
        lunar_text = f"{self.year}年{self.month}月 {lunar.gan_zhi}·{lunar.zodiac}"
        return i18n.calendar_header(self.year, self.month, lang, lunar_text)

    def weeks(self) -> list[list[CalendarCell]]:
        """按周（周一至周日）返回日历格。"""
        cells = self.lunar.month_cells(self.year, self.month)
        visible = [cell for cell in cells if self.min_date <= cell.date <= self.max_date]
        weeks: list[list[CalendarCell]] = []
        for index in range(0, len(visible), 7):
            weeks.append(visible[index:index + 7])
        return weeks
