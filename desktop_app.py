# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""
CMA 一单一库比对工具 - 桌面版启动器（极速启动优化版）
策略：先创建窗口并显示加载页（<0.3秒），后台初始化 Flask，就绪后跳转。
安全：反调试 + 逆向工具检测，防止暴力破解提取代码。
"""
import os
import sys
import threading
import time
import ctypes

# 最关键修复：Windows 上强制 Python 的文本 I/O 使用 UTF-8，避免 'gbk' codec 错误
os.environ.setdefault('PYTHONUTF8', '1')

# ============================================================
# 反暴力破解检测（必须在最前面运行）
# ============================================================
from guard import run_guard
run_guard()

# 优化：禁用 .pyc 写入，减少磁盘 I/O
sys.dont_write_bytecode = True

# 确保工作目录是用户可写目录（避免 EXE 在 Program Files 时需要管理员权限）
if getattr(sys, 'frozen', False):
    # 优先级：LOCALAPPDATA > APPDATA > TEMP > 用户目录
    _work_dir = None
    for _env_key in ('LOCALAPPDATA', 'APPDATA', 'TEMP', 'TMP'):
        _base = os.environ.get(_env_key, '')
        if _base:
            _candidate = os.path.join(_base, 'CMA_Compare')
            try:
                os.makedirs(_candidate, exist_ok=True)
                # 验证目录可写
                _test_file = os.path.join(_candidate, '.write_test')
                with open(_test_file, 'w') as _f:
                    _f.write('ok')
                os.remove(_test_file)
                _work_dir = _candidate
                break
            except (OSError, PermissionError):
                continue
    if not _work_dir:
        # 最终兜底：用户目录
        _work_dir = os.path.join(os.path.expanduser('~'), 'CMA_Compare')
        os.makedirs(_work_dir, exist_ok=True)
    os.chdir(_work_dir)
else:
    os.chdir(os.path.dirname(os.path.abspath(__file__)))

# ⚡ 关键优化：不在模块级别导入 app（Flask 太重），延迟到后台线程中加载
import webview

TITLE = "CMA 一单一库比对工具V3.2"
HOST = "127.0.0.1"
PORT = 15080

_exit_requested = False
window = None
_flask_ready = threading.Event()

# ---- 预加载：窗口立即显示的 loading 页面（纯 HTML，零依赖） ----
LOADING_HTML = """
<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8">
<style>
  *{margin:0;padding:0;box-sizing:border-box}
  body{display:flex;align-items:center;justify-content:center;height:100vh;
       background:linear-gradient(135deg,#667eea 0%,#764ba2 100%);font-family:"Microsoft YaHei",sans-serif;overflow:hidden}
  .loader{text-align:center;color:#fff}
  .spinner{width:64px;height:64px;margin:0 auto 24px;border:4px solid rgba(255,255,255,.2);
           border-top-color:#fff;border-radius:50%;animation:spin .7s linear infinite}
  @keyframes spin{to{transform:rotate(360deg)}}
  h1{font-size:28px;font-weight:300;letter-spacing:2px;margin-bottom:8px}
  p{font-size:14px;opacity:.7}
</style>
</head>
<body>
<div class="loader">
  <div class="spinner"></div>
  <h1>CMA 一单一库比对工具</h1>
  <p>正在启动请稍后</p>
</div>
</body>
</html>
"""


class AppApi:
    """暴露给 JS 的 API"""
    def exit_app(self):
        global _exit_requested
        _exit_requested = True
        try:
            window.destroy()
        except Exception:
            pass
        os._exit(0)


def start_flask():
    """后台线程：延迟导入 Flask（与窗口创建并行）"""
    global _flask_ready
    try:
        from app import app as flask_app
        _flask_ready.set()
        flask_app.run(
            host=HOST, port=PORT, debug=False,
            use_reloader=False, threaded=True
        )
    except Exception:
        _flask_ready.set()  # 即使失败也设置，避免主线程死等


def main():
    global window

    # 1️⃣ 先创建窗口（瞬时完成，用户立刻看到加载页）
    window = webview.create_window(
        title=TITLE,
        html=LOADING_HTML,
        width=1280,
        height=820,
        min_size=(960, 600),
        resizable=True,
        fullscreen=False,
        text_select=True,
        js_api=AppApi(),
        easy_drag=False,
    )

    # 2️⃣ 后台启动 Flask（与窗口显示并行，不阻塞 UI）
    flask_thread = threading.Thread(target=start_flask, daemon=True)
    flask_thread.start()

    # 3️⃣ Flask 就绪后跳转到实际页面 + 启动自动同步
    def _check_flask_and_navigate():
        _flask_ready.wait()  # 等待 Flask 启动完成
        time.sleep(0.1)      # 给 Flask 一点呼吸空间
        try:
            window.load_url(f"http://{HOST}:{PORT}")
        except Exception:
            pass

    threading.Thread(target=_check_flask_and_navigate, daemon=True).start()

    # 4️⃣ 关闭事件处理
    def on_closing():
        global _exit_requested
        if _exit_requested:
            return True
        def _show_modal():
            time.sleep(0.05)
            try:
                window.evaluate_js('showExitModal()')
            except Exception:
                pass
        threading.Thread(target=_show_modal, daemon=True).start()
        return False

    window.events.closing += on_closing

    # 5️⃣ 启动窗口主循环（窗口已经创建好了，直接进入事件循环）
    webview.start(debug=False)


if __name__ == '__main__':
    # Windows: 设置高 DPI 感知
    if sys.platform == 'win32':
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
    main()
