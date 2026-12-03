# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""
CMA 自动同步模块
启动时调用新站接口 https://cma.caqit.org.cn/h5/standardData/exportLibrary
导出最新全量标准库 Excel，导入数据库并与上一批次比对，输出增删结果。
"""
import os, sys, re, time, io, json, datetime, threading
os.environ.setdefault('PYTHONUTF8', '1')

import requests
import pandas as pd

# 禁用 SSL 警告（部分政府网站证书问题）
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ── 如果作为独立脚本运行，自动添加项目根路径 ──
if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# ── 常量 ──
# 新站（V2）：全量标准库导出接口（POST，返回 xlsx 流）
CMA_LIBRARY_EXPORT_URL = "https://cma.caqit.org.cn/h5/standardData/exportLibrary"
CMA_REFERER = "https://cma.caqit.org.cn/web/"
FILENAME_TEMPLATE = "标准库全量 {date_str}.xlsx"

# ── 全局同步状态（供 Flask 路由查询） ──
_sync_status = {
    'running': False,
    'phase': 'idle',        # idle → downloading → parsing → importing → comparing → done / error
    'progress': 0,           # 0-100
    'phase_progress': 0,     # 当前阶段内独立进度 0-100
    'message': '',
    'result': None,          # {added: N, deleted: N, total: N, batch_id: N, ...}
    'error': None,
    'started_at': None,
    'finished_at': None,
    # ── 下载进度详情（新增） ──
    'downloaded_bytes': 0,
    'total_bytes': 0,
    'download_speed': 0,     # bytes/sec
    'eta_seconds': 0,        # 预估剩余秒数
    'phase_label': '',       # 当前阶段中文标签
}
_sync_lock = threading.Lock()


def get_sync_status():
    """获取同步状态快照（线程安全）"""
    with _sync_lock:
        return dict(_sync_status)


# ── 辅助函数 ──
def safe_str(val, default=''):
    """安全转字符串，抵抗 NaN/numpy/bytes 等"""
    if val is None:
        return default
    if isinstance(val, str):
        return val
    if hasattr(val, 'decode') and not isinstance(val, str):
        for enc in ['utf-8', 'gb18030', 'latin-1']:
            try:
                return val.decode(enc)
            except (UnicodeDecodeError, UnicodeError):
                continue
    # float/NaN
    try:
        if pd.isna(val):
            return default
    except Exception:
        pass
    try:
        s = str(val)
        if s.lower() == 'nan':
            return default
        return s
    except Exception:
        return default


def _norm_header(s):
    """表头归一化"""
    s = str(s).strip()
    s = s.replace('（', '(').replace('）', ')').replace('／', '/').replace('　', '')
    s = ' '.join(s.split())
    return s


# ── 流式下载（实时进度 + ETA） ──
def _stream_download(url, save_path, display_filename):
    """使用 requests 流式下载文件，实时更新 _sync_status 中的进度/速度/ETA"""
    global _sync_status

    from utils import get_cma_session
    session = get_cma_session()
    session.headers.update({
        'Referer': CMA_REFERER,
        'Accept': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/octet-stream,*/*',
        'Content-Type': 'application/json',
    })

    try:
        # 新站导出接口为 POST，空 JSON 体即导出当前全量标准库
        resp = session.post(url, json={}, stream=True, timeout=(30, 600), allow_redirects=True)
        resp.raise_for_status()

        total_size = int(resp.headers.get('content-length', 0))
        downloaded = 0
        start_time = time.time()
        last_report_time = start_time
        chunk_size = 8192

        with _sync_lock:
            _sync_status['total_bytes'] = total_size
            _sync_status['downloaded_bytes'] = 0
            _sync_status['download_speed'] = 0
            _sync_status['eta_seconds'] = 0
            if total_size > 0:
                _sync_status['message'] = (
                    f'正在下载 {display_filename} (0 / {total_size // 1024} KB)...'
                )
            else:
                _sync_status['message'] = f'正在下载 {display_filename}（未知大小）...'

        content_chunks = []
        for chunk in resp.iter_content(chunk_size=chunk_size):
            if chunk:
                content_chunks.append(chunk)
                downloaded += len(chunk)

                now = time.time()
                should_report = (now - last_report_time >= 0.3)

                if should_report and total_size > 0:
                    elapsed = now - start_time
                    speed = downloaded / elapsed if elapsed > 0 else 0
                    eta = (total_size - downloaded) / speed if speed > 0 else 0
                    pct = min(int(downloaded / total_size * 100), 100)

                    with _sync_lock:
                        _sync_status['progress'] = pct
                        _sync_status['phase_progress'] = pct
                        _sync_status['downloaded_bytes'] = downloaded
                        _sync_status['total_bytes'] = total_size
                        _sync_status['download_speed'] = speed
                        _sync_status['eta_seconds'] = int(eta)
                        _sync_status['message'] = (
                            f'正在下载: {display_filename} '
                            f'({downloaded // 1024} / {total_size // 1024} KB)'
                        )
                    last_report_time = now
                elif should_report and total_size == 0:
                    # 无 content-length 时也报下载量
                    with _sync_lock:
                        _sync_status['downloaded_bytes'] = downloaded
                        _sync_status['message'] = (
                            f'正在下载: {display_filename} '
                            f'(已下载 {downloaded // 1024} KB)'
                        )
                    last_report_time = now

        content = b''.join(content_chunks)
        print(f"[AutoSync] 流式下载完成: {len(content):,} bytes")

        # 接口异常时可能返回 JSON 错误体而非 xlsx，提前拦截
        if not content or content[:1] == b'{':
            snippet = content[:300].decode('utf-8', 'ignore')
            raise RuntimeError(f'导出接口返回异常（非 Excel）：{snippet}')

        with open(save_path, 'wb') as f:
            f.write(content)

        with _sync_lock:
            _sync_status['progress'] = 20
            _sync_status['message'] = f'下载完成: {display_filename}'
            _sync_status['eta_seconds'] = 0

        return content

    except Exception as e:
        print(f"[AutoSync] 流式下载失败: {e}")
        raise

    finally:
        session.close()


# ── 核心：下载并同步 ──
def run_auto_sync(target_date=None):
    """
    自动同步主入口：
    1. 调用导出接口下载最新全量标准库 Excel
    2. 解析并导入数据库
    3. 与上一批次比对
    4. 更新系统设置
    """
    global _sync_status
    with _sync_lock:
        _sync_status.update({
            'running': True, 'phase': 'downloading', 'progress': 0,
            'phase_progress': 0,
            'message': '正在连接 CMA 服务器...', 'error': None, 'result': None,
            'started_at': datetime.datetime.now().isoformat(),
        })

    try:
        # ── 阶段 1：下载 Excel（流式下载 + 实时进度） ──
        if target_date is None:
            target_date = datetime.date.today().strftime('%Y-%m-%d')
        filename = FILENAME_TEMPLATE.format(date_str=target_date)
        url = CMA_LIBRARY_EXPORT_URL

        print(f"[AutoSync] 下载: {url} (target_date={target_date})")

        # 保存目录
        save_dir = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'CMA_Compare')
        os.makedirs(save_dir, exist_ok=True)
        save_path = os.path.join(save_dir, filename)

        with _sync_lock:
            _sync_status.update({
                'phase': 'downloading', 'progress': 0,
                'phase_progress': 0,
                'phase_label': '下载数据',
                'message': '正在连接 CMA 服务器...',
                'downloaded_bytes': 0, 'total_bytes': 0,
                'download_speed': 0, 'eta_seconds': 0,
            })

        # ── 使用 requests 流式下载（可在下载过程中实时报告进度） ──
        content = _stream_download(url, save_path, filename)
        file_size = os.path.getsize(save_path)
        print(f"[AutoSync] Excel 已保存到: {save_path} ({file_size:,} bytes)")

        with _sync_lock:
            _sync_status['phase'] = 'parsing'
            _sync_status['progress'] = 20
            _sync_status['phase_progress'] = 0
            _sync_status['phase_label'] = '解析数据'
            _sync_status['message'] = '正在解析 Excel 数据...'
            _sync_status['downloaded_bytes'] = 0
            _sync_status['total_bytes'] = 0
            _sync_status['download_speed'] = 0
            _sync_status['eta_seconds'] = 0

        # ── 阶段 2：解析 Excel ──
        df = pd.read_excel(io.BytesIO(content))
        print(f"[AutoSync] 解析到 {len(df)} 行, {len(df.columns)} 列: {list(df.columns)}")

        # 表头映射（与 app.py 中 _run_import_background 逻辑一致）
        EXPECTED_HEADERS = {
            'category': '领域',
            'standard_name': '标准(方法)名称',
            'standard_code': '标准编号(含年号)/文件号',
            'remark': '备注',
        }
        columns = [safe_str(c) for c in df.columns.tolist()]
        norm_cols = {_norm_header(c): c for c in columns}
        col_mapping = {}
        for key, expected in EXPECTED_HEADERS.items():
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

        missing = [v for k, v in EXPECTED_HEADERS.items() if k not in col_mapping]
        if missing:
            raise RuntimeError(f'Excel 列名不匹配，缺失：{"、".join(missing)}\n当前列：{columns}')

        # 解析完成
        with _sync_lock:
            _sync_status['phase_progress'] = 100

        # ── 阶段 3：导入数据库 ──
        with _sync_lock:
            _sync_status['phase'] = 'importing'
            _sync_status['progress'] = 30
            _sync_status['phase_progress'] = 0
            _sync_status['phase_label'] = '导入数据库'
            _sync_status['message'] = '正在写入数据库...'

        # 延迟导入（避免循环导入）
        from database import get_db, set_setting
        from compare_history import compare_data, save_comparison_results

        conn = get_db()
        c = conn.cursor()

        now = datetime.datetime.now()
        batch_date = target_date  # 导出/同步日期（新接口不再提供文件内数据日期）
        batch_name = target_date  # 目标日期，如 "2026-06-10"
        original_filename = filename

        # 获取上一个当前批次
        c.execute("SELECT id, batch_date FROM upload_batches WHERE is_current = 1 ORDER BY id DESC LIMIT 1")
        prev_row = c.fetchone()
        prev_batch_id = prev_row[0] if prev_row else None
        prev_batch_date = prev_row[1] if prev_row else None

        # 标记旧批次为非当前
        c.execute("UPDATE upload_batches SET is_current = 0")
        c.execute("UPDATE data_snapshots SET is_current = 0")

        # 创建新批次
        c.execute('''
            INSERT INTO upload_batches (batch_name, batch_date, filename, total_rows, is_current)
            VALUES (?, ?, ?, ?, 1)
        ''', (batch_name, batch_date, original_filename, len(df)))
        batch_id = c.lastrowid

        # 批量插入数据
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

            is_last = (idx + 1) == total_rows
            if len(batch_rows) >= 100 or is_last:
                if batch_rows:
                    c.executemany('''
                        INSERT INTO data_snapshots (batch_id, category, standard_name, standard_code, remark, snapshot_date, is_current)
                        VALUES (?, ?, ?, ?, ?, ?, 1)
                    ''', batch_rows)
                    batch_rows = []

            if (idx + 1) % 50 == 0 or is_last:
                with _sync_lock:
                    _sync_status['progress'] = 30 + int(55 * (idx + 1) / total_rows)
                    _sync_status['phase_progress'] = int(100 * (idx + 1) / total_rows)
                    _sync_status['message'] = f'正在写入数据库... {idx + 1}/{total_rows}'

        c.execute("UPDATE upload_batches SET total_rows = ? WHERE id = ?", (inserted, batch_id))
        conn.commit()

        # 导入完成
        with _sync_lock:
            _sync_status['phase_progress'] = 100

        # ── 阶段 4：比对 ──
        with _sync_lock:
            _sync_status['phase'] = 'comparing'
            _sync_status['progress'] = 85
            _sync_status['phase_progress'] = 0
            _sync_status['phase_label'] = '比对差异'
            _sync_status['message'] = f'正在比对 {inserted} 条数据...'

        diff_data = []
        diff_result = {'added': 0, 'deleted': 0, 'modified': 0}
        if prev_batch_id:
            diff_data = compare_data(prev_batch_id, batch_id)
            with _sync_lock:
                _sync_status['phase_progress'] = 30
                _sync_status['message'] = f'已比对完成，正在保存结果...'
            compare_filename = save_comparison_results(prev_batch_id, batch_id, diff_data)
            with _sync_lock:
                _sync_status['phase_progress'] = 80
                _sync_status['message'] = f'正在生成PDF报告（后台）...'
            diff_result = {
                'added': len([r for r in diff_data if r['change_type'] == '新增']),
                'deleted': len([r for r in diff_data if r['change_type'] == '删除']),
                'modified': len([r for r in diff_data if r['change_type'] == '修改']),
                'diff_file': compare_filename,
            }

        with _sync_lock:
            _sync_status['phase_progress'] = 100

        # 更新数量快照
        from collections import Counter
        cat_counts = Counter()
        for _, row in df.iterrows():
            cat = safe_str(row.get(col_mapping.get('category', '')), '未分类')
            cat_counts[cat] += 1
        for cat, cnt in cat_counts.items():
            c.execute('INSERT INTO count_snapshots (batch_id, category, count, snapshot_date) VALUES (?, ?, ?, ?)',
                      (batch_id, cat, cnt, batch_date))
        conn.commit()
        conn.close()

        # 更新系统设置
        set_setting('db_is_fresh', '1')
        set_setting('website_total_count', str(inserted))
        set_setting('last_freshness_check', now.strftime('%Y-%m-%d %H:%M:%S'))

        # ── 完成 ──
        with _sync_lock:
            _sync_status.update({
                'phase': 'done', 'progress': 100, 'running': False,
                'phase_label': '完成',
                'message': f'同步完成！{inserted} 条在库，新增 {diff_result["added"]} 条，删除 {diff_result["deleted"]} 条，修改 {diff_result["modified"]} 条',
                'result': {
                    'success': True,
                    'batch_id': batch_id,
                    'batch_name': batch_name,
                    'total': inserted,
                    'added': diff_result['added'],
                    'deleted': diff_result['deleted'],
                    'modified': diff_result['modified'],
                    'prev_batch_date': prev_batch_date,
                    'prev_batch_id': prev_batch_id,
                    'diff_file': diff_result.get('diff_file', ''),
                },
                'finished_at': datetime.datetime.now().isoformat(),
            })

        print(f"[AutoSync] 完成！共 {inserted} 条, 新增 {diff_result['added']} 条, 删除 {diff_result['deleted']} 条, 修改 {diff_result['modified']} 条")
        return True

    except Exception as e:
        import traceback
        err_msg = f'{type(e).__name__}: {e}'
        print(f"[AutoSync] 失败: {err_msg}")
        traceback.print_exc()

        with _sync_lock:
            _sync_status.update({
                'phase': 'error', 'progress': 0, 'running': False,
                'phase_label': '失败',
                'message': f'同步失败: {err_msg}',
                'error': err_msg,
                'finished_at': datetime.datetime.now().isoformat(),
            })
        return False


def start_auto_sync_async(target_date=None):
    """在后台线程中启动自动同步（非阻塞）"""
    if _sync_status.get('running'):
        print("[AutoSync] 已有同步任务在进行中，跳过")
        return

    t = threading.Thread(target=run_auto_sync, args=(target_date,), daemon=True)
    t.start()
    return t


# ============================================================
# Flask 路由注册（由 app.py 在导入时调用）
# ============================================================
def register_routes(app):
    """将自动同步相关的 API 路由注册到 Flask app"""
    from flask import jsonify, request

    @app.route('/api/auto-sync/status', methods=['GET'])
    def auto_sync_status():
        """查询自动同步状态"""
        return jsonify(get_sync_status())

    @app.route('/api/auto-sync/trigger', methods=['POST'])
    def auto_sync_trigger():
        """手动触发自动同步（如果未在运行中），可选 target_date 参数"""
        if _sync_status.get('running'):
            return jsonify({'success': False, 'error': '同步任务已在运行中'}), 409
        data = request.get_json(silent=True) or {}
        target_date = data.get('target_date') or None
        start_auto_sync_async(target_date=target_date)
        return jsonify({'success': True, 'message': '同步任务已启动'})

# ============================================================
# 独立测试
# ============================================================
if __name__ == '__main__':
    print("[AutoSync] 手动运行自动同步...")
    start_auto_sync_async()

    # 等待完成
    while _sync_status.get('running'):
        status = get_sync_status()
        print(f"  进度: {status['progress']}% - {status['message']}")
        time.sleep(1)

    status = get_sync_status()
    print(f"\n最终状态: phase={status['phase']}")
    if status.get('result'):
        print(f"  结果: {json.dumps(status['result'], ensure_ascii=False, indent=2)}")
    if status.get('error'):
        print(f"  错误: {status['error']}")
