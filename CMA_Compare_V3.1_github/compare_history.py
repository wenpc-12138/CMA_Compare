# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""能力库更新历史比对引擎 + 结果保存"""

import time as _time
import re as _phase_re
import threading
from collections import defaultdict as _defaultdict
from difflib import SequenceMatcher as _SM

from database import get_db
from config import DIFF_DIR
from utils import normalize_text

# PDF 导出函数（延迟导入避免循环引用）
_export_beautiful_pdf_diff = None
_export_beautiful_pdf_upload = None

def _get_pdf_export():
    global _export_beautiful_pdf_diff, _export_beautiful_pdf_upload
    if _export_beautiful_pdf_diff is None:
        from pdf_export import export_diff_pdf as _f1, export_compare_pdf as _f2
        _export_beautiful_pdf_diff = _f1
        _export_beautiful_pdf_upload = _f2
    return _export_beautiful_pdf_diff, _export_beautiful_pdf_upload


def _extract_core_number(code):
    """提取标准核心编号"""
    if not code:
        return ''
    c = normalize_text(code)
    m = _phase_re.search(r'(\d[\d.]*)', c)
    if m:
        core = m.group(1).replace('.', '')
        if core and len(core) >= 2:
            return core[:8] if len(core) > 8 else core
    return ''


def _build_adjust_desc(p_name, p_code, p_category, p_remark,
                       c_name, c_code, c_category, c_remark):
    """生成调整说明"""
    changed = []
    if normalize_text(p_name) != normalize_text(c_name):
        changed.append('\u6807\u51c6(\u65b9\u6cd5)\u540d\u79f0')
    if normalize_text(p_code) != normalize_text(c_code):
        changed.append('\u6807\u51c6\u7f16\u53f7(\u542b\u5e74\u53f7)/\u6587\u4ef6\u53f7')
    if (p_category or '') != (c_category or ''):
        changed.append('\u9886\u57df')
    if (p_remark or '') != (c_remark or ''):
        changed.append('\u5907\u6ce8')
    return '\u3001'.join(changed) if changed else ''


def _load_batch_snapshots(c, batch_id):
    """批量加载批次快照"""
    c.execute('''SELECT standard_name, standard_code, remark, category
                 FROM data_snapshots WHERE batch_id = ? ORDER BY category''', (batch_id,))
    return [dict(r) for r in c.fetchall()]


