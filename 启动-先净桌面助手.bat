@echo off
chcp 936 >nul
setlocal EnableExtensions

set "ROOT=%~dp0"
set "RUNTIME_EXE=%ROOT%build\runtime\XianJingDesk.exe"
set "RUNTIME_APP=%ROOT%build\app\desktop_organizer_lite\main.py"
set "SOURCE_APP=%ROOT%src\desktop_organizer_lite\main.py"

if exist "%RUNTIME_EXE%" if exist "%RUNTIME_APP%" goto :use_runtime

echo [提示] 未找到内置裁剪运行时，尝试回退到系统 Python...
set "PYTHON_EXE="
for /f "delims=" %%I in ('where python.exe 2^>nul') do if not defined PYTHON_EXE set "PYTHON_EXE=%%~fI"
if not defined PYTHON_EXE (
    echo [错误] 未在 PATH 中找到 python.exe。
    echo 请先运行「重新构建安装包.bat」生成内置运行时，或安装 Python 3.13 并加入 PATH。
    exit /b 1
)
if not exist "%SOURCE_APP%" (
    echo [错误] 缺少应用入口文件：%SOURCE_APP%
    exit /b 1
)
echo 使用系统 Python 启动：%PYTHON_EXE%
"%PYTHON_EXE%" "%SOURCE_APP%"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo [错误] 应用异常退出，退出码：%RC%
exit /b %RC%

:use_runtime
echo 使用内置裁剪运行时启动「先净桌面助手」...
"%RUNTIME_EXE%" -S -E "%RUNTIME_APP%"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo [错误] 应用异常退出，退出码：%RC%
exit /b %RC%
