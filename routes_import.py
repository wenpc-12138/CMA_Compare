# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""能力库导入路由"""

import os, uuid, datetime, threading, re
from pathlib import Path

from flask import Blueprint, request, jsonify
from database import get_db, set_setting
import config
from utils import safe_str, _get_pd, _read_csv_safe, _log_error, normalize_text
from compare_history import compare_data, save_comparison_results

import_bp = Blueprint('import_data', __name__)


def _fetch_website_total():
    """通过新站 API 获取网站上的总数据量"""
    from utils import get_cma_session
    try:
        s = get_cma_session()
        s.headers.update({
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'Referer': 'https://cma.caqit.org.cn/web/',
        })
        # 新站列表接口为 POST；limit 必须 >= 2
        resp = s.post(
            'https://cma.caqit.org.cn/h5/standardData/list',
            json={'source': 1, 'is_export': 2, 'page': 1, 'limit': 2},
            timeout=20
        )
        if resp.status_code == 200:
            data = resp.json() or {}
            return (data.get('data') or {}).get('total', 0)
        return None
    except Exception as e:
        print(f"[FreshnessCheck] \u83b7\u53d6\u7f51\u7ad9\u6570\u91cf\u5931\u8d25: {e}")
        return None


def _run_import_background(filepath, filename, original_filename):
    """后台运行导入任务"""
    _step = ''
    try:
        config._import_progress['phase'] = 'parsing'
        config._import_progress['filename'] = original_filename

        _step = 'parse_file'
        if filepath.endswith('.csv'):
            df = _read_csv_safe(filepath)
        elif filepath.lower().endswith('.xls') and not filepath.lower().endswith('.xlsx'):
            config._import_progress['phase'] = 'error'
            config._import_progress['error'] = '\u4e0d\u652f\u6301 .xls \u683c\u5f0f\uff0c\u8bf7\u8f6c\u4e3a .xlsx \u683c\u5f0f\u540e\u91cd\u65b0\u4e0a\u4f20'
            return
        else:
            df = _get_pd().read_excel(filepath)

        def _norm_header(s):
            s = str(s).strip()
            s = s.replace('\uff08', '(').replace('\uff09', ')').replace('\uff0f', '/').replace('\u3000', '')
            s = ' '.join(s.split())
            return s

        def _safe_col_str(val):
            if isinstance(val, bytes):
                for enc in ['utf-8', 'gb18030', 'latin-1']:
                    try:
                        return val.decode(enc)
                    except (UnicodeDecodeError, UnicodeError):
                        continue
                return str(val)
            if hasattr(val, 'decode') and not isinstance(val, str):
                for enc in ['utf-8', 'gb18030', 'latin-1']:
                    try:
                        return val.decode(enc)
                    except (UnicodeDecodeError, UnicodeError):
                        continue
            return str(val)

        EXPECTED_HEADERS = {
            'category': '\u9886\u57df',
            'standard_name': '\u6807\u51c6(\u65b9\u6cd5)\u540d\u79f0',
            'standard_code': '\u6807\u51c6\u7f16\u53f7(\u542b\u5e74\u53f7)/\u6587\u4ef6\u53f7',
            'remark': '\u5907\u6ce8',
        }

        _step = 'norm_columns'
        columns = [_safe_col_str(c) for c in df.columns.tolist()]
        col_mapping = {}
        norm_cols = {_norm_header(c): c for c in columns}

        for key, expected in EXPECTED_HEADERS.items():
            if expected in norm_cols:
                col_mapping[key] = norm_cols[expected]

        if 'standard_code' not in col_mapping:
            for norm_col, raw_col in norm_cols.items():
                if norm_col.startswith('\u6807\u51c6\u7f16\u53f7'):
                    col_mapping['standard_code'] = raw_col
                    break
        if 'standard_name' not in col_mapping:
            for norm_col, raw_col in norm_cols.items():
                if norm_col.startswith('\u6807\u51c6') and '\u540d\u79f0' in norm_col:
                    col_mapping['standard_name'] = raw_col
                    break

        missing = [v for k, v in EXPECTED_HEADERS.items() if k not in col_mapping]
        if missing:
            config._import_progress['error'] = (
                '\u8bf7\u4f7f\u7528\u6b63\u5e38\u7684\u6570\u636e\u5e93\u4e0a\u4f20\uff01\n'
                '\u4e0a\u4f20\u6587\u4ef6\u8868\u5934\u9700\u5305\u542b\u4ee5\u4e0b\u56db\u5217\uff1a\n'
                '\u9886\u57df\u3001\u6807\u51c6(\u65b9\u6cd5)\u540d\u79f0\u3001\u6807\u51c6\u7f16\u53f7(\u542b\u5e74\u53f7)/\u6587\u4ef6\u53f7\u3001\u5907\u6ce8\n'
                f'\u5f53\u524d\u7f3a\u5931\uff1a{"\u3001".join(missing)}'
            )
            config._import_progress['running'] = False
            return

        now = datetime.datetime.now()
        _fn_date_match = re.search(r'(\d{4}-\d{2}-\d{2})', original_filename)
        if _fn_date_match:
            batch_date = _fn_date_match.group(1)
        else:
            batch_date = now.strftime('%Y-%m-%d')
        batch_name = f"{batch_date} - {original_filename}"

        conn = get_db()
        c = conn.cursor()

        c.execute("SELECT id, batch_date FROM upload_batches WHERE is_current = 1 ORDER BY id DESC LIMIT 1")
        prev_row = c.fetchone()
        prev_batch_id = prev_row[0] if prev_row else None
        prev_batch_date = prev_row[1] if prev_row else None

        c.execute("UPDATE upload_batches SET is_current = 0")
        c.execute("UPDATE data_snapshots SET is_current = 0")

        c.execute('''
            INSERT INTO upload_batches (batch_name, batch_date, filename, total_rows, is_current)
            VALUES (?, ?, ?, ?, 1)
        ''', (batch_name, batch_date, original_filename, len(df)))
        batch_id = c.lastrowid
        config._import_progress['batch_id'] = batch_id
        config._import_progress['total'] = len(df)
        config._import_progress['current'] = 0
        config._import_progress['phase'] = 'inserting'

        inserted = 0
        total_rows = len(df)
        batch_rows = []
        BATCH_SIZE = 100
        for idx, (_, row) in enumerate(df.iterrows()):
            category = safe_str(row.get(col_mapping.get('category', '')), '\u672a\u5206\u7c7b') if col_mapping.get('category') else '\u672a\u5206\u7c7b'
            standard_name = safe_str(row.get(col_mapping.get('standard_name', ''), ''))
            standard_code = safe_str(row.get(col_mapping.get('standard_code', ''), ''))
            remark = safe_str(row.get(col_mapping.get('remark', ''), '')) if col_mapping.get('remark') else ''

            if standard_name or standard_code:
                batch_rows.append((batch_id, category, standard_name, standard_code, remark, batch_date))
                inserted += 1

            is_last = (idx + 1) == total_rows
            if len(batch_rows) >= BATCH_SIZE or is_last:
                if batch_rows:
                    c.executemany('''
                        INSERT INTO data_snapshots (batch_id, category, standard_name, standard_code, remark, snapshot_date, is_current)
                        VALUES (?, ?, ?, ?, ?, ?, 1)
                    ''', batch_rows)
                    batch_rows = []

            if (idx + 1) % 10 == 0 or is_last:
                config._import_progress['current'] = idx + 1

        c.execute("UPDATE upload_batches SET total_rows = ? WHERE id = ?", (inserted, batch_id))
        conn.commit()

        config._import_progress['phase'] = 'comparing'
        config._import_progress['current'] = 0
        config._import_progress['total'] = 100
        diff_result = {'added': 0, 'deleted': 0, 'modified': 0}
        if prev_batch_id:
            config._import_progress['current'] = 10
            diff_data = compare_data(prev_batch_id, batch_id)
            config._import_progress['current'] = 40
            save_comparison_results(prev_batch_id, batch_id, diff_data)
            config._import_progress['current'] = 90
            diff_result = {
                'added': len([r for r in diff_data if r['change_type'] == '\u65b0\u589e']),
                'deleted': len([r for r in diff_data if r['change_type'] == '\u5220\u9664']),
                'modified': len([r for r in diff_data if r['change_type'] == '\u4fee\u6539'])
            }
        config._import_progress['current'] = 100

        c.execute('''SELECT category, COUNT(*) as cnt FROM data_snapshots
                     WHERE batch_id = ? GROUP BY category''', (batch_id,))
        for row in c.fetchall():
            c.execute('INSERT INTO count_snapshots (batch_id, category, count, snapshot_date) VALUES (?, ?, ?, ?)',
                      (batch_id, row[0], row[1], batch_date))

        conn.commit()
        conn.close()

        def _refresh_freshness_async():
            try:
                local_total = inserted
                website_total = _fetch_website_total()
                if website_total is not None:
                    is_fresh = (local_total == website_total)
                    set_setting('db_is_fresh', '1' if is_fresh else '0')
                    set_setting('website_total_count', str(website_total))
                    set_setting('last_freshness_check',
                                datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
            except Exception as e:
                print(f"[freshness] \u540e\u53f0\u68c0\u67e5\u65b0\u9c9c\u5ea6\u5931\u8d25: {e}")
                set_setting('db_is_fresh', '-1')
        threading.Thread(target=_refresh_freshness_async, daemon=True).start()

        config._import_progress['phase'] = 'done'
        config._import_progress['result'] = {
            'success': True,
            'batch_id': batch_id,
            'batch_name': batch_name,
            'inserted': inserted,
            'snapshot_date': batch_date,
            'prev_batch_id': prev_batch_id,
            'prev_batch_date': prev_batch_date,
            'added_count': diff_result['added'],
            'deleted_count': diff_result['deleted'],
            'modified_count': diff_result['modified'],
            'message': f'\u6210\u529f\u4e0a\u4f20 {inserted} \u6761\u6570\u636e\uff0c\u6279\u6b21\uff1a{batch_name}'
        }
        config._import_progress['running'] = False

    except Exception as e:
        import traceback as _tb
        _log_error(f"[_run_import_background] step={_step}, \u6587\u4ef6={original_filename}", e)
        config._import_progress['error'] = f'[{_step}] {type(e).__name__}: {e}\nTRACEBACK:\n{_tb.format_exc()}'
        config._import_progress['running'] = False


@import_bp.route('/api/import-data', methods=['POST'])
def import_data():
    if config._import_progress['running']:
        return jsonify({'success': False, 'error': '\u6709\u5bfc\u5165\u4efb\u52a1\u6b63\u5728\u8fdb\u884c\u4e2d\uff0c\u8bf7\u7b49\u5f85\u5b8c\u6210'}), 409

    if 'file' not in request.files:
        return jsonify({'success': False, 'error': '\u672a\u627e\u5230\u6587\u4ef6'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'error': '\u6587\u4ef6\u540d\u4e3a\u7a7a'}), 400

    ext = Path(file.filename).suffix
    save_filename = f"import_{uuid.uuid4().hex}{ext}"
    save_path = config.TEMP_DIR / save_filename
    file.save(str(save_path))

    config._import_progress = {
        'running': True,
        'batch_id': None,
        'filename': file.filename,
        'total': 0,
        'current': 0,
        'phase': '',
        'result': None,
        'error': None
    }

    threading.Thread(target=_run_import_background,
                     args=(str(save_path), save_filename, file.filename),
                     daemon=True).start()

    return jsonify({
        'success': True,
        'message': '\u5bfc\u5165\u4efb\u52a1\u5df2\u542f\u52a8',
        'filename': file.filename,
        'poll_url': '/api/import-progress'
    })


@import_bp.route('/api/import-progress', methods=['GET'])
def import_progress():
    return jsonify(config._import_progress)
