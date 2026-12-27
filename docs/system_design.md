# 先净桌面助手 — 系统设计（v1.1.0 / v2 现行口径）

> 本文档为 v1.1.0 现行系统设计基线（与 `docs/ARCHITECTURE_INCREMENTAL_v2.md` 同步），
> 完整替代 v1.0.0 系统设计；类图/时序图见 `docs/class-diagram.mermaid` 与
> `docs/sequence-diagram.mermaid`。

| 项目 | 内容 |
| --- | --- |
| 文档版本 | v2.0（增量架构，基于 `docs/ARCHITECTURE.md` v1.0） |
| 架构师 | 高见远（Gao） |
| 上游输入 | `docs/PRD_INCREMENTAL_v2.md`（产品经理许清楚）+ 主理人核实的 3 条根因线索 |
| 目标版本 | `APP_VERSION = "1.1.0"`，安装程序名 `先净桌面助手_Setup.exe` 与静默安装行为不变 |
| 技术基线 | Python 3.13 标准库 + ctypes 直调 Win32 GDI 原生窗口（零第三方、零联网） |
| 路径约定 | 全部路径相对项目根目录；项目位于移动 U 盘，盘符可能变化，**严禁硬编码盘符**，启动器使用 `%~dp0` |

---

## 0. 根因定位与增量变更总览

### 0.1 已核实的忙光标 / Explorer 忙状态根因（必须闭环）

| # | 根因位置（相对路径） | 机理 | 架构修复 |
| --- | --- | --- | --- |
| RC-1 | `src/desktop_organizer_lite/win32/window.py:82` `wnd_class.hCursor = None`，且 `on_message` 未处理 `WM_SETCURSOR` | `WNDCLASSW` 未注册默认光标，DefWindowProc 在 `WM_SETCURSOR` 时沿用系统当前残留光标（此前若 Explorer 处于忙态则为 `IDC_WAIT`），鼠标移入面板不重置为箭头 | 注册 `hCursor = W.load_arrow_cursor()`（`LoadCursorW(0, IDC_ARROW)`）；`on_message` 显式处理 `WM_SETCURSOR` → `SetCursor(IDC_ARROW)` 并返回 `TRUE(1)` |
| RC-2 | `src/desktop_organizer_lite/ui/panel.py:315-337` 的 `WM_TIMER`，除 `CLOCK_TIMER_ID=1` 外还有 `config.AUTO_TIMER_ID=2`（60s 调 `self.organizer.scan_and_organize_new()`） | 周期性扫描桌面且触发 `SHChangeNotify`，令 Explorer 持续进入忙状态，进而把忙光标传播到鼠标悬停的置顶工具窗 | 彻底删除 `AUTO_TIMER_ID`、`AUTO_SCAN_INTERVAL_MS`、`WM_TIMER(2)` 分支、`scan_and_organize_new()` 与自动整理提示；`SHChangeNotify` 仅在用户手动点「桌面整理」「还原桌面」时触发 |
| RC-3 | `src/desktop_organizer_lite/win32/window.py:204-205` `WM_DESTROY` 中硬编码 `kill_timer(1)` / `kill_timer(2)`，以及 `ui/layout.py::AUTO_TOGGLE`、`core/settings.py::auto_organize`、`config.py` 自动整理常量 | 残留自动整理符号与硬编码定时器 ID，删除不彻底会留下验收红线违例 | `Win32Window` 改为以 `self._timers: set[int]` 跟踪已注册定时器，`WM_DESTROY` 统一遍历注销，不硬编码任何 ID；全量清理 `AUTO_TOGGLE`/`auto_organize`/`AUTO_*`/`auto_on` 及关联单测 |

> **补充关键发现**：`Win32Window.register()` 当前 `wnd_class.style = 0`，未设置 `CS_DBLCLKS (0x0008)`。Win32 仅在窗口类带 `CS_DBLCLKS` 时才向窗口投递 `WM_LBUTTONDBLCLK`，否则双击只会收到两次 `WM_LBUTTONUP`。变更 A 的「双击打开容器项」必须同时把 `wnd_class.style` 设为 `T.CS_DBLCLKS`。

### 0.2 增量变更范围一览

| 变更 | 性质 | 涉及层次 | 核心动作 |
| --- | --- | --- | --- |
| A：分类内嵌容器（P0） | 新增 + 替换 | `ui/` 新增 2 模块、`win32/` 扩展、`ui/panel.py` 集成 | 分类标签点击由 `W.shell_open(category_dir)` 改为展开/切换/收起 200px 下方面板区，图标网格展示分类目录一级内容 |
| B：删除自动整理 + 修复忙光标（P0） | 删除 + 修复 | `config`/`core`/`ui`/`win32`/`tests` | 仅保留 `CLOCK_TIMER_ID=1`；功能行两等分；注册类光标 + `WM_SETCURSOR` 返回 `IDC_ARROW`；无等待光标、无后台轮询 |
| 不变边界 | 严格冻结 | 时间/日历/农历、计算器、6 类规则与排除项、整理/还原、拖拽与位置记忆、折叠/关闭、离线/低内存/启动 <2s、盘符无关、`%~dp0` 启动器、安装包名与静默安装 | 不得改动，回归测试全覆盖 |

---

# Part A：系统设计

## 1. 实现方案与分层增量策略

### 1.1 核心技术难点与选型

| 难点 | 方案 | 理由 |
| --- | --- | --- |
| 零第三方包获取系统文件图标 | `ctypes.WinDLL("shell32").SHGetFileInfoW` + `gdi32.DrawIconEx` 缩放至 24×24 | 复用现有 Win32 绑定模式，无 Pillow / PyQt / 图标资源包；`.lnk` 不传 `SHGFI_USEFILEATTRIBUTES` 以解析目标程序图标 |
| `HICON` 句柄与内存受控（50 次切换 GDI/User 净增长 ≤10、内存 <40MB） | `OrderedDict` 有界 LRU（`max_size=256`）+ 按策略复用键 + 淘汰/清空/`WM_DESTROY` 全量 `DestroyIcon` | 系统 `HICON` 属 USER/GDI 对象，必须成对释放；按扩展名缓存使 100 个同类文件仅占 1 个句柄 |
| 长文件名单行省略号 | `gdi32.DrawTextW` + `DT_SINGLELINE \| DT_END_ELLIPSIS \| DT_VCENTER \| DT_CENTER \| DT_NOPREFIX` | 现有 `TextOutW` 无裁剪省略能力；`DrawTextW` 由 GDI 在给定 RECT 内自动截断并追加 `…` |
| 双击打开 | `WNDCLASSW.style = CS_DBLCLKS` + `WM_LBUTTONDBLCLK` 分发 + `W.shell_open(item.path)` | 必须具备类样式才能收到双击消息；只对当前分类容器内的命中项调用 `ShellExecuteW`，分类标签本身**绝不**调用 |
| 互斥 200px 下方面板区 | `Layout` 持有 `calendar_open` / `container_open` 两个互斥布尔，统一 `window_size()` 与中心化 `_apply_layout()` 夹取工作区 | 避免日历 + 容器叠加导致 640px 过高遮挡任务栏；一次夹取逻辑供折叠/展开/日历/分类/DPI 复用 |
| 忙光标根因闭环 | 组合修复：注册类光标 + `WM_SETCURSOR` 硬返回箭头 + 删除 60s 定时器 + 不使用 `IDC_WAIT` + 图标按可视格惰性获取 | 单一措施不足以覆盖 Explorer 残留忙光标传播；组合修复可经验收 10/11 实测闭环 |
| 无后台轮询列表刷新 | 事件驱动：展开/切换分类、手动整理/还原后、单实例唤醒时按需 `scan()` | PRD 明确禁止后台目录轮询定时器；一次分类目录一级 `os.scandir` 在 100 项内 < 5ms |

### 1.2 架构模式与分层增量原则

沿用 v1 的**分层单体 + 单线程事件驱动消息循环**：

```
main.py ──► core/（纯业务：classifier / organizer / manifest / settings / lunar）
              ▲
              │
win32/（types / api / window / gdi）◄── ui/（theme / layout / calendar_view / panel / icon_cache / category_container）
```

