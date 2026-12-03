# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""
CMA 一单一库比对工具 - 反暴力破解保护模块 V3
轻量防护：调试检测 + 逆向工具检测 + 完整性校验
（已移除：虚拟机检测、磁盘大小检测、内存检测、CPU检测、MAC检测）
"""
import os
import sys
import ctypes
import hashlib
import time


# ============================================================
# 第一层：调试器检测
# ============================================================
def _check_debugger():
    """多维度检测调试器 (Windows)"""
    try:
        if sys.platform != 'win32':
            return False

        # 方法1: IsDebuggerPresent
        if ctypes.windll.kernel32.IsDebuggerPresent():
            return True

        # 方法2: CheckRemoteDebuggerPresent
        present = ctypes.c_bool(False)
        ctypes.windll.kernel32.CheckRemoteDebuggerPresent(
            ctypes.windll.kernel32.GetCurrentProcess(),
            ctypes.byref(present)
        )
        if present.value:
            return True

        # 方法3: NtGlobalFlag (PEB 偏移检测)
        try:
            PEB_OFFSET = 0x60
            ptr = ctypes.windll.ntdll.NtCurrentTeb()
            peb_ptr = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))
            peb_addr = ctypes.cast(peb_ptr[PEB_OFFSET // ctypes.sizeof(ctypes.c_void_p)], ctypes.c_void_p).value
            if peb_addr:
                nt_global_flag = ctypes.cast(peb_addr + 0xBC, ctypes.POINTER(ctypes.c_uint32))
                if nt_global_flag.contents.value & 0x70:
                    return True
        except Exception:
            pass

        # 方法4: OutputDebugString 反检测（发送特殊字符串，调试器会捕获）
        try:
            ctypes.windll.kernel32.OutputDebugStringW('guard_check')
        except Exception:
            pass

    except Exception:
        pass
    return False


# ============================================================
# 第二层：逆向工具进程检测
# ============================================================
def _check_reverse_tools():
    """检测常见逆向/破解工具的进程"""
    tool_keywords = [
        'x64dbg', 'x32dbg', 'ollydbg', 'ida', 'idaq', 'ida64',
        'windbg', 'immunity', 'frida', 'cheatengine',
        'dnspy', 'ilspy', 'reflector', 'justdecompile',
        'process hacker', 'process monitor', 'procmon',
        'wireshark', 'httpdebugger', 'charles',
        'pyinstxtractor', 'uncompyle6', 'decompyle3',
        'scylla', 'dumpulator', 'hyperdbg',
    ]
    try:
        import subprocess
        # 兼容性增强：某些受限环境可能无 tasklist 或无 PATH
        # 使用 CREATE_NO_WINDOW 避免弹出控制台窗口
        creationflags = 0
        if sys.platform == 'win32':
            try:
                creationflags = subprocess.CREATE_NO_WINDOW
            except Exception:
                pass
        result = subprocess.run(
            ['tasklist', '/fo', 'csv', '/nh'],
            capture_output=True, text=True, timeout=5,
            creationflags=creationflags,
            stdin=subprocess.DEVNULL,
        )
        output_lower = result.stdout.lower()
        for kw in tool_keywords:
            if kw in output_lower:
                return True
    except (FileNotFoundError, PermissionError, OSError):
        # tasklist 不可用或无权限访问（某些企业策略限制），跳过进程检测
        pass
    except Exception:
        pass
    return False


# ============================================================
# 第三层：文件完整性校验
# ============================================================
def _verify_integrity():
    """验证 EXE/脚本 和数据库的完整性"""
    try:
        # 获取当前文件路径
        if getattr(sys, 'frozen', False):
            target = sys.executable
        else:
            target = os.path.abspath(__file__)

        if not os.path.exists(target):
            return True  # 开发环境跳过

        with open(target, 'rb') as f:
            data = f.read()

        # EXE 大小检查（打包后至少 15MB）
        if getattr(sys, 'frozen', False) and len(data) < 15_000_000:
            return False

        # 内容特征验证：检查是否包含 Flask 特征
        if b'flask' not in data.lower() and b'werkzeug' not in data.lower():
            if getattr(sys, 'frozen', False):
                return False

        return True
    except Exception:
        return True


def _verify_database():
    """验证数据库文件未损坏/未替换"""
    try:
        import sqlite3
        db_paths = ['cma_data.db']
        if getattr(sys, 'frozen', False):
            work_dir = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'CMA_Compare')
            db_paths.append(os.path.join(work_dir, 'cma_data.db'))

        for db_path in db_paths:
            if os.path.exists(db_path):
                conn = sqlite3.connect(db_path)
                cur = conn.cursor()
                # 验证核心表存在
                cur.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='data_snapshots'")
                if cur.fetchone()[0] == 0:
                    conn.close()
                    return False
                conn.close()
                return True
        return True  # 首次运行无数据库也允许
    except Exception:
        return True


# ============================================================
# 第四层：时间反调试（Timing Attack Detection）
# ============================================================
def _check_timing():
    """检测单步执行导致的时间异常"""
    try:
        t1 = time.perf_counter()
        # 简单运算不应超过 0.01 秒
        _ = sum(i * i for i in range(1000))
        t2 = time.perf_counter()
        if (t2 - t1) > 0.05:  # 超过 50ms 说明被单步调试
            return True
    except Exception:
        pass
    return False


# ============================================================
# 主入口
# ============================================================
def run_guard():
    """执行所有安全检查，返回 True 通过 / False 未通过"""

    # 第一层：调试器检测
    if _check_debugger():
        _show_error_and_exit('检测到调试环境，程序无法运行')

    # 第二层：逆向工具进程检测
    if _check_reverse_tools():
        _show_error_and_exit('检测到逆向分析进程，程序无法运行')

    # 第三层：文件完整性
    if not _verify_integrity():
        _show_error_and_exit('程序文件已被篡改，请重新下载')

    # 第四层：时间反调试
    if _check_timing():
        _show_error_and_exit('检测到调试环境，程序无法运行')

    # 数据库完整性
    if not _verify_database():
        _show_error_and_exit('数据库文件异常，请重新下载')

    return True


def _show_error_and_exit(msg):
    """显示错误弹窗并立即退出"""
    try:
        if sys.platform == 'win32':
            ctypes.windll.user32.MessageBoxW(0, msg, '安全警告', 0x10)
    except Exception:
        pass
    os._exit(1)
