# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""PDF 美化导出模块 —— 使用系统免费中文字体（优先黑体 SimHei，备选等线/微软雅黑）"""

import os
import sys
import datetime

# 修复 fpdf 的 pickle.load 在 Windows 上默认用 GBK 的问题（关键！）
os.environ.setdefault('PYTHONUTF8', '1')

from fpdf import FPDF

# 修复 Windows 控制台 GBK 编码
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

# ============================================================
# 字体工具
# ============================================================

def _find_cn_font():
    """查找系统可用的中文字体，返回 (regular_path, bold_path)"""
    windir = os.environ.get('WINDIR', 'C:/Windows')
    candidates = [
        # (regular, bold)
        (os.path.join(windir, 'Fonts', 'simhei.ttf'),
         os.path.join(windir, 'Fonts', 'simhei.ttf')),      # 黑体
        (os.path.join(windir, 'Fonts', 'Deng.ttf'),
         os.path.join(windir, 'Fonts', 'Dengb.ttf')),        # 等线
        (os.path.join(windir, 'Fonts', 'msyh.ttc'),
         os.path.join(windir, 'Fonts', 'msyhbd.ttc')),       # 微软雅黑
        (os.path.join(windir, 'Fonts', 'simsun.ttc'),
         os.path.join(windir, 'Fonts', 'simsun.ttc')),       # 宋体
    ]
    # 也检查本地 fonts 目录
    local_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'fonts')
    for reg_name, bold_name in [('Deng.ttf', 'Dengb.ttf')]:
        candidates.insert(0, (os.path.join(local_dir, reg_name),
                              os.path.join(local_dir, bold_name)))

    for reg, bold in candidates:
        if os.path.exists(reg):
            b = bold if os.path.exists(bold) else reg
            return reg, b
    # 兜底：无中文字体
    return None, None


# 模块级字体路径缓存
_FONT_REG, _FONT_BOLD = _find_cn_font()

FN = 'CNF'  # fpdf2 字体族名，避免与内置字体冲突


def _setup_font(pdf):
    """为 pdf 对象注册中文字体（每个 FPDF 实例需要单独注册）"""
    global FN
    if _FONT_REG is None:
        # 中文字体不可用时，回退到内置 Helvetica，避免崩溃
        print("[pdf] 警告：未找到中文字体，PDF 中文将无法正常显示")
        FN = 'Helvetica'
        return
    
    # ★ uni=True 关键：告诉 fpdf 这是 Unicode TrueType 字体，而非 pickle 缓存文件
    #    不加 uni=True 会导致 fpdf 用 pickle.load() 打开 TTF 文件，触发 Windows GBK 解码崩溃
    pdf.add_font(FN, '', _FONT_REG, uni=True)
    pdf.add_font(FN, 'B', _FONT_BOLD, uni=True)


# ============================================================
# 通用绘制工具
# ============================================================

BORDER_COLOR = (170, 170, 170)


def _wrap_text(pdf, txt, max_w_mm, font_style='', font_size=9):
    """使用 fpdf2 get_string_width 精确测量换行，返回行列表（杜绝 CJK 乱断字）"""
    if not txt:
        return [""]
    text = str(txt)
    lines = []
    rem = text
    while rem:
        if pdf.get_string_width(rem) <= max_w_mm:
            lines.append(rem)
            break
        lo, hi = 1, len(rem)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if pdf.get_string_width(rem[:mid]) <= max_w_mm:
                lo = mid
            else:
                hi = mid - 1
        if lo == 0:
            lo = 1
        lines.append(rem[:lo])
        rem = rem[lo:]
    return lines if lines else [""]


def _estimate_lines(pdf, txt, col_w_mm, font_style='', font_size=9):
    """精确估算文本行数（基于真实宽度测量）"""
    if not txt:
        return 1
    pdf.set_font(FN, font_style, font_size)
    return min(len(_wrap_text(pdf, txt, col_w_mm - 2, font_style, font_size)), 10)


