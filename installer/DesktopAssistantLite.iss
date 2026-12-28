#define MyAppName "先净桌面助手"
#define MyAppVersion "1.5.3"
#define MyAppExeName "XianJingDesk.exe"

[Setup]
AppId={{8F3C5E62-9A14-4D7B-B2E0-6C1A9F4D83B7}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=DesktopAssistantLite
DefaultDirName={localappdata}\Programs\XianJingDesktopAssistant
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\build\output
OutputBaseFilename=先净桌面助手_Setup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\icon.ico
; 与程序内单实例互斥体同名：卸载时自动提示先关闭正在运行的助手
AppMutex=Local\DesktopOrganizerLite_SingleInstance
; 卸载前让系统尝试关闭占用文件的程序，减少「文件正在使用」提示
CloseApplications=yes
RestartApplications=no
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
; Unicode True — Inno Setup 6 默认启用 Unicode（Unicode True 在 IS6 中已移除该指令）
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "在桌面创建「先净桌面助手」快捷方式"; GroupDescription: "其他任务："
Name: "startupicon"; Description: "开机时自动启动"; GroupDescription: "其他任务："; Flags: unchecked

[Files]
Source: "..\build\runtime\*"; DestDir: "{app}\runtime"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\build\app\*"; DestDir: "{app}\app"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "icon.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autodesktop}\先净桌面助手.lnk"; Filename: "{app}\runtime\{#MyAppExeName}"; Parameters: "-S -E ""{app}\app\desktop_organizer_lite\main.py"""; IconFilename: "{app}\icon.ico"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "先净桌面助手"; ValueData: """{app}\runtime\{#MyAppExeName}"" -S -E ""{app}\app\desktop_organizer_lite\main.py"""; Tasks: startupicon

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
