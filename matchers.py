# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""模糊比对引擎 (fuzzy_match)"""

import re, math
from utils import (
    _get_fuzz, normalize_text,
    _STRIP_AMD_COR_RE, _STRIP_ED_VER_RE, _SMARTPARSE_XG_RE, _BARE_AMD_COR_RE,
)
from parsers import _has_modification, _extract_std_prefix, _prefix_family

_CROSS_FAMILY_PENALTY = 30


def fuzzy_match(name, code, db_data_normalized, threshold=80, db_index=None):
    """模糊匹配：在数据库中进行模糊比对"""
    fuzz, process = _get_fuzz()
    best_score = 0
    best_match = None

    search_key = normalize_text(f"{name} {code}")
    search_name = normalize_text(name) if name else ''
    search_code = normalize_text(code) if code else ""
    if search_code.startswith('nb/'):
        search_code = search_code[3:].strip()
        search_key = normalize_text(f"{name} {search_code}")

    # ---------- 候选集选择：按编码前缀分桶 ----------
    if db_index and search_code and len(search_code) >= 2:
        prefix = search_code[:2]
        if prefix.isascii():
            prefix = prefix.upper()
        else:
            prefix = '__cn__'
        candidates = list(db_index.get(prefix, []))

        has_chinese = bool(search_name and re.search(r'[\u4e00-\u9fff]', search_name))
        if has_chinese and prefix != '__cn__':
            _cn = db_index.get('__cn__')
            if _cn:
                candidates.extend(_cn)
        _other = db_index.get('__other__')
        if _other:
            candidates.extend(_other)
        if not candidates:
            candidates = db_data_normalized
    else:
        candidates = db_data_normalized

    # ---------- 预计算搜索常量 ----------
    _quicks = []
    for _i in range(min(3, len(search_key) - 2)):
        _q = search_key[_i:_i + 3]
        if len(_q) == 3 and _q not in _quicks:
            _quicks.append(_q)
    if not _quicks and len(search_key) >= 3:
        _quicks = [search_key[:3]]
    if search_code:
        _cd_all = re.sub(r'[^\d]', '', search_code)
        if len(_cd_all) >= 5:
            _cq5 = _cd_all[:5]
            if _cq5 not in _quicks:
                _quicks.append(_cq5)

    _num_quicks = []
    if search_code:
        _cd = re.sub(r'[^\d]', '', search_code)
        if len(_cd) >= 3:
            for _ni in range(min(3, len(_cd) - 2)):
                _nq = _cd[_ni:_ni + 3]
                if _nq not in _num_quicks:
                    _num_quicks.append(_nq)

    # 预提取搜索编号的核心数字组
    _search_code_clean = search_code
    if search_code:
        _search_code_clean = _STRIP_AMD_COR_RE.sub('', search_code)
        _search_code_clean = _STRIP_ED_VER_RE.sub('', _search_code_clean)
        _search_code_clean = _SMARTPARSE_XG_RE.sub('', _search_code_clean)
    s_nums_raw = re.findall(r'\d+', _search_code_clean) if _search_code_clean else []
    _s_core_nums = list(s_nums_raw)
    _s_year = None
    if s_nums_raw and len(s_nums_raw[-1]) == 4:
        try:
            yr = int(s_nums_raw[-1])
            if 1900 <= yr <= 2100:
                _s_core_nums = s_nums_raw[:-1]
                _s_year = yr
        except Exception:
            pass
    _s_core_joined = ''.join(_s_core_nums)

    # 大桶加速
    _code_num_prefix = ''
    if len(candidates) > 2000 and search_code:
        _cd = re.sub(r'[^\d]', '', search_code)
        if len(_cd) >= 5:
            _code_num_prefix = _cd[:5]
        elif len(_cd) >= 3:
            _code_num_prefix = _cd[:3]

    # ---------- Phase 1: 快速扫描 ----------
    _scored = set()
    _phase1_top = []
    _LOWER_BOUND = max(20, threshold * 0.55)

    for item in candidates:
        db_combined = item['_norm_combined']
        passed = False
        for _q in _quicks:
            if _q in db_combined:
                passed = True
                break
        if not passed and _num_quicks:
            _nc = item['_norm_code']
            for _nq in _num_quicks:
                if _nq in _nc:
                    passed = True
                    break
        if not passed:
            continue
        if _code_num_prefix and _code_num_prefix not in item['_code_digits']:
            continue

        _scored.add(item['_row']['id'])

        # 编号号段硬门槛（Phase 1 快速版）
        if _s_core_joined and search_code:
            db_core = item.get('_code_digits_clean', item['_code_digits'])
            if len(db_core) >= 4:
                _try_core = db_core
                if len(db_core) >= 4:
                    _tail4 = db_core[-4:]
                    try:
                        _ty = int(_tail4)
                        if 1900 <= _ty <= 2100:
                            _try_core = db_core[:-4]
                    except Exception:
                        pass
                if not (_try_core.startswith(_s_core_joined) or _s_core_joined.startswith(_try_core)):
                    continue

        combined = fuzz.partial_ratio(search_key, db_combined)
        if combined >= _LOWER_BOUND:
            _phase1_top.append((combined, item))

        # 超高置信度提前终止
        if combined >= threshold + 15:
            _skip_early = False
            if _s_core_nums and search_code:
                _d_code_clean = item.get('_norm_code_clean', item['_norm_code'])
                _d_nums = re.findall(r'\d+', _d_code_clean)
                _d_core_nums = list(_d_nums)
                _d_year = None
                if _d_nums and len(_d_nums[-1]) == 4:
                    try:
                        yr = int(_d_nums[-1])
                        if 1900 <= yr <= 2100:
                            _d_core_nums = _d_nums[:-1]
                            _d_year = yr
                    except Exception:
                        pass
                if _d_core_nums and _s_core_nums != _d_core_nums:
                    _skip_early = True
                elif _s_year is not None and _d_year is not None and _d_year != _s_year:
                    _skip_early = True
            if not _skip_early:
                _early_input_mod = _has_modification(search_code, search_name)
                _early_db_mod = _has_modification(item['_norm_code'], item['_norm_name'])
                if _early_input_mod != _early_db_mod:
                    _skip_early = True
            if not _skip_early:
                _phase1_top = [(combined, item)]
                break

    # ---------- Phase 2: Top-K 详细评分 ----------
    def _extract_core_and_year(db_code_str):
        _cleaned = _STRIP_AMD_COR_RE.sub('', db_code_str)
        _cleaned = _STRIP_ED_VER_RE.sub('', _cleaned)
        _cleaned = _SMARTPARSE_XG_RE.sub('', _cleaned)
        d_nums = re.findall(r'\d+', _cleaned)
        d_core = list(d_nums)
        d_year = None
        if d_nums and len(d_nums[-1]) == 4:
            try:
                yr = int(d_nums[-1])
                if 1900 <= yr <= 2100:
                    d_core = d_nums[:-1]
                    d_year = yr
            except Exception:
                pass
        return d_core, d_year

    _TOPK = 20
    if _phase1_top:
        _phase1_top.sort(key=lambda x: x[0], reverse=True)
        for combined_raw, item in _phase1_top[:_TOPK]:
            db_name = item['_norm_name']
            db_code = item['_norm_code']
            if db_code.startswith('nb/'):
                db_code = db_code[3:].strip()

            # 编号号段硬门槛
            if search_code and db_code and _s_core_nums:
                _d_core_nums, _d_year = _extract_core_and_year(db_code)
                if _d_core_nums and _s_core_nums != _d_core_nums:
                    _min_len = min(len(_s_core_nums), len(_d_core_nums))
                    if _s_core_nums[:_min_len] != _d_core_nums[:_min_len]:
                        continue

            # 修改单/勘误差异检测
            input_has_mod = _has_modification(search_code, search_name)
            db_has_mod = _has_modification(item['_norm_code'], item['_norm_name'])
            if input_has_mod and not db_has_mod:
                continue

            # 中文标准编码但DB无编码
            if search_code and not db_code and any('\u4e00' <= c <= '\u9fff' for c in search_code):
                continue

            # 详细评分
            name_only_score = fuzz.partial_ratio(search_name, db_name) if search_name else 0
            code_only_score = fuzz.partial_ratio(search_code, db_code) if search_code else 0
            token_score = fuzz.token_sort_ratio(search_name, db_name) if (search_name and len(search_name) >= 4 and len(db_name) >= 4) else 0
            combined_score = name_only_score * 0.45 + code_only_score * 0.45 + token_score * 0.10
            combined_score = max(combined_score, combined_raw)

            # 年份差异
            if search_code and db_code and _s_core_nums:
                _d_core_nums, _d_year = _extract_core_and_year(db_code)
                if _d_core_nums and _s_core_nums == _d_core_nums:
                    if _s_year is not None and _d_year is not None and _s_year != _d_year:
                        if combined_score >= threshold:
                            combined_score = threshold - 0.1

            # 子编号差异惩罚
            if _s_core_nums and _d_core_nums and len(_s_core_nums) != len(_d_core_nums):
                combined_score = combined_score - 5

            # 跨类型前缀惩罚
            if search_code and db_code:
                input_pfx = _extract_std_prefix(search_code)
                db_pfx = _extract_std_prefix(item['_norm_code'])
                if input_pfx and db_pfx:
                    input_fam = _prefix_family(input_pfx)
                    db_fam = _prefix_family(db_pfx)
                    if (input_fam == 'intl' and db_fam == 'cn') or (input_fam == 'cn' and db_fam == 'intl'):
                        combined_score = combined_score - _CROSS_FAMILY_PENALTY
                    elif input_fam == 'intl' and db_fam == 'intl' and input_pfx != db_pfx:
                        if _s_core_nums and _d_core_nums and _s_core_nums != _d_core_nums:
                            combined_score = combined_score - 25

            if combined_score > best_score:
                best_score = combined_score
                best_match = item['_row']
                if best_score >= threshold:
                    break

    # 回退：输入含修改单/勘误 → 剥离后重试
    if best_score < threshold and search_code:
        input_has_mod = _has_modification(search_code, search_name)
        if input_has_mod:
            _retry_name = search_name
            _retry_name = re.sub(r'cor[.\s]*\d*', '', _retry_name, flags=re.IGNORECASE)
            _retry_name = re.sub(r'\u52d8\u8bef\u8868?\d*', '', _retry_name)
            _retry_name = re.sub(r'\u7b2c?\d+\u53f7\u4fee\u6539\u5355', '', _retry_name)
            _retry_name = re.sub(r'(?:\u53ca\u5176|\u4ee5\u53ca)?\u4fee\u6539\u5355.*$', '', _retry_name)
            _retry_name = _BARE_AMD_COR_RE.sub('', _retry_name)
            _retry_name = _retry_name.strip()

            _retry_code = search_code
            _retry_code = _STRIP_AMD_COR_RE.sub('', _retry_code)
            _retry_code = _SMARTPARSE_XG_RE.sub('', _retry_code)
            _retry_code = _STRIP_ED_VER_RE.sub('', _retry_code)
            _retry_code = re.sub(r'\u52d8\u8bef\u8868?\d*', '', _retry_code).strip()
            _retry_code = re.sub(r'\u7b2c?\d+\u53f7\u4fee\u6539\u5355', '', _retry_code).strip()
            _retry_code = re.sub(r'cor[.\s]*\d*', '', _retry_code, flags=re.IGNORECASE).strip()

            if _retry_name != search_name or _retry_code != search_code:
                _retry_match, _retry_score, _retry_name_r, _retry_code_r = fuzzy_match(
                    _retry_name, _retry_code, db_data_normalized, threshold=threshold, db_index=db_index
                )
                if _retry_score > best_score:
                    return _retry_match, _retry_score, _retry_name_r, _retry_code_r

    # 回退2：子编号剥离重试
    if best_score < threshold and search_code and _s_core_nums and len(_s_core_nums) > 1:
        _retry_code = search_code
        _last_num = _s_core_nums[-1]
        _retry_code = re.sub(r'[.\-\u2014]' + re.escape(_last_num) + r'(?=$|[.\-\u2014:])', '', _retry_code, count=1)
        if _retry_code != search_code:
            _retry_match, _retry_score, _retry_name_r, _retry_code_r = fuzzy_match(
                search_name, _retry_code, db_data_normalized, threshold=threshold, db_index=db_index
            )
            if _retry_score > best_score:
                return _retry_match, _retry_score, _retry_name_r, _retry_code_r

    if best_score >= threshold:
        return best_match, best_score, best_match['standard_name'], best_match['standard_code']
    if best_match and best_score >= 10:
        return best_match, best_score, best_match['standard_name'], best_match['standard_code']
    return None, 0, None, None
