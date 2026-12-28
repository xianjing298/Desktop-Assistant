# -*- coding: utf-8 -*-
"""桌面整理与一键还原核心逻辑。

仅处理桌面根目录一级项目；移动前确保目标不覆盖任何已有项；占用或
权限异常时跳过并记录，不终止占用进程。
"""

from __future__ import annotations

import datetime
import errno
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .. import config
from .classifier import CategoryRule, Classifier
from .manifest import Manifest, ManifestStore, MoveRecord, now_iso


@dataclass
class OrganizeResult:
    """整理/还原操作结果。"""

    moved: int = 0
    skipped: int = 0
    failed: list[str] = field(default_factory=list)
    already_clean: bool = False


@dataclass
class ImportResult:
    """拖入归档结果（桌面图标拖到分类卡片）。"""

    moved: int = 0
    skipped: int = 0
    failed: list[str] = field(default_factory=list)


@dataclass
class DeleteResult:
    """删除结果（容器里右键「删除」/选中按 Delete）。"""

    deleted: int = 0
    failed: list[str] = field(default_factory=list)


class Organizer:
    """在虚拟或真实桌面上执行分类归纳与还原。"""

    def __init__(
        self,
        desktop: Path,
        category_root: Path,
        manifest_store: ManifestStore,
        classifier: Classifier | None = None,
        dynamic_desktop: bool = True,
        public_desktop: Path | None = None,
        include_public_desktop: bool = False,
    ) -> None:
        self.desktop: Path = desktop
        self.public_desktop: Path | None = public_desktop
        self.include_public_desktop: bool = bool(include_public_desktop)
        self.category_root: Path = category_root
        self.manifest_store: ManifestStore = manifest_store
        self.classifier: Classifier = classifier or Classifier()
        self.dynamic_desktop: bool = dynamic_desktop
        self._last_error: str = ""
        # 当前启用的分类（可由用户在面板上增删），顺序即标签顺序。
        self.categories: list[str] = list(config.CATEGORIES)

    def set_categories(self, categories: list[str] | tuple[str, ...]) -> None:
        """更新启用的分类列表（保持传入顺序），并确保目录存在。"""
        cleaned = [str(item) for item in categories if str(item).strip()]
        if cleaned:
            self.categories = cleaned
        self.ensure_category_dirs()

    def resolve_category(self, category: str) -> str:
        """把任意分类名映射到当前启用的分类名。

        用户删掉某个分类后，自动整理仍可能按扩展名规则算出旧分类名，
        此时落到「其它」，没有「其它」则落到最后一个分类。
        """
        if category in self.categories:
            return category
        folded = {item.casefold(): item for item in self.categories}
        hit = folded.get(str(category).casefold())
        if hit:
            return hit
        if config.CATEGORY_FALLBACK_NAME in self.categories:
            return config.CATEGORY_FALLBACK_NAME
        return self.categories[-1] if self.categories else config.CATEGORY_FALLBACK_NAME

    def ensure_category_dirs(self) -> None:
        """创建分类总目录及当前各分类子目录（幂等），并把总目录设为隐藏。"""
        self.category_root.mkdir(parents=True, exist_ok=True)
        for category in self.categories:
            (self.category_root / category).mkdir(parents=True, exist_ok=True)
        self.hide_category_root()

    def hide_category_root(self) -> None:
        """给「桌面整理」目录加上隐藏属性：文件仍可正常读写，桌面不再显示它。"""
        if sys.platform != "win32":
            return
        try:
            from ..win32.api import Win32API
            from ..win32.types import FILE_ATTRIBUTE_HIDDEN

            Win32API.add_file_attributes(self.category_root, FILE_ATTRIBUTE_HIDDEN)
        except (ImportError, OSError):
            pass

    def _refresh_desktop(self) -> Path:
        """每次操作动态解析桌面路径，兼容 OneDrive 重定向与配置迁移。"""
        if self.dynamic_desktop and sys.platform == "win32":
            try:
                from ..win32.api import Win32API

                self.desktop = Win32API.get_desktop_path()
                self.category_root = self.desktop / config.CATEGORY_ROOT_NAME
                if self.public_desktop is not None or self.include_public_desktop:
                    self.public_desktop = Win32API.get_public_desktop_path()
            except OSError:
                pass
        return self.desktop

    @staticmethod
    def is_admin() -> bool:
        """当前进程是否有管理员权限（移动公共桌面项目的前提）。"""
        if sys.platform != "win32":
            return False
        try:
            from ..win32.api import Win32API

            return Win32API.is_user_admin()
        except (ImportError, OSError):
            return False

    def public_desktop_source(self) -> tuple[Path, str, str] | None:
        """返回 (目录, 来源标记, 不可用原因)；未启用时返回 None。"""
        if not self.include_public_desktop:
            return None
        public = self.public_desktop
        if public is None:
            try:
                public = config.get_public_desktop_path()
            except OSError:
                public = None
            self.public_desktop = public
        if public is None or not public.is_dir():
            return None, "public", "公共桌面不存在"
        return public, "public", ""

    def _notify(self) -> None:
        """通知 Explorer 刷新桌面图标缓存（仅手动整理/还原时调用）。"""
        if sys.platform != "win32":
            return
        try:
            from ..win32.api import Win32API

            Win32API.notify_directory_changed(self.desktop)
            Win32API.notify_directory_changed(self.category_root)
            if self.public_desktop is not None:
                Win32API.notify_directory_changed(self.public_desktop)
        except (ImportError, OSError):
            pass

    @staticmethod
    def _log_event(text: str) -> None:
        """记录跳过/失败事件到 app.log（单文件 ≤100KB，滚动 2 份）。"""
        try:
            path = config.get_log_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.stat().st_size > config.LOG_MAX_BYTES:
                second = path.with_name(path.name + ".2")
                first = path.with_name(path.name + ".1")
                if second.exists():
                    os.replace(second, path.with_name(path.name + ".3"))
                if first.exists():
                    os.replace(first, second)
                os.replace(path, first)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(f"[{now_iso()}] {text}\n")
        except OSError:
            pass

    def organize(self) -> OrganizeResult:
        """扫描桌面一级并归类到 6 个分类文件夹；幂等、不覆盖。"""
        desktop = self._refresh_desktop()
        self.ensure_category_dirs()
        manifest = self.manifest_store.load()
        # 只有「分类目录里的存档仍存在」时才跳过同名桌面项：
        # 否则用户先整理、再还原、又新建同名文件后，新文件将永远无法归类。
        known_sources = {
            item.source_name.casefold()
            for item in manifest.items
            if (self.category_root / item.category / item.stored_name).exists()
        }
        result = OrganizeResult()
        app_shortcut = Path(config.APP_SHORTCUT_NAME)
        new_records: list[MoveRecord] = []

        # 来源列表：用户桌面；开启开关时再叠加公共桌面（需管理员权限）。
        sources: list[tuple[Path, str]] = [(desktop, "desktop")]
        public_source = self.public_desktop_source()
        if public_source is not None:
            public_dir, _origin, unavailable = public_source
            if unavailable:
                result.failed.append(f"<公共桌面>: {unavailable}")
            elif not self.is_admin():
                result.failed.append("<公共桌面>: 需要管理员权限")
                self._log_event("SKIP public desktop: 需要管理员权限")
            else:
                sources.append((Path(public_dir), "public"))

        for source_dir, origin in sources:
            try:
                entries = sorted(os.scandir(source_dir), key=lambda e: e.name)
            except OSError as exc:
                code = exc.winerror if sys.platform == "win32" else exc.errno
                result.failed.append(f"<{source_dir.name}>: {code}")
                continue

            for entry in entries:
                src = Path(entry.path)
                if self.classifier.is_excluded(src, self.category_root, app_shortcut):
                    result.skipped += 1
                    continue
                if src.name.casefold() in known_sources:
                    result.skipped += 1
                    continue
                try:
                    rule = self.classifier.classify(src, self.category_root, app_shortcut)
                    category = self.resolve_category(
                        rule.value if isinstance(rule, CategoryRule) else str(rule)
                    )
                    target_dir = self.category_root / category
                    target_dir.mkdir(parents=True, exist_ok=True)
                    dst = self.unique_target(target_dir, src.name)
                except OSError as exc:
                    code = exc.winerror if sys.platform == "win32" else exc.errno
                    result.failed.append(f"{src.name}: {code}")
                    self._log_event(f"SKIP classify {src.name}: {code}")
                    continue

                if self._move_safe(src, dst):
                    result.moved += 1
                    new_records.append(MoveRecord(src.name, category, dst.name, origin))
                    known_sources.add(src.name.casefold())
                else:
                    result.failed.append(f"{src.name}: {self._last_error}")
                    self._log_event(f"FAIL move {src.name}: {self._last_error}")

        if result.moved:
            self._notify()
            manifest.items.extend(new_records)
            manifest.organized = True
            manifest.desktop_snapshot = str(desktop)
            self.manifest_store.save(manifest)
        result.already_clean = result.moved == 0 and not result.failed
        return result

    def restore(self) -> OrganizeResult:
        """按映射清单将全部归类项目移回桌面根目录；分类目录保留。"""
        desktop = self._refresh_desktop()
        manifest = self.manifest_store.load()
        result = OrganizeResult()
        remaining: list[MoveRecord] = []

        for record in manifest.items:
            src = self.category_root / record.category / record.stored_name
            if not src.exists():
                result.skipped += 1
                continue
            base = desktop
            if record.origin == "public":
                public = self.public_desktop
                if public is not None and public.is_dir() and self.is_admin():
                    base = public
                else:
                    # 公共桌面写不进去（无管理员权限）时退回用户桌面：
                    # 卸载前还原尤其需要这个兜底，否则图标会留在整理目录里。
                    self._log_event(f"FALLBACK restore {record.source_name}: 退回用户桌面")
            dst = self.unique_target(base, record.source_name)
            if self._move_safe(src, dst):
                result.moved += 1
                # 已成功回到桌面（含重名重命名的情形）即消费掉该映射，
                # 不再保留指向分类目录的失效记录，避免「还原桌面」按钮卡死。
            else:
                result.failed.append(f"{record.source_name}: {self._last_error}")
                self._log_event(f"FAIL restore {record.source_name}: {self._last_error}")
                remaining.append(record)

        if result.moved:
            self._notify()
        if remaining:
            manifest.items = remaining
            manifest.organized = bool(remaining)
            manifest.desktop_snapshot = str(desktop)
            self.manifest_store.save(manifest)
        else:
            self.manifest_store.clear()

        result.already_clean = result.moved == 0 and not result.failed
        return result

    def restore_category(self, category: str) -> OrganizeResult:
        """把某个分类目录里的全部项目移回桌面，并消费该分类的映射记录。

        用于删除分类卡片：保证被删卡片里的文件不会困在「桌面整理」里。
        """
        desktop = self._refresh_desktop()
        result = OrganizeResult()
        directory = self.category_root / category
        manifest = self.manifest_store.load()
        origins = {
            item.stored_name: item.origin for item in manifest.items
            if item.category.casefold() == category.casefold()
        }
        if directory.is_dir():
            try:
                entries = sorted(os.scandir(directory), key=lambda e: e.name)
            except OSError as exc:
                code = exc.winerror if sys.platform == "win32" else exc.errno
                result.failed.append(f"<{category}>: {code}")
                return result
            for entry in entries:
                src = Path(entry.path)
                base = desktop
                if origins.get(src.name) == "public" and self.public_desktop is not None:
                    if self.is_admin() and self.public_desktop.is_dir():
                        base = self.public_desktop
                    else:
                        # 同上：写不进公共桌面就放回用户桌面。
                        self._log_event(f"FALLBACK restore-category {src.name}: 退回用户桌面")
                try:
                    dst = self.unique_target(base, src.name)
                except OSError as exc:
                    code = exc.winerror if sys.platform == "win32" else exc.errno
                    result.failed.append(f"{src.name}: {code}")
                    continue
                if self._move_safe(src, dst):
                    result.moved += 1
                else:
                    result.failed.append(f"{src.name}: {self._last_error}")
                    self._log_event(f"FAIL restore-category {src.name}: {self._last_error}")

        remaining = [
            item for item in manifest.items
            if item.category.casefold() != category.casefold()
        ]
        manifest.items = remaining
        manifest.organized = bool(remaining)
        manifest.desktop_snapshot = str(desktop)
        if remaining:
            self.manifest_store.save(manifest)
        else:
            self.manifest_store.clear()

        # 目录为空则一并删除，避免残留空分类文件夹。
        if directory.is_dir():
            try:
                if not any(os.scandir(directory)):
                    directory.rmdir()
            except OSError:
                pass
        if result.moved:
            self._notify()
        result.already_clean = result.moved == 0 and not result.failed
        return result

    def restore_paths(self, paths: list[Path]) -> OrganizeResult:
        """把指定的几个项目移回桌面根目录，并去掉它们对应的映射记录。

        用于容器里右键「发送回桌面」：只动这几个文件，其它分类项不受影响。
        """
        desktop = self._refresh_desktop()
        result = OrganizeResult()
        manifest = self.manifest_store.load()
        origins = {item.stored_name: item.origin for item in manifest.items}
        moved_from: list[Path] = []
        for raw in paths:
            src = Path(raw)
            if not src.exists():
                result.failed.append(f"{src.name}: 不存在")
                continue
            base = desktop
            if origins.get(src.name) == "public" and self.public_desktop is not None:
                if self.is_admin() and self.public_desktop.is_dir():
                    base = self.public_desktop
                else:
                    # 公共桌面写不进去时退回用户桌面：用户要的是「回到桌面」。
                    base = desktop
                    self._log_event(f"FALLBACK restore-path {src.name}: 退回用户桌面")
            try:
                dst = self.unique_target(base, src.name)
            except OSError as exc:
                code = exc.winerror if sys.platform == "win32" else exc.errno
                result.failed.append(f"{src.name}: {code}")
                continue
            if self._move_safe(src, dst):
                result.moved += 1
                moved_from.append(src)
            else:
                result.failed.append(f"{src.name}: {self._last_error}")
                self._log_event(f"FAIL restore-path {src.name}: {self._last_error}")

        if moved_from:
            names = {(path.parent.name.casefold(), path.name.casefold()) for path in moved_from}
            remaining = [
                item for item in manifest.items
                if (item.category.casefold(), item.stored_name.casefold()) not in names
            ]
            manifest.items = remaining
            manifest.organized = bool(remaining)
            manifest.desktop_snapshot = str(desktop)
            if remaining:
                self.manifest_store.save(manifest)
            else:
                self.manifest_store.clear()
            self._notify()
        result.already_clean = result.moved == 0 and not result.failed
        return result

    def _normalized(self, path: Path) -> str:
        """路径规范化（大小写无关 + 解析符号链接），用于归属比较。"""
        try:
            return os.path.normcase(str(Path(path).resolve()))
        except OSError:
            return os.path.normcase(str(path))

    def _inside_category_root(self, src: Path) -> bool:
        """判断拖入项是否已位于分类总目录内（含总目录本身与其上级）。"""
        root = self._normalized(self.category_root)
        target = self._normalized(src)
        return (
            target == root
            or target.startswith(root + os.sep)
            or root.startswith(target + os.sep)
        )

    def import_paths(self, paths: list[str], category: str) -> ImportResult:
        """把拖入的文件/文件夹移动进指定分类目录（不覆盖、可还原）。

        只有来源位于桌面根目录的项才写入映射清单，保证「还原桌面」能把它们
        送回桌面；从其它磁盘拖入的项只移动、不计入还原清单。
        """
        if category not in self.categories:
            raise ValueError(f"未知分类: {category}")
        desktop = self._refresh_desktop()
        desktop_key = self._normalized(desktop)
        target_dir = self.category_root / category
        target_dir.mkdir(parents=True, exist_ok=True)
        self.hide_category_root()
        manifest = self.manifest_store.load()
        records = list(manifest.items)
        recorded = {item.source_name.casefold() for item in records}
        target_key = self._normalized(target_dir)
        result = ImportResult()

        for raw in paths:
            src = Path(raw)
            try:
                if not src.exists():
                    result.failed.append(f"{src.name}: not_found")
                    continue
                if self._inside_category_root(src) or self._normalized(src.parent) == target_key:
                    result.skipped += 1
                    continue
                dst = self.unique_target(target_dir, src.name)
            except OSError as exc:
                code = exc.winerror if sys.platform == "win32" else exc.errno
                result.failed.append(f"{src.name}: {code}")
                self._log_event(f"SKIP drop-import {src.name}: {code}")
                continue

            from_desktop = self._normalized(src.parent) == desktop_key
            if not self._move_safe(src, dst):
                result.failed.append(f"{src.name}: {self._last_error}")
                self._log_event(f"FAIL drop-import {src.name}: {self._last_error}")
                continue
            result.moved += 1
            if from_desktop and src.name.casefold() not in recorded:
                records.append(MoveRecord(src.name, category, dst.name))
                recorded.add(src.name.casefold())

        if result.moved:
            self._notify()
            manifest.items = records
            manifest.organized = manifest.organized or bool(records)
            manifest.desktop_snapshot = str(desktop)
            self.manifest_store.save(manifest)
        return result

    def delete_paths(self, paths: list[Path]) -> DeleteResult:
        """把指定项目删除到回收站，并同步清掉它们的映射记录。

        删除走 Shell 的「移到回收站」，用户随时能从回收站找回来；
        分类目录里的项被删掉后，对应 manifest 记录一并移除，避免
        「还原桌面」时去还原一个已经不存在的文件。
        """
        result = DeleteResult()
        removed: list[Path] = []
        for raw in paths:
            src = Path(raw)
            if not src.exists():
                result.failed.append(f"{src.name}: 不存在")
                continue
            if not self._recycle_one(src):
                result.failed.append(f"{src.name}: {self._last_error or 'recycle_failed'}")
                self._log_event(f"FAIL delete {src.name}: {self._last_error}")
                continue
            result.deleted += 1
            removed.append(src)

        if removed:
            keys = {(path.parent.name.casefold(), path.name.casefold()) for path in removed}
            try:
                manifest = self.manifest_store.load()
                kept = [
                    item for item in manifest.items
                    if (item.category.casefold(), item.stored_name.casefold()) not in keys
                ]
                if len(kept) != len(manifest.items):
                    manifest.items = kept
                    manifest.organized = bool(kept)
                    if kept:
                        self.manifest_store.save(manifest)
                    else:
                        self.manifest_store.clear()
            except OSError:
                pass
            self._notify()
        return result

    def _recycle_one(self, path: Path) -> bool:
        """把单个项目移进回收站；非 Windows 平台直接失败。"""
        self._last_error = ""
        if sys.platform != "win32":
            self._last_error = "not_windows"
            return False
        try:
            from ..win32.api import Win32API

            return bool(Win32API.recycle_path(path))
        except (ImportError, OSError) as exc:
            self._last_error = type(exc).__name__
            return False

    def forget_moved_out(self, paths: list[Path]) -> int:
        """把已被拖出分类目录的文件从映射清单删除（文件本体由资源管理器搬走）。

        返回删除的记录条数；没有任何匹配时不写盘。
        """
        keys: set[tuple[str, str]] = set()
        for path in paths:
            item = Path(path)
            keys.add((item.parent.name.casefold(), item.name.casefold()))
        if not keys:
            return 0
        manifest = self.manifest_store.load()
        kept = [
            record for record in manifest.items
            if (record.category.casefold(), record.stored_name.casefold()) not in keys
        ]
        removed = len(manifest.items) - len(kept)
        if removed <= 0:
            return 0
        manifest.items = kept
        manifest.organized = bool(kept)
        self.manifest_store.save(manifest)
        return removed

    @staticmethod
    def unique_target(directory: Path, name: str) -> Path:
        """生成不覆盖任何已有文件的目标路径，冲突追加 (1)/(2)...。"""
        candidate = directory / name
        if not candidate.exists():
            # Windows 大小写不敏感，需额外比对小写名称集合。
            try:
                existing = {entry.name.casefold() for entry in os.scandir(directory)}
            except OSError:
                existing = set()
            if name.casefold() not in existing:
                return candidate
        path = Path(name)
        stem, suffix = path.stem, path.suffix
        for index in range(1, 1000):
            new_name = f"{stem} ({index}){suffix}"
            candidate = directory / new_name
            if not candidate.exists():
                try:
                    existing = {entry.name.casefold() for entry in os.scandir(directory)}
                except OSError:
                    existing = set()
                if new_name.casefold() not in existing:
                    return candidate
        raise OSError(f"无法为 {name} 生成唯一目标名称（超过 999 次冲突）")

    def _move_safe(self, src: Path, dst: Path) -> bool:
        """安全移动：优先 os.rename，EXDEV 回退 shutil.move，绝不覆盖。"""
        self._last_error = ""
        if dst.exists():
            self._last_error = "target_exists"
            return False
        try:
            src.rename(dst)
            return True
        except OSError as exc:
            code = exc.winerror if sys.platform == "win32" else exc.errno
            if code == errno.EXDEV or code == 17:
                try:
                    shutil.move(str(src), str(dst))
                    return True
                except OSError as move_exc:
                    code = move_exc.winerror if sys.platform == "win32" else move_exc.errno
                    self._last_error = f"Win32Error:{code}"
                    return False
            self._last_error = f"Win32Error:{code}"
            return False
