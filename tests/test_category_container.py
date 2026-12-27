# -*- coding: utf-8 -*-
"""分类图标容器、图标 LRU 缓存与网格交互单测。"""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from desktop_organizer_lite import config  # noqa: E402
from desktop_organizer_lite.core.classifier import Classifier  # noqa: E402
from desktop_organizer_lite.core.manifest import ManifestStore  # noqa: E402
from desktop_organizer_lite.core.organizer import Organizer  # noqa: E402
from desktop_organizer_lite.ui.category_container import CategoryContainerView, CategoryItem  # noqa: E402
from desktop_organizer_lite.ui.icon_cache import IconCache  # noqa: E402
from desktop_organizer_lite.ui.layout import CONTAINER_COLS, CONTAINER_ROWS_VISIBLE, Layout  # noqa: E402


class FakeIconSource:
    """可注入的图标提供者与销毁计数器。"""

    def __init__(self) -> None:
        self.next_handle: int = 1000
        self.calls: list[tuple[str, bool]] = []
        self.destroyed: list[int] = []
        self.fail_path: str = ""

    def provider(self, path: Path | str, use_attr: bool):
        text = str(path)
        self.calls.append((text, use_attr))
        if self.fail_path and self.fail_path.casefold() in text.casefold():
            return None
        self.next_handle += 1
        return self.next_handle

    def destroyer(self, hicon: int) -> None:
        self.destroyed.append(hicon)


class TestCategoryItem(unittest.TestCase):
    """CategoryItem 显示名与图标键策略。"""

    def test_icon_key_and_display_name(self) -> None:
        lnk = CategoryItem("微信.lnk", "微信", Path("C:/桌面/程序/微信.lnk"), False, ".lnk")
        self.assertEqual(lnk.icon_key(), "c:/桌面/程序/微信.lnk")
        img = CategoryItem("Photo.PNG", "Photo.PNG", Path("C:/桌面/图片/Photo.PNG"), False, ".png")
        self.assertEqual(img.icon_key(), ".png")
        plain = CategoryItem("README", "README", Path("C:/桌面/其它/README"), False, "")
        self.assertEqual(plain.icon_key(), "<none>")


