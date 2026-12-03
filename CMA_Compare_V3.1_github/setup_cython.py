# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""
CMA 一单一库比对工具 - Cython 核心模块编译脚本
将核心 .py 编译为原生 .pyd (Windows) / .so (Linux)，防止反编译
要求: pip install cython
      Windows: 需安装 Visual Studio Build Tools (C++ 编译器)
"""

import os
import sys
import shutil
from pathlib import Path

ROOT = Path(__file__).parent

# ---- 需要 Cython 编译的核心模块 ----
# 这些模块包含核心业务逻辑，编译后变为二进制 .pyd，无法直接反编译
CYTHON_MODULES = [
    'auto_sync.py',      # 自动同步核心逻辑
    'scraper.py',        # 网页抓取核心
    'pdf_export.py',     # PDF 导出核心
    'guard.py',          # 反调试保护模块
]

# ---- 入口文件保持为 .py（由 PyInstaller AES 加密保护 .pyc）----
# desktop_app.py, app.py 通过 PyInstaller block_cipher 加密


def clean_build():
    """清理旧的 Cython 编译产物"""
    for pattern in ['*.pyd', '*.c', '*.so', '*.html']:
        for f in ROOT.glob(pattern):
            if f.name != 'setup_cython.py':
                print(f'  清理: {f.name}')
                f.unlink()
    # 清理 build 目录
    build_dir = ROOT / 'build'
    if build_dir.exists():
        shutil.rmtree(build_dir)


def check_cython():
    """检查 Cython 是否已安装"""
    try:
        import Cython
        print(f'  Cython 版本: {Cython.__version__}')
        return True
    except ImportError:
        print('  [错误] Cython 未安装，请运行: pip install cython')
        return False


def build_cython_modules():
    """使用 Cython 编译核心模块为 .pyd"""
    from setuptools import setup, Extension
    from Cython.Build import cythonize

    # 检查源文件是否存在
    sources = []
    for mod in CYTHON_MODULES:
        src = ROOT / mod
        if not src.exists():
            print(f'  [警告] 源文件不存在，跳过: {mod}')
            continue
        sources.append(str(src))

    if not sources:
        print('  [错误] 没有找到可编译的源文件')
        return False

    print(f'  编译模块: {", ".join(CYTHON_MODULES)}')

    # Cython 编译指令
    compiler_directives = {
        'language_level': '3',           # Python 3
        'boundscheck': False,            # 禁用边界检查（性能优化）
        'wraparound': False,             # 禁用负索引检查
        'cdivision': True,               # C 风格除法
        'embedsignature': False,         # 不在二进制中嵌入函数签名
    }

    try:
        setup(
            name='cma_core',
            ext_modules=cythonize(
                sources,
                compiler_directives=compiler_directives,
                nthreads=os.cpu_count() or 4,
            ),
            script_args=['build_ext', '--inplace'],
        )
        return True
    except Exception as e:
        print(f'  [错误] Cython 编译失败: {e}')
        return False


def verify_build():
    """验证 .pyd 文件是否生成成功"""
    all_ok = True
    for mod in CYTHON_MODULES:
        name = mod.replace('.py', '')
        # .pyd 文件名格式: module_name.cp3XX-win_amd64.pyd
        found = list(ROOT.glob(f'{name}*.pyd')) or list(ROOT.glob(f'{name}*.so'))
        if found:
            fsize = found[0].stat().st_size
            print(f'  ✓ {found[0].name} ({fsize:,} bytes)')
        else:
            print(f'  ✗ {mod} -> .pyd 未找到')
            all_ok = False
    return all_ok


def main():
    print('=' * 56)
    print('  CMA 一单一库比对工具 - Cython 核心模块编译')
    print('=' * 56)
    print()

    # 1. 检查依赖
    print('[1/4] 检查 Cython 依赖...')
    if not check_cython():
        sys.exit(1)

    # 2. 清理旧文件
    print('\n[2/4] 清理旧的编译产物...')
    clean_build()

    # 3. 编译
    print('\n[3/4] Cython 编译核心模块 -> .pyd...')
    if not build_cython_modules():
        sys.exit(1)

    # 4. 验证
    print('\n[4/4] 验证编译结果...')
    if verify_build():
        print('\n  编译成功！核心模块已转为二进制 .pyd 文件。')
        print('  现在可以运行 build.bat 进行 PyInstaller 打包。')
    else:
        print('\n  [警告] 部分模块编译失败，请检查错误信息。')
        sys.exit(1)


if __name__ == '__main__':
    os.chdir(str(ROOT))
    main()
