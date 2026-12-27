# -*- coding: utf-8 -*-
"""守卫测试：界面模块凡用到 i18n 必须真的 import，避免 NameError 只在真机触发。"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

IMPORT_RE = re.compile(r"^\s*(from\s+\S+\s+import\s+[^\n]*\bi18n\b|import\s+\S*\bi18n\b)", re.M)
USAGE_RE = re.compile(r"\bi18n\.")


class TestModuleImports(unittest.TestCase):
    """静态检查：使用 i18n 的模块必须导入它。"""

    def test_modules_using_i18n_import_it(self) -> None:
        """所有 `i18n.` 用法都必须有对应 import（曾因漏导入导致切换分类失败）。"""
        offenders = []
        for path in sorted(SRC.rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            if USAGE_RE.search(text) and not IMPORT_RE.search(text):
                offenders.append(str(path.relative_to(SRC)))
        self.assertEqual(offenders, [], "以下模块用了 i18n 但未导入：" + ", ".join(offenders))

    def test_container_text_available_in_all_languages(self) -> None:
        """容器标题与空态文案在四种语言下都能取到。"""
        from desktop_organizer_lite.core import i18n

        for code in i18n.LANGUAGE_CODES:
            self.assertTrue(i18n.display_category("图片", code))
            self.assertTrue(i18n.tr("items", code, n=2))
            self.assertTrue(i18n.tr("empty_items", code))


if __name__ == "__main__":
    unittest.main()
