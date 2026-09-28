@echo off
chcp 65001 >nul
title 智能文案工作台 - 启动器
cd /d "%~dp0"

echo.
echo   ========================================
echo     ✨ 智能文案工作台
echo     全场景智能产品文案创作工作流 v2.4.0
echo   ========================================
echo.

REM 查找 Python 环境
set "PYTHON_CMD="
py -3 --version >nul 2>&1
if %errorlevel% equ 0 (
    set "PYTHON_CMD=py -3"
    goto :found
)
python --version >nul 2>&1
if %errorlevel% equ 0 (
    set "PYTHON_CMD=python"
    goto :found
)
if exist "C:\Python310\python.exe" set "PYTHON_CMD=C:\Python310\python.exe"
if exist "C:\Python311\python.exe" set "PYTHON_CMD=C:\Python311\python.exe"
if exist "C:\Python312\python.exe" set "PYTHON_CMD=C:\Python312\python.exe"

if "%PYTHON_CMD%"=="" (
    echo   ❌ 未找到 Python，请安装 Python 3.10+ 并加入 PATH
    pause
    exit /b 1
)

:found
echo   正在启动 GUI 启动器...
echo.

start "" /B %PYTHON_CMD% "%~dp0gui_launcher.py"