- **最小改动**：`core/lunar*`、`core/classifier.py`、`core/manifest.py`、`core/single_instance.py`、`ui/calendar_view.py`、`win32/dialogs.py`、构建工具链**零改动**；
- **新增隔离**：分类容器模型、图标 LRU 缓存、容器视图独立成 `ui/category_container.py` 与 `ui/icon_cache.py`，不把业务逻辑堆进 `panel.py`；
- **可测试性**：`IconCache` 允许注入图标提供者（fake provider）以在 Linux/无 Win32 环境单测淘汰与 `DestroyIcon` 次数；`CategoryContainerView.scan()` 接受任意目录路径，可用 `tempfile` 单测排序与过滤；`Layout` 为纯几何计算。

---

## 2. 变更文件列表（相对路径）与职责

### 2.1 新增文件

| 路径 | 职责 |
| --- | --- |
| `src/desktop_organizer_lite/ui/icon_cache.py` | `IconCache` 有界 LRU 缓存（256）；键策略（`.lnk` 全路径 / 其他扩展名）；通用文件图标回退；`DestroyIcon` 生命周期管理；可注入 provider 便于单测 |
| `src/desktop_organizer_lite/ui/category_container.py` | `CategoryItem` dataclass、`CategoryContainerView`（目录一级扫描与过滤、排序、滚动状态、命中测试、悬停/选中、GDI 网格绘制、滚轮步进、空态与滚动指示条） |
| `tests/test_category_container.py` | 扫描排序/隐藏系统/`desktop.ini`/`.lnk` 显示名；LRU 淘汰与 `DestroyIcon` 计数；滚动边界与命中盒；空分类 |
| `tests/test_panel_interaction.py` | 面板分类切换/收起/互斥/整理还原后刷新/单实例唤醒刷新的状态机测试（mock Win32） |
| `tests/test_cursor_contract.py` | 静态契约测试：`hCursor`、`WM_SETCURSOR`、`CS_DBLCLKS`、`WM_DESTROY` 无硬编码 timer ID、无等待光标、无 `AUTO_*` 符号 |

### 2.2 修改文件

| 路径 | 修改内容 |
| --- | --- |
| `src/desktop_organizer_lite/__init__.py` | `APP_VERSION` → `"1.1.0"` |
| `src/desktop_organizer_lite/config.py` | `APP_VERSION` → `"1.1.0"`；删除 `AUTO_SCAN_INTERVAL_MS`、`AUTO_TIMER_ID` 与 `__all__` 中对应项；仅保留 `CLOCK_TIMER_ID=1`、`CLOCK_TIMER_MS=1000` |
| `src/desktop_organizer_lite/core/settings.py` | `Settings` 删除 `auto_organize` 字段；`load()` 忽略旧配置中的该键；`save()` 不再输出该键 |
| `src/desktop_organizer_lite/core/organizer.py` | 删除 `scan_and_organize_new()` 与 `_organize_once(empty_notice)` 参数，逻辑内联回 `organize()`；保留 `organize()` / `restore()` / `_notify()` / `unique_target()` / `_move_safe()` 不变 |
| `src/desktop_organizer_lite/win32/types.py` | 新增 `SHFILEINFOW`、`LoadCursorW` 所需 `IDC_ARROW`、`CS_DBLCLKS`、`WM_MOUSEWHEEL`、`WM_LBUTTONDBLCLK`、`SHGFI_*`、`DT_*`、`DI_NORMAL` |
| `src/desktop_organizer_lite/win32/api.py` | 新增绑定 `LoadCursorW`、`SetCursor`、`DrawIconEx`、`DrawTextW`、`DestroyIcon`、`SHGetFileInfoW`、`ScreenToClient`；`Win32API` 新增 `load_arrow_cursor()`、`set_arrow_cursor()`、`get_file_icon()`、`destroy_icon()`、`draw_icon()`、`draw_text_ellipsis()` |
| `src/desktop_organizer_lite/win32/window.py` | `wnd_class.style = T.CS_DBLCLKS`；`wnd_class.hCursor = W.load_arrow_cursor()`；`WM_SETCURSOR` 返回 `TRUE`；新增 `WM_MOUSEWHEEL` / `WM_LBUTTONDBLCLK` 分发与 `on_mouse_wheel` / `on_lbutton_dblclk` 钩子；`self._timers` 跟踪定时器，`WM_DESTROY` 遍历注销（去除硬编码 1/2） |
| `src/desktop_organizer_lite/win32/gdi.py` | 新增 `draw_text_ellipsis(hdc, rect, text, color, gdi, size_px, ...)` 与 `draw_icon(hdc, hicon, x, y, cx, cy)` |
| `src/desktop_organizer_lite/ui/theme.py` | 新增 `SCROLLBAR_COLOR`（滚动指示条）与 `EMPTY_HINT_COLOR`（空态提示）；其余颜色常量不变 |
| `src/desktop_organizer_lite/ui/layout.py` | `HitTarget` 删除 `AUTO_TOGGLE`；`CALENDAR_HEIGHT` → `BOTTOM_PANEL_HEIGHT=200`；构造参数增加 `container_open` 且与 `calendar_open` 互斥；`window_size()` 统一 +200；功能行改为两等分（`organize_rect` + `calc_rect`）并删除 `auto_rect`；`notice_rect` 调整至 y=180；新增 `container_rect` 与 `intersects("container", ...)` |
| `src/desktop_organizer_lite/ui/panel.py` | 集成 `CategoryContainerView` / `IconCache`；`active_tag` 默认 `""`；`open_category()` → `toggle_category()`；新增 `on_mouse_wheel()` / `on_lbutton_dblclk()`；`on_paint` 绘制容器；`on_mouse_move` 更新悬停；整理/还原后与单实例唤醒时按需刷新容器；`toggle_calendar()` 与容器互斥；删除 `auto_on`、自动整理定时器与 `AUTO_TOGGLE` 分支；`_apply_layout()` 统一夹取工作区；`on_destroy()` 释放 `IconCache` |
| `tests/test_layout.py` | 适配 `BOTTOM_PANEL_HEIGHT` / `container_open` / 互斥 / 两等分功能行 / `intersects("container")` / 100%/150%/200% DPI |
| `tests/test_manifest.py` | 删除 `auto_organize` 断言；新增「旧配置含 `auto_organize: true` 启动忽略、保存后字段消失」用例 |
| `tests/test_organizer.py` | 删除 `test_auto_scan_only_new_items` |
| `tests/test_e2e_smoke.py` | 提高静态扫描门禁：禁止 `AUTO_TIMER_ID` / `AUTO_SCAN_INTERVAL_MS` / `auto_organize` / `AUTO_TOGGLE` / `scan_and_organize_new`；校验 `APP_VERSION == "1.1.0"` 与安装脚本版本一致 |
| `installer/DesktopAssistantLite.iss` | `#define MyAppVersion "1.1.0"`；其余安装/静默行为、图标、快捷方式、卸载保留策略不变 |
| `docs/ARCHITECTURE.md`、`docs/system_design.md`、`docs/class-diagram.mermaid`、`docs/sequence-diagram.mermaid`、`docs/PRD.md`、`README-移动盘使用说明.md` | 同步为 v2 口径，删除自动整理描述，补充分类内嵌容器与光标契约 |

### 2.3 明确不改动文件

`src/desktop_organizer_lite/main.py`、`core/{classifier.py,manifest.py,single_instance.py,lunar.py,lunar_data.py}`、`ui/calendar_view.py`、`win32/dialogs.py`、`tools/*`、`启动-先净桌面助手.bat`、`重新构建安装包.bat`、`installer/icon.ico`。

> 注：`build/app/` 为构建期由源码同步的产物目录，由 `重新构建安装包.bat` 统一刷新，禁止手工改 `build/app/` 绕过源码。

---

## 3. 数据结构与接口

### 3.1 类图（Mermaid）

