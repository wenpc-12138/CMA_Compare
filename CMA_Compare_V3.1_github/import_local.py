# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""本地 Excel 导入脚本：将本地 Excel 文件导入为 cma_data.db"""
import sys, os, datetime, pandas as pd
os.environ.setdefault('PYTHONUTF8', '1')

EXCEL_PATH = r"C:\Users\wenpc\Desktop\能力项目库 2026-06-06.xlsx"
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cma_data.db')

def safe_str(val, default=''):
    if val is None: return default
    if isinstance(val, str): return val
    if hasattr(val, 'decode') and not isinstance(val, str):
        for enc in ['utf-8', 'gb18030', 'latin-1']:
            try: return val.decode(enc)
            except: continue
    try:
        if pd.isna(val): return default
    except: pass
    try:
        s = str(val)
        return '' if s.lower() == 'nan' else s
    except: return default

def _norm_header(s):
    s = str(s).strip()
    s = s.replace('（', '(').replace('）', ')').replace('／', '/').replace('　', '')
    s = ' '.join(s.split())
    return s

def main():
    import sqlite3
    
    print(f"读取: {EXCEL_PATH}")
    df = pd.read_excel(EXCEL_PATH)
    print(f"解析: {len(df)} 行, {len(df.columns)} 列: {list(df.columns)}")
    
    # 表头映射
    EXPECTED = {'category': '领域', 'standard_name': '标准(方法)名称', 'standard_code': '标准编号(含年号)/文件号', 'remark': '备注'}
    columns = [safe_str(c) for c in df.columns.tolist()]
    norm_cols = {_norm_header(c): c for c in columns}
    col_mapping = {}
    for key, expected in EXPECTED.items():
        if expected in norm_cols:
            col_mapping[key] = norm_cols[expected]
    
    # 容错
    if 'standard_code' not in col_mapping:
        for nc, rc in norm_cols.items():
            if nc.startswith('标准编号'):
                col_mapping['standard_code'] = rc
                break
    if 'standard_name' not in col_mapping:
        for nc, rc in norm_cols.items():
            if nc.startswith('标准') and '名称' in nc:
                col_mapping['standard_name'] = rc
                break
    
    missing = [v for k, v in EXPECTED.items() if k not in col_mapping]
    if missing:
        raise RuntimeError(f'列名不匹配，缺失：{"、".join(missing)}\n当前列：{columns}')
    print(f"列映射: {col_mapping}")
    
    # 连接数据库
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
        print(f"删除旧数据库: {DB_PATH}")
    
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    # 建表
    c.executescript('''
    CREATE TABLE IF NOT EXISTS upload_batches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        batch_name TEXT, batch_date TEXT, filename TEXT,
        total_rows INTEGER, is_current INTEGER DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS data_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        batch_id INTEGER, category TEXT, standard_name TEXT,
        standard_code TEXT, remark TEXT, snapshot_date TEXT,
        is_current INTEGER DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS count_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        batch_id INTEGER, category TEXT, count INTEGER, snapshot_date TEXT
    );
    CREATE TABLE IF NOT EXISTS comparison_results (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        batch_id INTEGER, prev_batch_id INTEGER,
        change_type TEXT, category TEXT, standard_name TEXT,
        standard_code TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS system_settings (
        key TEXT PRIMARY KEY, value TEXT
    );
    CREATE TABLE IF NOT EXISTS upload_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        batch_id INTEGER, action TEXT, detail TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    ''')
    
    now = datetime.datetime.now()
    # batch_date 使用数据本身日期（从文件名提取 2026-06-06），而非导入时间
    data_date = '2026-06-06'
    batch_date = f'{data_date} 00:00:00'   # 前端截取前10位显示为 2026-06-06
    batch_name = data_date
    filename = '能力项目库 2026-06-06.xlsx'
    
    # 创建批次
    c.execute('INSERT INTO upload_batches (batch_name, batch_date, filename, total_rows, is_current) VALUES (?,?,?,?,1)',
              (batch_name, batch_date, filename, len(df)))
    batch_id = c.lastrowid
    
    # 批量插入
    inserted = 0
    batch_rows = []
    total_rows = len(df)
    for idx, (_, row) in enumerate(df.iterrows()):
        category = safe_str(row.get(col_mapping.get('category', '')), '未分类')
        standard_name = safe_str(row.get(col_mapping.get('standard_name', ''), ''))
        standard_code = safe_str(row.get(col_mapping.get('standard_code', ''), ''))
        remark = safe_str(row.get(col_mapping.get('remark', ''), ''))
        
        if standard_name or standard_code:
            batch_rows.append((batch_id, category, standard_name, standard_code, remark, batch_date))
            inserted += 1
        
        if len(batch_rows) >= 100 or (idx + 1) == total_rows:
            if batch_rows:
                c.executemany('INSERT INTO data_snapshots (batch_id, category, standard_name, standard_code, remark, snapshot_date, is_current) VALUES (?,?,?,?,?,?,1)', batch_rows)
                batch_rows = []
        
        if (idx + 1) % 500 == 0:
            print(f"  进度: {idx + 1}/{total_rows}")
    
    c.execute("UPDATE upload_batches SET total_rows = ? WHERE id = ?", (inserted, batch_id))
    
    # 分类计数
    from collections import Counter
    cat_counts = Counter()
    for _, row in df.iterrows():
        cat = safe_str(row.get(col_mapping.get('category', '')), '未分类')
        cat_counts[cat] += 1
    for cat, cnt in cat_counts.items():
        c.execute('INSERT INTO count_snapshots (batch_id, category, count, snapshot_date) VALUES (?,?,?,?)',
                  (batch_id, cat, cnt, batch_date))
    
    # 系统设置
    c.execute("INSERT OR REPLACE INTO system_settings (key, value) VALUES ('db_is_fresh', '1')")
    c.execute("INSERT OR REPLACE INTO system_settings (key, value) VALUES ('website_total_count', ?)", (str(inserted),))
    c.execute("INSERT OR REPLACE INTO system_settings (key, value) VALUES ('last_freshness_check', ?)", (batch_date,))
    
    conn.commit()
    
    # 验证
    c.execute("SELECT COUNT(*) FROM data_snapshots WHERE is_current = 1")
    count = c.fetchone()[0]
    print(f"\n✅ 导入完成！共 {count} 条数据")
    print(f"   批次ID: {batch_id}")
    print(f"   分类: {dict(cat_counts)}")
    print(f"   数据库: {DB_PATH}")
    
    conn.close()

if __name__ == '__main__':
    main()
