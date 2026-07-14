# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""
CMA 数据抓取模块
使用 Playwright 自动化浏览器从 cma.caqit.org.cn 抓取数据
"""

import time
import os
import re
import sys
import glob
from pathlib import Path

# 修复 Windows 控制台 GBK 编码
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

# Playwright 可选导入
try:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False


CMA_URL = "https://cma.caqit.org.cn/#/data"
DOWNLOAD_DIR = Path(__file__).parent / "static" / "data"


def ensure_download_dir():
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)


def scrape_cma_data(progress_callback=None):
    """
    从 CMA 网站抓取所有领域的数据
    
    策略：
    1. 打开网页
    2. 获取所有领域列表
    3. 逐个领域点击下载按钮
    4. 解析下载的文件
    5. 返回结构化数据
    
    Returns:
        list[dict]: [{'category': '领域', 'standard_name': '标准名称', 'standard_code': '标准编号', 'remark': '备注'}, ...]
    """
    if not PLAYWRIGHT_AVAILABLE:
        raise ImportError("需要安装 playwright: pip install playwright && python -m playwright install chromium")

    ensure_download_dir()

    def log(msg):
        print(f"[Scraper] {msg}")
        if progress_callback:
            progress_callback(msg)

    all_data = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,  # 需要可视化以处理可能的交互
            args=['--disable-blink-features=AutomationControlled']
        )
        context = browser.new_context(
            accept_downloads=True,
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        )
        page = context.new_page()

        try:
            # ============================================================
            # 第一步：打开页面
            # ============================================================
            log("正在打开网页...")
            page.goto(CMA_URL, wait_until='networkidle', timeout=30000)
            time.sleep(3)  # 等待 Vue 渲染

            # 尝试获取页面结构
            log("正在分析页面结构...")
            page_content = page.content()

            # ============================================================
            # 第二步：尝试通过 API 获取数据
            # ============================================================
            log("尝试通过 API 获取数据列表...")

            # 监听网络请求来发现 API
            api_urls = []
            def capture_request(request):
                url = request.url
                if '/api/' in url and 'cma.caqit' in url:
                    api_urls.append(url)

            page.on('request', capture_request)

            # 等待可能的 API 请求
            time.sleep(2)

            if api_urls:
                log(f"发现 {len(api_urls)} 个 API 端点")

            # ============================================================
            # 第三步：分析页面的下载按钮
            # ============================================================
            log("正在寻找下载按钮...")

            # 尝试多种选择器来找到下载相关的元素
            download_selectors = [
                'button:has-text("下载")',
                'a:has-text("下载")',
                '[class*="download"]',
                '[class*="Download"]',
                'button:has-text("导出")',
                'a:has-text("导出")',
                '.el-button:has-text("下载")',
                '.ant-btn:has-text("下载")',
            ]

            download_buttons = []
            for selector in download_selectors:
                try:
                    elements = page.query_selector_all(selector)
                    if elements:
                        download_buttons = elements
                        log(f"使用选择器 '{selector}' 找到 {len(elements)} 个下载按钮")
                        break
                except Exception:
                    continue

            if not download_buttons:
                # 尝试通过截图来分析页面
                log("未能自动识别下载按钮，尝试获取页面快照...")
                page.screenshot(path=str(DOWNLOAD_DIR / "page_screenshot.png"))

                # 输出页面文本内容辅助分析
                text = page.inner_text('body')
                log(f"页面文本长度: {len(text)}")
                log(f"页面文本前500字符: {text[:500]}")

                # 尝试查找所有按钮
                all_buttons = page.query_selector_all('button, a, [role="button"]')
                log(f"页面中共有 {len(all_buttons)} 个按钮/链接元素")

                button_texts = []
                for btn in all_buttons:
                    try:
                        txt = btn.inner_text().strip()
                        if txt:
                            button_texts.append(txt)
                    except Exception:
                        pass
                log(f"按钮文本: {button_texts}")

            # ============================================================
            # 第四步：逐领域下载数据
            # ============================================================
            # 尝试获取领域（分类）列表
            category_selectors = [
                '[class*="category"]',
                '[class*="field"]',
                '[class*="tab"]',
                '.el-tabs__item',
                '.ant-tabs-tab',
                '[class*="领域"]',
                'nav a',
                '.sidebar-item',
                '.menu-item',
            ]

            categories = []
            for selector in category_selectors:
                try:
                    elements = page.query_selector_all(selector)
                    if len(elements) > 1:
                        for el in elements:
                            try:
                                txt = el.inner_text().strip()
                                if txt and len(txt) < 30 and txt not in categories:
                                    categories.append(txt)
                            except Exception:
                                pass
                        if categories:
                            log(f"发现 {len(categories)} 个分类: {categories}")
                            break
                except Exception:
                    continue

            # 如果没有找到分类，尝试从下载按钮反向推导
            if not categories and download_buttons:
                # 对每个下载按钮，尝试找到其所属的分类标签
                for i, btn in enumerate(download_buttons):
                    category_name = f"领域_{i+1}"
                    try:
                        # 尝试向上查找可能的分类标签
                        parent = btn.evaluate('''el => {
                            let p = el.parentElement;
                            for (let i = 0; i < 5; i++) {
                                if (!p) break;
                                let text = p.innerText.split('\\n')[0].trim();
                                if (text && text.length < 30 && !text.includes('下载')) return text;
                                p = p.parentElement;
                            }
                            return null;
                        }''')
                        if parent:
                            category_name = parent
                    except Exception:
                        pass
                    categories.append(category_name)

            # ============================================================
            # 第五步：下载并解析数据
            # ============================================================
            if download_buttons and categories:
                log("开始下载各领域数据...")

                for i, (btn, cat) in enumerate(zip(download_buttons, categories)):
                    try:
                        log(f"正在下载: {cat} ({i+1}/{len(categories)})")

                        # 清理下载目录中的旧文件
                        old_files = set(glob.glob(str(DOWNLOAD_DIR / "*.*")))
                        
                        # 点击下载
                        with page.expect_download(timeout=30000) as download_info:
                            btn.click()
                        
                        download = download_info.value
                        filename = f"{cat}_{int(time.time())}{Path(download.suggested_filename).suffix}"
                        filepath = DOWNLOAD_DIR / filename
                        download.save_as(str(filepath))
                        log(f"已保存: {filename}")

                        # 解析下载的文件
                        data = parse_downloaded_file(str(filepath), cat)
                        if data:
                            all_data.extend(data)
                            log(f"  解析到 {len(data)} 条数据")
                        else:
                            log(f"  警告: 未能解析到数据")

                    except PlaywrightTimeout:
                        log(f"  下载超时: {cat}，跳过")
                    except Exception as e:
                        log(f"  下载出错: {cat} - {e}")

            else:
                log("无法定位下载按钮或分类，尝试备用方案...")
                # 备用方案：尝试通过 API 直接获取
                all_data = try_api_fallback(page, log)

        except Exception as e:
            log(f"抓取过程出错: {e}")
            import traceback
            traceback.print_exc()
        finally:
            browser.close()

    return all_data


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


def parse_downloaded_file(filepath, category):
    """
    解析下载的 Excel/CSV 文件
    
    期望的列结构：
    - 标准(方法)名称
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
            if '名称' in col_str or '方法' in col_str:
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

        for _, row in df.iterrows():
            item = {
                'category': category,
                'standard_name': str(row.get(col_map.get('name', ''), '')).strip() if col_map.get('name') in row.index else '',
                'standard_code': str(row.get(col_map.get('code', ''), '')).strip() if col_map.get('code') else '',
                'remark': str(row.get(col_map.get('remark', ''), '')).strip() if col_map.get('remark') else '',
            }

            # 跳过空行
            if item['standard_name'] or item['standard_code']:
                data.append(item)

        return data

    except Exception as e:
        print(f"解析文件出错: {filepath} - {e}")
        return []


