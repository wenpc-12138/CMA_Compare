# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""上传比对路由（Excel模糊比对）"""

import os, re, json, uuid, datetime, threading, math
from pathlib import Path

from flask import Blueprint, request, jsonify, send_file
from database import get_db
import config
from utils import safe_str, normalize_text, _get_pd, _read_csv_safe, _log_error, _STRIP_AMD_COR_RE, _STRIP_ED_VER_RE, _SMARTPARSE_XG_RE
from parsers import smart_parse
from matchers import fuzzy_match

# PDF导出（延迟导入）
def _get_pdf_export():
    from pdf_export import export_compare_pdf as _export_beautiful_pdf_upload
    return _export_beautiful_pdf_upload

upload_bp = Blueprint('upload_compare', __name__)


def _prepare_single_mode(df, columns, filename):
    """单列模式：取第一列"""
    first_col = columns[0]
    raw_rows = []
    for _, row in df.iterrows():
        val = str(row[first_col]).strip()
        if val and val.lower() != 'nan':
            raw_rows.append(val)

    original_count = len(raw_rows)
    seen = set()
    deduped_rows = []
    dups_removed = 0
    for v in raw_rows:
        key = v.lower()
        if key not in seen:
            seen.add(key)
            deduped_rows.append(v)
        else:
            dups_removed += 1

    file_id = str(uuid.uuid4())
    config._pending_compare[file_id] = {
        'filename': filename,
        'original_count': original_count,
        'deduped_count': len(deduped_rows),
        'dups_removed': dups_removed,
        'rows': deduped_rows,
        'threshold': 80
    }

    return jsonify({
        'success': True,
        'mode': 'single',
        'file_id': file_id,
        'filename': filename,
        'original_count': original_count,
        'deduped_count': len(deduped_rows),
        'dups_removed': dups_removed,
        'message': f'文件已上传（单列模式）：原始 {original_count} 条，去重后 {len(deduped_rows)} 条（去除重复 {dups_removed} 条）'
    })


def _prepare_dual_mode_direct(df, columns, filename, name_col_name, code_col_name):
    """双列模式（精准版）：已通过表头匹配到名称列和编号列，直接使用"""
    raw_rows = []
    for _, row in df.iterrows():
        name_val = str(row[name_col_name]).strip()
        code_val = str(row[code_col_name]).strip()
        if name_val.lower() == 'nan':
            name_val = ''
        if code_val.lower() == 'nan':
            code_val = ''
        if not name_val and not code_val:
            continue
        raw_rows.append((name_val, code_val))

    return _build_dual_result(raw_rows, filename, name_col_name, code_col_name, False)


def _build_dual_result(raw_rows, filename, name_col_name, code_col_name, swapped):
    """构建双列模式的上传结果"""
    original_count = len(raw_rows)
    seen = set()
    deduped_rows = []
    dups_removed = 0
    for v in raw_rows:
        if isinstance(v, tuple):
            key = (v[0].lower(), v[1].lower())
        else:
            key = v.lower()
        if key not in seen:
            seen.add(key)
            deduped_rows.append(v)
        else:
            dups_removed += 1

    file_id = str(uuid.uuid4())
    config._pending_compare[file_id] = {
        'filename': filename,
        'original_count': original_count,
        'deduped_count': len(deduped_rows),
        'dups_removed': dups_removed,
        'rows': deduped_rows,
        'threshold': 80
    }

    return jsonify({
        'success': True,
        'mode': 'dual',
        'file_id': file_id,
        'filename': filename,
        'original_count': original_count,
        'deduped_count': len(deduped_rows),
        'dups_removed': dups_removed,
        'detected_name_col': name_col_name,
        'detected_code_col': code_col_name,
        'swapped': swapped,
        'message': f'文件已上传（双列模式）：原始 {original_count} 条，去重后 {len(deduped_rows)} 条（去除重复 {dups_removed} 条）。识别方式："{name_col_name}"列为名称，"{code_col_name}"列为编号。'
    })