```mermaid
classDiagram
    direction LR

    class Config {
        <<module 修改>>
        +str APP_NAME
        +str APP_VERSION = "1.1.0"
        +str CATEGORY_ROOT_NAME
        +tuple CATEGORIES
        +int CLOCK_TIMER_ID = 1
        +int CLOCK_TIMER_MS = 1000
        +get_desktop_path() Path
        +get_category_root() Path
        +get_settings_path() Path
    }

    class Win32Types {
        <<module 修改>>
        +SHFILEINFOW
        +WM_SETCURSOR
        +WM_MOUSEWHEEL
        +WM_LBUTTONDBLCLK
        +CS_DBLCLKS
        +IDC_ARROW
        +SHGFI_ICON
        +SHGFI_LARGEICON
        +SHGFI_USEFILEATTRIBUTES
        +DT_END_ELLIPSIS
        +DI_NORMAL
    }

    class Win32API {
        <<module 修改>>
        +load_arrow_cursor() int
        +set_arrow_cursor() None
        +get_file_icon(path, use_file_attributes) int
        +destroy_icon(hicon) None
        +draw_icon(hdc, hicon, x, y, cx, cy) None
        +draw_text_ellipsis(hdc, rect, text, color, gdi, size_px) None
        +get_file_attributes(path) int
        +shell_open(path) bool
        +notify_directory_changed(path) None
        +get_work_area() tuple
    }

    class Win32Window {
        <<修改>>
        +int hwnd
        +int dpi
        +set~int~ _timers
        +register() None
        +create() None
        +set_pos(x, y, w, h) None
        +invalidate(rect) None
        +set_timer(timer_id, ms) None
        +kill_timer(timer_id) None
        +on_message(msg, wparam, lparam) int
        +on_paint(hdc, paint_rect) None
        +on_timer(timer_id) None
        +on_lbutton_down(x, y) None
        +on_lbutton_up(x, y) None
        +on_lbutton_dblclk(x, y) None
        +on_mouse_move(x, y) None
        +on_mouse_wheel(delta, x, y) None
        +on_dpi_changed(dpi) None
        +on_destroy() None
    }

    class GdiResources {
        +dict brushes
        +dict fonts
        +dict pens
        +scale(px) int
        +brush(color) int
        +font(size_px, bold, mono) int
        +close() None
    }

    class CategoryItem {
        <<新增 dataclass>>
        +str name
        +str display_name
        +Path path
        +bool is_dir
        +str suffix
        +icon_key() str
    }

    class IconCache {
        <<新增>>
        +int max_size
        +OrderedDict~str,int~ _lru
        +int _fallback_icon
        +Callable _provider
        +get(item) int
        +_fallback() int
        +clear() None
        +size() int
    }

    class CategoryContainerView {
        <<新增>>
        +Organizer organizer
        +IconCache icon_cache
        +str category
        +list~CategoryItem~ items
        +int scroll_row
        +int hover_index
        +int selected_index
        +open(category) None
        +close() None
        +refresh() None
        +scan(directory) list~CategoryItem~
        +hit_index(x, y, layout) int
        +set_hover(x, y, layout) bool
        +on_wheel(delta, layout) bool
        +draw(hdc, layout, gdi) None
        +max_scroll_row(layout) int
    }

    class HitTarget {
        <<enumeration 修改>>
        NONE
        TITLE_BAR
        COLLAPSE
        EXPAND
        CLOSE
        DATE_ROW
        TAG_PROGRAM
        TAG_IMAGE
        TAG_DOCUMENT
        TAG_ARCHIVE
        TAG_FOLDER
        TAG_OTHER
        ORGANIZE
        RESTORE
        CALC
        CAL_PREV
        CAL_NEXT
        CAL_TODAY
    }

    class Layout {
        <<修改>>
        +int dpi
        +bool expanded
        +bool calendar_open
        +bool container_open
        +Rect container_rect
        +Rect action_row_rect
        +Rect organize_rect
        +Rect calc_rect
        +Rect notice_rect
        +window_size() tuple
        +hit_test(x, y) HitTarget
        +rebuild() None
        +intersects(zone, paint_rect) bool
    }

    class FloatingPanel {
        <<修改>>
        +Organizer organizer
        +SettingsStore settings_store
        +Layout layout
        +GdiResources gdi
        +IconCache icon_cache
        +CategoryContainerView container_view
        +str active_tag
        +str time_text
        +str date_text
        +CalendarView calendar
        +bool organized
        +bool always_on_top
        +start() None
        +on_paint(hdc, paint_rect) None
        +on_timer(timer_id) None
        +on_lbutton_up(x, y) None
        +on_lbutton_dblclk(x, y) None
        +on_mouse_move(x, y) None
        +on_mouse_wheel(delta, x, y) None
        +on_message(msg, wparam, lparam) int
        +_apply_layout(calendar_open, container_open) None
        +toggle_calendar() None
        +toggle_category(category) None
        +_handle_organize_or_restore(target) None
        +launch_calculator() None
        +save_position() None
        +on_destroy() None
    }

    class Settings {
        <<修改>>
        +int pos_x
        +int pos_y
        +bool expanded
        +bool always_on_top
    }

    class SettingsStore {
        +load() Settings
        +save(settings) None
    }

    class Organizer {
        <<修改>>
        +Path desktop
        +Path category_root
        +ManifestStore manifest_store
        +Classifier classifier
        +ensure_category_dirs() None
        +organize() OrganizeResult
        +restore() OrganizeResult
        +unique_target(directory, name) Path
    }

    class OrganizeResult {
        +int moved
        +int skipped
        +list failed
        +bool already_clean
    }

    class CalendarView {
        +header_text() str
        +weeks() list
    }

    Win32Window <|-- FloatingPanel : inherits
    Win32Window ..> Win32API : wraps
    Win32Window ..> Win32Types : uses
    FloatingPanel *-- Layout : owns
    FloatingPanel *-- GdiResources : owns
    FloatingPanel *-- IconCache : owns
    FloatingPanel *-- CategoryContainerView : owns
    FloatingPanel ..> CalendarView : renders
    FloatingPanel ..> Organizer : organize/restore
    FloatingPanel ..> SettingsStore : persists
    FloatingPanel ..> Win32API : shell_open/shell_execute
    CategoryContainerView *-- IconCache : uses
    CategoryContainerView ..> Organizer : category_root
    CategoryContainerView "1" *-- "0..*" CategoryItem : scans
    CategoryContainerView ..> GdiResources : draws
    CategoryContainerView ..> Layout : geometry
    IconCache ..> Win32API : SHGetFileInfoW/DestroyIcon
    GdiResources ..> Win32API : DrawTextW/DrawIconEx
    Layout ..> HitTarget : returns
    Organizer ..> OrganizeResult : returns
    SettingsStore "1" *-- "1" Settings : loads/saves
```

### 3.2 关键 dataclass 与常量

```python
# ui/category_container.py
@dataclass(frozen=True)
class CategoryItem:
    """分类目录一级的单个可展示项。"""
    name: str           # 磁盘文件名（含扩展名），用于排序与打开
    display_name: str   # .lnk 去掉 .lnk 后缀；其余为 name
    path: Path          # 完整路径，双击 ShellExecuteW 打开
    is_dir: bool
    suffix: str         # name 的小写扩展名，如 ".lnk" / ".jpg" / ""

    def icon_key(self) -> str:
        # .lnk → 完整路径（不区分大小写），其他 → 扩展名（无扩展名用 "<none>"）
        return self.path.as_posix().casefold() if self.suffix == ".lnk" else (self.suffix or "<none>")


# ui/layout.py 新增/调整常量（逻辑 96 DPI）
BASE_WIDTH = 260
EXPANDED_HEIGHT = 240
COLLAPSED_HEIGHT = 40
BOTTOM_PANEL_HEIGHT = 200          # 日历与分类容器共用，互斥
CONTAINER_TITLE_H = 22             # 容器标题行 "图片 · 12 项"
CONTAINER_MARGIN_X = 8
CONTAINER_COLS = 4
CONTAINER_CELL_W = 60
CONTAINER_CELL_H = 54
CONTAINER_GAP_X = 1
CONTAINER_GAP_Y = 1
CONTAINER_ROWS_VISIBLE = 3         # 4 列 × 3 行 = 12 项可见
CONTAINER_ICON_PX = 24
CONTAINER_SCROLLBAR_W = 4
WHEEL_DELTA = 120
WHEEL_STEP_ROWS = 1                # 每格滚轮滚动 1 行（= 4 项），见 §5 待明确事项


# ui/layout.py HitTarget 删除 AUTO_TOGGLE = 14，其余枚举值保持不变
```