def try_api_fallback(page, log_func):
    """备用方案：尝试通过API获取数据"""
    import requests
    import json

    possible_apis = [
        '/api/data/list',
        '/api/data/export',
        '/api/category/list',
        '/api/standard/list',
        '/api/v1/data',
        '/api/v1/standards',
    ]

    # 获取当前页面中的 JS 变量
    js_data = page.evaluate('''() => {
        const data = {};
        if (window.__INITIAL_STATE__) data.__INITIAL_STATE__ = window.__INITIAL_STATE__;
        if (window.store) data.store = window.store;
        if (window.$store) data.$store = window.$store;
        return JSON.stringify(data);
    }''')

    log_func(f"JS数据: {js_data[:500]}")

    return []


def check_website_counts():
    """
    检查网站上各领域的数量显示
    返回 dict: {category: count}
    """
    if not PLAYWRIGHT_AVAILABLE:
        raise ImportError("需要安装 playwright")

    counts = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        try:
            page.goto(CMA_URL, wait_until='networkidle', timeout=30000)
            time.sleep(3)

            # 尝试获取数量信息
            # 寻找包含数字的文本元素（通常在下载按钮旁边）
            count_elements = page.query_selector_all('[class*="count"], [class*="num"], [class*="total"], [class*="badge"], .el-badge__content')

            if count_elements:
                for el in count_elements:
                    try:
                        text = el.inner_text().strip()
                        if text.isdigit():
                            # 尝试找到关联的分类
                            parent_text = page.evaluate('''el => {
                                let p = el.parentElement;
                                for (let i = 0; i < 5; i++) {
                                    if (!p) break;
                                    let siblings = p.children;
                                    for (let s of siblings) {
                                        if (s !== el && s.innerText && s.innerText.length < 30) {
                                            return s.innerText.trim();
                                        }
                                    }
                                    p = p.parentElement;
                                }
                                return "未知";
                            }''', el)
                            counts[parent_text] = int(text)
                    except Exception:
                        pass

        finally:
            browser.close()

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
