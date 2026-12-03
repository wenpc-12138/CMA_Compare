# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""标准编号/名称智能解析 (smart_parse)"""

import re
from utils import (
    _get_pd, normalize_text, _strip_punct,
    _STANDARD_CODE_PREFIXES, _GENE_STRAIN_PREFIXES,
    _INTL_FAMILY_PREFIXES, _CN_FAMILY_PREFIXES, _CROSS_FAMILY_PENALTY,
    _SMARTPARSE_APPENDIX_RE, _SMARTPARSE_XG_RE, _SMARTPARSE_CODE_RE,
    _STRIP_AMD_COR_RE, _STRIP_ED_VER_RE, _BARE_AMD_COR_RE,
    _CHINESE_STD_RE, _STRIP_PUNCT_RE, _STRIP_NB_TAIL_RE,
    _GENE_STRAIN_PATTERN_RE,
)


def _extract_std_prefix(code_str):
    """从标准编码提取类型前缀"""
    if not code_str:
        return ''
    m = re.match(r'^([\u4e00-\u9fff]+)', code_str)
    if m:
        return m.group(1)
    m = re.match(r'^([A-Za-z]+)', code_str)
    if m:
        return m.group(1).upper()
    return ''


def _prefix_family(pfx):
    """返回前缀所属族系: 'intl' | 'cn' | 'other'"""
    if pfx in _INTL_FAMILY_PREFIXES:
        return 'intl'
    if pfx in _CN_FAMILY_PREFIXES:
        return 'cn'
    if pfx and re.match(r'^[\u4e00-\u9fff]+$', pfx):
        return 'cn'
    return 'other'


def _has_modification(code, name):
    """检测标准是否包含修改单/勘误/修订标识"""
    if code:
        if _SMARTPARSE_XG_RE.search(code):
            return True
        if _STRIP_AMD_COR_RE.search(code):
            return True
    if name:
        if _SMARTPARSE_XG_RE.search(name):
            return True
        if _STRIP_AMD_COR_RE.search(name):
            return True
        if _BARE_AMD_COR_RE.search(name):
            return True
        if '\u4fee\u6539\u5355' in name:
            return True
        if '\u52d8\u8bef' in name:
            return True
    return False