### 3.3 关键函数签名与 Win32 绑定契约

**`win32/types.py` 新增**
```python
CS_DBLCLKS = 0x0008
IDC_ARROW = 32512
WM_LBUTTONDBLCLK = 0x0203
WM_MOUSEWHEEL = 0x020A

SHGFI_ICON = 0x000000100
SHGFI_LARGEICON = 0x000000000
SHGFI_USEFILEATTRIBUTES = 0x000000010

DT_LEFT = 0x00000000
DT_CENTER = 0x00000001
DT_VCENTER = 0x00000004
DT_SINGLELINE = 0x00000020
DT_NOPREFIX = 0x00000080
DT_END_ELLIPSIS = 0x00008000
DI_MASK = 0x00000001
DI_IMAGE = 0x00000002
DI_NORMAL = DI_MASK | DI_IMAGE  # 0x00000003

class SHFILEINFOW(ctypes.Structure):
    _fields_ = [
        ("hIcon", HICON),
        ("iIcon", ctypes.c_int),
        ("dwAttributes", DWORD),
        ("szDisplayName", ctypes.c_wchar * 260),
        ("szTypeName", ctypes.c_wchar * 80),
    ]
```

**`win32/api.py` 新增绑定与高层方法（所有 `argtypes`/`restype` 显式声明）**
```python
LoadCursorW = _bind(_user32, "LoadCursorW", (T.HANDLE, ctypes.c_wchar_p), T.HANDLE)  # 注意：IDC_ARROW 为整数资源 ID，需 c_void_p(T.IDC_ARROW) 传入
SetCursor = _bind(_user32, "SetCursor", (T.HANDLE,), T.HANDLE)
ScreenToClient = _bind(_user32, "ScreenToClient", (T.HWND, ctypes.POINTER(T.POINT)), T.BOOL)
DrawIconEx = _bind(_user32, "DrawIconEx",
    (T.HDC, ctypes.c_int, ctypes.c_int, T.HICON, ctypes.c_int, ctypes.c_int,
     T.UINT, ctypes.c_void_p, T.UINT), T.BOOL)
DrawTextW = _bind(_user32, "DrawTextW",
    (T.HDC, ctypes.c_wchar_p, ctypes.c_int, ctypes.POINTER(T.RECT), T.UINT), ctypes.c_int)
DestroyIcon = _bind(_user32, "DestroyIcon", (T.HICON,), T.BOOL)
SHGetFileInfoW = _bind(_shell32, "SHGetFileInfoW",
    (ctypes.c_wchar_p, T.DWORD, ctypes.POINTER(T.SHFILEINFOW), T.UINT, T.UINT), T.UINT_PTR)

class Win32API:
    @staticmethod
    def load_arrow_cursor() -> int:
        """返回系统共享 IDC_ARROW 句柄（禁止 DestroyCursor）。"""
        return int(LoadCursorW(None, ctypes.c_void_p(T.IDC_ARROW)) or 0)

    @staticmethod
    def set_arrow_cursor() -> None:
        """立即把当前光标重置为标准箭头。"""
        arrow = Win32API.load_arrow_cursor()
        if arrow:
            SetCursor(T.HANDLE(arrow))

    @staticmethod
    def get_file_icon(path: Path | str, use_file_attributes: bool = False) -> int | None:
        """SHGetFileInfoW(SHGFI_ICON|SHGFI_LARGEICON) 提取系统大图标；失败返回 None。
        .lnk 需 use_file_attributes=False 以解析目标程序图标。
        """
        flags = T.SHGFI_ICON | T.SHGFI_LARGEICON
        if use_file_attributes:
            flags |= T.SHGFI_USEFILEATTRIBUTES
        info = T.SHFILEINFOW()
        ret = SHGetFileInfoW(str(path), 0, ctypes.byref(info), ctypes.sizeof(info), flags)
        if not ret or not info.hIcon:
            return None
        return int(info.hIcon)

    @staticmethod
    def destroy_icon(hicon: int) -> None:
        if hicon:
            DestroyIcon(T.HICON(hicon))
```
> `LoadCursorW` 的第二参数 `lpCursorName` 为 `LPCWSTR`，但 `IDC_ARROW=32512` 是**整数资源 ID**，必须按 `MAKEINTRESOURCE` 语义以 `ctypes.c_void_p(32512)` 传入（`c_wchar_p` 配合 `c_void_p` 实参）。单元测试需覆盖该绑定不崩溃。

**`win32/gdi.py` 新增**
```python
def draw_text_ellipsis(
    hdc: int, rect: tuple[int, int, int, int], text: str, color: int,
    gdi: GdiResources, size_px: int = 10, bold: bool = False,
    align: int = T.DT_CENTER,
) -> None:
    """在 rect 内单行绘制文本，超长自动省略号；绘制完恢复原字体与 BkMode。"""
    rc = T.RECT(*rect)
    flags = T.DT_SINGLELINE | T.DT_END_ELLIPSIS | T.DT_VCENTER | T.DT_NOPREFIX | align
    old_font = W.SelectObject(T.HDC(hdc), T.HANDLE(gdi.font(size_px, bold)))
    try:
        W.SetBkMode(T.HDC(hdc), T.TRANSPARENT)
        W.SetTextColor(T.HDC(hdc), T.COLORREF(color))
        W.DrawTextW(T.HDC(hdc), text, len(text), ctypes.byref(rc), T.UINT(flags))
    finally:
        W.SelectObject(T.HDC(hdc), old_font)

def draw_icon(hdc: int, hicon: int, x: int, y: int, cx: int, cy: int) -> None:
    """DrawIconEx 缩放绘制 HICON；hicon 为 0 时静默跳过。"""
    if hicon:
        W.DrawIconEx(T.HDC(hdc), x, y, T.HICON(hicon), cx, cy, 0, None, T.DI_NORMAL)
```

**`win32/window.py` 修改要点**
```python
def register(self) -> None:
    ...
    wnd_class.style = T.CS_DBLCLKS               # 新增：启用 WM_LBUTTONDBLCLK
    wnd_class.hCursor = W.load_arrow_cursor()    # 修复 RC-1：注册类光标 IDC_ARROW
    ...

def set_timer(self, timer_id: int, ms: int) -> None:
    if self.hwnd:
        W.SetTimer(T.HWND(self.hwnd), T.UINT_PTR(timer_id), T.UINT(ms), None)
        self._timers.add(int(timer_id))          # 新增：跟踪已注册定时器

def kill_timer(self, timer_id: int) -> None:
    if self.hwnd:
        W.KillTimer(T.HWND(self.hwnd), T.UINT_PTR(timer_id))
    self._timers.discard(int(timer_id))

def on_message(self, msg: int, wparam: int, lparam: int) -> int:
    if msg == T.WM_SETCURSOR:
        W.set_arrow_cursor()                     # 修复 RC-1：显式重置，永不沿用 IDC_WAIT
        return 1                                 # TRUE，短路 DefWindowProc
    if msg == T.WM_MOUSEWHEEL:
        delta = (int(wparam) >> 16) & 0xFFFF
        if delta >= 0x8000:
            delta -= 0x10000
        pt = T.POINT(W.GET_X_LPARAM(lparam), W.GET_Y_LPARAM(lparam))
        W.ScreenToClient(T.HWND(self.hwnd), ctypes.byref(pt))
        self.on_mouse_wheel(delta, int(pt.x), int(pt.y))
        return 0
    if msg == T.WM_LBUTTONDBLCLK:
        self.on_lbutton_dblclk(W.GET_X_LPARAM(lparam), W.GET_Y_LPARAM(lparam))
        return 0
    ...
    if msg == T.WM_DESTROY:
        if not self._destroyed:
            self._destroyed = True
            for tid in tuple(self._timers):      # 修复 RC-3：无硬编码 1/2
                self.kill_timer(tid)
            self.on_destroy()
            _WINDOW_REGISTRY.pop(self.hwnd, None)
            W.PostQuitMessage(0)
        return 0
```

