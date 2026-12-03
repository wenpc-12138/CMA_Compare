# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""通用工具函数、预编译正则、标准前缀集、延迟加载"""

import os, re, datetime, traceback, sys
from io import BytesIO

# ---- 重型依赖延迟加载 ----
_pd = None
def _get_pd():
    global _pd
    if _pd is None:
        import pandas as _pandas
        _pd = _pandas
    return _pd

_fuzz = None
_process = None
def _get_fuzz():
    global _fuzz, _process
    if _fuzz is None:
        from rapidfuzz import fuzz as _f, process as _p
        _fuzz = _f
        _process = _p
    return _fuzz, _process

_openpyxl = None
def _get_openpyxl():
    global _openpyxl
    if _openpyxl is None:
        import openpyxl
        _openpyxl = openpyxl
    return _openpyxl


# ============================================================
# 工具函数
# ============================================================

# ---- CMA 网站 TLS 兼容适配器 ----
# CMA 服务器只接受 TLS 1.2 + 低安全级别，而新版 OpenSSL 默认 TLS 1.3
# 导致 SSLV3_ALERT_HANDSHAKE_FAILURE。此处统一创建兼容 Session。
_cma_adapter = None

def get_cma_session():
    """创建兼容 CMA 服务器 TLS 配置的 requests.Session

    CMA 服务器 cma.caqit.org.cn 仅支持 TLS 1.2 及较低安全级别的密码套件，
    Python 3.13 默认 OpenSSL 3.5 用 TLS 1.3 + SECLEVEL=2 握手会被服务器拒绝。

    注意：requests >= 2.34 的 send() 调用 get_connection_with_tls_context()
    按 verify/cert 参数重建 TLS 上下文，会覆盖 init_poolmanager 中设置的
    ssl_context，因此必须重写该方法强制使用 TLS 1.2 连接池。
    """
    global _cma_adapter
    import ssl
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.ssl_ import create_urllib3_context
    from urllib3.connectionpool import HTTPSConnectionPool
    from urllib.parse import urlparse

    if _cma_adapter is None:
        class _CMACompatAdapter(HTTPAdapter):
            def __init__(self, *args, **kwargs):
                # 必须先构建 SSL 上下文：super().__init__() 内部会调用
                # init_poolmanager()，其需要引用 self._cma_ssl_ctx
                ctx = create_urllib3_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                ctx.minimum_version = ssl.TLSVersion.TLSv1_2
                ctx.maximum_version = ssl.TLSVersion.TLSv1_2
                ctx.set_ciphers('ALL:@SECLEVEL=1')
                self._cma_ssl_ctx = ctx
                super().__init__(*args, **kwargs)

            def init_poolmanager(self, *args, **kwargs):
                # 老路径兼容：也把上下文传给 PoolManager
                kwargs['ssl_context'] = self._cma_ssl_ctx
                return super().init_poolmanager(*args, **kwargs)

            def get_connection_with_tls_context(self, request, verify,
                                                proxies=None, cert=None):
                # requests>=2.34 新路径：绕过 verify/cert 重建逻辑，
                # 直接返回使用 TLS 1.2 上下文的本机连接池
                u = urlparse(request.url)
                host, port = u.hostname, u.port or 443
                return HTTPSConnectionPool(
                    host, port,
                    ssl_context=self._cma_ssl_ctx,
                    cert_reqs='CERT_NONE',
                    assert_hostname=False,
                )
        _cma_adapter = _CMACompatAdapter()

    s = requests.Session()
    s.mount('https://', _cma_adapter)
    s.headers.update({
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
        'Accept': '*/*',
    })
    return s


def safe_str(val, default=''):
    """安全转换为字符串，处理 NaN/None/bytes"""
    pd = _get_pd()
    if pd.isna(val) or val is None:
        return default
    if isinstance(val, bytes):
        try:
            s = val.decode('utf-8').strip()
        except Exception:
            try:
                s = val.decode('gb18030').strip()
            except Exception:
                s = val.decode('latin-1').strip()
    else:
        s = str(val).strip()
    s = s.rstrip('.')
    return '' if s.lower() == 'nan' else s


