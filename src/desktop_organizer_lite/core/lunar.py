# -*- coding: utf-8 -*-
"""1900–2100 农历、干支、生肖与月历格算法（纯标准库，零联网）。"""

from __future__ import annotations

import calendar
import datetime
from dataclasses import dataclass

from .. import config
from . import lunar_data

STEMS = "甲乙丙丁戊己庚辛壬癸"
BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
ANIMALS = "鼠牛虎兔龙蛇马羊猴鸡狗猪"
WEEKDAYS = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
MONTH_NAMES = ("", "正月", "二月", "三月", "四月", "五月", "六月", "七月", "八月", "九月", "十月", "冬月", "腊月")
DAY_NAMES = (
    "", "初一", "初二", "初三", "初四", "初五", "初六", "初七", "初八", "初九", "初十",
    "十一", "十二", "十三", "十四", "十五", "十六", "十七", "十八", "十九", "二十",
    "廿一", "廿二", "廿三", "廿四", "廿五", "廿六", "廿七", "廿八", "廿九", "三十",
)


@dataclass(frozen=True)
class LunarDate:
    """农历日期与干支生肖。"""

    lunar_year: int
    lunar_month: int                # 1..12，不含闰月偏移
    lunar_day: int                  # 1..30
    is_leap: bool
    gan_zhi: str
    zodiac: str

    def month_name(self) -> str:
        """返回农历月名（闰月带「闰」前缀）。"""
        return ("闰" if self.is_leap else "") + MONTH_NAMES[self.lunar_month]

    def day_name(self) -> str:
        """返回农历日名（初一..三十）。"""
        return DAY_NAMES[self.lunar_day]


@dataclass(frozen=True)
class CalendarCell:
    """月历中的单个日期格。"""

    date: datetime.date
    in_month: bool
    lunar_month: int
    lunar_day: int
    is_leap: bool
    gan_zhi: str
    zodiac: str

    def label(self) -> str:
        """农历短标注：初一显示月名，其余显示日名。"""
        if self.lunar_day == 1 and 1 <= self.lunar_month <= 12:
            return ("闰" if self.is_leap else "") + MONTH_NAMES[self.lunar_month]
        if 1 <= self.lunar_day <= 30:
            return DAY_NAMES[self.lunar_day]
        return ""


class LunarCalendar:
    """基于内置数据表的农历换算器。"""

    def __init__(self) -> None:
        self.min_date: datetime.date = config.MIN_LUNAR_DATE
        self.max_date: datetime.date = config.MAX_LUNAR_DATE

    @staticmethod
    def _info(year: int) -> int:
        """取指定年份的 16-bit 数据表条目。"""
        if not (lunar_data.MIN_YEAR <= year <= lunar_data.MAX_YEAR):
            raise ValueError(f"年份超出农历范围: {year}")
        return lunar_data.LUNAR_INFO[year - lunar_data.MIN_YEAR]

    @staticmethod
    def _month_days(info: int, month: int) -> int:
        """返回正常农历月天数（29 或 30）。"""
        return 30 if (info >> (15 - (month - 1))) & 1 else 29

    @staticmethod
    def _leap_month(info: int) -> int:
        """返回闰月月份（0 表示无闰月）。"""
        return info & 0x000F

    @staticmethod
    def _leap_days(info: int) -> int:
        """返回闰月天数（29 或 30）。"""
        return 30 if (info >> 16) & 1 else 29

    @classmethod
    def days_in_lunar_year(cls, year: int) -> int:
        """返回指定农历年的总天数。"""
        info = cls._info(year)
        total = sum(cls._month_days(info, month) for month in range(1, 13))
        if cls._leap_month(info):
            total += cls._leap_days(info)
        return total

    @classmethod
    def new_year_date(cls, year: int) -> datetime.date:
        """返回指定农历年正月初一的公历日期。"""
        start = lunar_data.BASE_DATE
        for y in range(lunar_data.MIN_YEAR, year):
            start += datetime.timedelta(days=cls.days_in_lunar_year(y))
        return start

    @staticmethod
    def gan_zhi_shengxiao(lunar_year: int) -> tuple[str, str]:
        """按农历正月初一为界计算干支与生肖。"""
        offset = lunar_year - 4
        return (STEMS[offset % 10] + BRANCHES[offset % 12], ANIMALS[offset % 12])

    def lunar_from_date(self, d: datetime.date) -> LunarDate:
        """将公历日期转换为农历日期。"""
        if not isinstance(d, datetime.date):
            raise TypeError("d 必须为 datetime.date")
        if d < self.min_date or d > self.max_date:
            raise ValueError(f"日期超出农历支持范围 {self.min_date}..{self.max_date}: {d}")
        offset = (d - self.min_date).days
        year = lunar_data.MIN_YEAR
        for _ in range(lunar_data.MAX_YEAR - lunar_data.MIN_YEAR + 1):
            year_days = self.days_in_lunar_year(year)
            if offset < year_days:
                break
            offset -= year_days
            year += 1
        else:
            raise ValueError(f"日期定位失败: {d}")

        info = self._info(year)
        leap_month = self._leap_month(info)
        leap_days = self._leap_days(info)
        for month in range(1, 13):
            days = self._month_days(info, month)
            if offset < days:
                gz, zodiac = self.gan_zhi_shengxiao(year)
                return LunarDate(year, month, offset + 1, False, gz, zodiac)
            offset -= days
            if leap_month == month:
                if offset < leap_days:
                    gz, zodiac = self.gan_zhi_shengxiao(year)
                    return LunarDate(year, month, offset + 1, True, gz, zodiac)
                offset -= leap_days
        raise ValueError(f"农历月定位失败: {d}")

    def month_cells(self, year: int, month: int) -> list[CalendarCell]:
        """生成周一为首列的月历格（含上下月补位，每行 7 格）。"""
        first = datetime.date(year, month, 1)
        start = first - datetime.timedelta(days=first.weekday())
        _, last_day = calendar.monthrange(year, month)
        total = first.weekday() + last_day
        rows = (total + 6) // 7
        cells: list[CalendarCell] = []
        for index in range(rows * 7):
            current = start + datetime.timedelta(days=index)
            in_month = current.year == year and current.month == month
            try:
                lunar = self.lunar_from_date(current)
                cells.append(CalendarCell(
                    current, in_month, lunar.lunar_month, lunar.lunar_day,
                    lunar.is_leap, lunar.gan_zhi, lunar.zodiac,
                ))
            except ValueError:
                cells.append(CalendarCell(current, in_month, 0, 0, False, "", ""))
        return cells

    def format_date_line(self, d: datetime.date) -> str:
        """格式化主日期行，例如「12月27日 星期日 丙午·马·冬月十九」。"""
        lunar = self.lunar_from_date(d)
        weekday = WEEKDAYS[d.weekday()]
        return (
            f"{d.month}月{d.day}日 {weekday} "
            f"{lunar.gan_zhi}·{lunar.zodiac}·{lunar.month_name()}{lunar.day_name()}"
        )


__all__ = ["LunarDate", "CalendarCell", "LunarCalendar", "WEEKDAYS", "MONTH_NAMES", "DAY_NAMES"]
