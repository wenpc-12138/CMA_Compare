// ============================================================
// CMA 一单一库比对工具 - 前端脚本
// ============================================================

let searchTimeout = null;
let currentDiffPrevDate = '';
let currentDiffCurrDate = '';

// ============================================================
// Tab 切换
// ============================================================
document.querySelectorAll('.nav-tab').forEach(tab => {
    tab.addEventListener('click', () => switchTab(tab.dataset.tab));
});

function switchTab(tabId) {
    document.querySelectorAll('.nav-tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
    const tab = document.querySelector(`[data-tab="${tabId}"]`);
    if (tab) tab.classList.add('active');
    const panel = document.getElementById(tabId);
    if (panel) panel.classList.add('active');

    if (tabId === 'tab-data') { refreshDashboard(); loadCategories(); loadData(); }
    if (tabId === 'tab-history') { loadComparisonHistory(); }
}

// ============================================================
// Toast 提示
// ============================================================
function showToast(msg, type) {
    type = type || 'info';
    const toast = document.createElement('div');
    toast.className = 'toast toast-' + type;
    toast.textContent = msg;
    document.body.appendChild(toast);
    setTimeout(function() { toast.remove(); }, 3500);
}

// ============================================================
// API 请求
// ============================================================
function api(url, options) {
    options = options || {};
    return fetch(url, {
        headers: { 'Content-Type': 'application/json' },
        ...options
    }).then(function(res) { return res.json(); })
    .catch(function(e) {
        showToast('网络请求失败: ' + e.message, 'error');
        return { success: false, error: e.message };
    });
}

// ============================================================
// 退出弹窗
// ============================================================
function showExitModal() {
    document.getElementById('exitModalOverlay').classList.add('show');
}

function hideExitModal() {
    document.getElementById('exitModalOverlay').classList.remove('show');
}

function doExitApp() {
    // 调用 pywebview 暴露的 API 退出程序
    if (window.pywebview && window.pywebview.api) {
        window.pywebview.api.exit_app();
    } else {
        // 浏览器中测试时直接关闭页面
        window.close();
    }
}

// 点击遮罩层关闭退出弹窗
document.addEventListener('DOMContentLoaded', function() {
    var exitOverlay = document.getElementById('exitModalOverlay');
    if (exitOverlay) {
        exitOverlay.addEventListener('click', function(e) {
            if (e.target === exitOverlay) {
                hideExitModal();
            }
        });
    }
});

// ============================================================
// 全局新鲜度状态
// ============================================================
var dbIsFresh = null;
var dbWebsiteCount = 0;
var dbLocalCount = 0;

// ============================================================
// 仪表盘
// ============================================================
function refreshDashboard() {



    Promise.all([
        api('/api/counts'),
        api('/api/snapshot-dates'),
        api('/api/current-snapshot-date'),
        api('/api/db-freshness-status')
    ]).then(function(results) {
        var countsRes = results[0];
        var datesRes = results[1];
        var currentRes = results[2];
        var freshnessRes = results[3];

        if (countsRes.counts) {
            var total = 0;
            countsRes.counts.forEach(function(c) { total += c.count; });
            document.getElementById('statTotal').textContent = total.toLocaleString();
            document.getElementById('statCategories').textContent = countsRes.counts.length;
        }
        // 显示当前数据库的日期（从Excel文件名中提取）
        var displayDate = '无数据';
        if (currentRes.filename) {
            var match = currentRes.filename.match(/(\d{4}-\d{2}-\d{2})/);
            if (match) {
                displayDate = match[1];
            }
        }
        if (displayDate === '无数据' && currentRes.date) {
            var d = currentRes.date;
            displayDate = d.length >= 10 ? d.substring(0, 10) : d;
        }
        document.getElementById('statDate').textContent = displayDate;

        // 数据库新鲜度看板
        dbIsFresh = freshnessRes.is_fresh;
        dbWebsiteCount = freshnessRes.website_count;
        var freshnessEl = document.getElementById('statFreshness');
        var freshnessCard = document.getElementById('statFreshnessCard');
        if (freshnessEl) {
            if (dbIsFresh === true) {
                freshnessEl.textContent = '最新';
                freshnessEl.className = 'stat-value success';
                if (freshnessCard) freshnessCard.style.borderBottom = '3px solid var(--success)';
            } else if (dbIsFresh === false) {
                freshnessEl.textContent = '过期';
                freshnessEl.className = 'stat-value danger';
                if (freshnessCard) freshnessCard.style.borderBottom = '3px solid var(--danger)';
            } else {
                freshnessEl.textContent = '未检查';
                freshnessEl.className = 'stat-value warning';
                if (freshnessCard) freshnessCard.style.borderBottom = '3px solid var(--warning)';
            }
        }
    }).catch(function() {


    });
}

// ============================================================
// 启动时自动弹出数据库更新检查
// ============================================================
var _freshnessPhase = 'idle';  // idle | checking | up-to-date | update-available | syncing | sync-done | error
var _freshnessTargetDate = '';  // 检测到的最新可用日期，传递给下载接口

function showFreshnessModal() {
    _freshnessPhase = 'idle';
    var overlay = document.getElementById('freshnessModalOverlay');
    var body = document.getElementById('freshnessModalBody');
    var btn = document.getElementById('freshnessModalBtn');
    var closeBtn = document.getElementById('freshnessModalClose');
    var timeEl = document.getElementById('freshnessModalTime');
    var titleEl = document.getElementById('freshnessModalTitle');
    var progDiv = document.getElementById('freshnessModalProgress');

    overlay.style.display = 'flex';
    btn.style.display = 'none';
    if (closeBtn) closeBtn.style.display = 'none';
    if (progDiv) progDiv.style.display = 'none';
    if (titleEl) titleEl.textContent = '数据库更新检查';
    if (timeEl) timeEl.textContent = '';
    body.innerHTML = '<div style="text-align:center;padding:20px;color:var(--text-secondary);">正在连接服务器检查更新...</div>';

    _freshnessPhase = 'checking';

    api('/api/check-today-update', { method: 'POST' }).then(function(res) {
        if (!res.success) {
            _freshnessPhase = 'error';
            body.innerHTML = '<div style="text-align:center;padding:20px;color:#C42B1C;">检查失败: ' + escHtml(res.error || '网络异常') + '</div>';
            btn.textContent = '继续使用';
            btn.style.display = 'inline-flex';
            btn.onclick = closeFreshnessModal;
            return;
        }

        var today = res.today || '';
        var latestDate = res.latest_available_date || '';
        var currentDate = res.current_db_date || '';
        // 缓存目标日期，供后续 triggerFreshnessUpdate 使用
        _freshnessTargetDate = latestDate || today;
        if (timeEl) timeEl.textContent = new Date().toLocaleString('zh-CN');

        if (res.update_needed) {
            // ── 有数据更新 → 自动开始下载 ──
            _freshnessPhase = 'update-available';
            if (titleEl) titleEl.textContent = '发现数据更新';
            var updateDateDisplay = latestDate || today;
            body.innerHTML = '<div style="text-align:center;padding:12px 0;">' +
                '<div style="font-size:1.1em;font-weight:700;color:#0F7B0F;margin-bottom:8px;">&#8593; 检测到新版本！</div>' +
                '<div style="background:#DFF6DD;border-radius:8px;padding:12px;margin:8px 0;">' +
                '<div>当前数据库：<strong>' + escHtml(currentDate) + '</strong> → 最新：<strong style="color:#0F7B0F;">' + escHtml(updateDateDisplay) + '</strong></div>' +
                '</div>' +
                '<div style="font-size:0.85em;color:var(--text-secondary);margin-top:8px;">正在自动下载更新，请稍候...</div>' +
                '</div>';
            btn.style.display = 'none';
            // 自动触发更新（会用 _freshnessTargetDate）
            triggerFreshnessUpdate();
        } else {
            // ── 数据库已是最新 ──
            _freshnessPhase = 'up-to-date';
            if (titleEl) titleEl.textContent = '数据库状态';
            var dateInfo = currentDate ? '数据库日期：<strong>' + escHtml(currentDate) + '</strong>' : '暂无数据';
            body.innerHTML = '<div style="text-align:center;padding:12px 0;">' +
                '<div style="font-size:1.3em;font-weight:700;color:#0F7B0F;margin-bottom:8px;">&#10003; 数据库已是最新！</div>' +
                '<div style="color:var(--text-secondary);">' + dateInfo + '</div>' +
                '<div style="font-size:0.85em;color:var(--text-tertiary);margin-top:4px;">' + escHtml(res.current_count.toLocaleString()) + ' 条数据</div>' +
                '</div>';
            btn.textContent = '继续使用';
            btn.style.display = 'inline-flex';
            btn.onclick = closeFreshnessModal;
        }
        refreshDashboard();
    }).catch(function(e) {
        _freshnessPhase = 'error';
        body.innerHTML = '<div style="text-align:center;padding:20px;color:#C42B1C;">检查出错: ' + escHtml(e.message || '') + '</div>';
        btn.textContent = '继续使用';
        btn.style.display = 'inline-flex';
        btn.onclick = closeFreshnessModal;
    });
}

function triggerFreshnessUpdate() {
    // 用户点击"立即更新"或自动触发
    _freshnessPhase = 'syncing';
    var body = document.getElementById('freshnessModalBody');
    var btn = document.getElementById('freshnessModalBtn');
    var progDiv = document.getElementById('freshnessModalProgress');
    var titleEl = document.getElementById('freshnessModalTitle');

    if (titleEl) titleEl.textContent = '正在更新数据库';
    // 标题居中显示在进度条上方
    body.innerHTML = '';
    btn.style.display = 'none';
    if (progDiv) progDiv.style.display = 'block';
    document.getElementById('freshnessProgressFill').style.width = '0%';
    document.getElementById('freshnessProgressPct').textContent = '0%';
    document.getElementById('freshnessProgressMsg').textContent = '';
    var badgeEl = document.getElementById('freshnessPhaseBadge');
    if (badgeEl) { badgeEl.textContent = '下载数据'; badgeEl.className = 'sync-phase-badge downloading'; badgeEl.style.display = 'inline-block'; }
    var dlMsgEl = document.getElementById('freshnessDlMsg');
    if (dlMsgEl) dlMsgEl.style.display = 'none';

    // 触发后台同步，传入目标日期
    api('/api/auto-sync/trigger', { method: 'POST', body: JSON.stringify({ target_date: _freshnessTargetDate || '' }) }).then(function(res) {
        if (!res.success && res.error) {
            // 如果同步任务已在运行中，直接开始轮询
            if (res.error.indexOf('已在运行') >= 0) {
                pollFreshnessSyncProgress();
                return;
            }
            body.innerHTML = '<div style="text-align:center;padding:20px;color:#C42B1C;">启动失败: ' + escHtml(res.error) + '</div>';
            btn.textContent = '关闭';
            btn.style.display = 'inline-flex';
            btn.onclick = closeFreshnessModal;
            return;
        }
        // 开始轮询进度
        pollFreshnessSyncProgress();
    }).catch(function() {
        body.innerHTML = '<div style="text-align:center;padding:20px;color:#C42B1C;">无法启动更新任务</div>';
        btn.textContent = '关闭';
        btn.style.display = 'inline-flex';
        btn.onclick = closeFreshnessModal;
    });
}

function pollFreshnessSyncProgress() {
    var syncPollTimer = setInterval(function() {
        api('/api/auto-sync/status').then(function(res) {
            var fill = document.getElementById('freshnessProgressFill');
            var pct = document.getElementById('freshnessProgressPct');
            var msg = document.getElementById('freshnessProgressMsg');
            var badge = document.getElementById('freshnessPhaseBadge');
            var dlMsg = document.getElementById('freshnessDlMsg');

            if (res.phase === 'done') {
                clearInterval(syncPollTimer);
                _freshnessPhase = 'sync-done';
                if (dlMsg) dlMsg.style.display = 'none';
                showFreshnessSyncResult(res);
            } else if (res.phase === 'error') {
                clearInterval(syncPollTimer);
                _freshnessPhase = 'error';
                if (dlMsg) dlMsg.style.display = 'none';
                showFreshnessSyncError(res);
            } else if (res.phase !== 'idle') {
                // 使用阶段内独立进度 (0-100)
                var phasePct = res.phase_progress || 0;
                if (fill) fill.style.width = phasePct + '%';
                if (pct) pct.textContent = phasePct + '%';

                // 阶段标签
                var phaseLabels = {
                    'downloading': '下载数据',
                    'parsing': '解析数据',
                    'importing': '导入数据库',
                    'comparing': '比对差异'
                };
                var label = res.phase_label || phaseLabels[res.phase] || '处理中';
                if (badge) {
                    badge.textContent = label;
                    badge.className = 'sync-phase-badge ' + (res.phase || '');
                    badge.style.display = 'inline-block';
                }

                // 非下载阶段：显示在进度条下方的阶段描述
                if (msg) {
                    if (res.phase === 'downloading') {
                        msg.textContent = '';  // 下载阶段由 dlMsg 单独显示，避免重复
                    } else {
                        var phaseMsgs = {
                            'parsing': '正在解析 Excel 数据...',
                            'importing': res.message || '正在导入数据库...',
                            'comparing': res.message || '正在比对差异...'
                        };
                        msg.textContent = phaseMsgs[res.phase] || res.message || '';
                    }
                }

                // 下载详情消息（KB 进度 + ETA）放在进度条下方
                if (res.phase === 'downloading') {
                    if (dlMsg) {
                        dlMsg.style.display = 'block';
                        var msgText = res.message || '正在下载...';
                        // 拼接 ETA
                        var etaText = '';
                        if (res.eta_seconds > 0) {
                            var etaSec = res.eta_seconds;
                            if (etaSec < 60) {
                                etaText = '  剩余约 ' + etaSec + ' 秒';
                            } else if (etaSec < 3600) {
                                etaText = '  剩余约 ' + Math.ceil(etaSec / 60) + ' 分钟';
                            } else {
                                etaText = '  剩余约 ' + Math.ceil(etaSec / 3600) + ' 小时';
                            }
                        }
                        dlMsg.textContent = msgText + etaText;
                    }
                } else {
                    if (dlMsg) dlMsg.style.display = 'none';
                }
            }
        }).catch(function() {});
    }, 500);
}

function showFreshnessSyncResult(res) {
    var body = document.getElementById('freshnessModalBody');
    var btn = document.getElementById('freshnessModalBtn');
    var closeBtn = document.getElementById('freshnessModalClose');
    var progDiv = document.getElementById('freshnessModalProgress');
    var titleEl = document.getElementById('freshnessModalTitle');

    if (titleEl) titleEl.textContent = '更新完成';
    if (progDiv) progDiv.style.display = 'none';

    var result = res.result || {};
    var total = result.total || 0;
    var added = result.added || 0;
    var deleted = result.deleted || 0;
    var modified = result.modified || 0;

    var prevBatchId = result.prev_batch_id;
    var currBatchId = result.batch_id;
    var hasDiff = (added > 0 || deleted > 0 || modified > 0) && prevBatchId && currBatchId;

    var diffSuffix = hasDiff ? '' : '，无差异变化';
    body.innerHTML = '<div style="text-align:center;padding:12px 0;">' +
        '<div style="font-size:1.3em;font-weight:700;color:#0F7B0F;margin-bottom:8px;">&#10003; 数据库更新完成！</div>' +
        '<div style="background:#DFF6DD;border-radius:8px;padding:12px;margin:8px 0;">' +
        '<div style="display:flex;justify-content:center;gap:18px;flex-wrap:wrap;">' +
        '<div style="text-align:center;"><div style="font-size:1.5em;font-weight:700;">' + total.toLocaleString() + '</div><div style="font-size:0.85em;color:var(--text-secondary);">总数据量</div></div>' +
        '<div style="text-align:center;"><div style="font-size:1.5em;font-weight:700;color:#0F7B0F;">' + added + '</div><div style="font-size:0.85em;color:var(--text-secondary);">新增</div></div>' +
        '<div style="text-align:center;"><div style="font-size:1.5em;font-weight:700;color:#C42B1C;">' + deleted + '</div><div style="font-size:0.85em;color:var(--text-secondary);">删除</div></div>' +
        '<div style="text-align:center;"><div style="font-size:1.5em;font-weight:700;color:#D4A017;">' + modified + '</div><div style="font-size:0.85em;color:var(--text-secondary);">修改</div></div>' +
        '</div></div>' +
        '<div style="font-size:0.85em;color:var(--text-secondary);margin-top:8px;">' +
        '数据库已更新至最新版本' + diffSuffix +
        '</div>' +
        '</div>';

    // 确认按钮
    btn.textContent = '确认';
    btn.style.display = 'inline-flex';
    btn.onclick = function() {
        closeFreshnessModal();
        refreshDashboard();
        loadCategories();
        loadData();
        stopAutoSyncPolling();
    };

    // 差异按钮（有差异时显示）
    if (closeBtn) {
        closeBtn.style.display = hasDiff ? 'inline-flex' : 'none';
        closeBtn.textContent = '查看数据库差异';
        closeBtn.onclick = function() {
            closeFreshnessModal();
            switchTab('tab-history');
            setTimeout(function() {
                viewComparisonDetail(prevBatchId, currBatchId);
            }, 200);
        };
    }

    refreshDashboard();
}

function showFreshnessSyncError(res) {
    var body = document.getElementById('freshnessModalBody');
    var btn = document.getElementById('freshnessModalBtn');
    var progDiv = document.getElementById('freshnessModalProgress');
    var titleEl = document.getElementById('freshnessModalTitle');

    if (titleEl) titleEl.textContent = '更新失败';
    if (progDiv) progDiv.style.display = 'none';
    body.innerHTML = '<div style="text-align:center;padding:12px 0;">' +
        '<div style="font-size:1.1em;font-weight:700;color:#C42B1C;">数据库更新失败</div>' +
        '<div style="color:var(--text-secondary);margin-top:8px;">' + escHtml(res.error || res.message || '未知错误') + '</div>' +
        '<div style="font-size:0.85em;color:var(--text-tertiary);margin-top:8px;">请检查网络连接后重试</div>' +
        '</div>';
    btn.textContent = '关闭';
    btn.style.display = 'inline-flex';
    btn.onclick = closeFreshnessModal;
}

function closeFreshnessModal() {
    document.getElementById('freshnessModalOverlay').style.display = 'none';
}

// ============================================================
// 核对网站数量（手动触发）
// ============================================================
function checkWebsiteCounts() {



    api('/api/check-counts', { method: 'POST' }).then(function(res) {
        var container = document.getElementById('countCheckResult');
        var content = document.getElementById('countCheckContent');
        container.style.display = 'block';

        if (res.success) {
            if (res.has_differences) {
                var html = '<div style="margin-bottom:12px;color:#C42B1C;font-weight:600;">检测到数量差异！</div>';
                html += '<table><thead><tr><th>领域</th><th>本地数量</th><th>网站数量</th><th>差异</th></tr></thead><tbody>';
                res.differences.forEach(function(d) {
                    var sign = d.diff > 0 ? '+' : '';
                    html += '<tr><td>' + d.category + '</td><td>' + d.local_count + '</td><td>' + d.website_count + '</td>';
                    html += '<td style="color:' + (d.diff > 0 ? '#0F7B0F' : '#C42B1C') + '">' + sign + d.diff + '</td></tr>';
                });
                html += '</tbody></table>';
                html += '<div style="margin-top:12px;"><button class="btn btn-success btn-sm" onclick="scrapeWebsite()">⬇️ 下载最新数据</button></div>';
                content.innerHTML = html;
                showToast('检测到数量差异，建议下载最新数据', 'warning');
            } else {
                content.innerHTML = '<div style="color:#0F7B0F;">所有领域数量一致，无需更新</div>';
                showToast('数据已是最新', 'success');
            }
        } else {
            content.innerHTML = '<div style="color:#C42B1C;">核对失败: ' + res.error + '</div>' +
                '<div style="margin-top:8px;color:var(--text-secondary);font-size:0.85em;">提示：请确保已安装 Playwright 浏览器 (playwright install chromium)</div>';
            showToast('核对失败，请检查网络或浏览器配置', 'error');
        }
    }).finally(function() {
        if (btn) { btn.disabled = false; btn.textContent = '核对网站数量'; }
    });
}

// ============================================================
// 抓取网站数据
// ============================================================
function scrapeWebsite() {
    var btns = document.querySelectorAll('.btn-success');
    btns.forEach(function(b) { b.disabled = true; b.textContent = '抓取中...'; });

    var progresses = document.querySelectorAll('[id^="scrapeProgress"]');
    progresses.forEach(function(p) { p.style.display = 'block'; });




    api('/api/scrape', { method: 'POST' }).then(function(res) {
        if (!res.success) {
            showToast('抓取启动失败: ' + res.error, 'error');
            progresses.forEach(function(p) { p.style.display = 'none'; });
            btns.forEach(function(b) { b.disabled = false; b.textContent = '开始抓取'; });
        } else {
            showToast('抓取任务已启动，请稍候...', 'info');
            pollScrapeStatus(btns, progresses);
        }
    }).catch(function(e) {
        showToast('抓取出错: ' + e.message, 'error');


        progresses.forEach(function(p) { p.style.display = 'none'; });
        btns.forEach(function(b) { b.disabled = false; b.textContent = '开始抓取'; });
    });
}

function pollScrapeStatus(btns, progresses) {
    var attempts = 0;
    var interval = setInterval(function() {
        attempts++;
        api('/api/scrape-status').then(function(res) {
            var textEls = document.querySelectorAll('[id*="scrapeProgressText"]');
            textEls.forEach(function(el) { el.textContent = res.progress || '处理中...'; });

            if (!res.running) {
                clearInterval(interval);
                progresses.forEach(function(p) { p.style.display = 'none'; });
                btns.forEach(function(b) { b.disabled = false; b.textContent = '开始抓取'; });

                if (res.error) {
                    showToast('抓取失败: ' + res.error, 'error');


                } else if (res.result) {
                    var r = res.result;
                    showToast('抓取完成! 共 ' + r.total + ' 条数据', 'success');
                    var resultEl = document.getElementById('scrapeResult2');
                    if (resultEl) {
                        var html = '<div style="color:#0F7B0F;">抓取完成</div>';
                        html += '<div>总数据: ' + r.total + ' 条 | 日期: ' + r.snapshot_date + '</div>';
                        if (r.prev_date) {
                            html += '<div>新增: ' + r.added + ' 条 | 删除: ' + r.deleted + ' 条</div>';
                        }
                        resultEl.innerHTML = html;
                    }


                    refreshDashboard();
                    loadCategories();
                }
            }
        });

        if (attempts >= 120) {
            clearInterval(interval);
            showToast('抓取超时，请检查网络', 'warning');


            progresses.forEach(function(p) { p.style.display = 'none'; });
            btns.forEach(function(b) { b.disabled = false; b.textContent = '开始抓取'; });
        }
    }, 2000);
}

// ============================================================
// 数据浏览
// ============================================================
function loadCategories() {
    api('/api/categories').then(function(res) {
        var sel = document.getElementById('filterCategory');
        if (sel) {
            sel.innerHTML = '<option value="">全部领域</option>';
            (res.categories || []).forEach(function(c) {
                sel.innerHTML += '<option value="' + c + '">' + c + '</option>';
            });
        }
        // 更新领域数量
        var dc = document.getElementById('domainCount');
        if (dc) {
            var cnt = (res.categories || []).length;
            dc.textContent = '共 ' + cnt + ' 个领域';
        }
    });
}

function debounceSearch() {
    if (searchTimeout) clearTimeout(searchTimeout);
    searchTimeout = setTimeout(function() { loadData(); }, 400);
}

function loadData(page) {
    page = page || 1;
    var category = document.getElementById('filterCategory').value;
    var search = document.getElementById('filterSearch').value;
    var ps = document.getElementById('perPageSelect');
    var perPage = ps ? parseInt(ps.value) : 50;

    api('/api/data?category=' + encodeURIComponent(category) + '&search=' + encodeURIComponent(search) + '&page=' + page + '&per_page=' + perPage)
    .then(function(res) {
        var container = document.getElementById('dataTableContainer');
        if (res.data && res.data.length > 0) {
            var html = '<table><thead><tr><th>#</th><th>领域</th><th>标准(方法)名称</th><th>标准编号(含年号)/文件号</th><th>备注</th></tr></thead><tbody>';
            res.data.forEach(function(r, i) {
                var sn = escHtml(r.standard_name || '');
                var sc = escHtml(r.standard_code || '');
                var rm = escHtml(r.remark || '');
                html += '<tr><td>' + ((page - 1) * perPage + i + 1) + '</td>';
                html += '<td class="cell-category"><span class="badge badge-info">' + escHtml(r.category || '') + '</span></td>';
                html += '<td data-tooltip="' + sn + '">' + sn + '</td>';
                html += '<td data-tooltip="' + sc + '">' + sc + '</td>';
                html += '<td data-tooltip="' + rm + '">' + rm + '</td></tr>';
            });
            html += '</tbody></table>';
            container.innerHTML = html;
            renderPagination(res.page, res.total_pages);
        } else {
            container.innerHTML = '<div class="empty-state"><div class="icon">-</div><div>暂无数据</div><div class="action-hint">请先上传能力库数据</div></div>';
            document.getElementById('dataPagination').innerHTML = '';
        }
    });
}

function changePerPage() {
    loadData(1);
}

function renderPagination(current, total) {
    var container = document.getElementById('dataPagination');
    if (total <= 1) { container.innerHTML = ''; return; }

    var maxShow = 10;
    var half = Math.floor(maxShow / 2);
    var start = Math.max(1, current - half);
    var end = Math.min(total, start + maxShow - 1);
    if (end - start + 1 < maxShow) {
        start = Math.max(1, end - maxShow + 1);
    }

    var perPage = document.getElementById('perPageSelect') ? document.getElementById('perPageSelect').value : 50;
    var html = '<div class="pagination-bar">';
    html += '<button class="btn-page" ' + (current === 1 ? 'disabled' : '') + ' onclick="loadData(' + (current - 1) + ')">◀ 上一页</button>';
    for (var i = start; i <= end; i++) {
        html += '<button class="btn-page' + (i === current ? ' active' : '') + '" onclick="loadData(' + i + ')">' + i + '</button>';
    }
    html += '<button class="btn-page" ' + (current === total ? 'disabled' : '') + ' onclick="loadData(' + (current + 1) + ')">下一页 ▶</button>';
    html += '<select id="perPageSelect" onchange="changePerPage()" class="per-page-select">' +
        '<option value="10"' + (perPage == 10 ? ' selected' : '') + '>10条/页</option>' +
        '<option value="20"' + (perPage == 20 ? ' selected' : '') + '>20条/页</option>' +
        '<option value="30"' + (perPage == 30 ? ' selected' : '') + '>30条/页</option>' +
        '<option value="50"' + (perPage == 50 ? ' selected' : '') + '>50条/页</option>' +
        '<option value="100"' + (perPage == 100 ? ' selected' : '') + '>100条/页</option>' +
        '<option value="200"' + (perPage == 200 ? ' selected' : '') + '>200条/页</option>' +
        '</select>';
    html += '</div>';
    container.innerHTML = html;
}

function exportCurrentData() {
    var category = document.getElementById('filterCategory').value;
    var search = document.getElementById('filterSearch').value;
    api('/api/data?category=' + encodeURIComponent(category) + '&search=' + encodeURIComponent(search) + '&page=1&per_page=100000')
    .then(function(res) {
        if (res.data && res.data.length > 0) {
            var csv = '\uFEFF领域,标准(方法)名称,标准编号(含年号)/文件号,备注\n';
            res.data.forEach(function(r) {
                csv += '"' + (r.category || '') + '","' + (r.standard_name || '') + '","' + (r.standard_code || '') + '","' + (r.remark || '') + '"\n';
            });
            var blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
            var url = URL.createObjectURL(blob);
            var a = document.createElement('a');
            a.href = url;
            a.download = 'cma_export_' + new Date().toISOString().slice(0,10) + '.csv';
            a.click();
            URL.revokeObjectURL(url);
            showToast('导出成功', 'success');
        }
    });
}

// ============================================================
// 手动上传
// ============================================================
function handleDragOver(e) {
    e.preventDefault();
    e.stopPropagation();
    var zone = document.getElementById('uploadZone');
    if (zone) zone.style.borderColor = '#0078D4';
}

function handleDrop(e) {
    e.preventDefault();
    e.stopPropagation();
    var zone = document.getElementById('uploadZone');
    if (zone) zone.style.borderColor = '';
    var files = e.dataTransfer.files;
    if (files.length > 0) {
        doUploadFile(files[0]);
    }
}

function handleFileUpload(input) {
    var file = input.files[0];
    if (file) doUploadFile(file);
    input.value = '';
}

function doUploadFile(file) {
    var formData = new FormData();
    formData.append('file', file);

    // 显示进度条
    var progressDiv = document.getElementById('importProgress');
    var progressFill = document.getElementById('importProgressFill');
    var progressText = document.getElementById('importProgressText');
    var progressMsg = document.getElementById('importProgressMsg');
    var progressTitle = document.getElementById('importProgressTitle');
    var resultDiv = document.getElementById('importResult');

    resultDiv.innerHTML = '';
    progressDiv.style.display = 'block';
    progressTitle.textContent = '导入进度';
    progressFill.style.width = '10%';
    progressMsg.textContent = '正在解析文件...';

    fetch('/api/import-data', { method: 'POST', body: formData })
    .then(function(r) { return r.json(); })
    .then(function(res) {
        if (!res.success) {
            progressDiv.style.display = 'none';
            resultDiv.innerHTML = '<div style="color:#C42B1C;font-weight:600;">上传失败</div>' +
                '<div style="color:var(--text-secondary);white-space:pre-line;">' + escHtml(res.error || '未知错误') + '</div>';
            showToast('上传失败', 'error');
            return;
        }

        // 轮询进度
        pollImportProgress(file);
    }).catch(function(e) {
        progressDiv.style.display = 'none';
        resultDiv.innerHTML = '<div style="color:#C42B1C;">上传出错: ' + escHtml(e.message) + '</div>';
        showToast('网络错误', 'error');
    });
}

function pollImportProgress(file) {
    var progressDiv = document.getElementById('importProgress');
    var progressFill = document.getElementById('importProgressFill');
    var progressText = document.getElementById('importProgressText');
    var progressMsg = document.getElementById('importProgressMsg');
    var progressTitle = document.getElementById('importProgressTitle');
    var resultDiv = document.getElementById('importResult');

    fetch('/api/import-progress')
    .then(function(r) { return r.json(); })
    .then(function(data) {
        if (!data.running && data.error) {
            progressDiv.style.display = 'none';
            resultDiv.innerHTML = '<div style="color:#C42B1C;font-weight:600;">导入失败</div>' +
                '<div style="color:var(--text-secondary);white-space:pre-line;">' + escHtml(data.error) + '</div>';
            showToast('导入失败', 'error');
            return;
        }

        var phase = data.phase || '';
        var pct = 0;
        if (phase === 'parsing') {
            pct = 10;
            progressMsg.textContent = '正在解析文件...';
        } else if (phase === 'inserting') {
            if (data.total > 0) {
                pct = 10 + Math.round((data.current / data.total) * 75);
            }
            progressMsg.textContent = '正在导入数据... ' + data.current + ' / ' + data.total;
        } else if (phase === 'comparing') {
            pct = 90;
            progressMsg.textContent = '正在比对数据...';
        } else if (phase === 'done' && data.result) {
            pct = 100;
            progressTitle.textContent = '导入完成';
            progressFill.style.width = '100%';
            progressMsg.textContent = '';
            progressText.textContent = data.result.inserted + ' / ' + data.result.inserted;
            setTimeout(function() { progressDiv.style.display = 'none'; }, 500);

            var res = data.result;
            var html = '<div style="color:#0F7B0F;font-weight:600;margin-bottom:8px;">上传成功!</div>';
            html += '<div>文件: <strong>' + escHtml(file.name) + '</strong></div>';
            html += '<div>批次: <strong>' + escHtml(res.batch_name || res.snapshot_date) + '</strong></div>';
            html += '<div>上传数据: <strong>' + res.inserted + '</strong> 条</div>';

            if (res.prev_batch_id) {
                html += '<div style="margin-top:8px;padding:8px;background:#F7F7F7;border-radius:8px;">';
                html += '<strong>与上次数据比对结果：</strong><br>';
                html += '<span style="color:#0F7B0F;">新增: ' + res.added_count + ' 条</span> &nbsp; ';
                html += '<span style="color:#C42B1C;">删除: ' + res.deleted_count + ' 条</span> &nbsp; ';
                html += '<span style="color:#D4A017;">修改: ' + (res.modified_count || 0) + ' 条</span>';
                if (res.added_count > 0 || res.deleted_count > 0 || res.modified_count > 0) {
                    html += ' <button class="btn btn-outline btn-sm" onclick="switchTab(\'tab-history\');setTimeout(function(){viewComparisonDetail(\'' + res.prev_batch_id + '\',\'' + res.batch_id + '\')},300)" style="margin-left:8px;">查看详情 →</button>';
                }
                html += '</div>';
            } else {
                html += '<div style="margin-top:8px;color:var(--text-secondary);">这是首次上传，暂无比对数据。再次上传时会自动比对。</div>';
            }

            resultDiv.innerHTML = html;
            showToast('上传成功! ' + res.inserted + ' 条数据', 'success');
            // 上传完成后强制刷新数据库新鲜度，并重置版本轮询
            api('/api/check-db-freshness', { method: 'POST' }).then(function() {
                refreshDashboard();
            }).catch(function() {
                refreshDashboard();
            });
            // 同步版本号，避免轮询误报
            api('/api/db-version').then(function(verRes) {
                dbCurrentVersion = verRes.version || '';
                dbUpdateNotified = false;
            }).catch(function() {});
            loadCategories();
            return;
        }

        progressFill.style.width = pct + '%';
        if (data.total > 0 && phase === 'inserting') {
            progressText.textContent = data.current + ' / ' + data.total;
        }

        if (data.running) {
            setTimeout(function() { pollImportProgress(file); }, 300);
        }
    }).catch(function(e) {
        progressDiv.style.display = 'none';
        showToast('进度查询失败: ' + e.message, 'error');
    });
}

// ============================================================
// 比对历史
// ============================================================
function loadComparisonHistory() {
    api('/api/comparison-history').then(function(res) {
        var container = document.getElementById('historyList');
        if (res.date_pairs && res.date_pairs.length > 0) {
            var html = '<table><thead><tr><th>#</th><th>数据库 (新)</th><th>数据库 (旧)</th><th>操作</th></tr></thead><tbody>';
            res.date_pairs.forEach(function(pair, i) {
                var currDisplay = pair.curr_name || pair.curr;
                var prevDisplay = pair.prev_name || pair.prev;
                if (currDisplay.length >= 19) currDisplay = currDisplay.substring(0,10) + ' ' + currDisplay.substring(11,19);
                if (prevDisplay.length >= 19) prevDisplay = prevDisplay.substring(0,10) + ' ' + prevDisplay.substring(11,19);
                html += '<tr><td>' + (i+1) + '</td><td>' + escHtml(currDisplay) + '</td><td>' + escHtml(prevDisplay) + '</td>';
                html += '<td><button class="btn btn-outline btn-sm" onclick="viewComparisonDetail(\'' + (pair.prev_batch_id || pair.prev) + '\',\'' + (pair.curr_batch_id || pair.curr) + '\')">查看详情</button></td></tr>';
            });
            html += '</tbody></table>';
            container.innerHTML = html;
        } else {
            container.innerHTML = '<div class="empty-state"><div class="icon">-</div><div>暂无比对记录</div><div class="action-hint">上传多次数据后会自动生成比对记录</div></div>';
            document.getElementById('historyDetail').style.display = 'none';
        }
    });
}

var currentDiffAllResults = [];  // 缓存全部比对结果，用于前端筛选

function viewComparisonDetail(prevDate, currDate) {
    currentDiffPrevDate = prevDate;
    currentDiffCurrDate = currDate;

    var params = '';
    if (/^\d+$/.test(prevDate) && /^\d+$/.test(currDate)) {
        params = 'prev_batch_id=' + prevDate + '&curr_batch_id=' + currDate;
    } else {
        params = 'prev_date=' + encodeURIComponent(prevDate) + '&curr_date=' + encodeURIComponent(currDate);
    }

    api('/api/comparison-detail?' + params).then(function(res) {
        var detail = document.getElementById('historyDetail');
        detail.style.display = 'block';

        // 缓存全量数据
        currentDiffAllResults = res.all;

        // 填充领域筛选下拉框
        var catSelect = document.getElementById('diffCategoryFilter');
        catSelect.innerHTML = '<option value="">全部领域</option>';
        if (res.categories && res.categories.length > 0) {
            res.categories.forEach(function(cat) {
                catSelect.innerHTML += '<option value="' + escHtml(cat) + '">' + escHtml(cat) + '</option>';
            });
        }

        // 重置类型筛选
        document.getElementById('diffTypeFilter').value = '';

        // 显示摘要
        renderDiffSummary(res);

        // 显示全量数据
        renderDiffTable(res.all);

        detail.scrollIntoView({ behavior: 'smooth' });
    });
}

function applyDiffFilters() {
    var typeFilter = document.getElementById('diffTypeFilter').value;
    var catFilter = document.getElementById('diffCategoryFilter').value;
    var searchEl = document.getElementById('diffSearch');
    diffFilterSearch = searchEl ? searchEl.value.trim().toLowerCase() : '';

    var filtered = currentDiffAllResults;
    if (typeFilter) {
        filtered = filtered.filter(function(r) { return r.change_type === typeFilter; });
    }
    if (catFilter) {
        filtered = filtered.filter(function(r) { return r.category === catFilter; });
    }
    if (diffFilterSearch) {
        filtered = filtered.filter(function(r) {
            return (r.standard_name || '').toLowerCase().indexOf(diffFilterSearch) >= 0 ||
                   (r.standard_code || '').toLowerCase().indexOf(diffFilterSearch) >= 0;
        });
    }

    // 重新计算摘要
    var added = filtered.filter(function(r) { return r.change_type === '新增'; });
    var deleted = filtered.filter(function(r) { return r.change_type === '删除'; });
    var modified = filtered.filter(function(r) { return r.change_type === '修改'; });

    var summary = {
        added_count: added.length,
        deleted_count: deleted.length,
        modified_count: modified.length,
        all: filtered
    };
    renderDiffSummary(summary);
    renderDiffTable(filtered);
}

function renderDiffSummary(res) {
    var summary = document.getElementById('diffSummary');
    var currDisplay = currentDiffCurrDate;
    var prevDisplay = currentDiffPrevDate;
    summary.innerHTML =
        '<div class="diff-summary-item"><span style="font-size:0.85em;">数据库 (新)</span><br><strong>' + escHtml(currDisplay) + '</strong></div>' +
        '<div class="diff-summary-item"><span style="font-size:0.85em;">数据库 (旧)</span><br><strong>' + escHtml(prevDisplay) + '</strong></div>' +
        '<div class="diff-summary-item"><span style="color:#0F7B0F;">新增</span><br><span class="num" style="color:#0F7B0F;">' + (res.added_count || 0) + '</span></div>' +
        '<div class="diff-summary-item"><span style="color:#C42B1C;">删除</span><br><span class="num" style="color:#C42B1C;">' + (res.deleted_count || 0) + '</span></div>' +
        '<div class="diff-summary-item"><span style="color:#856404;">修改</span><br><span class="num" style="color:#856404;">' + (res.modified_count || 0) + '</span></div>';
}

// 差异表格分页与搜索
var diffPage = 1;
var diffPerPage = 50;
var diffCurrentRows = [];
var diffFilterSearch = '';
var diffSearchTimeout = null;

function debounceDiffSearch() {
    if (diffSearchTimeout) clearTimeout(diffSearchTimeout);
    diffSearchTimeout = setTimeout(function() { applyDiffFilters(); }, 300);
}

function renderDiffTable(rows, resetPage) {
    diffCurrentRows = rows;
    if (resetPage !== false) diffPage = 1;
    showDiffPage();
}

function showDiffPage() {
    var totalPages = Math.ceil(diffCurrentRows.length / diffPerPage) || 1;
    if (diffPage > totalPages) diffPage = totalPages;
    if (diffPage < 1) diffPage = 1;

    var start = (diffPage - 1) * diffPerPage;
    var pageRows = diffCurrentRows.slice(start, start + diffPerPage);

    // 一次性构建 HTML（避免 innerHTML += 逐行重绘卡死）
    var html = '';
    for (var i = 0; i < pageRows.length; i++) {
        var r = pageRows[i];
        var snFull = escHtml(r.standard_name || '');
        var scFull = escHtml(r.standard_code || '');
        var rmFull = escHtml(r.remark || '');

        if (r.change_type === '新增') {
            html += '<tr class="row-added"><td><span class="badge badge-success">新增</span></td>' +
                '<td class="cell-category"><span class="badge badge-info">' + escHtml(r.category || '') + '</span></td>' +
                '<td data-tooltip="' + snFull + '" class="cell-name">' + snFull + '</td>' +
                '<td data-tooltip="' + scFull + '" class="cell-code">' + scFull + '</td>' +
                '<td></td>' +
                '<td data-tooltip="' + rmFull + '" class="cell-remark">' + rmFull + '</td></tr>';
        } else if (r.change_type === '删除') {
            html += '<tr class="row-deleted"><td><span class="badge badge-danger">删除</span></td>' +
                '<td class="cell-category"><span class="badge badge-info">' + escHtml(r.category || '') + '</span></td>' +
                '<td data-tooltip="' + snFull + '" class="cell-name">' + snFull + '</td>' +
                '<td data-tooltip="' + scFull + '" class="cell-code">' + scFull + '</td>' +
                '<td></td>' +
                '<td data-tooltip="' + rmFull + '" class="cell-remark">' + rmFull + '</td></tr>';
        } else {
            // 修改：单行显示，hover 显示前后对比
            var adjustDesc = r.adjust_desc || '';
            var pName = r.prev_name || r.standard_name || '';
            var pCode = r.prev_code || r.standard_code || '';
            var pRemark = r.prev_remark || '';
            var pCategory = r.prev_category || r.category || '';
            var cName = r.standard_name || '';
            var cCode = r.standard_code || '';
            var cRemark = r.remark || '';
            var cCategory = r.category || '';

            var catChanged = adjustDesc.indexOf('领域') >= 0;
            var nameChanged = adjustDesc.indexOf('标准(方法)名称') >= 0;
            var codeChanged = adjustDesc.indexOf('标准编号') >= 0;
            var remarkChanged = adjustDesc.indexOf('备注') >= 0;

            // 工具提示：显示前后变化
            function fieldTooltip(before, after, changed) {
                if (changed && before !== after) {
                    return escHtml('修改前: ' + before + '\n修改后: ' + after);
                }
                return escHtml(after || before);
            }

            // 单元格样式（有变化加底色区分）
            function cellMarkup(before, after, changed, fullEsc) {
                if (changed && before !== after) {
                    return '<span class="mod-before">' + escHtml(fullEsc || before) + '</span> <span class="mod-arrow">→</span> <span class="mod-after">' + escHtml(fullEsc || after) + '</span>';
                }
                return escHtml(fullEsc || after || before);
            }

            var catDisplay = cellMarkup(pCategory, cCategory, catChanged);
            var nameDisplay = cellMarkup(pName, cName, nameChanged);
            var codeDisplay = cellMarkup(pCode, cCode, codeChanged);
            var remarkDisplay = cellMarkup(pRemark, cRemark, remarkChanged);

            var nameTooltip = fieldTooltip(pName, cName, nameChanged);
            var codeTooltip = fieldTooltip(pCode, cCode, codeChanged);
            var remarkTooltip = fieldTooltip(pRemark, cRemark, remarkChanged);
            var catTooltip = fieldTooltip(pCategory, cCategory, catChanged);

            html += '<tr class="row-modified">' +
                '<td><span class="badge badge-modified">修改</span></td>' +
                '<td data-tooltip="' + catTooltip + '" class="cell-category">' + catDisplay + '</td>' +
                '<td data-tooltip="' + nameTooltip + '" class="cell-name">' + nameDisplay + '</td>' +
                '<td data-tooltip="' + codeTooltip + '" class="cell-code">' + codeDisplay + '</td>' +
                '<td data-tooltip="' + escHtml(adjustDesc) + '" class="cell-adjust">' + escHtml(adjustDesc) + '</td>' +
                '<td data-tooltip="' + remarkTooltip + '" class="cell-remark">' + remarkDisplay + '</td>' +
                '</tr>';
        }
    }

    document.getElementById('diffTableBody').innerHTML = html;

    // 分页控件
    var pagination = document.getElementById('diffPagination');
    if (!pagination) {
        pagination = document.createElement('div');
        pagination.id = 'diffPagination';
        pagination.className = 'pagination';
        var detailCard = document.getElementById('historyDetail');
        detailCard.appendChild(pagination);
    }
    var pageHtml = '<span style="font-size:0.85em;color:var(--text-secondary);margin-right:8px;">共 ' + diffCurrentRows.length + ' 条，' + totalPages + ' 页</span>';
    if (diffPage > 1) {
        pageHtml += '<button class="btn btn-outline btn-sm" onclick="diffPage=1;showDiffPage()">首页</button>';
        pageHtml += '<button class="btn btn-outline btn-sm" onclick="diffPage--;showDiffPage()">上一页</button>';
    }
    pageHtml += '<span style="margin:0 6px;">' + diffPage + '/' + totalPages + '</span>';
    if (diffPage < totalPages) {
        pageHtml += '<button class="btn btn-outline btn-sm" onclick="diffPage++;showDiffPage()">下一页</button>';
        pageHtml += '<button class="btn btn-outline btn-sm" onclick="diffPage=' + totalPages + ';showDiffPage()">末页</button>';
    }
    pagination.innerHTML = pageHtml;
}

function downloadCurrentDiff() {
    if (currentDiffPrevDate && currentDiffCurrDate) {
        var filename = 'diff_' + currentDiffCurrDate + '_vs_' + currentDiffPrevDate + '.xlsx';
        window.open('/api/download-diff/' + filename, '_blank');
    }
}

// ============================================================
// 上传比对
// ============================================================
var pendingFileId = null;
var allCompareResults = null;
var comparePage = 1;
var comparePerPage = 50;
var compareTotalPages = 1;
var compareFilterSearch = '';
var compareFilterStatus = 'all';
var compareFilterCategory = 'all';

function handleCompareDragOver(e) {
    e.preventDefault();
    e.stopPropagation();
    var zone = document.getElementById('compareUploadZone');
    if (zone) zone.style.borderColor = '#0F7B0F';
}

function handleCompareDrop(e) {
    e.preventDefault();
    e.stopPropagation();
    var zone = document.getElementById('compareUploadZone');
    if (zone) zone.style.borderColor = '';
    var files = e.dataTransfer.files;
    if (files.length > 0) {
        prepareCompareFile(files[0]);
    }
}

function handleCompareUpload(input) {
    var file = input.files[0];
    if (!file) return;
    prepareCompareFile(file);
    input.value = '';
}

function prepareCompareFile(file) {
    var formData = new FormData();
    formData.append('file', file);

    document.getElementById('compareFileInfo').innerHTML =
        '<div style="color:#0078D4;padding:10px;">正在上传并分析 <strong>' + escHtml(file.name) + '</strong> ...</div>';
    document.getElementById('compareResult').innerHTML = '';
    document.getElementById('compareProgress').style.display = 'none';

    fetch('/api/upload-compare-prepare', { method: 'POST', body: formData })
    .then(function(r) { return r.json(); })
    .then(function(res) {
        if (res.success) {
            pendingFileId = res.file_id;
            allCompareResults = null;
            comparePage = 1;
            comparePerPage = 50;
            compareTotalPages = 1;
            compareFilterSearch = '';
            compareFilterStatus = 'all';
            compareFilterCategory = 'all';

            var isDual = (res.mode === 'dual');
            var html = '<div style="background:#f0fdf4;padding:12px;border-radius:8px;margin-bottom:8px;">';
            html += '<div style="font-weight:600;color:#0F7B0F;">文件已就绪' + (isDual ? '（双列模式）' : '（单列模式）') + '</div>';
            html += '<div style="margin-top:4px;">文件: <strong>' + escHtml(res.filename) + '</strong></div>';
            if (isDual) {
                if (res.swapped) {
                    html += '<div>列识别: <strong style="color:#0078D4;">已自动对调</strong></div>';
                }
                html += '<div>名称列: <strong>' + escHtml(res.detected_name_col) + '</strong> | 编号列: <strong>' + escHtml(res.detected_code_col) + '</strong></div>';
            }
            html += '<div>原始条目: <strong>' + res.original_count + '</strong> 条</div>';
            if (res.dups_removed > 0) {
                html += '<div>去除重复: <strong style="color:#9D5D00;">' + res.dups_removed + '</strong> 条</div>';
            }
            html += '<div>待比对: <strong style="color:#0078D4;">' + res.deduped_count + '</strong> 条</div>';
            html += '</div>';
            html += '<button class="btn btn-primary" onclick="startCompare()" style="margin-top:8px;">开始比对</button>';

            document.getElementById('compareFileInfo').innerHTML = html;
        } else {
            document.getElementById('compareFileInfo').innerHTML =
                '<div style="color:#C42B1C;">上传失败: ' + escHtml(res.error || '未知错误') + '</div>';
        }
    }).catch(function(e) {
        document.getElementById('compareFileInfo').innerHTML =
            '<div style="color:#C42B1C;">上传出错: ' + escHtml(e.message) + '</div>';
    });
}

function toggleCompareCard() {
    var body = document.getElementById('compareCardBody');
    var icon = document.getElementById('compareToggleIcon');
    if (body.style.display === 'none') {
        body.style.display = '';
        icon.textContent = '▲';
    } else {
        body.style.display = 'none';
        icon.textContent = '▼';
    }
}

function startCompare() {
    if (!pendingFileId) return;

    // 如果数据库过期，弹窗提醒
    if (dbIsFresh === false) {
        var confirmMsg = '检测到数据库已过期！\n\n' +
            '本地数据库与网站数据不一致，比对结果可能不准确。\n\n' +
            '建议先更新数据库数据再执行比对。\n\n' +
            '是否仍然继续进行比对？';
        if (!confirm(confirmMsg)) {
            return;
        }
    }

    var threshold = document.getElementById('matchThreshold').value;
    document.getElementById('compareProgress').style.display = 'block';
    document.getElementById('compareProgressFill').style.width = '0%';
    document.getElementById('compareProgressText').textContent = '准备中...';
    document.getElementById('compareProgressMsg').textContent = '正在启动比对任务...';

    function doStart() {
        api('/api/start-upload-compare', {
            method: 'POST',
            body: JSON.stringify({ file_id: pendingFileId, threshold: parseInt(threshold) })
        }).then(function(res) {
            if (res.success) {
                // 自动折叠比对卡片
                document.getElementById('compareCardBody').style.display = 'none';
                document.getElementById('compareToggleIcon').textContent = '▼';
                pollCompareProgress();
            } else if (res.error && res.error.indexOf('已有比对任务') !== -1) {
                // 自动重置并重试
                document.getElementById('compareProgressMsg').textContent = '检测到卡住的旧任务，正在自动清理...';
                api('/api/reset-compare', { method: 'POST' }).then(function(rst) {
                    if (rst.success) {
                        document.getElementById('compareProgressMsg').textContent = '已清理，重新启动...';
                        doStart();  // 重试
                    } else {
                        document.getElementById('compareProgressMsg').textContent = '清理失败，请刷新页面后重试';
                        showToast('启动比对失败：' + (res.error || '未知错误'), 'error');
                    }
                });
            } else {
                document.getElementById('compareProgressMsg').textContent = '启动失败: ' + (res.error || '未知错误');
                showToast('启动比对失败', 'error');
            }
        });
    }

    doStart();
}

function pollCompareProgress() {
    var attempts = 0;
    var interval = setInterval(function() {
        attempts++;
        api('/api/upload-compare-status').then(function(res) {
            var total = res.total || 0;
            var current = res.current || 0;
            var pct = total > 0 ? Math.round(current / total * 100) : 0;

            document.getElementById('compareProgressFill').style.width = pct + '%';
            document.getElementById('compareProgressText').textContent = current + ' / ' + total;
            document.getElementById('compareProgressMsg').textContent = res.progress || '';

            if (!res.running) {
                clearInterval(interval);
                document.getElementById('compareProgress').style.display = 'none';

                if (res.error) {
                    showToast('比对失败: ' + res.error, 'error');
                    document.getElementById('compareResult').innerHTML =
                        '<div style="color:#C42B1C;">比对失败: ' + escHtml(res.error) + '</div>';
                } else if (res.result) {
                    renderCompareResults(res.result);
                    showToast('比对完成: ' + res.result.matched + ' 匹配 / ' + res.result.unmatched + ' 未匹配', 'success');
                }
            }
        });

        if (attempts >= 900) {
            clearInterval(interval);
            showToast('比对超时（15分钟）', 'warning');
            document.getElementById('compareProgress').style.display = 'none';
        }
    }, 1000);
}

function renderCompareResults(data) {
    allCompareResults = data.results;
    comparePage = 1;
    comparePerPage = 50;
    compareFilterSearch = '';
    compareFilterStatus = 'all';
    compareFilterCategory = 'all';

    // 收集所在领域去重
    var categories = [];
    var catSet = {};
    data.results.forEach(function(r) {
        var cat = r.match_category || '';
        if (cat && !catSet[cat]) { catSet[cat] = true; categories.push(cat); }
    });
    categories.sort();

    var html = '<div style="margin-bottom:12px;">';
    html += '<span style="font-weight:600;">比对完成 </span>';
    html += '<span style="margin:0 8px;">总计: <strong>' + data.total + '</strong> 条</span>';
    html += '<span style="color:#0F7B0F;margin:0 8px;">在库: <strong>' + data.matched + '</strong> 条</span>';
    html += '<span style="color:#E6A817;margin:0 8px;">疑似在库: <strong>' + (data.suspected || 0) + '</strong> 条</span>';
    html += '<span style="color:#C42B1C;margin:0 8px;">不在库: <strong>' + data.unmatched + '</strong> 条</span>';
    if (data.result_file) {
        html += '<button class="btn btn-outline btn-sm" style="margin-left:12px;" id="downloadCompareBtn" onclick="downloadUploadResult(\'' + data.result_file + '\')">下载比对结果</button>';
    } else {
        html += '<button class="btn btn-outline btn-sm" style="margin-left:12px;opacity:0.6;" id="downloadCompareBtn" disabled>PDF 生成中...</button>';
        // 后台轮询 PDF 是否生成完毕
        (function pollPdfReady() {
            var attempts = 0;
            var pdfPoll = setInterval(function() {
                attempts++;
                api('/api/upload-compare-status').then(function(res) {
                    if (res.result && res.result.result_file) {
                        clearInterval(pdfPoll);
                        var btn = document.getElementById('downloadCompareBtn');
                        if (btn) {
                            btn.disabled = false;
                            btn.style.opacity = '1';
                            btn.textContent = '下载比对结果';
                            btn.onclick = function() { downloadUploadResult(res.result.result_file); };
                        }
                    }
                });
                if (attempts >= 120) clearInterval(pdfPoll); // 最多等 2 分钟
            }, 1000);
        })();
    }
    html += '</div>';

    // 搜索筛选
    html += '<div class="search-bar" style="margin-bottom:10px;">';
    html += '<input type="text" id="compareSearchInput" placeholder="搜索比对结果..." onkeyup="filterCompareResults()" style="min-width:200px;">';
    html += '<select id="compareFilterStatus" onchange="filterCompareResults()">';
    html += '<option value="all">全部</option><option value="matched">在库</option><option value="suspected">疑似在库</option><option value="unmatched">不在库</option>';
    html += '</select>';
    html += '<select id="compareFilterCategory" onchange="filterCompareResults()">';
    html += '<option value="all">全部领域</option>';
    categories.forEach(function(c) {
        html += '<option value="' + escHtml(c) + '">' + escHtml(c) + '</option>';
    });
    html += '</select>';
    html += '</div>';

    html += '<div class="table-container"><table id="compareTable"><thead><tr>';
    html += '<th>#</th><th>输入内容</th><th>是否在库</th><th>匹配度</th><th>标准(方法)名称</th><th>标准编号(含年号)/文件号</th><th>所在领域</th>';
    html += '</tr></thead><tbody id="compareTableBody">';
    html += '</tbody></table></div>';
    html += '<div id="comparePagination"></div>';

    document.getElementById('compareResult').innerHTML = html;
    renderComparePage(1);
}

function renderComparePage(page) {
    comparePage = page;

    // 先根据筛选条件过滤数据
    var filtered = allCompareResults;
    var search = compareFilterSearch.toLowerCase();
    if (search) {
        filtered = filtered.filter(function(r) {
            return (r.input_value || '').toLowerCase().indexOf(search) >= 0;
        });
    }
    if (compareFilterStatus !== 'all') {
        filtered = filtered.filter(function(r) {
            if (compareFilterStatus === 'matched') return r.in_database;
            if (compareFilterStatus === 'suspected') return !r.in_database && r.match_score >= 10 && r.match_name;
            return !r.in_database && r.match_score < 10;
        });
    }
    if (compareFilterCategory !== 'all') {
        filtered = filtered.filter(function(r) {
            return (r.match_category || '') === compareFilterCategory;
        });
    }

    compareTotalPages = Math.ceil(filtered.length / comparePerPage);
    if (compareTotalPages === 0) compareTotalPages = 1;
    var start = (page - 1) * comparePerPage;
    var end = Math.min(start + comparePerPage, filtered.length);
    var pageData = filtered.slice(start, end);

    var html = '';
    pageData.forEach(function(r, i) {
        var globalIdx = start + i + 1;
        var isSuspected = !r.in_database && r.match_score >= 10 && r.match_name;
        var hasMatchInfo = r.in_database || isSuspected;

        // 在库(≥阈值): 绿色; 疑似在库: 黄色; 不在库: 默认
        var rowClass = r.in_database ? 'row-matched' : (isSuspected ? 'row-suspected' : 'row-deleted');
        var statusHtml = r.in_database
            ? '<span class="badge badge-success">在库</span>'
            : (isSuspected
                ? '<span class="badge badge-warning" style="background:#E6A817;color:#fff;">疑似在库</span>'
                : '<span class="badge badge-danger">不在库</span>');

        // 匹配度颜色：≥阈值 绿色数字，<阈值 黄色数字+疑似
        var scoreColor = r.in_database ? '#0F7B0F' : '#E6A817';
        var scoreHtml = '<span style="color:' + scoreColor + ';font-weight:700;">' + r.match_score + '%</span>';
        if (isSuspected) {
            scoreHtml += ' <span style="color:#E6A817;font-weight:600;font-size:0.85em;">疑似</span>';
        }

        html += '<tr class="' + rowClass + '">';
        html += '<td>' + globalIdx + '</td>';
        html += '<td class="cell-search" data-tooltip="' + escHtml(r.input_value) + '">' + escHtml(r.input_value) + '</td>';
        html += '<td>' + statusHtml + '</td>';
        html += '<td>' + scoreHtml + '</td>';
        html += '<td data-tooltip="' + (hasMatchInfo ? escHtml(r.match_name) : '') + '">' + (hasMatchInfo ? escHtml(r.match_name) : '<span class="not-in-db">-</span>') + '</td>';
        html += '<td data-tooltip="' + (hasMatchInfo ? escHtml(r.match_code) : '') + '">' + (hasMatchInfo ? escHtml(r.match_code) : '<span class="not-in-db">-</span>') + '</td>';
        html += '<td>' + (hasMatchInfo ? '<span class="badge badge-info">' + escHtml(r.match_category) + '</span>' : '<span class="not-in-db">-</span>') + '</td>';
        html += '</tr>';
    });

    if (filtered.length === 0) {
        html = '<tr><td colspan="7" style="text-align:center;padding:20px;color:var(--text-secondary);">没有匹配的比对结果</td></tr>';
    }

    document.getElementById('compareTableBody').innerHTML = html;
    renderComparePagination(comparePage, compareTotalPages);
}

function changeComparePerPage() {
    comparePerPage = parseInt(document.getElementById('comparePerPageSelect').value) || 50;
    renderComparePage(1);
}

function renderComparePagination(current, total) {
    var container = document.getElementById('comparePagination');
    if (total <= 1) { container.innerHTML = ''; return; }

    var maxShow = 10;
    var half = Math.floor(maxShow / 2);
    var start = Math.max(1, current - half);
    var end = Math.min(total, start + maxShow - 1);
    if (end - start + 1 < maxShow) {
        start = Math.max(1, end - maxShow + 1);
    }

    var html = '<div class="pagination-bar">';
    html += '<button class="btn-page" ' + (current === 1 ? 'disabled' : '') + ' onclick="renderComparePage(' + (current - 1) + ')">◀ 上一页</button>';
    for (var i = start; i <= end; i++) {
        html += '<button class="btn-page' + (i === current ? ' active' : '') + '" onclick="renderComparePage(' + i + ')">' + i + '</button>';
    }
    html += '<button class="btn-page" ' + (current === total ? 'disabled' : '') + ' onclick="renderComparePage(' + (current + 1) + ')">下一页 ▶</button>';
    html += '<select id="comparePerPageSelect" onchange="changeComparePerPage()" class="per-page-select">' +
        '<option value="10"' + (comparePerPage == 10 ? ' selected' : '') + '>10条/页</option>' +
        '<option value="20"' + (comparePerPage == 20 ? ' selected' : '') + '>20条/页</option>' +
        '<option value="30"' + (comparePerPage == 30 ? ' selected' : '') + '>30条/页</option>' +
        '<option value="50"' + (comparePerPage == 50 ? ' selected' : '') + '>50条/页</option>' +
        '<option value="100"' + (comparePerPage == 100 ? ' selected' : '') + '>100条/页</option>' +
        '<option value="200"' + (comparePerPage == 200 ? ' selected' : '') + '>200条/页</option>' +
        '</select>';
    html += '</div>';
    container.innerHTML = html;
}

function filterCompareResults() {
    compareFilterSearch = (document.getElementById('compareSearchInput') || {}).value || '';
    compareFilterStatus = (document.getElementById('compareFilterStatus') || {}).value || 'all';
    compareFilterCategory = (document.getElementById('compareFilterCategory') || {}).value || 'all';
    renderComparePage(1);
}

function downloadUploadResult(filename) {
    window.open('/api/download-upload-result/' + filename, '_blank');
}

// ============================================================
// 工具函数
// ============================================================
function escHtml(str) {
    if (!str || str === 'nan' || str === 'NaN') return '';
    return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function closeModal(e) {
    if (e && e.target !== document.getElementById('modalOverlay')) return;
    document.getElementById('modalOverlay').classList.remove('show');
}

// ============================================================
// Win11 风格自定义 Tooltip
// ============================================================
function initWinTooltip() {
    var tip = document.getElementById('winTooltip');
    var timer = null;

    document.addEventListener('mouseover', function(e) {
        var el = e.target.closest('[data-tooltip]');
        if (!el) return;
        var text = el.getAttribute('data-tooltip');
        if (!text || !text.trim()) return;
        tip.textContent = text;
        tip.classList.add('show');
    });

    document.addEventListener('mousemove', function(e) {
        if (!tip.classList.contains('show')) return;
        var x = e.clientX + 14;
        var y = e.clientY + 14;
        // 防止溢出右边界
        var tw = tip.offsetWidth;
        var th = tip.offsetHeight;
        if (x + tw > window.innerWidth) x = e.clientX - tw - 10;
        if (y + th > window.innerHeight) y = e.clientY - th - 10;
        tip.style.left = x + 'px';
        tip.style.top = y + 'px';
    });

    document.addEventListener('mouseout', function(e) {
        var el = e.target.closest('[data-tooltip]');
        if (!el) return;
        tip.classList.remove('show');
    });
}

// ============================================================
// 数据库版本轮询（每10秒检测一次是否有更新）
// ============================================================
var dbCurrentVersion = '';
var dbPollTimer = null;
var dbUpdateNotified = false;

function startDbPolling() {
    // 先获取当前版本号
    api('/api/db-version').then(function(res) {
        dbCurrentVersion = res.version || '';
    }).catch(function() {});

    // 每60秒(1分钟)轮询
    if (dbPollTimer) clearInterval(dbPollTimer);
    dbPollTimer = setInterval(function() {
        api('/api/db-version').then(function(res) {
            var newVersion = res.version || '';
            if (dbCurrentVersion && newVersion && newVersion !== dbCurrentVersion && !dbUpdateNotified) {
                // 数据库已更新，弹窗提醒
                dbUpdateNotified = true;
                var overlay = document.getElementById('freshnessModalOverlay');
                var body = document.getElementById('freshnessModalBody');
                var btn = document.getElementById('freshnessModalContinue');
                var timeEl = document.getElementById('freshnessModalTime');
                overlay.style.display = 'flex';
                btn.style.display = 'inline-flex';
                btn.textContent = '刷新页面';
                btn.onclick = function() { location.reload(); };
                if (timeEl) timeEl.textContent = new Date().toLocaleString('zh-CN');
                body.innerHTML = '' +
                    '<div style="text-align:center;padding:16px;">' +
                        '<div style="font-size:2em;margin-bottom:8px;">&#9888;</div>' +
                        '<div style="color:#C42B1C;font-weight:600;font-size:1.1em;margin-bottom:8px;">数据库已更新</div>' +
                        '<div style="color:var(--text-secondary);line-height:1.6;">' +
                            '检测到能力数据库有新版本上传，当前页面数据已过期。<br>' +
                            '请刷新页面获取最新数据库。' +
                        '</div>' +
                        '<div style="margin-top:10px;font-size:0.85em;color:var(--text-secondary);">' +
                            '最新版本: ' + escHtml(newVersion) + '<br>条数: ' + (res.total_rows || 0).toLocaleString() +
                        '</div>' +
                    '</div>';
                showToast('数据库已更新，请刷新页面', 'warning');
            }
            // 同步最新版本（用户刷新后重置状态）
            dbCurrentVersion = newVersion;
        }).catch(function() {});
    }, 60000);
}

function stopDbPolling() {
    if (dbPollTimer) {
        clearInterval(dbPollTimer);
        dbPollTimer = null;
    }
}

// ============================================================
// 自动同步轮询（启动时后台下载最新能力库并比对）
// ============================================================
var autoSyncTimer = null;
var autoSyncDone = false;

function startAutoSyncPolling() {
    if (autoSyncTimer) return;
    autoSyncTimer = setInterval(function() {
        api('/api/auto-sync/status').then(function(res) {
            var bar = document.getElementById('syncStatusBar');
            var text = document.getElementById('syncStatusText');
            var fill = document.getElementById('syncProgressFill');
            var pct = document.getElementById('syncProgressPct');
            var badge = document.getElementById('syncPhaseBadge');

            if (res.phase === 'idle') {
                // 尚未开始，不显示
                return;
            }

            if (res.phase === 'done' && !autoSyncDone) {
                autoSyncDone = true;
                stopAutoSyncPolling();
                if (bar) { bar.style.display = 'none'; }
                var total = res.result ? res.result.total : 0;
                var added = res.result ? res.result.added : 0;
                var deleted = res.result ? res.result.deleted : 0;
                var modified = res.result ? res.result.modified : 0;
                showToast('自动同步完成！' + total.toLocaleString() + ' 条在库，新增 ' + added + ' 条，删除 ' + deleted + ' 条，修改 ' + modified + ' 条', 'success');
                refreshDashboard();
                loadCategories();
                loadData();
            } else if (res.phase === 'error' && !autoSyncDone) {
                autoSyncDone = true;
                stopAutoSyncPolling();
                // 状态栏短暂显示错误信息后消失
                if (bar) { bar.style.background = 'linear-gradient(90deg, #FDE7E9, #F9D6D9)'; }
                if (text) { text.textContent = '数据库更新失败'; text.style.color = '#C42B1C'; }
                if (badge) { badge.style.display = 'none'; }
                if (fill) { fill.style.background = '#C42B1C'; fill.style.width = '100%'; }
                if (pct) { pct.textContent = '失败'; pct.style.color = '#C42B1C'; }
                setTimeout(function() { if (bar) { bar.style.display = 'none'; } }, 4000);
                // Toast 提示用户
                var errMsg = res.error || res.message || '无法连接服务器或今日数据尚未发布';
                showToast('数据库同步失败：' + errMsg, 'error');
            } else if (res.phase !== 'done' && res.phase !== 'error') {
                // 进行中：显示状态栏
                if (bar) { bar.style.display = 'block'; }

                // 阶段标签
                var phaseLabelMap = {
                    'downloading': '下载数据',
                    'parsing': '解析数据',
                    'importing': '导入数据库',
                    'comparing': '比对差异'
                };
                var label = res.phase_label || phaseLabelMap[res.phase] || '处理中';
                if (badge) {
                    badge.textContent = label;
                    badge.className = 'sync-phase-badge ' + (res.phase || '');
                    badge.style.display = 'inline-block';
                }

                var phaseLabels = {
                    'downloading': res.message || '正在下载能力数据库...',
                    'parsing': '正在解析 Excel 数据...',
                    'importing': '正在导入数据库...',
                    'comparing': '正在比对差异...'
                };
                var baseText = phaseLabels[res.phase] || res.message || '处理中...';
                // 下载阶段 ETA 拼接在消息后面
                if (res.phase === 'downloading' && res.eta_seconds > 0) {
                    var etaSec2 = res.eta_seconds;
                    if (etaSec2 < 60) {
                        baseText += '  剩余约 ' + etaSec2 + ' 秒';
                    } else if (etaSec2 < 3600) {
                        baseText += '  剩余约 ' + Math.ceil(etaSec2 / 60) + ' 分钟';
                    } else {
                        baseText += '  剩余约 ' + Math.ceil(etaSec2 / 3600) + ' 小时';
                    }
                }
                if (text) { text.textContent = baseText; }
                if (fill) { fill.style.width = (res.progress || 0) + '%'; }
                if (pct) { pct.textContent = (res.progress || 0) + '%'; }
            }
        }).catch(function() {});
    }, 800);
}

function stopAutoSyncPolling() {
    if (autoSyncTimer) {
        clearInterval(autoSyncTimer);
        autoSyncTimer = null;
    }
}

// ============================================================
// 初始化
// ============================================================
document.addEventListener('DOMContentLoaded', function() {
    refreshDashboard();
    loadCategories();
    loadData();
    // 启动时自动弹出新鲜度检查
    showFreshnessModal();

    // Win11 风格自定义 Tooltip
    initWinTooltip();
});

// 页面关闭前清理定时器
window.addEventListener('beforeunload', function() {
    stopDbPolling();
    stopAutoSyncPolling();
});

// ============================================================
// 右键菜单 - 复制功能
// ============================================================
var _ctxMenuEl = null;
var _ctxMenuTarget = null;

function _getContextMenu() {
    if (!_ctxMenuEl) {
        _ctxMenuEl = document.createElement('div');
        _ctxMenuEl.className = 'context-menu';
        _ctxMenuEl.innerHTML = '<div class="context-menu-item" id="ctxCopyCell">' +
            '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>' +
            '复制</div>';
        document.body.appendChild(_ctxMenuEl);
        // 点击菜单项
        _ctxMenuEl.addEventListener('click', function(e) {
            var item = e.target.closest('.context-menu-item');
            if (item && item.id === 'ctxCopyCell' && _ctxMenuTarget) {
                _copyCellContent(_ctxMenuTarget);
            }
            _hideContextMenu();
        });
        // 点击其他地方关闭菜单
        document.addEventListener('click', function(e) {
            if (_ctxMenuEl && !_ctxMenuEl.contains(e.target)) {
                _hideContextMenu();
            }
        });
        // 滚动时关闭菜单
        window.addEventListener('scroll', function() { _hideContextMenu(); }, true);
        // ESC 关闭菜单
        document.addEventListener('keydown', function(e) {
            if (e.key === 'Escape') _hideContextMenu();
        });
    }
    return _ctxMenuEl;
}

function _showContextMenu(x, y, targetCell) {
    _ctxMenuTarget = targetCell;
    var menu = _getContextMenu();
    menu.style.display = 'block';
    menu.style.left = x + 'px';
    menu.style.top = y + 'px';
    // 防止菜单超出屏幕
    var rect = menu.getBoundingClientRect();
    if (rect.right > window.innerWidth) {
        menu.style.left = (x - rect.width) + 'px';
    }
    if (rect.bottom > window.innerHeight) {
        menu.style.top = (y - rect.height) + 'px';
    }
}

function _hideContextMenu() {
    if (_ctxMenuEl) {
        _ctxMenuEl.style.display = 'none';
    }
    _ctxMenuTarget = null;
}

function _copyCellContent(cell) {
    // 获取单元格显示文本（跳过 badge、span 等装饰元素，取纯文本）
    var text = (cell.textContent || '').replace(/\s+/g, ' ').trim();
    if (!text) return;
    // 使用 Clipboard API 复制
    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function() {
            showToast('已复制: ' + (text.length > 30 ? text.substring(0, 30) + '...' : text), 'success');
        }).catch(function() {
            _fallbackCopy(text);
        });
    } else {
        _fallbackCopy(text);
    }
}

function _fallbackCopy(text) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    ta.style.top = '-9999px';
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    try {
        document.execCommand('copy');
        showToast('已复制', 'success');
    } catch (e) {
        showToast('复制失败，请手动复制', 'error');
    }
    document.body.removeChild(ta);
}

// 在比对结果表格上启用右键菜单（事件委托）
document.addEventListener('contextmenu', function(e) {
    var cell = e.target.closest('#compareTable td');
    if (!cell) { _hideContextMenu(); return; }
    e.preventDefault();
    _showContextMenu(e.clientX, e.clientY, cell);
});