def smart_parse(cell_value):
    """从单元格中智能提取标准名称和编号"""
    if not isinstance(cell_value, str):
        cell_value = str(cell_value)

    # 0. 全角字符转半角
    result_chars = []
    for ch in cell_value:
        code_pt = ord(ch)
        if 0xFF01 <= code_pt <= 0xFF5E:
            result_chars.append(chr(code_pt - 0xFEE0))
        elif code_pt == 0x3000:
            result_chars.append(' ')
        else:
            result_chars.append(ch)
    cell_value = ''.join(result_chars)

    # 1. 去除书名号
    text = cell_value.replace('\u300a', ' ').replace('\u300b', ' ').strip()
    text = re.sub(r'\s+', ' ', text)
    text_len = len(text)

    # 2. 优先检测中文标准编号
    cn_tuples = []
    for m in _CHINESE_STD_RE.finditer(text):
        raw = m.group(0).strip()
        inst = m.group(1) or ''
        if m.group(2):
            num1, num2, year = m.group(2), m.group(3), m.group(4)
            _rest = raw[len(inst):]
            _gongao_m = re.match(r'\s*(\u516c\u544a|\u901a\u77e5|\u901a\u544a)', _rest)
            _gongao = _gongao_m.group(1) if _gongao_m else ''
            pure = f"{inst}{_gongao}\u7b2c{num1}\u53f7-{num2}-{year}"
        elif m.group(5) or m.group(6):
            year, num = (m.group(5) or ''), m.group(6)
            _rest = raw[len(inst):]
            _gongao_m = re.match(r'\s*(\u516c\u544a|\u901a\u77e5|\u901a\u544a)', _rest)
            _gongao = _gongao_m.group(1) if _gongao_m else ''
            pure = f"{inst}{_gongao}{year + '\u5e74' if year else ''}\u7b2c{num}\u53f7"
        elif m.group(7) and m.group(8):
            year, num = m.group(7), m.group(8)
            pure = f"{inst}[{year}]{num}\u53f7"
        elif m.group(9) and m.group(10):
            year, num = m.group(9), m.group(10)
            pure = f"{inst}\u53d1[{year}]{num}\u53f7"
        elif m.group(11) and m.group(12) and m.group(13):
            num, sub, year = m.group(11), m.group(12), m.group(13)
            pure = f"{inst}{num}\u53f7\u516c\u544a-{sub}-{year}"
        else:
            continue
        cn_score = 120 + len(raw)
        cn_tuples.append((cn_score, m.start(), m.end(), raw, pure))

    if len(cn_tuples) > 1:
        cn_tuples = [max(cn_tuples, key=lambda x: x[2])]

    # 3. 收集 ASCII 候选编号
    ascii_tuples = []
    for m in _SMARTPARSE_CODE_RE.finditer(text):
        raw = m.group(0).strip()
        prefix_match = re.match(r'^([A-Z]{2,})', raw, re.IGNORECASE)
        prefix = (prefix_match.group(1).upper() if prefix_match else '').rstrip()

        is_gene_strain = False
        if prefix and _GENE_STRAIN_PATTERN_RE.search(raw):
            is_gene_strain = True

        score = 0
        if prefix in _STANDARD_CODE_PREFIXES:
            score += 100
        if is_gene_strain:
            score -= 60
        if re.search(r'[\.\-\u2014:]\d{4}\b', raw):
            score += 50
        if m.start() > text_len * 0.5:
            score += 30
        score += len(re.sub(r'\s+', '', raw))
        ascii_tuples.append((score, m.start(), m.end(), raw, None))

    # 4. 合并候选
    all_tuples = cn_tuples + ascii_tuples
    if not all_tuples:
        return text.strip(), ''

    all_tuples.sort(key=lambda x: x[0], reverse=True)
    best_score, code_start, code_end, full_code_match, pre_built = all_tuples[0]

    if best_score < 50:
        return text.strip(), ''

    # 5. 提取纯编号
    if pre_built is not None:
        pure_code = pre_built
    else:
        pure_code = _SMARTPARSE_APPENDIX_RE.sub('', full_code_match).strip()

    # 5a. 扩展 Q/ 前缀
    if code_start >= 2:
        prefix_check = text[code_start-2:code_start].strip().upper()
        if prefix_check == 'Q/':
            code_start -= 2
            pure_code = text[code_start:code_end].strip()
            pure_code = _SMARTPARSE_APPENDIX_RE.sub('', pure_code).strip()

    # 5b. 扩展 (ED.N) 版本后缀
    _after_ed_check = text[code_end:].strip()
    _ed_match = re.match(r'(\(ED\.\d+\))\s*(:?\d*)\s*', _after_ed_check, re.IGNORECASE)
    if _ed_match and not pre_built:
        _ed_suffix = _ed_match.group(0).strip()
        pure_code = pure_code + _ed_suffix
        code_end += len(_after_ed_check[:len(_ed_suffix)])

    # 6. 分割名称
    before = text[:code_start].strip()
    after_full = text[code_end:].strip()
    after = _SMARTPARSE_APPENDIX_RE.sub('', after_full).strip()
    after = _STRIP_AMD_COR_RE.sub('', after).strip()
    after = _STRIP_ED_VER_RE.sub('', after).strip()

    # 7. 合并名称
    name_parts = []
    if before:
        name_parts.append(before)
    if after:
        _after_norm = _strip_punct(after).strip()
        is_dup = False
        for i, bp in enumerate(name_parts):
            _bp_norm = _strip_punct(bp).strip()
            if _after_norm == _bp_norm or _after_norm in _bp_norm or _bp_norm in _after_norm:
                if len(_after_norm) > len(_bp_norm):
                    name_parts[i] = after
                is_dup = True
                break
        if not is_dup:
            name_parts.append(after)
    name = ' '.join(name_parts) if name_parts else ''

    # 8. 兜底
    if not name:
        name = before or after_full or text
        if not name:
            name = cell_value.replace('\u300a', '').replace('\u300b', '').strip()

    # 9. 清理名称尾部噪声
    name = _STRIP_NB_TAIL_RE.sub('', name).strip()

    # 9a. 中文公文/通知编码检测
    if pure_code and any('\u4e00' <= c <= '\u9fff' for c in pure_code):
        is_gov_doc = ('\u53f7' in pure_code or '\u53d1' in pure_code) and \
                     ('\u901a\u77e5' in cell_value or '\u9644\u4ef6' in cell_value or '\u51fd' in cell_value)
        if is_gov_doc:
            tail_start = int(len(text) * 0.7)
            extra_candidates = []
            for m in _SMARTPARSE_CODE_RE.finditer(text):
                if m.start() >= tail_start:
                    raw = m.group(0).strip()
                    prefix_match = re.match(r'^([A-Z]{2,})', raw, re.IGNORECASE)
                    prefix = (prefix_match.group(1).upper() if prefix_match else '')
                    if prefix and re.search(r'[\.\-\u2014:]\d{4}\b', raw):
                        extra_candidates.append((m.start(), raw.strip()))
            if extra_candidates:
                extra_candidates.sort(key=lambda x: x[0], reverse=True)
                best_ali_code = extra_candidates[0][1]
                pure_code = _SMARTPARSE_APPENDIX_RE.sub('', best_ali_code).strip()
                new_code_start = extra_candidates[0][0]
                new_before = text[:new_code_start].strip()
                new_after = text[extra_candidates[0][0] + len(best_ali_code):].strip()
                new_after = _SMARTPARSE_APPENDIX_RE.sub('', new_after).strip()
                new_after = _STRIP_AMD_COR_RE.sub('', new_after).strip()
                new_name_parts = []
                if new_before:
                    new_name_parts.append(new_before)
                if new_after:
                    new_name_parts.append(new_after)
                name = ' '.join(new_name_parts) if new_name_parts else ''
                if not name:
                    name = new_before or new_after or cell_value.replace('\u300a', '').replace('\u300b', '').strip()
                name = _STRIP_NB_TAIL_RE.sub('', name).strip()
                if name and pure_code and normalize_text(name) == normalize_text(pure_code):
                    name = ''

    # 10. 若 name 与 pure_code 实质相同，清空 name
    if name and pure_code and normalize_text(name) == normalize_text(pure_code):
        name = ''

    return name, pure_code
