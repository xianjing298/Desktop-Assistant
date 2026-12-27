# 先净桌面助手（Desktop Assistant）

仿 360 桌面助手的轻量桌面整理工具。纯 Python 3.13 + ctypes 直调 Win32/GDI，不依赖第三方库；
悬浮面板本体 GDI 自绘，分层窗口（`UpdateLayeredWindow`）统一合成，无 Qt/Tk 界面框架。

## 功能

- **桌面整理 / 一键还原**：把桌面一级项目按扩展名归入「程序 / 图片 / 文档 / 压缩 / 目录 / 其它」，
  移动前不覆盖任何同名文件，占用或权限异常时跳过并记日志；还原按映射清单回到原处。
- **分类卡片可增删**：右键卡片名称可新建或删除分类；删除时自动把该卡片里的文件还原到桌面。
- **图标可拖入卡片**：支持从资源管理器把文件/快捷方式拖进指定分类卡片（OLE 拖放，移动语义）。
- **窗口右下角拖拽缩放**：宽度与内容区高度都可拉伸，尺寸持久化。
- **图标尺寸四档**：小 18 / 中 24 / 大 30 / 特大 38，256×256 jumbo 源图 + GDI+ 双三次重采样，无锯齿。
- **整理公共桌面（需管理员权限）**：设置里的开关，开启后连同 `C:\Users\Public\Desktop` 一起收纳；
  非管理员运行时自动跳过并提示。映射清单带 `origin` 字段，还原时分回各自桌面。
- **不抢焦点、不常驻置顶**：默认沉在普通窗口之下，点击面板才临时浮起，静置 8 秒后重新沉底。
- **系统卸载入口**：设置面板内「卸载本软件」，调用安装目录的 `unins000.exe`。

## 目录结构

```
src/desktop_organizer_lite/     应用源码
├── core/                       整理/分类/清单/设置/卸载等纯逻辑（可单元测试）
│   ├── classifier.py           扩展名与 .lnk 目标类型识别
│   ├── organizer.py            整理 / 还原 / 拖入归档
│   ├── manifest.py             映射清单（含 origin 来源标记）
│   ├── settings.py             位置、尺寸、图标尺寸、分类、公共桌面开关
│   ├── uninstall.py            卸载程序定位与启动
│   └── lunar.py, lunar_data.py 农历换算
├── ui/                         自绘界面
│   ├── panel.py                悬浮面板主窗口：绘制、命中、拖放、动作分发
│   ├── layout.py               布局与命中盒（DPI 感知）
│   ├── category_container.py   分类卡片网格与图标贴图
│   ├── icon_renderer.py        图标栅格化缓存
│   ├── context_menu.py         右键菜单（增删分类）
│   └── calendar_view.py        日历视图
└── win32/                      ctypes 封装的 Win32 / GDI / GDI+ / OLE 拖放
    ├── api.py, gdi.py, gdiplus.py, window.py, layered.py, dragdrop.py, types.py ...

tests/                          178 项 unittest（逻辑 + 布局 + 面板交互 + 拖放契约）
tools/                          构建脚本：裁剪 Python 运行时、调用 Inno Setup 出安装包
installer/                      Inno Setup 脚本与图标
docs/                           PRD、架构、时序、历次 CHANGELOG
```

## 本地运行

```bat
:: 需要 Python 3.13（64 位）
python src\desktop_organizer_lite\main.py
```

## 测试

```bat
python tests\run_tests.py
```

## 打包

```bat
python tools\build_runtime.py      :: 裁剪运行时到 build\runtime，并把源码复制到 build\app
python tools\build_installer.py    :: 调用 ISCC 生成 build\output\先净桌面助手_Setup.exe
```

需要本机安装 Inno Setup 6（脚本默认 `D:\InnoSetup6\ISCC.exe`，可在 `tools/build_installer.py` 改路径）。

## 运行期数据

- 设置：`%LOCALAPPDATA%\DesktopOrganizerLite\settings.json`
- 整理映射清单：`%LOCALAPPDATA%\DesktopOrganizerLite\manifest.json`
- 日志：`%LOCALAPPDATA%\DesktopOrganizerLite\app.log`（滚动保留）
- 分类根目录：`<桌面>\桌面整理\<分类>`

## 说明

- `build/`（裁剪后的 Python 运行时与安装包产物）与 `*.exe` 不入库，克隆后按「打包」一节重新构建即可。
- `.bat` 启动/构建脚本是 GBK 编码的中文命令行，仓库按原字节保留（`core.autocrlf=false`），
  在其他机器上改动时注意不要转成 UTF-8，否则 cmd 里会显示乱码。
- 项目可在 U 盘上直接开发：路径解析全部走 `SHGetKnownFolderPath`，与盘符无关；
  exFAT 盘上需执行一次 `git config --global --add safe.directory <项目路径>`。

## 授权

本作品保留所有权利（All rights reserved），详见 [LICENSE](LICENSE)。

未经作者书面许可，不得复制、修改、再分发或用于商业用途；Fork 副本仅限个人学习与评估。