class TestIconCache(unittest.TestCase):
    """有界 LRU 与 DestroyIcon 生命周期。"""

    def test_lru_eviction_and_destroy_count(self) -> None:
        """超过 256 时精确淘汰最久未用并逐项 DestroyIcon，总句柄 ≤ 257。"""
        fake = FakeIconSource()
        cache = IconCache(max_size=256, provider=fake.provider, destroyer=fake.destroyer)
        handles: dict[str, int] = {}
        for index in range(260):
            item = CategoryItem(
                f"item{index}.lnk", f"item{index}",
                Path(f"D:/分类/程序/item{index}.lnk"), False, ".lnk",
            )
            handles[item.name] = cache.get(item) or 0
        self.assertEqual(cache.size(), 256)
        self.assertEqual(cache.total_handles(), 256)
        self.assertEqual(len(fake.destroyed), 4)
        self.assertEqual(fake.destroyed[:4], [handles[f"item{i}.lnk"] for i in range(4)])
        # 命中最近项不触发淘汰或新提取
        before = len(fake.calls)
        recent = CategoryItem("item259.lnk", "item259", Path("D:/分类/程序/item259.lnk"), False, ".lnk")
        self.assertEqual(cache.get(recent), handles["item259.lnk"])
        self.assertEqual(len(fake.calls), before)
        self.assertEqual(len(fake.destroyed), 4)

        cache.clear()
        self.assertEqual(cache.size(), 0)
        self.assertEqual(cache.total_handles(), 0)
        self.assertEqual(len(fake.destroyed), 260)  # 4 次淘汰 + clear 时 256 次
        self.assertEqual(len(set(fake.destroyed)), 260)

    def test_lnk_uses_full_path_without_file_attributes(self) -> None:
        """.lnk 按全路径缓存且不加 SHGFI_USEFILEATTRIBUTES。"""
        fake = FakeIconSource()
        cache = IconCache(max_size=8, provider=fake.provider, destroyer=fake.destroyer)
        item = CategoryItem("a.lnk", "a", Path("D:/分类/程序/a.lnk"), False, ".lnk")
        first = cache.get(item)
        self.assertEqual(cache.get(item), first)
        self.assertEqual(fake.calls, [(str(Path("D:/分类/程序/a.lnk")), False)])
        self.assertEqual(fake.destroyed, [])

    def test_fallback_icon_cached_and_released(self) -> None:
        """图标提取失败时回退通用图标并记住结果，不重复调用 Shell。"""
        fake = FakeIconSource()
        fake.fail_path = "broken.lnk"
        cache = IconCache(max_size=8, provider=fake.provider, destroyer=fake.destroyer)
        item = CategoryItem("broken.lnk", "broken", Path("D:/分类/程序/broken.lnk"), False, ".lnk")
        first = cache.get(item)
        self.assertIsNotNone(first)
        self.assertEqual(cache.get(item), first)
        self.assertEqual(len([c for c in fake.calls if c[0].endswith("generic_file.bin")]), 1)
        self.assertEqual(cache.size(), 0)
        self.assertEqual(cache.total_handles(), 1)
        cache.clear()
        self.assertEqual(fake.destroyed, [first])
        self.assertEqual(len(set(fake.destroyed)), 1)
        self.assertEqual(cache.total_handles(), 0)

    def test_multiple_failed_keys_destroy_fallback_exactly_once(self) -> None:
        """多个失败键共享回退句柄时，clear 只销毁该唯一句柄一次（无 double-free）。"""
        fake = FakeIconSource()
        fake.fail_path = ".lnk"
        cache = IconCache(max_size=8, provider=fake.provider, destroyer=fake.destroyer)
        handles = []
        for index in range(3):
            item = CategoryItem(
                f"broken{index}.lnk", f"broken{index}",
                Path(f"D:/分类/程序/broken{index}.lnk"), False, ".lnk",
            )
            handles.append(cache.get(item))
        self.assertEqual(len(set(handles)), 1)
        self.assertEqual(cache.size(), 0)
        self.assertEqual(cache.total_handles(), 1)
        self.assertEqual(len([c for c in fake.calls if c[0].endswith("generic_file.bin")]), 1)
        cache.clear()
        self.assertEqual(len(fake.destroyed), 1)
        self.assertEqual(fake.destroyed, [handles[0]])
        self.assertEqual(cache.total_handles(), 0)

    def test_failed_keys_survive_lru_eviction(self) -> None:
        """失败键不占用 LRU，回退句柄不会因淘汰被释放后继续使用。"""
        fake = FakeIconSource()
        fake.fail_path = "broken.lnk"
        cache = IconCache(max_size=2, provider=fake.provider, destroyer=fake.destroyer)
        broken = CategoryItem("broken.lnk", "broken", Path("D:/分类/程序/broken.lnk"), False, ".lnk")
        fallback = cache.get(broken)
        for index in range(4):
            good = CategoryItem(f"ok{index}.lnk", f"ok{index}", Path(f"D:/分类/程序/ok{index}.lnk"), False, ".lnk")
            cache.get(good)
        self.assertEqual(cache.size(), 2)
        self.assertEqual(fake.destroyed, [1002, 1003])
        self.assertNotIn(fallback, fake.destroyed)
        self.assertEqual(cache.get(broken), fallback)
        cache.clear()
        self.assertEqual(len(fake.destroyed), len(set(fake.destroyed)))
        self.assertEqual(cache.total_handles(), 0)