def _get_error_log_path():
    """获取错误日志文件路径"""
    import tempfile
    log_dir = os.path.join(tempfile.gettempdir(), 'CMA_Compare_Logs')
    os.makedirs(log_dir, exist_ok=True)
    return os.path.join(log_dir, 'error.log')


def _log_error(context, exc=None):
    """记录错误到日志文件"""
    try:
        log_path = _get_error_log_path()
        ts = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(f"\n{'='*60}\n")
            f.write(f"[{ts}] {context}\n")
            if exc:
                f.write(traceback.format_exc())
            f.write(f"{'='*60}\n")
    except Exception:
        pass


def _read_csv_safe(filepath_or_buffer, header='infer'):
    """安全读取 CSV，自动检测编码"""
    pd = _get_pd()
    is_stream = hasattr(filepath_or_buffer, 'read') and not isinstance(filepath_or_buffer, str)
    if is_stream:
        raw_bytes = filepath_or_buffer.read()
    else:
        with open(filepath_or_buffer, 'rb') as f:
            raw_bytes = f.read()
    buf = BytesIO(raw_bytes)
    for enc in ['utf-8-sig', 'utf-8', 'gb18030', 'latin-1']:
        try:
            buf.seek(0)
            return pd.read_csv(buf, encoding=enc, header=header)
        except (UnicodeDecodeError, UnicodeError):
            continue
        except Exception as e:
            _log_error(f"[_read_csv_safe] 编码={enc} 时异常", e)
            continue
    buf.seek(0)
    try:
        return pd.read_csv(buf, encoding='utf-8', encoding_errors='replace', header=header)
    except Exception as e:
        _log_error(f"[_read_csv_safe] 全部编码尝试失败", e)
        buf.seek(0)
        return pd.read_csv(buf, encoding='latin-1', header=header)


def normalize_text(text):
    """标准化文本：去除书名号/空格、转换中文标点为英文标点"""
    pd = _get_pd()
    if pd.isna(text) or text is None:
        return ""
    text = str(text).strip()
    if text.lower() == 'nan':
        return ""
    text = text.replace('\u300a', '').replace('\u300b', '').replace('\u3008', '').replace('\u3009', '')
    punct_map = {
        '\uff0c': ',', '\u3002': '.', '\uff1b': ';', '\uff1a': ':', '\uff1f': '?', '\uff01': '!',
        '\u201c': '"', '\u201d': '"', '\u2018': "'", '\u2019': "'",
        '\uff08': '(', '\uff09': ')', '\u3010': '[', '\u3011': ']',
        '\uff5e': '~', '\u2014': '-', '\u2026': '...', '\u3001': ',',
        '\u3000': ' ', '\uff0f': '/', '\uff0d': '-', '\uff1a': ':',
        '\uff08': '(', '\uff09': ')', '\uff3c': '\\', '\uff64': ',', '\uff0c': ',',
    }
    for cn, en in punct_map.items():
        text = text.replace(cn, en)
    text = re.sub(r'\s+', '', text)
    return text


# ============================================================
# 预编译正则（模块级，避免重复编译）
# ============================================================