**`ui/icon_cache.py`**
```python
class IconCache:
    """有界 LRU 的 HICON 缓存，超限/清空/销毁时严格 DestroyIcon。"""
    def __init__(self, max_size: int = 256, provider=None) -> None: ...
    def get(self, item: CategoryItem) -> int | None: ...   # 命中移至队尾；未命中提取 + 淘汰
    def clear(self) -> None: ...                           # 释放全部 HICON 与通用回退图标
    def size(self) -> int: ...
```
- `provider` 默认 `lambda path, use_attr: W.get_file_icon(path, use_attr)`；`.lnk` 传 `use_attr=False`，失败回退 `_fallback()`（按扩展名 `SHGFI_USEFILEATTRIBUTES` 提取的通用文件图标，独立持有并随 `clear()` 释放）。
- 缓存键：`item.icon_key()` → `.lnk` 全路径，其余按扩展名；`_fallback_icon` 不计入 LRU 但计入总句柄数（≤ 257）。

**`ui/category_container.py`**
```python
class CategoryContainerView:
    def __init__(self, organizer: Organizer, icon_cache: IconCache) -> None: ...
    def open(self, category: str, layout: Layout) -> None:
        """设置分类、扫描目录、重置 scroll_row=0 / hover_index=None / selected_index=None。"""
    def close(self) -> None:
        """清空分类与列表状态；不销毁共享 IconCache（由 Panel.on_destroy 统一释放）。"""
    def refresh(self) -> None:
        """重新扫描当前分类；保持滚动位置并夹取到新上界；修正选中/悬停索引。"""
    def scan(self, directory: Path) -> list[CategoryItem]:
        """仅一级：按文件名升序(casefold)、跳过 hidden/system/desktop.ini/Thumbs.db/~$*。"""
    def hit_index(self, x: int, y: int, layout: Layout) -> int:
        """返回可见网格内命中的 items 下标，未命中返回 -1。"""
    def set_hover(self, x: int, y: int, layout: Layout) -> bool:
        """更新 hover_index，返回是否发生变化（用于决定局部重绘）。"""
    def set_selected(self, index: int) -> None: ...
    def on_wheel(self, delta: int, layout: Layout) -> bool:
        """WHEEL_DELTA=120 每格滚动 1 行(=4 项)，夹取 [0, max_scroll_row]，返回是否变化。"""
    def max_scroll_row(self, layout: Layout) -> int: ...
    def draw(self, hdc: int, layout: Layout, gdi: GdiResources) -> None:
        """绘制标题「分类 · N 项」、空态「暂无文件」、4×3 网格、悬停/选中态、右侧滚动指示条。"""
```

**`ui/layout.py` 扩展**
```python
class Layout:
    def __init__(self, dpi: int, expanded: bool, calendar_open: bool = False,
                 container_open: bool = False) -> None:
        self.calendar_open = bool(calendar_open and expanded and not container_open)
        self.container_open = bool(container_open and expanded and not calendar_open)
        # 兼容旧调用：Layout(96, True, True) 仍是日历态
    def window_size(self) -> tuple[int, int]:
        # 折叠 260×40；展开 260×240；calendar_open 或 container_open 时 +200
    def intersects(self, zone: str, paint_rect: tuple[int, int, int, int]) -> bool:
        # mapping 新增 "container": self.container_rect
```

**`ui/panel.py` 修改要点**
```python
class FloatingPanel(Win32Window):
    active_tag: str = ""                        # 默认不高亮任何分类、容器收起
    icon_cache: IconCache                       # max_size=256
    container_view: CategoryContainerView

    def toggle_category(self, category: str) -> None:
        """同分类且已展开→收起并取消高亮；其他/未展开→展开并互斥收起日历。"""
    def _apply_layout(self, calendar_open: bool, container_open: bool) -> None:
        """重建 Layout、夹取工作区、set_pos、invalidate（统一替代散落的夹取逻辑）。"""
    def on_mouse_wheel(self, delta: int, x: int, y: int) -> None: ...
    def on_lbutton_dblclk(self, x: int, y: int) -> None:
        """命中容器项 → W.shell_open(item.path)；容器保持展开。"""
    def on_message(self, msg: int, wparam: int, lparam: int) -> int:
        # activate_msg 唤醒：置顶显示 + 若容器展开则 container_view.refresh() + invalidate(container_rect)
```

---

## 4. 程序调用流程（Mermaid 时序图）

```mermaid
sequenceDiagram
    autonumber
    actor User as 用户
    participant W32 as Win32API / 消息循环
    participant Win as Win32Window
    participant Panel as FloatingPanel
    participant Lay as Layout
    participant View as CategoryContainerView
    participant Cache as IconCache
    participant GDI as GdiResources
    participant Org as Organizer

    Note over User,Org: ① 启动（仅 1 秒时钟，无自动整理定时器）
    User->>Panel: 启动 / 单实例唤醒
    Panel->>Win: register() style=CS_DBLCLKS, hCursor=IDC_ARROW
    Panel->>W32: SetTimer(CLOCK_TIMER_ID=1, 1000)
    Panel->>Lay: Layout(dpi, expanded, calendar_open=False, container_open=False)
    Panel->>Cache: IconCache(max_size=256)
    Panel->>View: CategoryContainerView(organizer, icon_cache)

    Note over User,Org: ② WM_SETCURSOR 光标契约（RC-1 闭环）
    User->>W32: 鼠标移入面板
    W32->>Win: WM_SETCURSOR
    Win->>W32: load_arrow_cursor() + SetCursor(IDC_ARROW)
    Win-->>W32: return TRUE(1) 不调用 DefWindowProc

    Note over User,Org: ③ 点击分类标签展开容器（替代打开 Explorer）
    User->>W32: WM_LBUTTONUP 命中 TAG_IMAGE
    W32->>Panel: on_lbutton_up(x, y) → _dispatch_action
    Panel->>Panel: toggle_category("图片")
    alt 同分类且容器已展开
        Panel->>View: close()
        Panel->>Panel: active_tag = ""
        Panel->>Lay: Layout(dpi, expanded, calendar_open=False, container_open=False)
        Panel->>Panel: _apply_layout() 夹取工作区 → 240px
    else 首次展开或切换分类
        Panel->>Panel: active_tag = "图片"
        Panel->>Lay: Layout(dpi, expanded, calendar_open=False, container_open=True)
        Panel->>View: open("图片", layout) 重置 scroll_row=0, hover/selected=None
        View->>Org: 读取 category_root / "图片"
        View->>View: scan(directory) os.scandir 一级 + 过滤 + casefold 升序
        View-->>Panel: list~CategoryItem~
        Panel->>Panel: _apply_layout() 夹取工作区 → 440px
    end
    Panel->>W32: InvalidateRect(全客户区)

    Note over User,Org: ④ WM_PAINT 惰性取图标与绘制
    W32->>Panel: WM_PAINT(rcPaint)
    Panel->>Lay: intersects("container", rcPaint)
    Panel->>View: draw(hdc, layout, gdi)
    loop 仅可视 4×3 单元格
        View->>Cache: get(item)
        alt 缓存命中
            Cache-->>View: hicon（move_to_end）
        else 未命中
            Cache->>W32: SHGetFileInfoW(SHGFI_ICON|SHGFI_LARGEICON)
            W32-->>Cache: hicon（.lnk 不加 USEFILEATTRIBUTES）
            alt 提取失败
                Cache->>W32: 通用文件图标回退
            end
            Cache->>Cache: 超 256 则 popitem(last=False) + DestroyIcon
            Cache-->>View: hicon
        end
        View->>GDI: draw_icon(DrawIconEx 24×24) + draw_text_ellipsis(DT_END_ELLIPSIS)
    end
    View->>GDI: 绘制标题「图片 · N 项」/「暂无文件」/ 右侧细滚动指示条

    Note over User,Org: ⑤ 悬停、单击选中、双击打开单项
    User->>W32: WM_MOUSEMOVE
    W32->>Panel: on_mouse_move(x, y)
    Panel->>View: set_hover(x, y, layout)
    alt hover_index 变化
        Panel->>W32: InvalidateRect(container_rect) 仅容器区
    end
    User->>W32: WM_LBUTTONUP（单击）
    W32->>Panel: on_lbutton_up → View.hit_index → View.set_selected(index)
    Panel->>W32: InvalidateRect(container_rect)
    User->>W32: WM_LBUTTONDBLCLK（双击）
    W32->>Win: on_message → on_lbutton_dblclk(x, y)
    Win->>Panel: on_lbutton_dblclk(x, y)
    Panel->>View: hit_index(x, y, layout)
    alt 命中容器项
        Panel->>W32: shell_open(item.path) → ShellExecuteW(path, "open")
        Note right of Panel: 容器保持展开，仅打开该项（.lnk / 文件 / 文件夹按系统默认）
    end

    Note over User,Org: ⑥ 滚轮滚动（每格 1 行，边界不越界）
    User->>W32: WM_MOUSEWHEEL(delta)
    W32->>Win: on_message → ScreenToClient → on_mouse_wheel(delta, x, y)
    Win->>Panel: on_mouse_wheel(delta, x, y)
    Panel->>View: on_wheel(delta, layout)
    View->>View: scroll_row += -sign(delta) * WHEEL_STEP_ROWS，夹取 [0, max_scroll_row]
    alt 位置变化
        Panel->>W32: InvalidateRect(container_rect)
    end

    Note over User,Org: ⑦ 日历互斥与整理/还原后刷新
    User->>W32: WM_LBUTTONUP 命中 DATE_ROW
    W32->>Panel: toggle_calendar()
    Panel->>View: close() 取消容器与 active_tag
    Panel->>Lay: Layout(dpi, expanded, calendar_open=True, container_open=False) → 440px
    Panel->>Panel: _apply_layout() 夹取工作区
    User->>W32: WM_LBUTTONUP 命中 ORGANIZE / RESTORE
    W32->>Panel: _handle_organize_or_restore(target)
    Panel->>Org: organize() / restore()（手动触发 SHChangeNotify）
    Org-->>Panel: OrganizeResult
    Panel->>Panel: show_notice(...)
    opt 容器处于展开态
        Panel->>View: refresh() → scan 当前分类目录
        View-->>Panel: 新 items，滚动夹取到新上界
        Panel->>W32: InvalidateRect(container_rect + action_row_rect + notice_rect)
    end

    Note over User,Org: ⑧ 单实例唤醒刷新与退出资源释放
    W32->>Panel: activate_msg
    Panel->>W32: set_window_topmost + show()
    opt 容器处于展开态
        Panel->>View: refresh()（低开销、无定时器）
    end
    User->>W32: WM_LBUTTONUP 命中 CLOSE → WM_DESTROY
    W32->>Win: WM_DESTROY
    Win->>Win: 遍历 _timers 全部 KillTimer（仅 CLOCK_TIMER_ID=1）
    Win->>Panel: on_destroy()
    Panel->>View: close()
    Panel->>Cache: clear() → DestroyIcon 全量释放
    Panel->>GDI: close() → DeleteObject 全量释放
    Panel->>Panel: save_position()（不再写 auto_organize）
```

