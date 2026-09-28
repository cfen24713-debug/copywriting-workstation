@echo off
chcp 65001 >nul
title 智能文案工作台 - 打包构建
cd /d "%~dp0"

echo.
echo   ========================================
echo     智能文案工作台 - Windows 桌面应用打包
echo     版本: 2.4.0
echo   ========================================
echo.

REM ========== 第1步：查找 Python 环境 ==========
echo   [1/5] 检查 Python 环境...
set "PYTHON_CMD="

REM 优先使用 py launcher（Python 官方安装器自带）
py -3 --version >nul 2>&1
if %errorlevel% equ 0 (
    set "PYTHON_CMD=py -3"
    goto :python_found
)

REM 其次尝试 PATH 中的 python
python --version >nul 2>&1
if %errorlevel% equ 0 (
    set "PYTHON_CMD=python"
    goto :python_found
)

REM 最后尝试常见安装路径
if exist "C:\Python310\python.exe" (
    set "PYTHON_CMD=C:\Python310\python.exe"
    goto :python_found
)
if exist "C:\Python311\python.exe" (
    set "PYTHON_CMD=C:\Python311\python.exe"
    goto :python_found
)
if exist "C:\Python312\python.exe" (
    set "PYTHON_CMD=C:\Python312\python.exe"
    goto :python_found
)
if exist "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" (
    set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
    goto :python_found
)
if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    goto :python_found
)
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    set "PYTHON_CMD=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    goto :python_found
)

echo   ❌ 未找到 Python，请安装 Python 3.10+ 并加入 PATH
echo      下载地址: https://www.python.org/downloads/
pause
exit /b 1

:python_found
for /f "tokens=*" %%v in ('%PYTHON_CMD% --version 2^>^&1') do set "PY_VER=%%v"
echo   ✅ 找到 %PY_VER% (%PYTHON_CMD%)

REM ========== 第2步：检查依赖 ==========
echo.
echo   [2/5] 检查并安装依赖...
%PYTHON_CMD% -m pip install -r requirements.txt -q
%PYTHON_CMD% -m pip install pyinstaller pywebview Pillow -q
echo   ✅ 依赖安装完成

REM ========== 第3步：清理旧构建 ==========
echo.
echo   [3/5] 清理旧构建文件...
if exist "dist" rmdir /s /q "dist"
if exist "build" rmdir /s /q "build"
echo   ✅ 清理完成

REM ========== 第4步：PyInstaller 打包 ==========
echo.
echo   [4/5] 开始 PyInstaller 打包（这可能需要几分钟）...
echo.
%PYTHON_CMD% -m PyInstaller copywriting_desktop.spec --noconfirm --clean
if %errorlevel% neq 0 (
    echo.
    echo   ❌ 打包失败！请检查上方错误信息。
    echo.
    echo   常见问题：
    echo   1. 缺少模块：pip install 模块名
    echo   2. 路径问题：确保在项目根目录运行此脚本
    echo   3. 杀毒软件拦截：暂时关闭杀毒软件重试
    pause
    exit /b 1
)
echo.
echo   ✅ 打包完成！

REM ========== 第5步：验证输出 ==========
echo.
echo   [5/5] 验证打包结果...
if exist "dist\智能文案工作台\智能文案工作台.exe" (
    echo   ✅ 可执行文件生成成功！
    echo.
    for %%A in ("dist\智能文案工作台\智能文案工作台.exe") do (
        echo   文件大小: %%~zA 字节
    )
) else (
    echo   ❌ 未找到生成的可执行文件！
    pause
    exit /b 1
)

echo.
echo   ========================================
echo     🎉 打包成功！
echo   ========================================
echo.
echo   输出目录: dist\智能文案工作台\
echo   可执行文件: dist\智能文案工作台\智能文案工作台.exe
echo.
echo   下一步操作:
echo   1. 直接运行: 双击 dist\智能文案工作台\智能文案工作台.exe
echo   2. 制作安装程序: 用 Inno Setup 编译 desktop\setup.iss
echo   3. 分发: 将 dist\智能文案工作台\ 文件夹压缩后分发
echo.

REM 可选：自动打开输出目录
explorer "dist\智能文案工作台"

pause