def _prepare_dual_mode(df, columns, filename):
    """双列模式：自动识别名称列/编号列，同行合并"""
    import re
    col_a_name = columns[0]
    col_b_name = columns[1]

    col_a = []
    col_b = []
    for _, row in df.iterrows():
        va = str(row[col_a_name]).strip()
        vb = str(row[col_b_name]).strip()
        if va.lower() == 'nan':
            va = ''
        if vb.lower() == 'nan':
            vb = ''
        col_a.append(va)
        col_b.append(vb)

    # 自动检测哪列是名称、哪列是标准号
    code_pattern = re.compile(r'^[A-Z]{2,3}(/[A-Z]+)?\s*\d')
    code_pattern_loose = re.compile(r'^[A-Z]{2,3}')

    def count_code_rows(values):
        cnt = 0
        for v in values:
            if not v:
                continue
            if code_pattern.match(v):
                cnt += 1
            elif code_pattern_loose.match(v) and re.search(r'\d', v):
                cnt += 1
        return cnt

    a_code_count = count_code_rows(col_a)
    b_code_count = count_code_rows(col_b)

    if b_code_count > a_code_count:
        name_col, code_col = col_a, col_b
        name_col_name, code_col_name = col_a_name, col_b_name
        swapped = True
    else:
        name_col, code_col = col_b, col_a
        name_col_name, code_col_name = col_b_name, col_a_name
        swapped = False

    # 同行合并：直接存 (name, code) 元组，避免后续 smart_parse 再拆一次
    raw_rows = []
    for name_val, code_val in zip(name_col, code_col):
        if not name_val and not code_val:
            continue
        # 清理编号中的杂音（NB/ 前缀等）
        clean_code = code_val.strip() if code_val else ''
        # 始终存储 (name, code) 元组
        raw_rows.append((name_val.strip() if name_val else '', clean_code))

    return _build_dual_result(raw_rows, filename, name_col_name, code_col_name, swapped)


@upload_bp.route('/api/upload-compare-prepare', methods=['POST'])
def upload_compare_prepare():
    """上传Excel文件，自动识别单列/双列模式，去重并暂存"""
    if 'file' not in request.files:
        return jsonify({'success': False, 'error': '未找到文件'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'error': '文件名为空'}), 400

    try:
        if file.filename.endswith('.csv'):
            df = _read_csv_safe(file, header=None)
        elif file.filename.lower().endswith('.xls') and not file.filename.lower().endswith('.xlsx'):
            return jsonify({'success': False, 'error': '不支持 .xls 格式，请转为 .xlsx 格式后重新上传'}), 400
        else:
            pd_lib = _get_pd()
            df = pd_lib.read_excel(file, header=None)

        # ------ 丢弃全空行（Excel 最大行数 1048575 空行性能杀手）------
        before_drop = len(df)
        df = df.dropna(how='all').reset_index(drop=True)
        _dropped = before_drop - len(df)
        if _dropped > 0:
            _log_error(f"[upload_compare_prepare] 丢弃 {_dropped} 行全空行，剩余 {len(df)} 行", None)

        # ------ 智能表头检测：判断第一行是真实表头还是数据行 ------
        columns = df.columns.tolist()
        if len(columns) < 1:
            return jsonify({'success': False, 'error': '文件至少需要一列数据'}), 400

        # 规范化关键词
        def _header_hint(col_name):
            s = str(col_name).strip().lower().replace('（', '(').replace('）', ')').replace(' ', '')
            return s

        # 检查第一行是否像表头（含"名称"/"编号"等关键词）
        _header_kw_all = ['标准(方法)名称', '标准方法名称', '方法名称', '标准名称', '名称',
                          '标准编号(含年号)', '标准编号含年号', '标准编号', '编号']
        _has_real_header = False
        if len(df) > 0:
            for col_idx in columns:
                v = str(df.iloc[0, col_idx]).strip()
                vn = _header_hint(v)
                for kw in _header_kw_all:
                    if vn == _header_hint(kw) or vn.startswith(_header_hint(kw)):
                        _has_real_header = True
                        break
                if _has_real_header:
                    break

        if _has_real_header:
            # 第一行是表头 → 提取列名，数据从第2行开始
            new_cols = []
            for col_idx in columns:
                v = str(df.iloc[0, col_idx]).strip()
                new_cols.append(v if v else f'Column_{col_idx}')
            df.columns = new_cols
            df = df.iloc[1:].reset_index(drop=True)
        else:
            # 第一行是数据（无表头文件）→ 使用泛用列名
            df.columns = [f'Column_{i}' for i in range(len(columns))]

        columns = df.columns.tolist()

        # ------ 智能列检测：根据表头匹配名称列和编号列 ------
        name_col = None
        code_col = None

        hints = {_header_hint(c): c for c in columns}

        # 按优先级匹配名称列
        for kw in ['标准(方法)名称', '标准方法名称', '方法名称', '标准名称', '名称']:
            for h, orig in hints.items():
                if h == _header_hint(kw) or h.startswith(_header_hint(kw)):
                    name_col = orig
                    break
            if name_col:
                break

        # 按优先级匹配编号列
        for kw in ['标准编号(含年号)', '标准编号含年号', '标准编号', '编号']:
            for h, orig in hints.items():
                if h == _header_hint(kw) or h.startswith(_header_hint(kw)):
                    if orig != name_col:  # 避免与名称列冲突
                        code_col = orig
                        break
            if code_col:
                break

        use_dual = False
        if name_col and code_col:
            # 精准匹配：直接使用识别到的名称列和编号列
            use_dual = True
        elif len(columns) >= 2:
            # 回退：检查第2列是否有有效数据
            second_col = columns[1]
            for _, row in df.iterrows():
                v2 = str(row[second_col]).strip()
                if v2 and v2.lower() != 'nan':
                    use_dual = True
                    break

        if use_dual:
            if name_col and code_col:
                return _prepare_dual_mode_direct(df, columns, file.filename, name_col, code_col)
            else:
                return _prepare_dual_mode(df, columns, file.filename)
        else:
            return _prepare_single_mode(df, columns, file.filename)

    except Exception as e:
        _log_error(f"[upload_compare_prepare] 文件={file.filename}", e)
        return jsonify({'success': False, 'error': f'{type(e).__name__}: {e}'}), 500


