# -*- coding: utf-8 -*-
"""图标高清渲染单测：尺寸归一化、按尺寸缓存、失败降级与句柄生命周期。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from desktop_organizer_lite.ui.icon_renderer import IconRenderer, normalize_size  # noqa: E402


class FakeRasterizer:
    """记录调用并发放递增句柄，可指定失败条件。"""

    def __init__(self) -> None:
        self.next_handle: int = 5000
        self.calls: list[tuple[int, int, int]] = []
        self.fail_when_size: int = 0

    def __call__(self, hicon: int, size: int, background: int = 0):
        self.calls.append((hicon, size, background))
        if self.fail_when_size and size == self.fail_when_size:
            return None
        self.next_handle += 1
        return self.next_handle


class Recorder:
    """销毁记录器。"""

    def __init__(self) -> None:
        self.destroyed: list[int] = []

    def __call__(self, hicon: int) -> None:
        self.destroyed.append(hicon)


class TestNormalizeSize(unittest.TestCase):
    """尺寸归一化：夹取边界并拒绝非法值。"""

    def test_clamps_and_rejects(self) -> None:
        self.assertEqual(normalize_size(38), 38)
        self.assertEqual(normalize_size("24"), 24)
        self.assertEqual(normalize_size(2), 8)
        self.assertEqual(normalize_size(4096), 256)
        self.assertIsNone(normalize_size(0))
        self.assertIsNone(normalize_size(-5))
        self.assertIsNone(normalize_size(None))
        self.assertIsNone(normalize_size("abc"))


class TestIconRenderer(unittest.TestCase):
    """按（键, 尺寸）缓存缩放图标。"""

    def test_same_key_and_size_cached(self) -> None:
        rast = FakeRasterizer()
        renderer = IconRenderer(rasterizer=rast, destroyer=Recorder())
        first = renderer.get("a.png", 100, 24)
        second = renderer.get("a.png", 100, 24)
        self.assertEqual(first, second)
        self.assertEqual(len(rast.calls), 1)
        self.assertEqual(renderer.size(), 1)

    def test_size_and_key_partition_cache(self) -> None:
        rast = FakeRasterizer()
        renderer = IconRenderer(rasterizer=rast, destroyer=Recorder())
        a24 = renderer.get("a.png", 100, 24)
        a38 = renderer.get("a.png", 100, 38)
        b24 = renderer.get("b.png", 100, 24)
        self.assertEqual(len({a24, a38, b24}), 3)
        self.assertEqual(len(rast.calls), 3)
        self.assertEqual(rast.calls[0], (100, 24, 0))
        self.assertEqual(rast.calls[1], (100, 38, 0))

    def test_missing_source_returns_none(self) -> None:
        rast = FakeRasterizer()
        renderer = IconRenderer(rasterizer=rast, destroyer=Recorder())
        self.assertIsNone(renderer.get("a.png", 0, 24))
        self.assertEqual(rast.calls, [])

    def test_failure_is_remembered_and_not_retried(self) -> None:
        rast = FakeRasterizer()
        rast.fail_when_size = 30
        renderer = IconRenderer(rasterizer=rast, destroyer=Recorder())
        self.assertIsNone(renderer.get("a.png", 100, 30))
        self.assertIsNone(renderer.get("a.png", 100, 30))
        self.assertEqual(len(rast.calls), 1)

    def test_eviction_destroys_handle(self) -> None:
        rast = FakeRasterizer()
        rec = Recorder()
        renderer = IconRenderer(max_entries=2, rasterizer=rast, destroyer=rec)
        first = renderer.get("a.png", 100, 24)
        renderer.get("b.png", 101, 24)
        renderer.get("c.png", 102, 24)
        self.assertEqual(renderer.size(), 2)
        self.assertEqual(rec.destroyed, [first])

    def test_clear_destroys_all_unique_handles(self) -> None:
        rast = FakeRasterizer()
        rec = Recorder()
        renderer = IconRenderer(rasterizer=rast, destroyer=rec)
        handles = {
            renderer.get("a.png", 100, 24),
            renderer.get("a.png", 100, 38),
            renderer.get("b.png", 101, 24),
        }
        renderer.clear()
        self.assertEqual(renderer.size(), 0)
        self.assertEqual(sorted(rec.destroyed), sorted(handles))
        self.assertEqual(renderer.total_handles(), 0)

    def test_rasterizer_exception_falls_back(self) -> None:
        def boom(hicon: int, size: int, background: int = 0):
            raise OSError("gdiplus 不可用")

        renderer = IconRenderer(rasterizer=boom, destroyer=Recorder())
        self.assertIsNone(renderer.get("a.png", 100, 24))


class TestRendererBackground(unittest.TestCase):
    """同一图标不同底色要分开缓存（预合成位图随底色变化）。"""

    def test_background_partitions_cache(self) -> None:
        from desktop_organizer_lite.ui.icon_renderer import IconRenderer

        calls: list[tuple[int, int, int]] = []

        def fake(hicon: int, size: int, background: int = 0):
            calls.append((hicon, size, background))
            return 9000 + len(calls)

        renderer = IconRenderer(rasterizer=fake, destroyer=lambda h: None)
        first = renderer.get("a.png", 100, 24, 0xFF1F232B)
        second = renderer.get("a.png", 100, 24, 0xFF2B231F)
        again = renderer.get("a.png", 100, 24, 0xFF1F232B)
        self.assertNotEqual(first, second)
        self.assertEqual(first, again)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], (100, 24, 0xFF1F232B))

class TestDegenerateJumbo(unittest.TestCase):
    """jumbo 坏图判定：内容不足画布 40% 时回退 48 图标列表。"""

    def _check(self, extent) -> bool:
        from desktop_organizer_lite.win32 import api as W
        from desktop_organizer_lite.win32 import gdiplus

        original = gdiplus.content_extent
        gdiplus.content_extent = lambda hicon: extent
        try:
            return W._degenerate_jumbo(1234)
        finally:
            gdiplus.content_extent = original

    def test_small_content_is_degenerate(self) -> None:
        self.assertTrue(self._check((16, 16, 256)))
        self.assertTrue(self._check((30, 30, 256)))
        self.assertTrue(self._check((0, 0, 256)))

    def test_full_content_is_fine(self) -> None:
        self.assertFalse(self._check((256, 256, 256)))
        self.assertFalse(self._check((180, 200, 256)))

    def test_unknown_extent_is_not_degenerate(self) -> None:
        self.assertFalse(self._check(None))
        self.assertFalse(self._check((48, 48, 0)))

class TestGdiplusOnWindows(unittest.TestCase):
    """真机冒烟：GDI+ 能把 256 图标重采样到任意显示尺寸。"""

    def test_rasterize_real_icon(self) -> None:
        if sys.platform != "win32":
            self.skipTest("仅 Windows")
        from desktop_organizer_lite.win32 import api as W
        from desktop_organizer_lite.win32 import gdiplus

        source = W.get_file_icon_jumbo(Path(sys.executable))
        if not source:
            self.skipTest("取不到 python.exe 图标")
        try:
            for px in (18, 24, 30, 38):
                scaled = gdiplus.rasterize_hicon(source, px)
                self.assertTrue(scaled, f"{px}px 重采样失败")
                W.destroy_icon(scaled)
        finally:
            W.destroy_icon(source)


if __name__ == "__main__":
    unittest.main()