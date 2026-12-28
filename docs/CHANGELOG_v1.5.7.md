# v1.5.7 更新说明

## 新增：手动检查更新 + 一键自动升级

设置页新增「检查更新」按钮，**只有用户点它才联网**，程序不会在后台自动查询。

- 点击后读取 GitHub 最新 Release（`xianjing298/Desktop-Assistant`），与本机 `APP_VERSION` 比对；
- 没有新版本 → 底部提示「已是最新版本 v1.5.7」；
- 有新版本 → 按钮变为「正在下载安装包 xx%」，下载完成后写一个临时升级脚本，静默安装新版本并自动重新启动程序；
- 网络不可用 / 下载失败 / 免安装（U 盘）运行时都有明确提示，不会卡住界面。

## 实现要点

- 新增 `win32/winhttp.py`：用系统 WinHTTP（`winhttp.dll`）做 HTTPS 请求与流式下载，不依赖 `ssl`/`urllib`，裁剪运行时也能用；
- 新增 `core/update.py`：版本比较、Release 资产挑选、下载地址白名单（只允许 `https` + GitHub 资产域）、`.part` 中转落盘、升级脚本生成与拉起；
- 网络能力**只允许**出现在这两个模块里，`tests/test_e2e_smoke.py` 把原来的「零网络」红线改成「网络符号收口」并加了解析测试；
- 设置页布局：版本号旁仍是 `v1.5.7`，「检查更新」放在「卸载本软件」下方，提示文字下移；设置态窗口高度黄金值 582 → 614；
- 全部文案补齐中 / 英 / 法 / 日四种语言。

## 测试

- 新增 `tests/test_update.py`（17 项）：版本解析与比较、资产挑选、Release 摘要、网络异常、下载地址校验、原子落盘、升级脚本内容；
- 新增 `tests/test_update_panel.py`（13 项）：按钮命中、点击分发、状态机（检查中/最新/失败/下载/安装/免安装）、进度钳制；
- 全套 278 项测试通过；构建自检清单补入 `core.update`、`win32.winhttp`、`win32.keyhook`、`win32.shell_menu`、`win32.dragsource`、`win32.dragdrop`、`win32.inputbox`、`ui.context_menu`、`ui.icon_cache`、`ui.category_container` 等模块。