@upload_bp.route('/api/start-upload-compare', methods=['POST'])
def start_upload_compare():
    """第二步：启动异步模糊比对"""
    data = request.get_json()
    file_id = data.get('file_id', '')
    threshold = int(data.get('threshold', 80))

    if file_id not in config._pending_compare:
        return jsonify({'success': False, 'error': '文件不存在或已过期，请重新上传'}), 400

    # ---- 智能清理旧任务 ----
    if config._compare_progress['running']:
        if config._compare_thread is not None and not config._compare_thread.is_alive():
            # 旧线程已死但状态未清理 → 自动重置
            config._compare_progress['running'] = False
            config._compare_thread = None
            config._compare_stop_event = None
        elif config._compare_stop_event is not None:
            # 旧线程还在运行 → 发出停止信号并等待（最多 3 秒）
            config._compare_stop_event.set()
            config._compare_thread.join(timeout=3)
            config._compare_progress['running'] = False
            config._compare_thread = None
            config._compare_stop_event = None
        else:
            # 无线程引用可操作 → 允许强制覆盖
            config._compare_progress['running'] = False
            config._compare_thread = None
            config._compare_stop_event = None

    pending = config._pending_compare[file_id]
    pending['threshold'] = threshold

    config._compare_stop_event = threading.Event()
    # 重建整个进度字典（必须引号赋值以修改 config 模块中的引用）
    config._compare_progress = {
        'running': True,
        'file_id': file_id,
        'total': pending['deduped_count'],
        'current': 0,
        'progress': '正在准备比对...',
        'result': None,
        'error': None
    }

    def run_compare():
        try:
            # 开始前再检查一次是否被取消
            if config._compare_stop_event and config._compare_stop_event.is_set():
                return
            config._compare_progress['progress'] = '正在加载数据库...'

            conn = get_db()
            c = conn.cursor()
            c.execute("SELECT * FROM data_snapshots WHERE is_current = 1")
            db_data = [dict(r) for r in c.fetchall()]
            conn.close()

            # 预计算归一化数据
            db_data_normalized = []
            for row in db_data:
                _raw_code = normalize_text(row['standard_code'] or '')
                # 剥离 NB/ 前缀，与 smart_parse 提取的编码保持一致
                _norm_code = _raw_code[3:] if _raw_code.startswith('nb/') else _raw_code
                # 剥离修订/勘误/修改单后缀后的编码（用于核心号段比对）
                _norm_code_clean = _STRIP_AMD_COR_RE.sub('', _norm_code)
                _norm_code_clean = _STRIP_ED_VER_RE.sub('', _norm_code_clean)
                _norm_code_clean = _SMARTPARSE_XG_RE.sub('', _norm_code_clean)
                db_data_normalized.append({
                    '_row': row,
                    '_norm_name': normalize_text(row['standard_name']),
                    '_norm_code': _norm_code,
                    '_norm_code_clean': _norm_code_clean,
                    '_norm_combined': normalize_text(f"{row['standard_name']} {_norm_code}"),
                    '_code_digits': re.sub(r'[^\d]', '', _norm_code),
                    '_code_digits_clean': re.sub(r'[^\d]', '', _norm_code_clean),
                })

            # 构建编码前缀索引（按标准号首2字母分桶）
            import re as _idx_re
            db_index = {}
            for item in db_data_normalized:
                code = item['_norm_code']
                if code and len(code) >= 2:
                    prefix = code[:2]
                    if prefix.isascii():
                        prefix = prefix.upper()
                    else:
                        prefix = '__cn__'
                else:
                    prefix = '__other__'
                db_index.setdefault(prefix, []).append(item)

            config._compare_progress['progress'] = '正在进行模糊比对（多线程加速）...'
            total = len(pending['rows'])
            results = [None] * total
            progress_lock = threading.Lock()
            completed_count = 0

            def process_one(idx, cell_value):
                if isinstance(cell_value, tuple):
                    # 双列模式：直接使用预解析的 (name, code)
                    name, code = cell_value
                    input_value = f"{name} {code}".strip() if name or code else ''
                else:
                    # 单列模式：smart_parse 解析
                    input_value = cell_value
                    name, code = smart_parse(cell_value)
                best_match, score, match_name, match_code = fuzzy_match(
                    name, code, db_data_normalized, threshold, db_index=db_index
                )
                in_db = score >= threshold
                # NaN 防护：JSON 不支持 NaN/Infinity
                safe_score = round(score, 1)
                if math.isnan(safe_score) or math.isinf(safe_score):
                    safe_score = 0.0
                return idx, {
                    'input_value': input_value,
                    'input_name': name,
                    'input_code': code,
                    'in_database': in_db,
                    'match_score': safe_score,
                    'match_name': match_name or '',
                    'match_code': match_code or '',
                    'match_category': best_match['category'] if best_match else '',
                    'match_remark': best_match['remark'] if best_match else ''
                }

            # 自适应线程数：不超过 CPU 核数，且不超过 8
            from concurrent.futures import ThreadPoolExecutor, as_completed
            max_workers = min(8, (os.cpu_count() or 4))
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = {executor.submit(process_one, i, v): i for i, v in enumerate(pending['rows'])}
                for future in as_completed(futures):
                    # 收到停止信号 → 取消剩余任务
                    if config._compare_stop_event and config._compare_stop_event.is_set():
                        for f in futures:
                            f.cancel()
                        break
                    try:
                        idx, r = future.result()
                        results[idx] = r
                    except Exception as task_err:
                        # 单条比对失败不影响整体，写入占位结果
                        orig_idx = futures[future]
                        results[orig_idx] = {
                            'input_value': str(pending['rows'][orig_idx]) if orig_idx < len(pending['rows']) else '',
                            'input_name': '',
                            'input_code': '',
                            'in_database': False,
                            'match_score': 0,
                            'match_name': '',
                            'match_code': '',
                            'match_category': '',
                            'match_remark': ''
                        }
                        _log_error(f"[process_one] idx={orig_idx} 失败", task_err)
                    with progress_lock:
                        completed_count += 1
                        config._compare_progress['current'] = completed_count

            # 被取消时停止后续统计和入库
            if config._compare_stop_event and config._compare_stop_event.is_set():
                return

            # 统计
            matched_count = 0
            suspected_count = 0
            unmatched_count = 0
            for r in results:
                if r['in_database']:
                    matched_count += 1
                elif r['match_score'] >= 10:
                    if not r['input_code'] and r['match_score'] < 35:
                        unmatched_count += 1
                    else:
                        suspected_count += 1
                else:
                    unmatched_count += 1

            # 构建 excel_data（添加"比对状态"列，用于PDF导出）
            excel_data = []
            for r in results:
                row = dict(r)
                if r['in_database']:
                    row['比对状态'] = '在库'
                elif r['match_score'] >= 10 and r['match_name']:
                    # 无编号输入提高疑似门槛到35，避免纯名称弱匹配误判
                    if not r['input_code'] and r['match_score'] < 35:
                        row['比对状态'] = '不在库'
                    else:
                        row['比对状态'] = '疑似在库'
                else:
                    row['比对状态'] = '不在库'
                excel_data.append(row)

            # 立即返回结果给前端（PDF 导出和 DB 写入改为后台线程，避免前端长时间等待）
            config._compare_progress['progress'] = '比对完成'
            config._compare_progress['result'] = {
                'results': results,
                'total': len(results),
                'matched': matched_count,
                'unmatched': unmatched_count,
                'suspected': suspected_count,
                'result_file': None,   # PDF 后台生成中
                'history_id': None     # DB 后台写入中
            }
            config._compare_progress['running'] = False
            config._compare_thread = None
            config._compare_stop_event = None

            # 后台线程：生成 PDF + 写入数据库（不阻塞前端展示）
            _filename = pending['filename']
            _total = len(results)

            def _save_results_background():
                _result_fn = f"upload_compare_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
                _result_fp = config.DIFF_DIR / _result_fn
                pdf_ok = True
                try:
                    _export_func = _get_pdf_export()
                    _export_func(excel_data, _result_fp, {
                        'total': _total,
                        'matched': matched_count,
                        'unmatched': unmatched_count,
                        'suspected': suspected_count,
                    })
                except Exception as pdf_err:
                    _log_error("[run_compare] PDF 导出失败，但不影响比对结果", pdf_err)
                    _result_fn = None
                    pdf_ok = False

                conn = get_db()
                try:
                    c = conn.cursor()
                    c.execute('''
                        INSERT INTO upload_history (filename, total_items, matched_items, unmatched_items, suspected_items, result_file)
                        VALUES (?, ?, ?, ?, ?, ?)
                    ''', (_filename, _total, matched_count, unmatched_count, suspected_count, _result_fn))
                    history_id = c.lastrowid

                    detail_rows = [(history_id, r['input_value'], r['input_name'], r['input_code'],
                                   1 if r['in_database'] else 0, r['match_score'],
                                   r['match_name'], r['match_code'], r['match_category'], r['match_remark'])
                                  for r in results]
                    c.executemany('''
                        INSERT INTO upload_compare_details
                            (history_id, input_value, input_name, input_code, in_database, match_score, match_name, match_code, match_category, match_remark)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''', detail_rows)
                    conn.commit()
                except Exception as db_err:
                    _log_error("[run_compare] DB 写入失败", db_err)
                    history_id = None
                finally:
                    conn.close()

                # 更新进度对象：填充 PDF 文件名和 history_id
                if config._compare_progress.get('result'):
                    config._compare_progress['result']['result_file'] = _result_fn
                    config._compare_progress['result']['history_id'] = history_id

            threading.Thread(target=_save_results_background, daemon=True).start()

        except Exception as e:
            _log_error(f"[run_compare_thread] 文件={pending.get('filename', 'unknown')}", e)
            if not config._compare_stop_event or not config._compare_stop_event.is_set():
                config._compare_progress['error'] = f'{type(e).__name__}: {e}'
                config._compare_progress['running'] = False
        finally:
            # finally 仅在比对被停止时兜底把 running 置 False
            if config._compare_stop_event and config._compare_stop_event.is_set():
                config._compare_progress['running'] = False

    config._compare_thread = threading.Thread(target=run_compare, daemon=True)
    config._compare_thread.start()

    return jsonify({'success': True, 'message': '比对任务已启动'})


@upload_bp.route('/api/upload-compare-status', methods=['GET'])
def upload_compare_status():
    """获取比对进度"""
    return jsonify(config._compare_progress)


@upload_bp.route('/api/reset-compare', methods=['POST'])
def reset_compare():
    """手动重置比对任务状态（用于超时/卡住后恢复）"""

    if config._compare_progress['running']:
        # 发出停止信号
        if config._compare_stop_event is not None:
            config._compare_stop_event.set()
        # 等待线程结束（最多 2 秒）
        if config._compare_thread is not None and config._compare_thread.is_alive():
            config._compare_thread.join(timeout=2)

    config._compare_progress = {
        'running': False,
        'file_id': None,
        'total': 0,
        'current': 0,
        'progress': '',
        'result': None,
        'error': None
    }
    config._compare_thread = None
    config._compare_stop_event = None

    return jsonify({'success': True, 'message': '比对任务已重置'})


@upload_bp.route('/api/download-upload-result/<filename>', methods=['GET'])
def download_upload_result(filename):
    """下载上传比对结果"""
    filepath = config.DIFF_DIR / filename
    if filepath.exists():
        return send_file(str(filepath), as_attachment=True)
    return jsonify({'error': '文件不存在'}), 404