def _draw_cell(pdf, w, h, txt, font_style='', font_size=9,
               bg=(255, 255, 255), fg=(0, 0, 0), align='C', border=1):
    """绘制普通单元格（单行）"""
    pdf.set_font(FN, font_style, font_size)
    pdf.set_fill_color(*bg)
    pdf.set_text_color(*fg)
    pdf.set_draw_color(*BORDER_COLOR)
    pdf.cell(w, h, str(txt) if txt else '', border=border, fill=True, align=align)


def _draw_text_cell(pdf, x, y, w, row_h, line_h, txt,
                    font_style='', font_size=9, bg=(255, 255, 255),
                    fg=(0, 0, 0), align='L'):
    """绘制多行文本：rect 背景 + 手动二分换行 + 逐行 cell()（完全避免 multi_cell 的 CJK 错乱）"""
    pdf.set_fill_color(*bg)
    pdf.set_draw_color(*BORDER_COLOR)
    pdf.rect(x, y, w, row_h, style='DF')
    if not txt:
        return
    pdf.set_font(FN, font_style, font_size)
    pdf.set_text_color(*fg)
    lines = _wrap_text(pdf, str(txt), w - 2, font_style, font_size)
    max_lines = max(1, int((row_h - 1) / line_h))
    lines = lines[:max_lines]
    cy = y + 0.5
    for line in lines:
        pdf.set_xy(x + 1, cy)
        pdf.cell(w - 2, line_h, line, align=align)
        cy += line_h


def _draw_header_row(pdf, col_w, headers, bg, fg, center_cols):
    """绘制表头行"""
    for i, h in enumerate(headers):
        _draw_cell(pdf, col_w[i], 8, h, 'B', 9, bg, fg,
                   align='C' if i in center_cols else 'C')