---

## 5. 待明确事项与默认决策

| # | 事项 | 默认决策（无进一步指示即执行） |
| --- | --- | --- |
| Q1 | PRD 中「每格滚轮滚动 1 行（3 项）」与「4 列 × 3 行可见」存在数值歧义：4 列网格下 1 行 = 4 项 | **按 1 行 = 4 项滚动**（与 4 列网格严格对齐、滚动始终行对齐，不出现半行错位）；常量 `WHEEL_STEP_ROWS = 1` 集中定义，若产品坚持 3 项则仅需改常量与去行对齐逻辑。已在 `docs/PRD_INCREMENTAL_v2.md` §7 #6 默认建议「1 行（3 项）」处标注该口径差异 |
| Q2 | `.lnk` 显示名来源 | 取 `.lnk` **文件名去掉 `.lnk` 后缀**（即快捷方式名），不解析目标路径；既符合「显示快捷方式名而非目标路径」，又避免每个 `.lnk` 做一次 COM/IShellLink 解析导致 UI 阻塞 |
| Q3 | `.lnk` 目标失效时图标 | `SHGetFileInfoW` 不加 `SHGFI_USEFILEATTRIBUTES` 返回 `None` 时，回退通用文件图标（按扩展名缓存），不弹错误、不阻塞；如需 `.lnk` 自身图标可在后续版本加二级回退 |
| Q4 | 容器宽度与高度 | 保持 260px 宽、下方追加 200px 高（总 440px，96 DPI）；与日历互斥，位置记忆沿用绝对物理像素并夹取工作区（PRD §7 #1/#2 默认建议） |
| Q5 | 启动默认分类高亮与容器状态 | 默认 `active_tag = ""`、容器收起、窗口 240px（PRD §7 #3 默认建议） |
| Q6 | 忙光标是否先现场诊断 | 不单独诊断；按主理人核实的 RC-1/RC-2 组合修复，并以验收标准 10/11 实测闭环（PRD §7 #7 默认建议） |
| Q7 | 容器项点击选中态在列表刷新后是否保留 | `refresh()` 尽量保留 `scroll_row` 并夹取到新上界；按路径匹配选中项若仍存在则保留选中，否则清空选中；`open()`（切换分类/首次展开）始终重置滚动与选中 |
| Q8 | 多显示器 / 工作区变化 | 沿用 v1：`Win32API.get_work_area()` 取主显示器工作区，`_apply_layout()` 统一夹取 `(x, y)` 至 `[left, right-width] × [top, bottom-height]`，不遮挡任务栏 |

---

# Part B：任务分解

## 6. 依赖包列表

```
# src/desktop_organizer_lite/requirements.txt
# 无第三方依赖：仅使用 Python 3.13 标准库
# 新增容器模块使用：ctypes / collections(OrderedDict) / dataclasses / os / pathlib / typing
```

- 运行时裁剪清单（v1 §6.2）**不变**：`collections/`、`ctypes/`、`pathlib.py` 等已在白名单中，`IconCache` 不引入任何新的标准库闭包。
- 构建期工具不变：Inno Setup 6.7.3（`ISCC.exe`）、Python 3.13.14、`tools/build_runtime.py`、`tools/build_installer.py`。

---

## 7. 有序任务列表（按依赖顺序，共 5 个任务）

### T01：基础设施与 Win32 底座升级（版本、光标契约、消息分发、自动整理清理）
- **优先级**：P0
- **依赖**：无
- **源文件**：
  - `src/desktop_organizer_lite/__init__.py`
  - `src/desktop_organizer_lite/config.py`
  - `src/desktop_organizer_lite/core/settings.py`
  - `src/desktop_organizer_lite/core/organizer.py`
  - `src/desktop_organizer_lite/win32/types.py`
  - `src/desktop_organizer_lite/win32/api.py`
  - `src/desktop_organizer_lite/win32/window.py`
  - `tests/test_manifest.py`
  - `tests/test_organizer.py`
- **实现要点**：`APP_VERSION="1.1.0"`；删除 `AUTO_TIMER_ID`/`AUTO_SCAN_INTERVAL_MS`/`auto_organize`/`scan_and_organize_new`；`SettingsStore.load()` 忽略旧键、不输出；`Win32Window` 设 `CS_DBLCLKS`、`hCursor=IDC_ARROW`、`WM_SETCURSOR` 返回 TRUE、分发 `WM_MOUSEWHEEL`/`WM_LBUTTONDBLCLK`、`_timers` 跟踪并统一注销；新增 `SHFILEINFOW`、`SHGetFileInfoW`、`LoadCursorW`、`SetCursor`、`DrawIconEx`、`DrawTextW`、`DestroyIcon`、`ScreenToClient` 绑定与 `Win32API` 高层封装。
- **验收标准**：`python tests/run_tests.py` 全通过；源码 `src/` 与 `tests/` 静态扫描零命中 `AUTO_TIMER_ID|AUTO_SCAN_INTERVAL_MS|auto_organize|AUTO_TOGGLE|scan_and_organize_new`；预置 `{"auto_organize": true}` 的 `settings.json` 启动不报错且保存后该键消失；`LoadCursorW(None, c_void_p(32512))` 与 `WM_SETCURSOR` 返回 1 可验证；`WM_DESTROY` 无硬编码 kill_timer(1/2)。
- **测试文件**：`tests/test_manifest.py`、`tests/test_organizer.py`（修改）；`tests/test_cursor_contract.py` 的底座部分（T04 完善）。

