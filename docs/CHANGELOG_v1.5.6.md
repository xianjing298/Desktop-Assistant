# v1.5.6 — 容器内可删除、右键接上系统菜单

## 1. 卡片里的图标现在可以删

| 入口 | 行为 |
| --- | --- |
| 右键图标 →「删除（移到回收站）」 | 调 `SHFileOperationW + FOF_ALLOWUNDO` 移进回收站，可恢复 |
| 选中图标 → 按键盘 `Delete` | 同上 |

配套：
- 删除后立刻刷新卡片，并从 `manifest.json` 里移除该条映射，避免「还原桌面」去还原一个不存在的文件；
- 删掉最后一项时清单直接清空（`organized=false`），状态行回到未整理；
- 删除失败（文件被占用等）不静默：界面提示「删除失败，文件可能被占用」，并把原因写进 `app.log` 的 `FAIL delete-item` 行。

**为什么需要全局键盘钩子**：面板是 `WS_EX_NOACTIVATE` 工具窗，永远拿不到键盘焦点，`WM_KEYDOWN` 不会送到它这里。因此新增 `win32/keyhook.py` 装一个 `WH_KEYBOARD_LL` 低级钩子，钩子里只做三件事——判断是不是 `VK_DELETE`、判断指针是否落在面板内且有选中项、`PostMessage` 给面板；真正的删除在面板消息循环里执行，避免钩子超时被系统摘掉。

## 2. 右键菜单不再是「只有一个发送回桌面」

对卡片里的图标右键，现在是四项：

1. **打开** —— `ShellExecute` 用默认程序打开；
2. **发送回桌面** —— 原来的逻辑，移回桌面并清映射；
3. **删除（移到回收站）** —— 见上；
4. **更多操作（系统菜单）…** —— 弹 Windows 原生右键菜单（打开方式、复制、属性、压缩、杀毒扫描等全部由 shell 提供）。

原生菜单走 `win32/shell_menu.py`：`SHParseDisplayName` → 父 `IShellFolder::GetUIObjectOf(IID_IContextMenu)` → `QueryContextMenu` → `TrackPopupMenuEx(TPM_RETURNCMD)` → `InvokeCommand(MAKEINTRESOURCE(cmd-1))`。

面板不是前台窗口，`TrackPopupMenuEx` 在非前台窗口上弹出会「点别处不消失」，所以菜单宿主是一个临时的 1×1 可激活置顶小窗（`SetForegroundWindow` 后弹菜单，用完立刻销毁）。菜单命令执行完会重新扫描卡片；如果命令把文件改名/移走/删掉了，相应映射记录一并清理。

## 3. 文案

新增 `menu_open` / `menu_delete` / `menu_shell` / `deleted_one` / `delete_failed`，中英法日四种语言齐全。

## 4. 测试

新增 `tests/test_item_delete.py`（15 项）：`delete_paths` 只删指定项且同步清单、最后一项清空清单、缺失文件记失败、四种菜单项顺序与行为、原生菜单执行后重同步、Delete 键的投递与不投递条件、钩子安装/卸载与只响应按下、文案四语言齐全。

合计 **247 项**全部通过（原 232 + 新 15）。