_SMARTPARSE_APPENDIX_RE = re.compile(r'\s*\u9644\u5f55\S*(?:\s+\S+){0,3}$', re.IGNORECASE)
_SMARTPARSE_XG_RE = re.compile(r'\s*/\s*XG\d+[\-\u2014]\d+')
_SMARTPARSE_CODE_RE = re.compile(
    r'('
    r'(?:(?:[A-Z]{2,}\s*/\s*)?'
    r'(?:[A-Z]{2,}(?:\s*\d+)?\s*/\s*(?:[A-Z]{1,3}\s*)?\d+)'
    r'|'
    r'[A-Z]{2,}(?:[\s\-\u2014:]+[A-Z]{2,})?[\s\-\u2014:]*\d+)'
    r'(?:[\.\-\u2014:](?:\d+|[A-Z]\d+))*'
    r'(?:v\d+)?'
    r'(?:Ed\.\d+\.\d+)?'
    r'(?:\s*/\s*XG\d+[\-\u2014]\d+)?'
    r'(?:\s*[+/]\s*(?:AMD|Amd|Cor|A)[.\s]*\d+[a-zA-Z]?(?:[\-\u2014:]\d+)*(?:\s*CSV)?)?'
    r'(?:\s*\u7b2c\d+\u53f7\u4fee\u6539\u5355)?'
    r'(?:\s*\u9644\u5f55\S*(?:\s+\S+){0,3})?'
    r')',
    re.IGNORECASE
)
_STRIP_AMD_COR_RE = re.compile(
    r'\s*[+/]\s*(?:AMD|Amd|Cor|A)[.\s]*\d+[a-zA-Z]?'
    r'(?:[\-\u2014:]\d+)*'
    r'(?:\s*CSV)?',
    re.IGNORECASE
)
_STRIP_ED_VER_RE = re.compile(r'Ed\.\d+(?:\.\d+)?', re.IGNORECASE)
_BARE_AMD_COR_RE = re.compile(
    r'\b(?:AMD|Amd|Cor|A)[.\s]*\d+[a-zA-Z]?'
    r'(?:[\-\u2014:]\d+)*'
    r'(?:\s*CSV)?',
    re.IGNORECASE
)
_CHINESE_STD_RE = re.compile(
    r'(\b(?:\u4e2d\u534e\u4eba\u6c11\u5171\u548c\u56fd)?[\u4e00-\u9fff]{2,4}(?:\u90e8|\u5c40|\u59d4|\u529e|\u9662|\u4f1a|\u7f72|\u5385|\u5904|\u4e2d\u5fc3|\u603b\u7ad9|\u516c\u544a|\u53d1|\u51fd|\u5b57|\u901a\u77e5|\u901a\u544a|\u4ee4|\u51b3\u5b9a|\u529e\u6cd5|\u6761\u4f8b|\u89c4\u5b9a|\u7ec6\u5219|\u6807\u51c6))'
    r'(?:'
    r'(?:\u516c\u544a|\u901a\u77e5|\u901a\u544a)?\u7b2c(\d+)\u53f7[-\u2014](\d+)[-\u2014](\d{4})'
    r'|'
    r'(?:\u516c\u544a|\u901a\u77e5|\u901a\u544a)?(?:(\d{4})\u5e74)?\u7b2c(\d+)\u53f7'
    r'|'
    r'\[(\d{4})\](\d+)\u53f7'
    r'|'
    r'\u53d1\[(\d{4})\](\d+)\u53f7'
    r'|'
    r'(\d+)\u53f7(?:\u516c\u544a|\u901a\u77e5|\u901a\u544a|\u6807\u51c6)[-\u2014](\d+(?:\.\d+)?)[-\u2014](\d{4})'
    r')',
)
_STRIP_PUNCT_RE = re.compile(r'[^\u4e00-\u9fff\w]', flags=re.ASCII)
_STRIP_NB_TAIL_RE = re.compile(r'\s+NB\s*/\s*T?\s*$')

_GENE_STRAIN_PATTERN_RE = re.compile(
    r'[A-Z]{2,4}\d{2,6}[A-Z](?:[-\u2014]\d{2,6}[A-Z]?)?',
    re.IGNORECASE
)

# ============================================================
# 标准前缀集与族系
# ============================================================

