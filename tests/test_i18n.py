# -*- coding: utf-8 -*-
"""多语言文案、日期格式、语言设置持久化与面板切换单测。"""

from __future__ import annotations

import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from desktop_organizer_lite import config  # noqa: E402
from desktop_organizer_lite.core import i18n  # noqa: E402
from desktop_organizer_lite.core.lunar import LunarCalendar  # noqa: E402
from desktop_organizer_lite.core.settings import Settings, SettingsStore  # noqa: E402
from desktop_organizer_lite.ui.panel import FloatingPanel  # noqa: E402

SAMPLE = datetime.date(2026, 12, 27)


class TestStrings(unittest.TestCase):
    """字符串表与分类显示名。"""

    def test_languages_are_four(self) -> None:
        """支持中文、英语、法语、日语四种语言。"""
        self.assertEqual(i18n.LANGUAGE_CODES, ("zh", "en", "fr", "ja"))

    def test_normalize_language_falls_back_to_chinese(self) -> None:
        """非法或空白语言值回退中文，大小写不敏感。"""
        self.assertEqual(i18n.normalize_language("EN"), "en")
        self.assertEqual(i18n.normalize_language("de"), "zh")
        self.assertEqual(i18n.normalize_language(None), "zh")

    def test_every_key_covers_all_languages(self) -> None:
        """每条文案都必须有四种语言，避免界面出现空串。"""
        for key, table in i18n.STRINGS.items():
            for code in i18n.LANGUAGE_CODES:
                self.assertTrue(table.get(code), f"{key} 缺少 {code}")

    def test_tr_formats_and_unknown_key_returns_key(self) -> None:
        """占位符按 kwargs 填充；未知键原样返回。"""
        self.assertEqual(i18n.tr("items", "en", n=3), "3 items")
        self.assertEqual(i18n.tr("items", "ja", n=3), "3 項目")
        self.assertEqual(i18n.tr("no_such_key", "en"), "no_such_key")

    def test_display_category_maps_builtin_but_keeps_custom(self) -> None:
        """内置分类按语言映射显示名，自建分类原样显示，中文界面不改动。"""
        self.assertEqual(i18n.display_category("程序", "en"), "Apps")
        self.assertEqual(i18n.display_category("目录", "fr"), "Dossiers")
        self.assertEqual(i18n.display_category("工作", "en"), "工作")
        self.assertEqual(i18n.display_category("程序", "zh"), "程序")

    def test_category_dirs_stay_chinese(self) -> None:
        """六个内置分类的目录名仍是中文（与磁盘一致）。"""
        self.assertEqual(
            set(i18n.CATEGORY_LABELS), set(config.CATEGORIES),
        )


class TestDateLine(unittest.TestCase):
    """日期行：中文含农历，其余语言只显示公历。"""

    def setUp(self) -> None:
        self.lunar = LunarCalendar()
        self.lunar_text = self.lunar.format_date_line(SAMPLE)

    def test_chinese_keeps_lunar(self) -> None:
        """中文界面保留公历 + 农历。"""
        text = i18n.date_line(SAMPLE, "zh", self.lunar_text)
        self.assertEqual(text, self.lunar_text)
        self.assertIn("冬月", text)

    def test_other_languages_hide_lunar(self) -> None:
        """英/法/日只输出公历，不出现农历字样。"""
        for code, expected in (
            ("en", "December 27, 2026 · Sunday"),
            ("fr", "27 décembre 2026 · dimanche"),
            ("ja", "2026年12月27日 日曜日"),
        ):
            text = i18n.date_line(SAMPLE, code, self.lunar_text)
            self.assertEqual(text, expected)
            self.assertNotIn("冬月", text)

    def test_shows_lunar_only_for_chinese(self) -> None:
        """农历开关仅中文为真。"""
        self.assertTrue(i18n.shows_lunar("zh"))
        for code in ("en", "fr", "ja"):
            self.assertFalse(i18n.shows_lunar(code))

    def test_calendar_header_and_weekdays(self) -> None:
        """日历标题与表头随语言变化。"""
        self.assertIn("2026年12月", i18n.calendar_header(2026, 12, "zh", "2026年12月 丙午·马"))
        self.assertEqual(i18n.calendar_header(2026, 12, "en"), "December 2026")
        self.assertEqual(i18n.calendar_header(2026, 12, "ja"), "2026年12月")
        self.assertEqual(i18n.weekday_header("en")[0], "Mo")
        self.assertEqual(i18n.weekday_header("fr")[6], "Di")


class TestPanelLanguage(unittest.TestCase):
    """面板日期行与语言持久化。"""

    def _bare_panel(self, lang: str) -> FloatingPanel:
        panel = FloatingPanel.__new__(FloatingPanel)
        panel.lang = lang
        panel.lunar = LunarCalendar()
        return panel

    def test_panel_compose_date_text(self) -> None:
        """面板日期行按语言分支，非中文不含农历。"""
        self.assertIn("冬月", self._bare_panel("zh")._compose_date_text(SAMPLE))
        for code in ("en", "fr", "ja"):
            text = self._bare_panel(code)._compose_date_text(SAMPLE)
            self.assertNotIn("冬月", text)
            self.assertNotIn("丙午", text)

    def test_panel_tr_uses_language(self) -> None:
        """面板 tr 走当前语言。"""
        self.assertEqual(self._bare_panel("fr").tr("organize"), "Ranger")
        self.assertEqual(self._bare_panel("ja").tr("restore"), "元に戻す")

    def test_language_persists_in_settings(self) -> None:
        """language 字段写入 settings.json 并能读回。"""
        with tempfile.TemporaryDirectory() as tmp:
            store = SettingsStore(Path(tmp) / "settings.json")
            store.save(Settings(language="fr"))
            payload = json.loads((Path(tmp) / "settings.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["language"], "fr")
            self.assertEqual(store.load().language, "fr")

    def test_legacy_settings_without_language_defaults_chinese(self) -> None:
        """旧配置文件没有 language 字段时默认中文。"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps({"pos_x": 1, "pos_y": 2}), encoding="utf-8")
            self.assertEqual(SettingsStore(path).load().language, "zh")


if __name__ == "__main__":
    unittest.main()
