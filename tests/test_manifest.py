# -*- coding: utf-8 -*-
"""清单原子写、损坏降级与设置持久化单测。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from desktop_organizer_lite.core.manifest import Manifest, ManifestStore, MoveRecord  # noqa: E402
from desktop_organizer_lite.core.settings import Settings, SettingsStore  # noqa: E402

LEGACY_AUTO_KEY = "auto_" + "organize"


class TestManifest(unittest.TestCase):
    """ManifestStore 行为测试。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "manifest.json"
        self.store = ManifestStore(self.path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_save_load_roundtrip(self) -> None:
        """保存再加载保留全部字段与中文字符。"""
        manifest = Manifest(
            organized=True,
            desktop_snapshot="C:\\Users\\Administrator\\Desktop",
            items=[MoveRecord("2024暑假致家长.pdf", "文档", "2024暑假致家长 (1).pdf")],
        )
        self.store.save(manifest)
        self.assertFalse(self.path.with_name("manifest.json.tmp").exists())
        loaded = self.store.load()
        self.assertTrue(loaded.organized)
        self.assertEqual(loaded.schema_version, 1)
        self.assertEqual(len(loaded.items), 1)
        self.assertEqual(loaded.items[0].stored_name, "2024暑假致家长 (1).pdf")
        self.assertTrue(loaded.updated_at)
        raw = self.path.read_text(encoding="utf-8")
        self.assertIn("2024暑假致家长", raw)

    def test_corrupt_backup_and_fallback(self) -> None:
        """损坏文件备份为 .bak 并返回空清单。"""
        self.path.write_text("{ broken json", encoding="utf-8")
        loaded = self.store.load()
        self.assertFalse(loaded.organized)
        self.assertEqual(loaded.items, [])
        self.assertTrue(self.path.with_name("manifest.json.bak").exists())
        self.assertFalse(self.path.exists())

    def test_clear(self) -> None:
        """清空映射但保留文件结构。"""
        self.store.save(Manifest(organized=True, items=[MoveRecord("a.txt", "文档", "a.txt")]))
        self.store.clear()
        loaded = self.store.load()
        self.assertFalse(loaded.organized)
        self.assertEqual(loaded.items, [])


class TestSettings(unittest.TestCase):
    """SettingsStore 行为测试。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "settings.json"
        self.store = SettingsStore(self.path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_defaults_and_roundtrip(self) -> None:
        """默认不置顶；存取往返一致且仅含约定字段（含尺寸与图标大小）。"""
        default = self.store.load()
        self.assertEqual((default.pos_x, default.pos_y), (-1, -1))
        self.assertTrue(default.expanded)
        self.assertFalse(default.always_on_top)
        target = Settings(pos_x=120, pos_y=80, expanded=False, always_on_top=True)
        self.store.save(target)
        self.assertEqual(self.store.load(), target)
        self.assertEqual(
            set(json.loads(self.path.read_text(encoding="utf-8"))),
            {
                "pos_x", "pos_y", "expanded", "always_on_top", "zorder_v2",
                "panel_width", "bottom_height", "icon_size", "categories",
                "organize_public_desktop", "language", "icon_order",
            },
        )

    def test_legacy_topmost_flag_dropped(self) -> None:
        """旧版本硬编码的 always_on_top=True 一次性失效，新语义下需显式标记。"""
        self.path.write_text(
            json.dumps({"always_on_top": True, "expanded": True}), encoding="utf-8"
        )
        self.assertFalse(self.store.load().always_on_top)
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        payload["zorder_v2"] = True
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        self.assertTrue(self.store.load().always_on_top)

    def test_legacy_config_ignored_and_stripped(self) -> None:
        """旧配置中的遗留开关被忽略，保存后该字段消失。"""
        payload = {
            "pos_x": 200, "pos_y": 150,
            "expanded": True, "always_on_top": False,
            LEGACY_AUTO_KEY: True,
        }
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        loaded = self.store.load()
        self.assertEqual(loaded, Settings(200, 150, True, False))
        self.assertFalse(hasattr(loaded, LEGACY_AUTO_KEY))
        self.store.save(loaded)
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertNotIn(LEGACY_AUTO_KEY, raw)

    def test_corrupt_fallback(self) -> None:
        """损坏配置降级默认值。"""
        self.path.write_text("[]", encoding="utf-8")
        self.assertEqual(self.store.load(), Settings())
        self.path.write_text("bad", encoding="utf-8")
        self.assertEqual(self.store.load(), Settings())


if __name__ == "__main__":
    unittest.main()