class TestCategoryContainerView(unittest.TestCase):
    """目录扫描、排序、过滤、滚动边界与命中几何。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Desktop"
        self.cat_root = self.root / config.CATEGORY_ROOT_NAME
        self.organizer = Organizer(
            self.root, self.cat_root, ManifestStore(Path(self.tmp.name) / "manifest.json"),
            Classifier(self.root / config.APP_SHORTCUT_NAME), dynamic_desktop=False,
        )
        self.organizer.ensure_category_dirs()
        self.fake = FakeIconSource()
        self.cache = IconCache(max_size=256, provider=self.fake.provider, destroyer=self.fake.destroyer)
        self.view = CategoryContainerView(self.organizer, self.cache)

    def tearDown(self) -> None:
        self.cache.clear()
        self.tmp.cleanup()

    def test_scan_filters_and_casefold_sort(self) -> None:
        """一级扫描、casefold 升序、跳过系统文件与 .lnk 显示名。"""
        directory = self.cat_root / "图片"
        for name in ("b.png", "A.JPG", "微信.lnk", "desktop.ini", "Thumbs.db", "~$tmp.png"):
            (directory / name).write_text("x", encoding="utf-8")
        (directory / "子目录").mkdir()
        items = self.view.scan(directory)
        self.assertEqual([i.name for i in items], ["A.JPG", "b.png", "子目录", "微信.lnk"])
        self.assertEqual(items[3].display_name, "微信")
        self.assertTrue(items[2].is_dir)
        self.assertEqual(items[0].suffix, ".jpg")

    def test_empty_category(self) -> None:
        """空分类 items 为空列表，滚动行上界为 0。"""
        layout = Layout(96, True, False, True)
        self.view.open("图片", layout)
        self.assertEqual(self.view.items, [])
        self.assertEqual(self.view.max_scroll_row(layout), 0)
        self.assertFalse(self.view.on_wheel(-120, layout))
        self.assertEqual(self.view.hit_index(100, 300, layout), -1)

    def test_scroll_and_hit_boxes(self) -> None:
        """20 项时按行滚动、上下边界不越界、命中盒与 DPI 一致。"""
        directory = self.cat_root / "图片"
        for index in range(20):
            (directory / f"img_{index:02d}.png").write_text("x", encoding="utf-8")
        for dpi in (96, 144, 192):
            layout = Layout(dpi, True, False, True)
            self.view.open("图片", layout)
            self.assertEqual(len(self.view.items), 20)
            self.assertEqual(self.view.max_scroll_row(layout), 2)
            rect = layout.container_rect
            grid_top = rect.y + layout.scale(22)
            cell_x = rect.x + layout.scale(8) + layout.scale(30)
            cell_y = grid_top + layout.scale(27)
            self.assertEqual(self.view.hit_index(cell_x, cell_y, layout), 0)
            # 标题行与滚动条区域不命中单元格
            self.assertEqual(self.view.hit_index(cell_x, rect.y + 2, layout), -1)
            self.assertTrue(self.view.set_hover(cell_x, cell_y, layout))
            self.assertFalse(self.view.set_hover(cell_x, cell_y, layout))
            self.assertEqual(self.view.hover_index, 0)
            self.assertTrue(self.view.on_wheel(-120, layout))
            self.assertEqual(self.view.scroll_row, 1)
            self.assertEqual(self.view.hit_index(cell_x, cell_y, layout), CONTAINER_COLS)
            self.assertTrue(self.view.on_wheel(-120, layout))
            self.assertEqual(self.view.scroll_row, 2)
            self.assertFalse(self.view.on_wheel(-120, layout))
            self.assertEqual(self.view.scroll_row, 2)
            self.assertTrue(self.view.on_wheel(120, layout))
            self.assertEqual(self.view.scroll_row, 1)
            self.assertTrue(self.view.on_wheel(120, layout))
            self.assertEqual(self.view.scroll_row, 0)
            self.assertFalse(self.view.on_wheel(120, layout))
            self.assertEqual(self.view.scroll_row, 0)

    def test_refresh_preserves_selection_and_clamps_scroll(self) -> None:
        """刷新保留仍存在的选中项与滚动位置，并夹取到新上界。"""
        directory = self.cat_root / "图片"
        for index in range(20):
            (directory / f"img_{index:02d}.png").write_text("x", encoding="utf-8")
        layout = Layout(96, True, False, True)
        self.view.open("图片", layout)
        self.view.scroll_row = 2
        self.view.set_selected(8)
        self.assertEqual(self.view.refresh(layout), None)
        self.assertEqual(self.view.scroll_row, 2)
        self.assertEqual(self.view.selected_index, 8)
        (directory / "img_08.png").unlink()
        self.view.refresh(layout)
        self.assertIsNone(self.view.selected_index)
        for index in range(10, 20):
            (directory / f"img_{index:02d}.png").unlink()
        self.view.refresh(layout)
        self.assertEqual(self.view.scroll_row, self.view.max_scroll_row(layout))

    def test_scan_100_items_performance(self) -> None:
        """100 项扫描 < 200ms。"""
        directory = self.cat_root / "文档"
        for index in range(100):
            (directory / f"doc_{index:03d}.txt").write_text("x", encoding="utf-8")
        start = time.perf_counter()
        items = self.view.scan(directory)
        elapsed = time.perf_counter() - start
        self.assertEqual(len(items), 100)
        self.assertLess(elapsed, 0.2)


if __name__ == "__main__":
    unittest.main()