class _ReportPDF(FPDF):
    """带自定义统一页眉页脚的 PDF 类，每页自动绘制标题与时间"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.report_title = ''
        self.report_time = ''

    def header(self):
        """每页自动绘制标题 + 生成时间"""
        if not self.report_title:
            return
        self.set_font(FN, 'B', 16)
        self.set_text_color(26, 60, 109)
        self.cell(0, 10, self.report_title, align='C')
        self.ln(10)
        self.set_font(FN, '', 9)
        self.set_text_color(100, 100, 100)
        self.cell(0, 6, f'生成时间：{self.report_time}', align='C')
        self.ln(6)
        self.ln(6)

    def footer(self):
        """每页自动绘制页脚：左空 | 中·环境检测实验员 | 右·页码"""
        self.set_y(-14)
        self.set_font(FN, '', 7)
        self.set_text_color(150, 150, 150)
        pw = self.w - self.l_margin - self.r_margin
        w3 = pw / 3
        self.cell(w3, 8, '', align='C')
        self.cell(w3, 8, '环境检测实验员', align='C')
        self.cell(w3, 8, f'第 {self.page_no()} 页  共 {{nb}} 页', align='R')


# ============================================================
# 比对结果 PDF 导出（上传比对）
# ============================================================

def export_compare_pdf(data_list, filepath, stats):
    """上传比对结果 -> 美化版 PDF"""
    # 按匹配度从高到低排列
    data_list = sorted(data_list,
                       key=lambda r: float(r.get('match_score', 0) or 0),
                       reverse=True)

    pdf = _ReportPDF(orientation='L', unit='mm', format='A4')
    _setup_font(pdf)
    pdf.set_auto_page_break(auto=False)   # 手动控制分页
    pdf.alias_nb_pages()
    now_str = datetime.datetime.now().strftime('%Y年%m月%d日 %H:%M')
    pdf.report_title = 'CMA 一单一库比对结果报告'
    pdf.report_time = now_str
    pdf.add_page()

    ROWS_PER_PAGE = 11  # 每页数据行数

    # ---- 颜色 ----
    C_BLUE_DARK   = (26, 60, 109)
    C_HEADER_BG   = (43, 87, 154)
    C_WHITE       = (255, 255, 255)
    C_STRIPE_EVEN = (255, 255, 255)
    C_STRIPE_ODD  = (242, 246, 252)
    C_GREEN_BG    = (226, 240, 217)
    C_YELLOW_BG   = (255, 242, 204)
    C_RED_BG      = (252, 228, 214)
    C_GREEN_TX    = (45, 106, 11)
    C_YELLOW_TX   = (156, 101, 0)
    C_RED_TX      = (192, 0, 0)
    C_SUM_BG      = (232, 237, 245)
    C_GRAY        = (100, 100, 100)

    # ---- 列定义 ----
    col_w = [8, 66, 66, 66, 24, 18, 24]  # mm，总计 272mm
    headers = ['序号', '输入内容', '匹配名称', '匹配编号',
               '领域分类', '匹配度(%)', '比对状态']
    text_cols = {1, 2, 3}
    center_cols = {0, 4, 5, 6}
    ROW_H = 12       # 固定行高（mm），保证整体美观统一
    LINE_H = 5.5     # 行内文字行高
    MAX_LINES = max(1, int((ROW_H - 1) / LINE_H))

    # ---- 统计摘要栏（仅首页） ----
    seg = [col_w[0]+col_w[1],
           col_w[2]+col_w[3],
           col_w[4]+col_w[5],
           col_w[6]]
    _draw_cell(pdf, seg[0], 8, f'总计：{stats["total"]} 条', 'B', 9, C_SUM_BG, C_BLUE_DARK, 'C')
    _draw_cell(pdf, seg[1], 8, f'在库：{stats["matched"]} 条', 'B', 9, C_GREEN_BG, C_GREEN_TX, 'C')
    _draw_cell(pdf, seg[2], 8, f'疑似：{stats["suspected"]} 条', 'B', 9, C_YELLOW_BG, C_YELLOW_TX, 'C')
    _draw_cell(pdf, seg[3], 8, f'不在库：{stats["unmatched"]} 条', 'B', 9, C_RED_BG, C_RED_TX, 'C')
    pdf.ln(10)

    # ---- 表头 ----
    _draw_header_row(pdf, col_w, headers, C_HEADER_BG, C_WHITE, center_cols)
    pdf.ln(8)

    # ---- 数据行 ----
    for idx, row in enumerate(data_list):
        # 每 11 行分页（首行 idx=0 除外），后续页仅重复表头
        if idx > 0 and idx % ROWS_PER_PAGE == 0:
            pdf.add_page()
            _draw_header_row(pdf, col_w, headers, C_HEADER_BG, C_WHITE, center_cols)
            pdf.ln(8)

        status = str(row.get('比对状态', ''))
        bg = C_STRIPE_EVEN if idx % 2 == 0 else C_STRIPE_ODD

        values = [
            str(idx + 1),                      # 0: 序号
            str(row.get('input_value', '')),    # 1: 输入内容
            str(row.get('match_name', '')),     # 2: 匹配名称
            str(row.get('match_code', '')),     # 3: 匹配编号
            str(row.get('match_category', '')), # 4: 领域分类
            str(row.get('match_score', '')),    # 5: 匹配度(%)
            status,                             # 6: 比对状态
        ]

        # 固定行高，统一美观
        row_h = ROW_H

        y0 = pdf.get_y()
        x_cursor = pdf.l_margin

        for i in range(len(headers)):
            # 关键：每列绘制前强制回正坐标
            pdf.set_xy(x_cursor, y0)
            txt = values[i]

            cell_bg = bg
            cell_fg = (0, 0, 0)
            cell_align = 'C' if i in center_cols else 'L'
            cell_style = ''

            if i == 6:
                if status == '在库':
                    cell_bg, cell_fg = C_GREEN_BG, C_GREEN_TX
                elif status == '疑似在库':
                    cell_bg, cell_fg = C_YELLOW_BG, C_YELLOW_TX
                else:
                    cell_bg, cell_fg = C_RED_BG, C_RED_TX
                cell_style = 'B'

            # 统一使用 _draw_text_cell，保证顶部对齐
            _draw_text_cell(pdf, x_cursor, y0, col_w[i], row_h, LINE_H,
                            txt, cell_style, 9, cell_bg, cell_fg, cell_align)
            x_cursor += col_w[i]

        pdf.set_xy(pdf.l_margin, y0 + row_h)

    pdf.output(str(filepath))


# ============================================================
# 差异比对 PDF 导出（数据库比对）
# ============================================================

def export_diff_pdf(data_list, filepath, stats):
    """数据库差异比对结果 -> 美化版 PDF"""
    pdf = _ReportPDF(orientation='L', unit='mm', format='A4')
    _setup_font(pdf)
    pdf.set_auto_page_break(auto=False)   # 手动控制分页
    pdf.alias_nb_pages()
    now_str = datetime.datetime.now().strftime('%Y年%m月%d日 %H:%M')
    pdf.report_title = 'CMA 数据库差异比对报告'
    pdf.report_time = now_str
    pdf.add_page()

    ROWS_PER_PAGE = 11

    C_BLUE_DARK   = (26, 60, 109)
    C_HEADER_BG   = (43, 87, 154)
    C_WHITE       = (255, 255, 255)
    C_STRIPE_EVEN = (255, 255, 255)
    C_STRIPE_ODD  = (242, 246, 252)
    C_GREEN_BG    = (226, 240, 217)
    C_RED_BG      = (252, 228, 214)
    C_GREEN_TX    = (45, 106, 11)
    C_RED_TX      = (192, 0, 0)
    C_SUM_BG      = (232, 237, 245)
    C_GRAY        = (100, 100, 100)

    col_w = [8, 18, 16, 52, 32]
    headers = ['序号', '领域分类', '变更类型', '标准(方法)名称', '标准编号(含年号)']
    text_cols = {3, 4}
    center_cols = {0, 1, 2}
    ROW_H = 12
    LINE_H = 5.5

    added = sum(1 for r in data_list if r.get('change_type') == '新增')
    removed = sum(1 for r in data_list if r.get('change_type') == '删除')

    # 摘要（仅首页）
    seg = [col_w[0] + col_w[1] + col_w[2], col_w[3] + col_w[4]]
    _draw_cell(pdf, seg[0], 8, f'总计变更：{stats["total"]} 条', 'B', 9, C_SUM_BG, C_BLUE_DARK, 'C')
    _draw_cell(pdf, seg[1], 8, f'新增：{added} 条  |  删除：{removed} 条', 'B', 9, C_SUM_BG, C_BLUE_DARK, 'C')
    pdf.ln(10)

    # 表头
    _draw_header_row(pdf, col_w, headers, C_HEADER_BG, C_WHITE, center_cols)
    pdf.ln(8)

    # 数据
    for idx, row in enumerate(data_list):
        if idx > 0 and idx % ROWS_PER_PAGE == 0:
            pdf.add_page()
            _draw_header_row(pdf, col_w, headers, C_HEADER_BG, C_WHITE, center_cols)
            pdf.ln(8)

        ct = str(row.get('change_type', ''))
        bg = C_STRIPE_EVEN if idx % 2 == 0 else C_STRIPE_ODD

        values = [
            str(idx + 1),
            str(row.get('category', '')),
            ct,
            str(row.get('standard_name', '')),
            str(row.get('standard_code', '')),
        ]

        # 固定行高
        row_h = ROW_H

        y0 = pdf.get_y()
        x_cursor = pdf.l_margin

        for i in range(len(headers)):
            pdf.set_xy(x_cursor, y0)
            txt = values[i]

            cell_bg = bg
            cell_fg = (0, 0, 0)
            cell_align = 'C' if i in center_cols else 'L'
            cell_style = ''

            if i == 2:
                if ct == '新增':
                    cell_bg, cell_fg = C_GREEN_BG, C_GREEN_TX
                elif ct == '删除':
                    cell_bg, cell_fg = C_RED_BG, C_RED_TX
                cell_style = 'B'

            _draw_text_cell(pdf, x_cursor, y0, col_w[i], row_h, LINE_H,
                            txt, cell_style, 9, cell_bg, cell_fg, cell_align)
            x_cursor += col_w[i]

        pdf.set_xy(pdf.l_margin, y0 + row_h)

    pdf.output(str(filepath))