### T02：布局与 GDI 绘制能力扩展
- **优先级**：P0
- **依赖**：T01
- **源文件**：
  - `src/desktop_organizer_lite/ui/layout.py`
  - `src/desktop_organizer_lite/ui/theme.py`
  - `src/desktop_organizer_lite/win32/gdi.py`
  - `tests/test_layout.py`
- **实现要点**：`BOTTOM_PANEL_HEIGHT=200`；`Layout` 增加 `container_open` 且与 `calendar_open` 互斥；`window_size()` 240/440/40；`HitTarget` 删除 `AUTO_TOGGLE`；功能行 26px 两等分（`organize_rect` + `calc_rect`），`notice_rect` 移至 y=180；新增 `container_rect` 与 `intersects("container")`；`GdiResources` 新增 `draw_text_ellipsis`（`DT_END_ELLIPSIS`）与 `draw_icon`（`DrawIconEx`）；`theme.py` 新增 `SCROLLBAR_COLOR`、`EMPTY_HINT_COLOR`。
- **验收标准**：96/144/192 DPI 下 240/440/40 换算正确（200% 下 480/880/80）；`calendar_open` 与 `container_open` 不可同时为真；所有 `hit_boxes` 不越界；无 `AUTO_TOGGLE`；`intersects("container", (0,240,260,440))` 为真而折叠态为假。
- **测试文件**：`tests/test_layout.py`（更新 + 新增互斥、两等分、容器裁剪与 150% DPI 用例）。

### T03：分类内嵌容器模型、图标 LRU 缓存与网格视图
- **优先级**：P0
- **依赖**：T01、T02
- **源文件**：
  - `src/desktop_organizer_lite/ui/icon_cache.py`（新增）
  - `src/desktop_organizer_lite/ui/category_container.py`（新增）
  - `tests/test_category_container.py`（新增）
- **实现要点**：`CategoryItem` / `IconCache(max_size=256)` / `CategoryContainerView`；按扩展名或 `.lnk` 全路径缓存，淘汰/`clear()` 调 `DestroyIcon`，通用图标回退；`scan()` 一级目录、casefold 升序、跳过隐藏/系统/`desktop.ini`/`Thumbs.db`/`~$*`；滚动每格 1 行、夹取 `[0, max_scroll_row]`；标题「分类 · N 项」、空态「暂无文件」、悬停 `CARD_HOVER`、选中 `ACCENT_BG` + `ACCENT` 细边框、4px 细滚动指示条；图标仅对可视格惰性获取。
- **验收标准**：100 项扫描 < 200ms；LRU 超过 256 时精确淘汰最久未用并逐项 `DestroyIcon`；`.lnk` 使用全路径键且不加 `SHGFI_USEFILEATTRIBUTES`；滚动到顶/底不越界、指示条位置与内容一致；空分类显示「暂无文件」。
- **测试文件**：`tests/test_category_container.py`（fake provider 验证缓存淘汰与图标提取参数、临时目录验证扫描与排序、滚动与命中盒几何）。

### T04：悬浮面板集成、互斥与刷新闭环
- **优先级**：P0
- **依赖**：T01、T02、T03
- **源文件**：
  - `src/desktop_organizer_lite/ui/panel.py`
  - `tests/test_panel_interaction.py`（新增）
  - `tests/test_cursor_contract.py`（新增）
- **实现要点**：`FloatingPanel` 装配 `IconCache` 与 `CategoryContainerView`；`open_category()` → `toggle_category()`（同标签收起、切换重置、互斥收起日历）；`_apply_layout()` 统一夹取工作区；`on_mouse_wheel` / `on_lbutton_dblclk` / `on_mouse_move` 悬停；`on_paint` 增加 `"container"` 区；整理/还原后与单实例唤醒按需 `refresh()`；删除 `auto_on` 与自动整理定时器分支；`on_destroy()` 释放 `IconCache` 后再释放 `GdiResources`。
- **验收标准**：点击 6 个分类标签各 2 次新增 Explorer 窗口 = 0；展开/收起高度 240↔440（96 DPI）；双击分类标签本身无动作，双击容器项按系统默认打开且容器保持展开；日历与容器互斥；整理/还原后展开态列表与磁盘一致；光标契约测试通过且无等待光标。
- **测试文件**：`tests/test_panel_interaction.py`、`tests/test_cursor_contract.py`。

### T05：文档同步、安装包重建与端到端验收
- **优先级**：P0
- **依赖**：T01、T02、T03、T04
- **源文件**：
  - `installer/DesktopAssistantLite.iss`
  - `docs/ARCHITECTURE.md`
  - `docs/system_design.md`
  - `docs/class-diagram.mermaid`
  - `docs/sequence-diagram.mermaid`
  - `docs/PRD.md`
  - `README-移动盘使用说明.md`
  - `tests/test_e2e_smoke.py`
- **实现要点**：`#define MyAppVersion "1.1.0"`；`重新构建安装包.bat` 同步 `src/` → `build/app/` 并以 `ISCC.exe` 编译产出 `build/output/先净桌面助手_Setup.exe`（静默安装 `OutputBaseFilename` 等不变）；文档删除自动整理口径、补充分类容器与光标契约；`test_e2e_smoke.py` 增加自动整理符号禁令与版本一致性静态扫描。
- **验收标准**：安装包版本 1.1.0、安装程序名不变、静默安装行为不变、盘符无关（`%~dp0`）；真机 50 次分类切换 GDI/User 净增长 ≤10、常驻内存 <40MB、100 项内切换 <200ms、空闲 CPU≈0、启动 <2s；连续 3 轮整理↔还原 + 20 次分类切换后光标为 `IDC_ARROW`；日历/农历/计算器/整理还原/拖拽位置记忆/离线零联网全回归通过。
- **测试文件**：`tests/test_e2e_smoke.py` + 真机实测清单（PRD §5 全部 14 项）。

### 7.1 任务依赖图

```mermaid
graph LR
    T01["T01 基础设施与 Win32 底座<br/>版本/光标/消息/清理自动整理"] --> T02["T02 布局与 GDI 绘制扩展"]
    T01 --> T03["T03 分类容器模型与图标 LRU 缓存"]
    T02 --> T03
    T01 --> T04["T04 面板集成与刷新闭环"]
    T02 --> T04
    T03 --> T04
    T01 --> T05["T05 文档同步与安装包重建"]
    T02 --> T05
    T03 --> T05
    T04 --> T05
```

---

## 8. 共享知识（跨文件约定）

