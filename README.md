# CMA 一单一库比对工具 V3.2

CMA (China Metrology Accreditation) 检验检测机构能力项目库管理与比对工具。

## 功能概述

| 功能 | 说明 |
|------|------|
| 能力库管理 | 导入/查看/搜索/导出 CMA 能力项目数据 |
| 上传比对 | 上传 Excel，逐条模糊比对是否在库 |
| 批次比对 | 两次导入之间自动增量比对（新增/删除/修改） |
| 更新历史 | 查看每次导入的差异报告，导出 PDF |
| 自动同步 | 启动时调用官方接口导出全量标准库并自动比对 |
| 反暴力破解 | 登录失败次数限制 + 延时锁定 |

## 官方数据源与接口

数据来自「检验检测机构资质认定能力项目库管理平台」新站（2026 年改版后）。

- **站点**：`https://cma.caqit.org.cn/web/#/standard`
- **全量导出（主用）**：`POST https://cma.caqit.org.cn/h5/standardData/exportLibrary`
  - 请求体 `{}`，返回 xlsx（约 2.4 MB，约 6.4 万条）
- **分页查询 / 总数**：`POST https://cma.caqit.org.cn/h5/standardData/list`
  - 请求体 `{"source":1,"is_export":2,"page":1,"limit":20}` → `data.total`、`data.data`
- **领域分类树**：`POST https://cma.caqit.org.cn/h5/field/tree` → 11 个一级领域

说明：

- 三个接口均为公开接口，无需登录 / token。
- `list` 的 `limit` 必须 **≥ 2**（`limit=1` 会被服务端拒绝："页码必须大于 1"）。
- 导出 Excel 列：`领域` / `标准（方法）名称` / `标准编号(含年号)/文件号` / `备注`，与旧版一致，导入逻辑无需改动。
- 旧接口 `/cma-admin/profile/能力项目库 YYYY-MM-DD.xlsx` 已随官网改版失效。
- 数据库新鲜度改为「网站总数 vs 本地条数」比对，不再依赖日期命名的文件。
- 服务器支持 TLS 1.2；`utils.get_cma_session()` 强制 TLS 1.2 以兼容部分 OpenSSL 环境。

## 技术栈

- **后端**: Python 3 + Flask + sqlite3 (标准库) + SQLite
- **前端**: Vanilla HTML/CSS/JS + Jinja2 模板
- **桌面**: pywebview + WebView2 (Windows)
- **比对**: rapidfuzz 模糊匹配 + 自定义 3 阶段检测引擎
- **导出**: fpdf2 PDF + openpyxl Excel

## 项目结构

```
├── app.py                  # Flask 主入口
├── desktop_app.py          # 桌面启动器
├── config.py               # 路径配置 + 全局状态
├── database.py             # 数据库连接与初始化
│
├── compare_history.py      # 批次比对引擎 (3 阶段增量比对)
├── matchers.py             # 模糊比对引擎 (单条匹配)
├── parsers.py              # 标准编号/名称智能解析
├── utils.py                # 公共工具函数 + 预编译正则 + CMA TLS 兼容适配器
│
├── routes_main.py          # 首页 + 数据管理路由
├── routes_history.py       # 比对历史路由
├── routes_import.py        # 导入路由
├── routes_upload.py        # 上传比对路由
├── routes_scraper.py       # 数据抓取 + 数据库新鲜度检查路由
│
├── scraper.py              # 网站数据抓取（直接调用官方接口导出/统计）
├── auto_sync.py            # 自动同步模块（导出全量库 + 入库 + 比对）
├── pdf_export.py           # PDF 导出
├── guard.py                # 反暴力破解保护
├── import_local.py         # 本地 Excel 导入脚本
├── setup_cython.py         # Cython 编译脚本
│
├── templates/
│   └── index.html          # 单页应用模板
├── static/
│   ├── app.js              # 前端逻辑
│   └── style.css           # 样式
│
├── build.spec              # PyInstaller 打包配置
├── app.manifest            # UAC 提权清单
├── requirements.txt        # Python 依赖
├── CHANGELOG_V3.0.md       # V3.0 更新日志
├── 更新说明_V3.2.md         # V3.2 更新说明
├── 更新说明_V3.1.md         # V3.1 更新说明
├── 软件介绍.md              # 软件介绍
└── 使用说明.txt             # 用户手册
```

## 核心算法

### 双引擎架构

