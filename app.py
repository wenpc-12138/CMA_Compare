# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""
CMA 一单一库比对工具 V3.1
功能：
1. 从 cma.caqit.org.cn 下载数据到本地数据库
2. 每次打开时核对数量，有差异时自动下载并比对
3. 比对历史记录查看（增/删/修改）
4. Excel上传模糊比对

架构：Flask Blueprint 模块化拆分
  config.py       - 路径配置 + 全局状态变量
  database.py     - 数据库连接、初始化、设置读写
  utils.py        - 工具函数、正则模式、前缀集
  parsers.py      - 智能解析（smart_parse）
  matchers.py     - 模糊匹配引擎（fuzzy_match）
  compare_history.py - 能力库更新历史比对引擎
  routes_main.py       - 基础路由（首页/数据管理）
  routes_history.py    - 比对历史路由
  routes_import.py     - 能力库导入路由
  routes_upload.py     - 上传比对路由
  routes_scraper.py    - 网站抓取/新鲜度检查路由
"""

import os, sys, datetime, traceback

# ---- Linux 兼容补丁（自动检测平台，Windows 上不生效）----
try:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'deploy_linux'))
    import linux_compat
    linux_compat.ensure_linux_compat()
except Exception:
    pass

# 最关键修复：Windows 上强制 Python 的文本 I/O 使用 UTF-8
os.environ.setdefault('PYTHONUTF8', '1')

# ---- 全局未捕获异常钩子（用于诊断编码类错误）----
_original_excepthook = sys.excepthook
def _global_excepthook(exc_type, exc_value, exc_tb):
    try:
        import tempfile
        log_dir = os.path.join(tempfile.gettempdir(), 'CMA_Compare_Logs')
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, 'error.log')
        ts = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(f"\n{'='*60}\n")
            f.write(f"[{ts}] [全局未捕获异常] {exc_type.__name__}: {exc_value}\n")
            tb_lines = traceback.format_exception(exc_type, exc_value, exc_tb)
            f.write(''.join(tb_lines))
            f.write(f"{'='*60}\n")
    except Exception:
        pass
    _original_excepthook(exc_type, exc_value, exc_tb)
sys.excepthook = _global_excepthook

# ---- 修复 Windows 控制台 GBK 编码问题 ----
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

# ---- 核心依赖 ----
from flask import Flask, render_template
from flask_cors import CORS
from config import BASE_DIR

# ---- 创建 Flask 应用 ----
app = Flask(__name__,
            template_folder=str(BASE_DIR / 'templates'),
            static_folder=str(BASE_DIR / 'static'))
app.secret_key = 'cma_compare_tool_secret_key_2024'
CORS(app)

# ---- 注册蓝图 ----
# 注意：database.init_db() 在 database 模块 import 时自动执行

from routes_main import main_bp
app.register_blueprint(main_bp)

from routes_history import history_bp
app.register_blueprint(history_bp)

from routes_import import import_bp
app.register_blueprint(import_bp)

from routes_upload import upload_bp
app.register_blueprint(upload_bp)

from routes_scraper import scrape_bp
app.register_blueprint(scrape_bp)

# ---- 自动同步模块 ----
try:
    from auto_sync import register_routes as _register_auto_sync
    _register_auto_sync(app)
    print("[App] 自动同步模块已加载")
except Exception as e:
    print(f"[App] 自动同步模块加载失败: {e}")

# ---- 启动应用 ----
if __name__ == '__main__':
    print("\n" + "=" * 60)
    print("  CMA 一单一库比对工具 V3.1")
    print("  访问地址: http://127.0.0.1:5000")
    print("=" * 60 + "\n")
    app.run(host='127.0.0.1', port=5000, debug=True)
