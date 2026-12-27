# -*- coding: utf-8 -*-
"""农历权威基准点与数据表连续性单测。"""

from __future__ import annotations

import datetime
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from desktop_organizer_lite.core.lunar import CalendarCell, LunarCalendar, LunarDate  # noqa: E402
from desktop_organizer_lite.core import lunar_data  # noqa: E402
from desktop_organizer_lite.ui.calendar_view import CalendarView  # noqa: E402

BASELINES = [
    # (公历日期, 星期, 干支, 生肖, 农历月名, 农历日名, 闰月)
    ("1900-01-31", "星期三", "庚子", "鼠", "正月", "初一", False),
    ("1901-02-19", "星期二", "辛丑", "牛", "正月", "初一", False),
    ("1976-08-27", "星期五", "丙辰", "龙", "八月", "初三", False),
    ("2000-01-01", "星期六", "己卯", "兔", "冬月", "廿五", False),
    ("2020-01-25", "星期六", "庚子", "鼠", "正月", "初一", False),
    ("2023-03-22", "星期三", "癸卯", "兔", "二月", "初一", True),
    ("2023-04-20", "星期四", "癸卯", "兔", "三月", "初一", False),
    ("2024-02-10", "星期六", "甲辰", "龙", "正月", "初一", False),
    ("2025-01-29", "星期三", "乙巳", "蛇", "正月", "初一", False),
    ("2025-07-25", "星期五", "乙巳", "蛇", "六月", "初一", True),
    ("2026-01-01", "星期四", "乙巳", "蛇", "冬月", "十三", False),
    ("2026-02-16", "星期一", "乙巳", "蛇", "腊月", "廿九", False),
    ("2026-02-17", "星期二", "丙午", "马", "正月", "初一", False),
    ("2026-12-27", "星期日", "丙午", "马", "冬月", "十九", False),
    ("2100-12-31", "星期五", "庚申", "猴", "腊月", "初一", False),
]


class TestLunar(unittest.TestCase):
    """农历算法正确性测试。"""

    def setUp(self) -> None:
        self.calendar = LunarCalendar()

    def test_baselines(self) -> None:
        """架构文档 3.4 节 15 个权威基准点。"""
        weekdays = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
        for text, weekday, gz, zodiac, month, day, is_leap in BASELINES:
            with self.subTest(date=text):
                d = datetime.date.fromisoformat(text)
                actual = self.calendar.lunar_from_date(d)
                self.assertEqual(weekdays[d.weekday()], weekday)
                self.assertEqual((actual.gan_zhi, actual.zodiac), (gz, zodiac))
                expect_month = ("闰" if is_leap else "") + month
                self.assertEqual(actual.month_name(), expect_month)
                self.assertEqual(actual.day_name(), day)
                self.assertEqual(actual.is_leap, is_leap)

    def test_prd_date_line(self) -> None:
        """PRD 基准日期行完全匹配。"""
        self.assertEqual(
            self.calendar.format_date_line(datetime.date(2026, 12, 27)),
            "12月27日 星期日 丙午·马·冬月十九",
        )

    def test_gan_zhi_shengxiao(self) -> None:
        """春节为界干支生肖公式。"""
        self.assertEqual(self.calendar.gan_zhi_shengxiao(2026), ("丙午", "马"))
        self.assertEqual(self.calendar.gan_zhi_shengxiao(2025), ("乙巳", "蛇"))
        self.assertEqual(self.calendar.gan_zhi_shengxiao(1900), ("庚子", "鼠"))

    def test_bounds_and_continuity(self) -> None:
        """1900-01-31..2100-12-31 边界与逐日连续性。"""
        self.assertEqual(len(lunar_data.LUNAR_INFO), 201)
        with self.assertRaises(ValueError):
            self.calendar.lunar_from_date(datetime.date(1900, 1, 30))
        with self.assertRaises(ValueError):
            self.calendar.lunar_from_date(datetime.date(2101, 1, 1))
        first = self.calendar.lunar_from_date(lunar_data.BASE_DATE)
        self.assertEqual((first.lunar_year, first.lunar_month, first.lunar_day), (1900, 1, 1))
        last = self.calendar.lunar_from_date(datetime.date(2100, 12, 31))
        self.assertEqual((last.lunar_year, last.lunar_month, last.lunar_day), (2100, 12, 1))
        # 1900..2099 各农历年天数之和应精确等于 2100 年春节距起点的天数。
        year_sum = sum(self.calendar.days_in_lunar_year(y) for y in range(1900, 2100))
        self.assertEqual(year_sum, (self.calendar.new_year_date(2100) - lunar_data.BASE_DATE).days)
        self.assertEqual(self.calendar.new_year_date(2100), datetime.date(2100, 2, 9))

    def test_table_structure(self) -> None:
        """月长仅 29/30、闰月月份合法且唯一、春节严格递增。"""
        prev = datetime.date.min
        for year in range(1900, 2101):
            info = lunar_data.LUNAR_INFO[year - 1900]
            leap = info & 0xF
            self.assertLessEqual(leap, 12)
            self.assertIn(30 if (info >> 16) & 1 else 29, (29, 30))
            for month in range(1, 13):
                self.assertIn(self.calendar._month_days(info, month), (29, 30))  # noqa: SLF001
            new_year = self.calendar.new_year_date(year)
            self.assertGreater(new_year, prev)
            prev = new_year
        self.assertEqual(self.calendar.new_year_date(1900), datetime.date(1900, 1, 31))
        self.assertEqual(self.calendar.new_year_date(2100), datetime.date(2100, 2, 9))

    def test_month_cells_and_view(self) -> None:
        """月历格与翻月视图。"""
        cells = self.calendar.month_cells(2023, 3)
        self.assertTrue(all(isinstance(c, CalendarCell) for c in cells))
        leap_first = next(c for c in cells if c.date == datetime.date(2023, 3, 22))
        self.assertTrue(leap_first.is_leap)
        self.assertEqual(leap_first.label(), "闰二月")
        self.assertTrue(all(len(week) == 7 for week in CalendarView(2026, 12).weeks()))
        self.assertIsInstance(self.calendar.lunar_from_date(datetime.date(2026, 12, 27)), LunarDate)
        view = CalendarView(2026, 12)
        view.next_month()
        self.assertEqual((view.year, view.month), (2027, 1))
        view.prev_month()
        self.assertEqual((view.year, view.month), (2026, 12))
        self.assertIn("2026年12月", view.header_text())
        view.set_bounds(datetime.date(1900, 1, 31), datetime.date(1901, 2, 18))
        view.next_month()
        self.assertEqual((view.year, view.month), (1901, 2))


if __name__ == "__main__":
    unittest.main()