| 引擎 | 文件 | 场景 |
|------|------|------|
| **批次比对引擎** | `compare_history.py` | 两次批次快照之间增量比对 |
| **模糊比对引擎** | `matchers.py` | 单条用户输入 vs 全量数据库 |

### 1. `smart_parse()` — 智能名称/编号拆分

自动将混合文本拆分为标准名称和编号：

```
输入: "GB/T 12345-2020 食品安全国家标准 某某检测方法"
输出: name="食品安全国家标准 某某检测方法", code="GB/T 12345-2020"
```

- 全角 -> 半角转换
- 去除书名号《》，保留内容
- 识别中文公文编号（如"国家药监局2023年第XX号"）
- ASCII 编号候选收集打分，基因株系惩罚 -60
- 扩展 Q/ 企业前缀、ED 版本后缀

### 2. `compare_data()` — 批次比对 (3 阶段)

```
Phase 1 — 编号精确匹配
  按 standard_code 建索引，同编号条目配对
  名称相似度判断是否标记为"修改"

Phase 2 — 编号变体匹配
  生成编号变体（去年份、去 Amd/Cor 修订后缀）
  GB/T <-> GB、GA <-> XF 双向跨前缀映射
  SequenceMatcher 验证名称相似度 >= 70%

Phase 3 — 纯新增/删除
  剩余未匹配条目归类为新增(当前批次)或删除(旧批次)
```

### 3. `fuzzy_match()` — 单条模糊比对

```
Phase 1 — 快速扫描
  前缀分桶(db_index) + 3-gram 快速过滤
  核心号段前缀匹配检测
  rapidfuzz partial_ratio >= threshold+15 直接返回

Phase 2 — Top-K 详细评分
  combined_score = name*0.45 + code*0.45 + token*0.10
  年份差异惩罚: 降到 threshold-0.1
  子编号数量差异: -5
  跨族系前缀惩罚: -30 (国际 vs 中国)

回退策略
  剥离修改单/勘误后缀 -> 递归重试
  剥离最后一段子编号 -> 递归重试
```

### 4. 文本标准化 (`normalize_text`)

统一的文本预处理管线，用于所有比对流程：

- 全角 -> 半角转换
- 去除非关键标点符号
- 英文字母统一小写
- 连续空白合并为单个空格

## V3.2 更新内容（官方接口迁移）

官网改版为新站 `https://cma.caqit.org.cn/web/#/standard`，原按日期命名的 Excel 下载链接失效，全面迁移到公开接口：

- `auto_sync.py`：下载改为 `POST /h5/standardData/exportLibrary`，保留流式进度 / 速度 / ETA 显示；对非 Excel 的 JSON 错误响应提前拦截
- `routes_scraper.py`：网站总数改用 `/h5/standardData/list`；新鲜度检查由「扫描日期文件」改为「网站总数 vs 本地条数」比对
- `routes_import.py`：导入后的网站总数核对同步改用新接口
- `scraper.py`：移除失效的 Playwright 页面抓取，改为直接调用导出接口下载并解析；各领域统计改用 `/h5/field/tree` + 分领域计数；修正空单元格被解析为字符串 `nan`
- 详见「官方数据源与接口」一节及 `更新说明_V3.2.md`

## V3.1 更新内容

- 修复 CMA 服务器 TLS 握手失败（服务器仅支持 TLS 1.2，Python OpenSSL 3.5 默认 TLS 1.3）
- 新增 `utils.get_cma_session()` 统一兼容适配器，替换全部连接代码
- 修复 requests 2.34 `get_connection_with_tls_context()` 覆盖 TLS 上下文问题
- 修复差异报告 PDF 导出 `KeyError: 'matched'` 崩溃
- 修复打包 EXE `_ssl` DLL 加载失败（`strip=True` 破坏 OpenSSL DLL）
- 详见 `更新说明_V3.1.md`

## 快速开始

```bash
# 1. 创建虚拟环境
python -m venv venv
venv\Scripts\activate  # Windows
# source venv/bin/activate  # Linux/Mac

# 2. 安装依赖
pip install -r requirements.txt

# 3. 初始化数据库
python -c "from database import init_db; init_db()"

# 4. 启动 Web 服务
python app.py
# 访问 http://localhost:5000

# 5. 或启动桌面版
python desktop_app.py
```

## 打包

```bash
python -m PyInstaller --clean build.spec
# 输出: dist/CMA一单一库比对工具V3.2.exe
```

## 许可证

MIT License
