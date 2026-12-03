# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""数据库连接、初始化、设置读写"""

import sqlite3
from config import DB_PATH


def get_db():
    """获取数据库连接"""
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    """初始化所有表结构"""
    conn = get_db()
    c = conn.cursor()

    # 上传批次表
    c.execute('''
        CREATE TABLE IF NOT EXISTS upload_batches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_name TEXT NOT NULL,
            batch_date TEXT NOT NULL,
            filename TEXT,
            total_rows INTEGER DEFAULT 0,
            is_current INTEGER DEFAULT 1,
            created_at TEXT DEFAULT (datetime('now','localtime'))
        )
    ''')

    # 主数据表
    c.execute('''
        CREATE TABLE IF NOT EXISTS data_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id INTEGER NOT NULL,
            category TEXT NOT NULL,
            standard_name TEXT,
            standard_code TEXT,
            remark TEXT,
            snapshot_date TEXT NOT NULL,
            is_current INTEGER DEFAULT 1,
            FOREIGN KEY (batch_id) REFERENCES upload_batches(id)
        )
    ''')

    # 比对历史表
    c.execute('''
        CREATE TABLE IF NOT EXISTS comparison_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            curr_batch_id INTEGER,
            prev_batch_id INTEGER,
            snapshot_date TEXT NOT NULL,
            prev_snapshot_date TEXT,
            category TEXT,
            change_type TEXT NOT NULL,
            standard_name TEXT,
            standard_code TEXT,
            remark TEXT,
            prev_code TEXT DEFAULT '',
            curr_code TEXT DEFAULT '',
            created_at TEXT DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (curr_batch_id) REFERENCES upload_batches(id),
            FOREIGN KEY (prev_batch_id) REFERENCES upload_batches(id)
        )
    ''')
    # 兼容迁移
    for col in [
        "prev_code TEXT DEFAULT ''", "curr_code TEXT DEFAULT ''",
        "prev_name TEXT DEFAULT ''", "prev_category TEXT DEFAULT ''",
        "prev_remark TEXT DEFAULT ''", "adjust_desc TEXT DEFAULT ''"
    ]:
        try:
            c.execute(f"ALTER TABLE comparison_history ADD COLUMN {col}")
        except sqlite3.OperationalError:
            pass

    # 数量快照表
    c.execute('''
        CREATE TABLE IF NOT EXISTS count_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id INTEGER,
            category TEXT NOT NULL,
            count INTEGER,
            snapshot_date TEXT NOT NULL,
            FOREIGN KEY (batch_id) REFERENCES upload_batches(id)
        )
    ''')

    # 上传比对记录表
    c.execute('''
        CREATE TABLE IF NOT EXISTS upload_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT,
            upload_date TEXT DEFAULT (datetime('now','localtime')),
            total_items INTEGER,
            matched_items INTEGER,
            unmatched_items INTEGER,
            suspected_items INTEGER DEFAULT 0,
            result_file TEXT
        )
    ''')
    try:
        c.execute('ALTER TABLE upload_history ADD COLUMN suspected_items INTEGER DEFAULT 0')
    except sqlite3.OperationalError:
        pass

    # 上传比对逐条详情表
    c.execute('''
        CREATE TABLE IF NOT EXISTS upload_compare_details (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            history_id INTEGER NOT NULL,
            input_value TEXT,
            input_name TEXT,
            input_code TEXT,
            in_database INTEGER DEFAULT 0,
            match_score REAL DEFAULT 0,
            match_name TEXT,
            match_code TEXT,
            match_category TEXT,
            match_remark TEXT,
            FOREIGN KEY (history_id) REFERENCES upload_history(id)
        )
    ''')

    # 系统设置表
    c.execute('''
        CREATE TABLE IF NOT EXISTS system_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    ''')

    defaults = [
        ('last_freshness_check', ''),
        ('website_total_count', '0'),
        ('db_is_fresh', '0'),
    ]
    for k, v in defaults:
        c.execute("INSERT OR IGNORE INTO system_settings (key, value) VALUES (?, ?)", (k, v))

    conn.commit()
    conn.close()


def get_setting(key, default=''):
    """读取系统设置"""
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT value FROM system_settings WHERE key = ?", (key,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else default


def set_setting(key, value):
    """写入/更新系统设置"""
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO system_settings (key, value) VALUES (?, ?)", (key, value))
    conn.commit()
    conn.close()


# 启动时自动初始化
init_db()