_STANDARD_CODE_PREFIXES = frozenset([
    'GB', 'HJ', 'DB', 'NY', 'SN', 'CJ', 'DZ', 'LY', 'YY',
    'WS', 'RB', 'JB', 'JC', 'JG', 'JT', 'SL', 'SY', 'SH',
    'HG', 'QB', 'CB', 'NB', 'DL', 'YD', 'SC', 'GA', 'SB',
    'SJ', 'EJ', 'CH', 'MH', 'QJ', 'TB', 'WB', 'WH', 'YB',
    'ZB', 'JJ', 'KA', 'BB', 'CB', 'DA', 'DB', 'FZ', 'GH',
    'GY', 'HB', 'HY', 'JR', 'JY', 'LB', 'LD', 'LS', 'LY',
    'MH', 'MT', 'NB', 'QB', 'QC', 'QJ', 'QX', 'SB', 'SC',
    'SD', 'SG', 'SJ', 'SL', 'SN', 'SY', 'SZ', 'TB', 'TD',
    'TY', 'WB', 'WH', 'WJ', 'WM', 'WS', 'XB', 'YC', 'YD',
    'YS', 'YY', 'ZB', 'ZC', 'ZY',
    'DG', 'CLM', 'CJJ', 'DD',
    'BJH', 'BJS',
    'ISO', 'IEC', 'EN', 'ASTM', 'ANSI', 'IEEE', 'BS', 'DIN',
    'NF', 'JIS', 'AS', 'CSA', 'UNE', 'UNI', 'SS', 'NEN', 'NS',
    'SFS', 'DS', 'AATCC', 'AOAC', 'API', 'ASME', 'AWS', 'CAC',
    'CEN', 'FDA', 'IPC', 'ISA', 'ITU', 'NIST', 'OIML', 'SAE',
    'UL', 'USP', 'EPA', 'FCC', 'ICH',
    'IECTS', 'IECTR', 'IECPAS', 'IECEX',
    'ISOTS', 'ISOTR', 'ISOPAS',
])

_GENE_STRAIN_PREFIXES = frozenset([
    'MON', 'Bt', 'HKB', 'SYN', 'DAS', 'MIR', 'DP', 'TC',
    'NK', 'GA', 'MS', 'ACS', 'BXN', 'COT', 'LL', 'RF', 'MSB', 'GH',
])

_INTL_FAMILY_PREFIXES = frozenset({
    'ISO', 'IEC', 'EN', 'ASTM', 'ANSI', 'IEEE', 'BS', 'DIN', 'NF', 'JIS',
    'AS', 'CSA', 'UNE', 'UNI', 'SS', 'NEN', 'NS', 'SFS', 'DS',
    'AATCC', 'AOAC', 'API', 'ASME', 'AWS', 'CAC', 'CEN', 'FDA', 'IPC',
    'ISA', 'ITU', 'NIST', 'OIML', 'SAE', 'UL', 'USP', 'EPA', 'FCC', 'ICH',
    'IECTS', 'IECTR', 'IECPAS', 'IECEX', 'ISOTS', 'ISOTR', 'ISOPAS',
})

_CN_FAMILY_PREFIXES = frozenset({
    'GB', 'HJ', 'YY', 'DB', 'NY', 'SN', 'CJ', 'DZ', 'LY', 'WS', 'RB', 'JB',
    'JC', 'JG', 'JT', 'SL', 'SY', 'SH', 'HG', 'QB', 'CB', 'NB', 'DL', 'YD',
    'SC', 'GA', 'SB', 'SJ', 'EJ', 'CH', 'MH', 'QJ', 'TB', 'WB', 'WH', 'YB',
    'ZB', 'KA', 'BB', 'FZ', 'GH', 'GY', 'HB', 'HY', 'JR', 'JY', 'LB', 'LD',
    'LS', 'MT', 'QC', 'QX', 'SD', 'SG', 'SZ', 'TD', 'TY', 'WJ', 'WM', 'XB',
    'YC', 'YS', 'ZC', 'ZY', 'JJ', 'DA', 'CX',
    'DG', 'CJJ',
    'BJH', 'BJS', 'CLM',
})

_CROSS_FAMILY_PENALTY = 30


def _strip_punct(text):
    """只保留中文、字母、数字"""
    return _STRIP_PUNCT_RE.sub('', text)
