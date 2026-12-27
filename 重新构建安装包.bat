@echo off
chcp 936 >nul
setlocal EnableExtensions

set "ROOT=%~dp0"
set "SRC_ARG="
set "ISCC_ARG="

:parse_args
if "%~1"=="" goto :args_done
set "ARG=%~1"
if /i "%ARG%"=="--source" goto :parse_source
if /i "%ARG%"=="--iscc" goto :parse_iscc
if /i "%ARG:~0,9%"=="--source=" goto :parse_source_eq
if /i "%ARG:~0,7%"=="--iscc=" goto :parse_iscc_eq
echo [警告] 忽略未知参数：%ARG%
shift
goto :parse_args

:parse_source
if "%~2"=="" (
    echo [错误] --source 缺少目录参数。
    exit /b 1
)
set "SRC_ARG=--source ""%~2"""
shift
shift
goto :parse_args

:parse_source_eq
set "SRC_ARG=--source ""%ARG:~9%"""
shift
goto :parse_args

:parse_iscc
if "%~2"=="" (
    echo [错误] --iscc 缺少路径参数。
    exit /b 1
)
set "ISCC_ARG=--iscc ""%~2"""
shift
shift
goto :parse_args

:parse_iscc_eq
set "ISCC_ARG=--iscc ""%ARG:~7%"""
shift
goto :parse_args

:args_done
set "PYTHON_EXE="
for /f "delims=" %%I in ('where python.exe 2^>nul') do if not defined PYTHON_EXE set "PYTHON_EXE=%%~fI"
if not defined PYTHON_EXE (
    echo [错误] 未在 PATH 中找到 python.exe，请先安装 Python 3.13 并加入 PATH。
    exit /b 1
)

echo 项目根目录：%ROOT%
echo [1/2] 裁剪 Python 3.13 运行时...
"%PYTHON_EXE%" "%ROOT%tools\build_runtime.py" %SRC_ARG%
if errorlevel 1 (
    echo [错误] 运行时构建失败，可用 --source 或 PYTHON_HOME 指定 Python 3.13 目录。
    exit /b 1
)

echo [2/2] 编译安装包...
"%PYTHON_EXE%" "%ROOT%tools\build_installer.py" %ISCC_ARG%
if errorlevel 1 (
    echo [错误] 安装包编译失败，可用 --iscc 或 ISCC_EXE 指定 ISCC.exe 路径。
    exit /b 1
)

echo 重建完成：%ROOT%build\output\先净桌面助手_Setup.exe
exit /b 0
