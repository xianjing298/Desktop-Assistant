# -*- coding: utf-8 -*-
"""构建期从 Windows ChineseLunisolarCalendar 生成农历数据表。

仅构建期运行（需要 PowerShell + .NET），生成结果写入
``src/desktop_organizer_lite/core/lunar_data.py``。运行时不依赖 PowerShell。
"""

from __future__ import annotations

import datetime
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "src" / "desktop_organizer_lite" / "core" / "lunar_data.py"

POWERSHELL_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$c = New-Object System.Globalization.ChineseLunisolarCalendar
for ($y = 1901; $y -le 2100; $y++) {
    $leap = $c.GetLeapMonth($y)
    $months = $c.GetMonthsInYear($y)
    $lengths = New-Object int[] $months
    for ($m = 1; $m -le $months; $m++) { $lengths[$m - 1] = $c.GetDaysInMonth($y, $m) }
    $normal = New-Object int[] 12
    $leapDays = 0
    $idx = 0
    for ($m = 1; $m -le $months; $m++) {
        if ($leap -gt 0 -and $m -eq $leap) { $leapDays = $lengths[$m - 1] }
        else { $normal[$idx] = $lengths[$m - 1]; $idx++ }
    }
    $ny = $c.ToDateTime($y, 1, 1, 0, 0, 0, 0).ToString('yyyy-MM-dd')
    $normText = ($normal -join ',')
    Write-Output "$y|$leap|$normText|$leapDays|$ny"
}
"""


def query_windows_calendar() -> list[tuple[int, int, list[int], int, datetime.date]]:
    """调用 PowerShell 读取 1901–2100 每年农历月长与春节日期。"""
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", POWERSHELL_SCRIPT],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    records: list[tuple[int, int, list[int], int, datetime.date]] = []
    for line in proc.stdout.splitlines():
        parts = line.strip().split("|")
        if len(parts) != 5:
            continue
        year = int(parts[0])
        leap = int(parts[1])
        normal = [int(x) for x in parts[2].split(",")]
        leap_days = int(parts[3])
        new_year = datetime.date.fromisoformat(parts[4])
        if len(normal) != 12:
            raise ValueError(f"{year} 年正常月份数不为 12")
        if leap > 0 and leap_days not in (29, 30):
            raise ValueError(f"{year} 年闰月天数非法: {leap_days}")
        records.append((year, leap, normal, leap_days, new_year))
    if len(records) != 200:
        raise ValueError(f"期望 200 年数据，实际 {len(records)} 年")
    return records


def pack_year(leap: int, normal: list[int], leap_days: int) -> int:
    """按经典 16-bit 位定义打包一年的农历信息。

    .NET ``GetLeapMonth`` 返回的是含闰月的原始序号（闰月插在该序号对应
    正常月之后），经典数据表 bits 0..3 存放的是闰月所跟随的正常月序号，
    因此需减 1。
    """
    value = (leap - 1) & 0x000F if leap > 0 else 0
    if leap_days == 30:
        value |= 1 << 16
    for index, days in enumerate(normal):
        if days == 30:
            value |= 1 << (15 - index)
        elif days != 29:
            raise ValueError(f"非法农历月长: {days}")
    return value


def build_table() -> list[int]:
    """生成 1900–2100 共 201 项数据表。"""
    classic_1900 = 0x04BD8
    records = query_windows_calendar()
    table = [classic_1900]
    prev_new_year = datetime.date(1900, 1, 31)
    for year, leap, normal, leap_days, new_year in records:
        if year != 1900 + len(table):
            raise ValueError(f"年份顺序错误: {year}")
        if new_year <= prev_new_year:
            raise ValueError(f"春节日期未严格递增: {year} {new_year} <= {prev_new_year}")
        prev_new_year = new_year
        table.append(pack_year(leap, normal, leap_days))
    return table


def write_module(table: list[int]) -> None:
    """输出 lunar_data.py 模块。"""
    lines = [
        "# -*- coding: utf-8 -*-",
        '"""1900–2100 农历数据表（构建期由 Windows ChineseLunisolarCalendar 校验生成）。',
        "",
        "位定义：",
        "  bits 0..3  : 闰月月份（0 表示无闰月）",
        "  bits 4..15 : 12 个正常农历月天数标志，bit15=正月 ... bit4=腊月，1=30 天、0=29 天",
        "  bit 16     : 闰月天数，1=30 天、0=29 天",
        '"""',
        "",
        "import datetime",
        "",
        "BASE_DATE = datetime.date(1900, 1, 31)  # 1900 年正月初一",
        "MIN_YEAR = 1900",
        "MAX_YEAR = 2100",
        "",
        "# 索引 i 对应公历 1900 + i 年；1900 年条目 0x04bd8 = 355 + 29 = 384 天。",
        "LUNAR_INFO: tuple[int, ...] = (",
    ]
    for index, value in enumerate(table):
        year = 1900 + index
        lines.append(f"    0x{value:05x},  # {year}")
    lines.extend([
        ")",
        "",
        "__all__ = [\"BASE_DATE\", \"MIN_YEAR\", \"MAX_YEAR\", \"LUNAR_INFO\"]",
        "",
    ])
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    """生成并自检农历数据表。"""
    table = build_table()
    if len(table) != 201:
        raise ValueError(f"数据表长度必须为 201，实际 {len(table)}")
    write_module(table)
    print(f"已生成 {OUTPUT}（{len(table)} 项，1900-2100）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
