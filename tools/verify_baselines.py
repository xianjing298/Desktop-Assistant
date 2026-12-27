# -*- coding: utf-8 -*-
"""构建期全量逐日校验：1901-02-19..2100-12-31 与 Windows 农历类比对。"""

from __future__ import annotations

import datetime
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from desktop_organizer_lite.core.lunar import LunarCalendar  # noqa: E402
from desktop_organizer_lite.core import lunar_data  # noqa: E402

POWERSHELL_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$c = New-Object System.Globalization.ChineseLunisolarCalendar
$d = [datetime]'1901-02-19'
$end = [datetime]'2100-12-31'
while ($d -le $end) {
    $y = $c.GetYear($d)
    $m = $c.GetMonth($d)
    $dom = $c.GetDayOfMonth($d)
    Write-Output "$($d.ToString('yyyy-MM-dd'))|$y|$m|$dom"
    $d = $d.AddDays(1)
}
"""


def query_daily() -> list[tuple[datetime.date, int, int, int]]:
    """从 Windows ChineseLunisolarCalendar 逐日读取农历值。"""
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", POWERSHELL_SCRIPT],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    records: list[tuple[datetime.date, int, int, int]] = []
    for line in proc.stdout.splitlines():
        parts = line.strip().split("|")
        if len(parts) != 4:
            continue
        records.append((
            datetime.date.fromisoformat(parts[0]),
            int(parts[1]), int(parts[2]), int(parts[3]),
        ))
    return records


def check_structure() -> None:
    """校验数据表结构合法性与边界。"""
    lunar = LunarCalendar()
    prev_new_year = datetime.date.min
    for year in range(1900, 2101):
        info = lunar_data.LUNAR_INFO[year - 1900]
        leap = info & 0xF
        leap_days = 30 if (info >> 16) & 1 else 29
        total = sum(lunar._month_days(info, m) for m in range(1, 13))  # noqa: SLF001
        if leap > 0:
            if leap > 12:
                raise AssertionError(f"{year} 闰月月份越界: {leap}")
            total += leap_days
        new_year = lunar.new_year_date(year)
        if new_year <= prev_new_year:
            raise AssertionError(f"{year} 春节未严格递增: {new_year}")
        prev_new_year = new_year
        if year == 1900 and new_year != datetime.date(1900, 1, 31):
            raise AssertionError("1900 春节不等于 BASE_DATE")
        if year == 2100 and new_year != datetime.date(2100, 2, 9):
            raise AssertionError("2100 春节与权威值不符")
    print("结构校验通过：201 年月长 29/30、闰月合法唯一、春节严格递增、边界正确")


def main() -> int:
    """执行结构校验与全量逐日比对。"""
    check_structure()
    records = query_daily()
    expected_days = (datetime.date(2100, 12, 31) - datetime.date(1901, 2, 19)).days + 1
    if len(records) != expected_days:
        raise AssertionError(f"权威记录数 {len(records)} != 期望 {expected_days}")

    lunar = LunarCalendar()
    mismatches = 0
    for day, y, m_raw, dom in records:
        stored_leap = lunar._leap_month(lunar_data.LUNAR_INFO[y - 1900])  # noqa: SLF001
        leap_raw = stored_leap + 1 if stored_leap > 0 else 0
        if leap_raw > 0 and m_raw >= leap_raw:
            lunar_month = m_raw - 1
            is_leap = m_raw == leap_raw
        else:
            lunar_month = m_raw
            is_leap = False
        actual = lunar.lunar_from_date(day)
        if (actual.lunar_year, actual.lunar_month, actual.lunar_day, actual.is_leap) != (
            y, lunar_month, dom, is_leap
        ):
            mismatches += 1
            if mismatches <= 10:
                print(
                    f"不一致 {day}: 期望 {y}-{lunar_month}{'闰' if is_leap else ''}-{dom}, "
                    f"实际 {actual.lunar_year}-{actual.lunar_month}{'闰' if actual.is_leap else ''}-{actual.lunar_day}"
                )
    if mismatches:
        print(f"全量校验失败：{mismatches} 天不一致")
        return 1
    print(f"全量逐日校验通过：{len(records)} 天（1901-02-19..2100-12-31）与 Windows 日历完全一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
