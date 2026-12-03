# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""
CMA 数据抓取模块
新版官网（https://cma.caqit.org.cn/web/#/standard）已改为纯前端 SPA + 公开接口，
无需浏览器即可直接调用接口抓取数据：

  POST /h5/standardData/exportLibrary   导出全量标准库 xlsx
  POST /h5/standardData/list            分页查询（含各领域 total）
  POST /h5/field/tree                   领域分类树
"""

import os
import re
import sys
import time
from pathlib import Path

# 修复 Windows 控制台 GBK 编码
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass


# ── 新站接口常量 ──
CMA_BASE = "https://cma.caqit.org.cn"
CMA_URL = "https://cma.caqit.org.cn/web/#/standard"
CMA_LIST_URL = CMA_BASE + "/h5/standardData/list"
CMA_EXPORT_URL = CMA_BASE + "/h5/standardData/exportLibrary"
CMA_FIELD_TREE_URL = CMA_BASE + "/h5/field/tree"
CMA_REFERER = "https://cma.caqit.org.cn/web/"

DOWNLOAD_DIR = Path(__file__).parent / "static" / "data"


def ensure_download_dir():
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _api_session():
    """构造带 TLS 兼容 + 新站请求头的会话"""
    from utils import get_cma_session
    s = get_cma_session()
    s.headers.update({
        'Accept': 'application/json, application/octet-stream, */*',
        'Content-Type': 'application/json',
        'Referer': CMA_REFERER,
    })
    return s


def scrape_cma_data(progress_callback=None):
    """
    从 CMA 新站接口导出全量标准库并解析为结构化数据。

    Returns:
        list[dict]: [{'category': '领域', 'standard_name': '标准名称',
                      'standard_code': '标准编号', 'remark': '备注'}, ...]
    """
    ensure_download_dir()

    def log(msg):
        print(f"[Scraper] {msg}")
        if progress_callback:
            progress_callback(msg)

    log("正在调用新站导出接口下载全量标准库...")
    s = _api_session()
    resp = s.post(CMA_EXPORT_URL, json={}, timeout=(30, 600))
    resp.raise_for_status()
    content = resp.content
    # 接口异常时返回 JSON 错误体而非 xlsx
    if not content or content[:1] == b'{':
        raise RuntimeError(f"导出接口返回异常（非 Excel）：{content[:300].decode('utf-8', 'ignore')}")

    filepath = DOWNLOAD_DIR / f"标准库全量_{int(time.time())}.xlsx"
    filepath.write_bytes(content)
    log(f"已下载 {len(content):,} 字节，正在解析...")

    data = parse_downloaded_file(str(filepath), '')
    log(f"解析到 {len(data)} 条数据")
    return data


def _read_csv_safe(filepath_or_buffer):
    """安全读取 CSV 文件，自动检测编码（UTF-8 → GB18030 → latin-1 保险回退）

    核心修复：无论传入文件路径还是流对象，都先读取全部原始字节到 BytesIO，
    完全避开 Windows 系统默认 GBK 编码的干扰。
    """
    import pandas as pd
    from io import BytesIO

    # 检测是否为文件流对象（有 read() 方法但不是字符串路径）
    is_stream = hasattr(filepath_or_buffer, 'read') and not isinstance(filepath_or_buffer, str)

    # ★ 关键：一律先读二进制字节，避免 pandas 内部用系统默认编码打开文件
    if is_stream:
        raw_bytes = filepath_or_buffer.read()
    else:
        with open(filepath_or_buffer, 'rb') as f:
            raw_bytes = f.read()

    buf = BytesIO(raw_bytes)

    for enc in ['utf-8-sig', 'utf-8', 'gb18030', 'latin-1']:
        try:
            buf.seek(0)
            return pd.read_csv(buf, encoding=enc)
        except (UnicodeDecodeError, UnicodeError):
            continue

    # 最终回退：utf-8 + errors='replace'
    buf.seek(0)
    try:
        return pd.read_csv(buf, encoding='utf-8', encoding_errors='replace')
    except Exception:
        buf.seek(0)
        return pd.read_csv(buf, encoding='latin-1')


def parse_downloaded_file(filepath, category=''):
    """
    解析下载的 Excel/CSV 文件

    期望的列结构（新版全量导出）：
    - 领域
    - 标准（方法）名称
    - 标准编号(含年号)/文件号
    - 备注
    """
    import pandas as pd

    try:
        if filepath.endswith('.csv'):
            df = _read_csv_safe(filepath)
        else:
            df = pd.read_excel(filepath)

        data = []
        columns = df.columns.tolist()
        col_map = {}

        for col in columns:
            col_str = str(col).strip()
            if any(k in col_str for k in ('领域', '类别', '分类', '行业')):
                col_map['category'] = col
            elif '名称' in col_str or '方法' in col_str:
                col_map['name'] = col
            elif '编号' in col_str or '号' in col_str or 'code' in col_str.lower():
                col_map['code'] = col
            elif '备注' in col_str or '说明' in col_str:
                col_map['remark'] = col

        # 如果找不到标准列名，用位置推断
        if 'name' not in col_map and len(columns) > 0:
            col_map['name'] = columns[0]
        if 'code' not in col_map and len(columns) > 1:
            col_map['code'] = columns[1]
        if 'remark' not in col_map and len(columns) > 2:
            col_map['remark'] = columns[2]

        def _cell(row, key):
            col = col_map.get(key)
            if col is None:
                return ''
            val = row.get(col, '')
            try:
                if pd.isna(val):
                    return ''
            except Exception:
                pass
            return str(val).strip()

        for _, row in df.iterrows():
            item = {
                'category': _cell(row, 'category') or category or '未分类',
                'standard_name': _cell(row, 'name'),
                'standard_code': _cell(row, 'code'),
                'remark': _cell(row, 'remark'),
            }

            # 跳过空行
            if item['standard_name'] or item['standard_code']:
                data.append(item)

        return data

    except Exception as e:
        print(f"解析文件出错: {filepath} - {e}")
        return []


def check_website_counts():
    """
    统计网站上各领域（一级分类）的数量
    返回 dict: {category: count}
    """
    s = _api_session()

    resp = s.post(CMA_FIELD_TREE_URL, json={}, timeout=30)
    resp.raise_for_status()
    fields = (resp.json() or {}).get('data') or []

    counts = {}
    for f in fields:
        name = f.get('name') or '未知领域'
        try:
            r = s.post(
                CMA_LIST_URL,
                json={'source': 1, 'is_export': 2, 'page': 1, 'limit': 2, 'field_id': f.get('id')},
                timeout=30
            )
            total = (r.json().get('data') or {}).get('total') or 0
        except Exception:
            total = 0
        counts[name] = int(total)

    return counts


if __name__ == '__main__':
    # 测试抓取
    try:
        data = scrape_cma_data()
        print(f"\n总共抓取到 {len(data)} 条数据")
        for i, item in enumerate(data[:5]):
            print(f"  {i+1}. [{item['category']}] {item['standard_name']} - {item['standard_code']}")
    except Exception as e:
        print(f"抓取出错: {e}")
