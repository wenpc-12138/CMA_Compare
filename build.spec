# -*- mode: python ; coding: utf-8 -*-
# 防伪标记: W W J
"""
PyInstaller 打包配置
CMA 一单一库比对工具V3.1
Cython 核心模块编译 + 反调试运行时保护
"""

import sys
import os
from pathlib import Path

ROOT = Path(SPECPATH)

# ---- 数据文件 ----
datas_list = [
    (str(ROOT / 'templates'), 'templates'),
    (str(ROOT / 'static'), 'static'),
    (str(ROOT / 'cma_data.db'), '.'),       # 能力数据库
]

# ---- Cython 编译的 .pyd 二进制模块 ----
binaries_list = []
for mod_name in ['auto_sync', 'scraper', 'pdf_export', 'guard']:
    pyd_files = list(ROOT.glob(f'{mod_name}*.pyd'))
    if pyd_files:
        binaries_list.append((str(pyd_files[0]), '.'))
        print(f'  [安全] 打包 Cython 模块: {pyd_files[0].name}')
    else:
        print(f'  [提示] 未找到 {mod_name}.pyd，将使用 .py 源码')

# ---- 隐藏导入 ----
hidden_imports = [
    'flask', 'flask_cors', 'jinja2', 'jinja2.ext', 'itsdangerous', 'click', 'blinker', 'markupsafe',
    'pandas', 'openpyxl',
    'rapidfuzz',
    'fpdf', 'fpdf.enums', 'fpdf.fonts',
    'webview', 'webview.platforms.edgechromium',
    'requests', 'urllib3', 'charset_normalizer', 'certifi', 'idna',
    'app', 'scraper', 'pdf_export', 'guard', 'auto_sync',  # 核心业务模块
    'config', 'database', 'utils', 'parsers', 'matchers', 'compare_history',  # 拆分的引擎/工具模块
    'routes_main', 'routes_history', 'routes_import', 'routes_upload', 'routes_scraper',  # Blueprint 路由模块
    'concurrent.futures', 'threading',        # 线程池与并发
    'tempfile', 'shutil',                     # 文件操作（兜底）
]

a = Analysis(
    ['desktop_app.py'],
    pathex=[str(ROOT)],
    binaries=binaries_list,
    datas=datas_list,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,  # 单文件模式：所有依赖嵌入 EXE
    a.zipfiles,
    a.datas,
    [],
    name='CMA一单一库比对工具V3.1',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / 'app_icon.ico'),
    manifest=str(ROOT / 'app.manifest'),
    uac_admin=False,
    uac_uiaccess=False,
)

# ---- 单文件模式（无 COLLECT）----