| 主题 | 约定 |
| --- | --- |
| **图标缓存键策略** | `CategoryItem.icon_key()`：`.lnk` → 完整路径 `casefold()`（避免不同目录同名快捷方式共用错误图标）；非 `.lnk` → 小写扩展名（含无扩展名 `"<none>"`）。`IconCache` 容量 256（LRU `OrderedDict`），通用回退图标单独持有，总 `HICON` ≤ 257 |
| **GDI / HICON 生命周期** | `SHGetFileInfoW(SHGFI_ICON)` 返回的 `HICON` 归调用方所有，必须 `DestroyIcon`；淘汰、`clear()`、`WM_DESTROY` 全部释放且清空字典；`GdiResources` 的画刷/字体/画笔统一 `DeleteObject`；`SetWindowRgn` 接管的新区域不由本方释放（先删旧区域）；`SelectObject` 后必须恢复原对象；`BeginPaint/EndPaint` 严格成对 |
| **光标契约** | `WNDCLASSW.hCursor = LoadCursorW(0, IDC_ARROW)`（系统共享，禁止 `DestroyCursor`）；`WM_SETCURSOR` 显式 `SetCursor(IDC_ARROW)` 并返回 `TRUE(1)`，短路 `DefWindowProc`；**全局禁止调用 `SetCursor(IDC_WAIT)`**；禁止 60s 文件扫描定时器；图标仅对可视格惰性获取并缓存，避免 UI 线程长时间阻塞 |
| **DPI 缩放** | Per-Monitor Aware V2（回退 `SetProcessDPIAware`）；逻辑尺寸按 96 DPI 定义，物理像素 `round(px * dpi / 96)`；字体高度 `-MulDiv(px, dpi, 96)`；`WM_DPICHANGED` 时重建 `Layout` 与 `GdiResources` 并夹取工作区；容器单元格/图标/滚动条均随 `layout.scale` 缩放 |
| **命中盒与裁剪** | 按钮命中优先于拖拽区；容器项命中由 `CategoryContainerView.hit_index()` 在 `layout.container_rect` 内按物理像素计算，越界返回 -1；`WM_PAINT` 用 `ps.rcPaint` 与 `Layout.intersects(zone, ...)` 求交，每秒时钟仅重绘 `time_rect`；悬停/选中变化仅 `InvalidateRect(container_rect)` |
| **窗口高度与位置夹取** | 展开 240、下方面板区（日历或容器互斥）200 → 440；折叠 40 且不下展开；任何高度变化统一走 `FloatingPanel._apply_layout()`，按 `Win32API.get_work_area()` 夹取 `(x, y)`，不遮挡任务栏；拖拽结束写 `settings.json` |
| **旧配置兼容** | `Settings` 不再定义 `auto_organize`；`SettingsStore.load()` 忽略旧文件中的该键（不报错、不读取）；`save()` payload 只含 `pos_x/pos_y/expanded/always_on_top`，旧字段在下次保存后自动消失；`manifest.json` schema_version 保持 1 不变 |
| **无后台定时器** | 全程序仅保留 `CLOCK_TIMER_ID=1`（1000ms，仅更新 `time_text` / 跨天 `date_text` / 提示过期）；`Win32Window._timers` 跟踪全部定时器并在 `WM_DESTROY` 遍历注销；**严禁**目录轮询定时器、忙轮询线程、`time.sleep` 循环 |
| **分类列表刷新时机** | ① 展开/切换分类 `open()`；② 手动「桌面整理」「还原桌面」后且容器展开 `refresh()`；③ 单实例唤醒且容器展开 `refresh()`。除此之外不主动扫描目录 |
| **排除策略继承** | 容器扫描沿用 `Classifier` 排除口径：`desktop.ini`、`Thumbs.db`、`~$*`、隐藏/系统属性项（`FILE_ATTRIBUTE_HIDDEN \| SYSTEM`）；不展示分类总目录之外的上级目录 |
| **严格不变红线** | 软件名「先净桌面助手」；时间/公历/星期/农历 1900–2100；系统计算器唯一快捷入口（`calc.exe`，禁止内置）；6 类分类规则与排除项；一键整理/还原（幂等、不覆盖、冲突加后缀）；拖拽与位置记忆；折叠/关闭；完全离线零联网（禁止 `socket`/`urllib`/`http`/`wininet` 等）；内存 <40MB、启动 <2s；盘符无关 `%~dp0`；安装包名 `先净桌面助手_Setup.exe` 与静默安装；严禁护眼/待办/搜索/二维码/广告/登录/Explorer 注入 |

---

## 9. 关键风险与缓解

| # | 风险 | 影响 | 缓解措施 |
| --- | --- | --- | --- |
| R1 | **图标提取失败或阻塞**（`.lnk` 目标位于离线网络路径 / Shell 扩展卡住） | 界面卡顿、`WM_SETCURSOR` 延迟、验收 10 失败 | `.lnk` 缓存键为完整路径，每个路径最多尝试一次；仅对可视 4×3 格惰性取图标；失败立即回退缓存的通用图标并记住失败结果（缓存 `None` 或用回退 `HICON` 占位），不重复调用 `SHGetFileInfoW`；不在 UI 线程做目录递归或网络探测 |
| R2 | **`.lnk` 目标失效 / 图标错误** | 显示空白或错误程序图标 | `.lnk` 不加 `SHGFI_USEFILEATTRIBUTES` 以交由 Shell 解析目标；返回 `None` 时回退通用文件图标；`SHGetFileInfoW` 失败不抛异常、不弹窗；仅写 `app.log` 错误码 |
| R3 | **大量文件滚动性能与内存** | 100 项以上滚动掉帧、内存 >40MB | 只保存 `CategoryItem` 轻量元数据（不缓存文件路径字符串以外的对象）；仅绘制可视 12 格，滚轮直接改 `scroll_row` 后局部重绘；无平滑动画；图标 LRU 上限 256 |
| R4 | **GDI / HICON 句柄泄漏**（50 次切换后净增长 >10） | 系统资源耗尽、验收 6 失败 | `IconCache` 淘汰与 `clear()` 逐项 `DestroyIcon`；`WM_DESTROY` 先 `View.close()` → `IconCache.clear()` → `GdiResources.close()`；通用回退图标单独释放；`SelectObject` 全部 `try/finally` 恢复；`tests/test_category_container.py` 用 fake provider 断言 `DestroyIcon` 次数与 `_lru` 长度 |
| R5 | **窗口高度超出屏幕 / 遮挡任务栏** | 440px（200% DPI 下 880px）在矮屏被截断 | 统一 `_apply_layout()` 按 `get_work_area()` 夹取 `x/y`；工作区高度不足时仍保证 `y <= bottom - height`；折叠态恒 40px 且不下展开；100%/150%/200% DPI 实测 |
| R6 | **与日历浮层互斥破坏 / 状态残留** | 日历与容器叠加到 640px、分类高亮残留 | `Layout` 构造内强制互斥归一化；`toggle_category()` 打开容器时置 `calendar_open=False`；`toggle_calendar()` 打开日历时 `active_tag=""` + `View.close()`；`active_tag` 仅当 `container_open` 为真时参与标签高亮 |
| R7 | **旧版 `settings.json` 兼容**（含 `auto_organize: true`） | 启动异常、或残留字段导致回归失败 | `Settings` 删除字段，`SettingsStore.load()` 不使用 `data.get("auto_organize")`，`save()` payload 硬编码 4 个键；`tests/test_manifest.py` 增加旧配置读写用例 |
| R8 | **双击不触发 / 单击重复触发拖拽** | 无法双击打开容器项 | `WNDCLASSW.style = CS_DBLCLKS`；`WM_LBUTTONDBLCLK` 独立分发且不走 `_dispatch_action`；容器区不在 `TITLE_BAR` 命中盒内，不会启动拖拽 |
| R9 | **安装包重建遗漏 / 盘符无关破坏** | 用户装到旧版 1.0.0，`%~dp0` 启动器失效 | `installer/DesktopAssistantLite.iss` 版本升 `1.1.0`，`重新构建安装包.bat` 先从 `src/` 同步至 `build/app/` 再编译；`tests/test_e2e_smoke.py` 校验 `APP_VERSION` 与安装脚本版本一致、静态扫描无盘符硬编码；安装/静默行为与 `AppId` 保持不变以确保原地升级 |
| R10 | **`SHChangeNotify` 仍致 Explorer 忙光标** | 手动整理后短暂忙光标超 500ms | 删除 60s 周期通知（主因），仅手动整理/还原各调用一次 `_notify()`；全过程不使用等待光标；`WM_SETCURSOR` 持续强制箭头，验收 11 连续 3 轮整理↔还原实测闭环 |

---

## 10. 交付索引

| 交付物 | 路径 |
| --- | --- |
| 本增量架构设计（主交付） | `docs/ARCHITECTURE_INCREMENTAL_v2.md` |
| v2 类图（独立提取） | `docs/class-diagram.mermaid` |
| v2 时序图（独立提取） | `docs/sequence-diagram.mermaid` |
| 上游增量 PRD | `docs/PRD_INCREMENTAL_v2.md` |
| v1 基线架构（保留至 T05 同步） | `docs/ARCHITECTURE.md`、`docs/system_design.md` |