def compare_data(prev_batch_id, curr_batch_id):
    """能力库更新历史比对 - 以标准编号为主键"""
    _t0 = _time.time()

    conn = get_db()
    c = conn.cursor()
    prev_rows = _load_batch_snapshots(c, prev_batch_id)
    curr_rows = _load_batch_snapshots(c, curr_batch_id)
    conn.close()

    prev_dict = {}
    for r in prev_rows:
        key = (normalize_text(r['standard_name']), normalize_text(r['standard_code']))
        prev_dict[key] = (r['standard_name'], r['standard_code'], r['remark'], r['category'])

    curr_dict = {}
    for r in curr_rows:
        key = (normalize_text(r['standard_name']), normalize_text(r['standard_code']))
        curr_dict[key] = (r['standard_name'], r['standard_code'], r['remark'], r['category'])

    prev_keys_all = set(prev_dict.keys())
    curr_keys_all = set(curr_dict.keys())
    reclassified_prev = set()
    reclassified_curr = set()
    results = []

    # Phase 1: CODE-ONLY 精确匹配
    prev_by_code = _defaultdict(list)
    for k, (on, oc, rk, cat) in prev_dict.items():
        nc = k[1]
        if nc:
            prev_by_code[nc].append((k, on, oc, rk, cat))

    curr_by_code = _defaultdict(list)
    for k, (on, oc, rk, cat) in curr_dict.items():
        nc = k[1]
        if nc:
            curr_by_code[nc].append((k, on, oc, rk, cat))

    common_codes = set(prev_by_code.keys()) & set(curr_by_code.keys())
    for nc in common_codes:
        p_entries = prev_by_code[nc]
        c_entries = curr_by_code[nc]

        if len(p_entries) == 1 and len(c_entries) == 1:
            pk, p_name, p_code, p_remark, p_category = p_entries[0]
            ck, c_name, c_code, c_remark, c_category = c_entries[0]
            reclassified_prev.add(pk)
            reclassified_curr.add(ck)
            adjust = _build_adjust_desc(p_name, p_code, p_category, p_remark,
                                        c_name, c_code, c_category, c_remark)
            if adjust:
                results.append({
                    'category': c_category, 'change_type': '\u4fee\u6539',
                    'standard_name': c_name, 'standard_code': c_code,
                    'remark': c_remark or '',
                    'prev_name': p_name, 'prev_code': p_code,
                    'prev_category': p_category, 'prev_remark': p_remark or '',
                    'adjust_desc': adjust,
                })
        elif len(p_entries) <= 30 and len(c_entries) <= 30:
            pending_p = [e for e in p_entries if e[0] not in reclassified_prev]
            pending_c = [e for e in c_entries if e[0] not in reclassified_curr]
            matched_c = set()
            for pk, pn, pc, prk, pcat in pending_p:
                p_nn = normalize_text(pn)
                for ck, cn, cc, crk, ccat in pending_c:
                    if ck in matched_c:
                        continue
                    if p_nn == normalize_text(cn):
                        matched_c.add(ck)
                        reclassified_prev.add(pk)
                        reclassified_curr.add(ck)
                        adjust = _build_adjust_desc(pn, pc, pcat, prk, cn, cc, ccat, crk)
                        if adjust:
                            results.append({
                                'category': ccat, 'change_type': '\u4fee\u6539',
                                'standard_name': cn, 'standard_code': cc,
                                'remark': crk or '',
                                'prev_name': pn, 'prev_code': pc,
                                'prev_category': pcat, 'prev_remark': prk or '',
                                'adjust_desc': adjust,
                            })
                        break

    # Phase 2: 编号前缀变体匹配
    _CN_PREFIX_MAP = {
        'gb/t': ['gb'], 'gbz/t': ['gbz'], 'gb/z/t': ['gb/z'],
        'hg/t': ['hg'], 'jb/t': ['jb'], 'jg/t': ['jg'],
        'qb/t': ['qb'], 'jc/t': ['jc'], 'hb/t': ['hb'],
    }
    _CN_PREFIX_REV = {}
    for _k, _vs in _CN_PREFIX_MAP.items():
        for _v in _vs:
            _CN_PREFIX_REV.setdefault(_v, []).append(_k)
    _CN_PREFIX_REV.setdefault('ga', []).append('xf')
    _CN_PREFIX_REV.setdefault('xf', []).append('ga')
    _CN_PREFIX_MAP.setdefault('ga/t', ['xf'])
    _CN_PREFIX_MAP.setdefault('xf/t', ['ga'])

    def _code_variants(nc):
        variants = set()
        variants.add(nc)

        # --- 去除尾部 (YYYY) 年份后缀（如 JC/T935-2004(2010) -> JC/T935-2004）---
        nc_clean = _phase_re.sub(r'\(\d{4}\)\s*$', '', nc)
        if nc_clean != nc:
            variants.add(nc_clean)

        # --- 标准 __STRIP__ 变体 ---
        _stripped = _phase_re.sub(r'[^a-z0-9]', '', nc_clean)
        if _stripped and len(_stripped) >= 4:
            variants.add('__STRIP__' + _stripped)

        # --- 国际标准 (IEC/ISO/EN 等)：去除修订后缀与年份 ---
        _intl_re = (
            r'^(?:iec|en|iso|bs|din|nf|jis|as|csa|une|uni|ss|nen|ns|sfs|ds'
            r'|astm|ansi|ieee|aatcc|aoac|api|asme|aws|cac|cen|fda|ipc|isa|itu'
            r'|nist|oiml|sae|ul|usp|epa|fcc|ich'
            r'|iects|iectr|iecpas|iecex|isots|isotr|isopas'
            r')'
        )
        if _phase_re.match(_intl_re, nc_clean, _phase_re.IGNORECASE):
            # 去除所有 AMD/Amd/Cor/A 修订后缀（含紧跟的 :年份）
            _amd_re = _phase_re.compile(
                r'[+:]\s*(?:AMD|Amd|Cor|A)\d+[a-zA-Z]?(?::\d+)?',
                flags=_phase_re.IGNORECASE
            )
            nc_noamd = _amd_re.sub('', nc_clean)
            if nc_noamd != nc_clean:
                _sn = _phase_re.sub(r'[^a-z0-9]', '', nc_noamd)
                if _sn and len(_sn) >= 4:
                    variants.add('__STRIP__' + _sn)

            # 对国际标准始终生成去除主年份后缀 :YYYY 的纯基准变体
            # （无论是否有 AMD，都生成，用于跨年份/跨版本匹配）
            nc_base = _phase_re.sub(r':\d{4}\s*$', '', nc_noamd)
            if nc_base != nc_noamd:
                _sb = _phase_re.sub(r'[^a-z0-9]', '', nc_base)
                if _sb and len(_sb) >= 4:
                    variants.add('__STRIP__' + _sb)

            # 标准化 +A 为 +AMD（如 +A1:2022 -> +AMD1:2022）
            nc_amd_norm = _phase_re.sub(
                r'\+(A)(\d+)', r'+AMD\2',
                nc_clean, flags=_phase_re.IGNORECASE
            )
            if nc_amd_norm != nc_clean:
                _sa = _phase_re.sub(r'[^a-z0-9]', '', nc_amd_norm)
                if _sa and len(_sa) >= 4:
                    variants.add('__STRIP__' + _sa)

        # --- 中文国标/行标前缀变体 ---
        for _pwt, _pwol in _CN_PREFIX_MAP.items():
            _m = _phase_re.match(r'^' + _phase_re.escape(_pwt) + r'(\d.*)', nc_clean)
            if _m:
                for _wot in _pwol:
                    variants.add(_wot + _m.group(1))
                break
        for _pwo, _pwl in _CN_PREFIX_REV.items():
            _has_t = any(nc_clean.startswith(_k) for _k in _CN_PREFIX_MAP if _k.startswith(_pwo) and _k != _pwo)
            if _has_t:
                continue
            _m = _phase_re.match(r'^' + _phase_re.escape(_pwo) + r'(\d.*)', nc_clean)
            if _m:
                for _wt in _pwl:
                    variants.add(_wt + _m.group(1))
                break

        return list(variants)

    remaining_prev = prev_keys_all - reclassified_prev
    remaining_curr = curr_keys_all - reclassified_curr

    prev_variant_index = _defaultdict(list)
    for k in remaining_prev:
        nc = k[1]
        if nc:
            for v in _code_variants(nc):
                prev_variant_index[v].append(k)

    curr_variant_index = _defaultdict(list)
    for k in remaining_curr:
        nc = k[1]
        if nc:
            for v in _code_variants(nc):
                curr_variant_index[v].append(k)

    common_variants = set(prev_variant_index.keys()) & set(curr_variant_index.keys())
    common_variants -= common_codes.intersection(common_variants)

    for v in common_variants:
        p_keys = [k for k in prev_variant_index[v] if k not in reclassified_prev]
        c_keys = [k for k in curr_variant_index[v] if k not in reclassified_curr]
        if not p_keys or not c_keys:
            continue
        if len(p_keys) == 1 and len(c_keys) == 1:
            pk, ck = p_keys[0], c_keys[0]
            p_name, p_code, p_remark, p_category = prev_dict[pk]
            c_name, c_code, c_remark, c_category = curr_dict[ck]

            p_nn = normalize_text(p_name)
            c_nn = normalize_text(c_name)
            if p_nn != c_nn:
                name_sim = _SM(None, p_nn, c_nn).ratio()
                if name_sim < 0.70:
                    continue

            reclassified_prev.add(pk)
            reclassified_curr.add(ck)
            adjust = _build_adjust_desc(p_name, p_code, p_category, p_remark,
                                        c_name, c_code, c_category, c_remark)
            if not adjust:
                adjust = '\u6807\u51c6\u7f16\u53f7(\u542b\u5e74\u53f7)/\u6587\u4ef6\u53f7'
            results.append({
                'category': c_category, 'change_type': '\u4fee\u6539',
                'standard_name': c_name, 'standard_code': c_code,
                'remark': c_remark or '',
                'prev_name': p_name, 'prev_code': p_code,
                'prev_category': p_category, 'prev_remark': p_remark or '',
                'adjust_desc': adjust,
            })

    # 纯新增
    for k in (curr_keys_all - reclassified_curr):
        on, oc, or_, cat = curr_dict[k]
        results.append({
            'category': cat, 'change_type': '\u65b0\u589e',
            'standard_name': on, 'standard_code': oc, 'remark': or_ or ''
        })

    # 纯删除
    for k in (prev_keys_all - reclassified_prev):
        on, oc, or_, cat = prev_dict[k]
        results.append({
            'category': cat, 'change_type': '\u5220\u9664',
            'standard_name': on, 'standard_code': oc, 'remark': or_ or ''
        })

    _elapsed = _time.time() - _t0
    print(f"[compare_data] \u6bd4\u5bf9\u5b8c\u6210\uff0c\u5171 {len(results)} \u6761\u7ed3\u679c\uff0c\u8017\u65f6 {_elapsed:.2f}s")

    return results


