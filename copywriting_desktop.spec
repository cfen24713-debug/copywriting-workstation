# -*- mode: python ; coding: utf-8 -*-
"""
智能文案工作台 - PyInstaller 打包配置
用法: pyinstaller copywriting_desktop.spec
"""
import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None

# 项目根目录
ROOT_DIR = Path(SPECPATH)

# ==================== Analysis ====================
a = Analysis(
    [str(ROOT_DIR / 'desktop_main.py')],
    pathex=[str(ROOT_DIR)],
    binaries=[],
    datas=[
        # HTML模板
        (str(ROOT_DIR / 'templates'), 'templates'),
        # 静态文件
        (str(ROOT_DIR / 'static'), 'static'),
        # 模块代码
        (str(ROOT_DIR / 'modules'), 'modules'),
        # 路由模块
        (str(ROOT_DIR / 'routers'), 'routers'),
        # 提示词
        (str(ROOT_DIR / 'prompts'), 'prompts'),
        # 配置文件
        (str(ROOT_DIR / 'config.py'), '.'),
        (str(ROOT_DIR / 'app.py'), '.'),
        # 图标
        (str(ROOT_DIR / 'desktop' / 'app_icon.ico'), 'desktop'),
    ],
    hiddenimports=[
        'uvicorn.logging',
        'uvicorn.loops',
        'uvicorn.loops.auto',
        'uvicorn.protocols',
        'uvicorn.protocols.http',
        'uvicorn.protocols.http.auto',
        'uvicorn.protocols.websockets',
        'uvicorn.protocols.websockets.auto',
        'uvicorn.lifespan',
        'uvicorn.lifespan.on',
        'uvicorn.lifespan.off',
        'fastapi',
        'starlette',
        'starlette.responses',
        'starlette.routing',
        'starlette.middleware',
        'aiohttp',
        'aiofiles',
        'multipart',
        'multipart.multipart',
        'pydantic',
        'webview',
        'webview.platforms',
        'webview.platforms.winforms',
        'webview.platforms.edgechromium',
        'clr_loader',
        'pythonnet',
        'PIL',
        # 路由子模块
        'routers',
        'routers.pages',
        'routers.copy',
        'routers.rewrite',
        'routers.optimize',
        'routers.adapt',
        'routers.media',
        'routers.system',
        'routers.common',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # 数据科学/绘图（不需要）
        'matplotlib', 'numpy', 'pandas', 'scipy', 'sklearn',
        # GUI 框架（pywebview 用 .NET WinForms，不需要 Qt）
        'PyQt5', 'PyQt6', 'PySide2', 'PySide6',
        # 其他不需要的
        'tkinter', 'unittest', 'test',
        'distutils', 'setuptools',
        'IPython', 'jupyter', 'notebook',
        'pytest', 'sphinx',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# ==================== PYZ ====================
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# ==================== EXE ====================
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='智能文案工作台',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,  # 不显示控制台窗口
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT_DIR / 'desktop' / 'app_icon.ico'),
    version=str(ROOT_DIR / 'desktop' / 'version_info.txt'),
)

# ==================== COLLECT ====================
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='智能文案工作台',
)
