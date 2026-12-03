# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""路径配置 + 全局状态变量"""

import os, sys
from pathlib import Path

# PyInstaller 打包后使用 sys._MEIPASS 作为资源根目录（只读）
# 可写数据放在 %LOCALAPPDATA%\CMA_Compare
if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys._MEIPASS)
    _local_appdata = os.environ.get('LOCALAPPDATA', '')
    if _local_appdata:
        DATA_ROOT = Path(_local_appdata) / 'CMA_Compare'
    else:
        DATA_ROOT = Path.home() / '.cma_compare'
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
else:
    BASE_DIR = Path(__file__).parent
    DATA_ROOT = BASE_DIR

DB_PATH = DATA_ROOT / "cma_data.db"
DATA_DIR = DATA_ROOT / "static" / "data"
DIFF_DIR = DATA_ROOT / "static" / "diffs"
TEMP_DIR = DATA_ROOT / "temp"

DATA_DIR.mkdir(parents=True, exist_ok=True)
DIFF_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)

# 打包后数据库初始化 & 旧版数据迁移
if getattr(sys, 'frozen', False) and not DB_PATH.exists():
    import shutil
    old_exe_dir = Path(os.path.dirname(sys.executable))
    old_db = old_exe_dir / 'cma_data.db'
    if old_db.exists():
        shutil.copy2(str(old_db), str(DB_PATH))
    else:
        bundled_db = BASE_DIR / 'cma_data.db'
        if bundled_db.exists():
            shutil.copy2(str(bundled_db), str(DB_PATH))

# ============================================================
# 全局状态变量
# ============================================================

# 上传比对待处理文件缓存
_pending_compare = {}

# 比对进度状态
_compare_progress = {
    'running': False,
    'file_id': None,
    'total': 0,
    'current': 0,
    'progress': '',
    'result': None,
    'error': None
}

# 比对线程引用 + 停止信号
_compare_thread = None
_compare_stop_event = None

# 能力库导入进度状态
_import_progress = {
    'running': False,
    'batch_id': None,
    'filename': '',
    'total': 0,
    'current': 0,
    'phase': '',
    'result': None,
    'error': None
}

# 爬虫状态
scraper_status = {
    'running': False,
    'progress': '',
    'result': None,
    'error': None
}