def save_comparison_results(prev_batch_id, curr_batch_id, results):
    """保存比对结果到数据库和文件"""
    conn = get_db()
    c = conn.cursor()

    c.execute("SELECT batch_date FROM upload_batches WHERE id = ?", (prev_batch_id,))
    prev_batch = c.fetchone()
    c.execute("SELECT batch_date FROM upload_batches WHERE id = ?", (curr_batch_id,))
    curr_batch = c.fetchone()

    prev_date_str = prev_batch[0] if prev_batch else str(prev_batch_id)
    curr_date_str = curr_batch[0] if curr_batch else str(curr_batch_id)

    BATCH_SIZE = 500
    row_buf = []
    for r in results:
        row_buf.append((
            curr_batch_id, prev_batch_id, curr_date_str, prev_date_str,
            r['category'], r['change_type'], r['standard_name'],
            r['standard_code'], r.get('remark', ''),
            r.get('prev_code', ''), r.get('curr_code', ''),
            r.get('prev_name', ''), r.get('prev_category', ''),
            r.get('prev_remark', ''), r.get('adjust_desc', '')
        ))
        if len(row_buf) >= BATCH_SIZE:
            c.executemany('''
                INSERT INTO comparison_history
                    (curr_batch_id, prev_batch_id, snapshot_date, prev_snapshot_date,
                     category, change_type, standard_name, standard_code, remark,
                     prev_code, curr_code, prev_name, prev_category, prev_remark, adjust_desc)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', row_buf)
            row_buf = []
    if row_buf:
        c.executemany('''
            INSERT INTO comparison_history
                (curr_batch_id, prev_batch_id, snapshot_date, prev_snapshot_date,
                 category, change_type, standard_name, standard_code, remark,
                 prev_code, curr_code, prev_name, prev_category, prev_remark, adjust_desc)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', row_buf)

    conn.commit()
    conn.close()

    safe_curr = curr_date_str.replace(':', '-').replace(' ', '_')
    safe_prev = prev_date_str.replace(':', '-').replace(' ', '_')
    filename = f"diff_{safe_curr}_vs_{safe_prev}.pdf"
    filepath = DIFF_DIR / filename

    _results_copy = results[:]
    _export_pdf, _ = _get_pdf_export()  # 差异比对报告（export_diff_pdf）
    threading.Thread(target=lambda: _export_pdf(_results_copy, filepath, {'total': len(_results_copy)}),
                     daemon=True).start()

    return filename
