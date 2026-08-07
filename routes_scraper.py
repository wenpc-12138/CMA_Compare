# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""网站数据抓取 + 数据库新鲜度检查路由"""

import datetime, threading
from flask import Blueprint, request, jsonify
from database import get_db, get_setting, set_setting
import config
from utils import _log_error
from compare_history import compare_data, save_comparison_results

scrape_bp = Blueprint('scrape', __name__)


def fetch_website_total():
    """通过 API 获取网站上的总数据量（无需认证）"""
    from utils import get_cma_session
    try:
        s = get_cma_session()
        s.headers.update({
            'Accept': 'application/json',
            'Referer': 'https://cma.caqit.org.cn/',
        })
        s.get('https://cma.caqit.org.cn/', timeout=15)
        resp = s.get(
            'https://cma.caqit.org.cn/cma-admin/system/standardData/list',
            params={'pageNum': 1, 'pageSize': 1},
            timeout=20
        )
        if resp.status_code == 200:
            data = resp.json()
            return data.get('total', 0)
        return None
    except Exception as e:
        print(f"[FreshnessCheck] 获取网站数量失败: {e}")
        return None


@scrape_bp.route('/api/scrape-status', methods=['GET'])
def get_scrape_status():
    return jsonify(config.scraper_status)


@scrape_bp.route('/api/scrape', methods=['POST'])
def trigger_scrape():
    """触发网站数据抓取"""

    if config.scraper_status['running']:
        return jsonify({'success': False, 'error': '抓取任务正在进行中'}), 400

    config.scraper_status = {
        'running': True,
        'progress': '正在启动浏览器...',
        'result': None,
        'error': None
    }

    def run_scrape():
        try:
            from scraper import scrape_cma_data
            config.scraper_status['progress'] = '正在连接网站...'
            data = scrape_cma_data(progress_callback=lambda msg: config.scraper_status.update({'progress': msg}))

            if not data:
                config.scraper_status['running'] = False
                config.scraper_status['error'] = '未获取到数据'
                return

            now = datetime.datetime.now()
            batch_date = now.strftime('%Y-%m-%d')
            batch_name = f"{batch_date} - 网站抓取"

            conn = get_db()
            c = conn.cursor()

            # 获取上一个当前批次
            c.execute("SELECT id FROM upload_batches WHERE is_current = 1 ORDER BY id DESC LIMIT 1")
            prev_row = c.fetchone()
            prev_batch_id = prev_row[0] if prev_row else None

            # 标记旧数据
            c.execute("UPDATE upload_batches SET is_current = 0")
            c.execute("UPDATE data_snapshots SET is_current = 0")

            # 创建新批次
            c.execute('''
                INSERT INTO upload_batches (batch_name, batch_date, filename, total_rows, is_current)
                VALUES (?, ?, ?, ?, 1)
            ''', (batch_name, batch_date, '网站抓取', len(data)))
            batch_id = c.lastrowid

            # 插入新数据（批量）
            config.scraper_status['progress'] = '正在保存数据到数据库...'
            data_rows = [(
                batch_id,
                item.get('category', '未知领域'),
                item.get('standard_name', ''),
                item.get('standard_code', ''),
                item.get('remark', ''),
                batch_date
            ) for item in data]
            c.executemany('''
                INSERT INTO data_snapshots (batch_id, category, standard_name, standard_code, remark, snapshot_date, is_current)
                VALUES (?, ?, ?, ?, ?, ?, 1)
            ''', data_rows)

            # 保存数量快照（批量）
            from collections import Counter
            cat_counts = Counter(item.get('category', '未知领域') for item in data)
            count_rows = [(batch_id, cat, cnt, batch_date) for cat, cnt in cat_counts.items()]
            c.executemany('''
                INSERT INTO count_snapshots (batch_id, category, count, snapshot_date)
                VALUES (?, ?, ?, ?)
            ''', count_rows)

            conn.commit()
            conn.close()

            # 如果有旧数据，自动比对
            diff_results = []
            if prev_batch_id:
                config.scraper_status['progress'] = '正在比对数据...'
                diff_results = compare_data(prev_batch_id, batch_id)
                save_comparison_results(prev_batch_id, batch_id, diff_results)

            config.scraper_status['running'] = False
            config.scraper_status['result'] = {
                'total': len(data),
                'batch_id': batch_id,
                'batch_date': batch_date,
                'prev_batch_id': prev_batch_id,
                'added': len([r for r in diff_results if r['change_type'] == '新增']),
                'deleted': len([r for r in diff_results if r['change_type'] == '删除'])
            }
            config.scraper_status['progress'] = '抓取完成'

        except Exception as e:
            config.scraper_status['running'] = False
            config.scraper_status['error'] = str(e)

    threading.Thread(target=run_scrape, daemon=True).start()

    return jsonify({'success': True, 'message': '抓取任务已启动'})


@scrape_bp.route('/api/check-counts', methods=['POST'])
def check_counts():
    """检查网站数量是否与本地一致"""
    try:
        from scraper import check_website_counts
        conn = get_db()
        c = conn.cursor()
        # 检查表是否存在且有数据
        c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='count_snapshots'")
        if not c.fetchone():
            conn.close()
            return jsonify({'success': True, 'differences': [], 'has_differences': False,
                           'local_counts': {}, 'website_counts': {}})
        c.execute('''
            SELECT category, count FROM count_snapshots
            WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM count_snapshots)
            ORDER BY category
        ''')
        local_counts = {row['category']: row['count'] for row in c.fetchall()}
        conn.close()

        # 网站数据获取可能超时，降级为只返回本地数据
        website_counts = {}
        try:
            website_counts = check_website_counts()
        except Exception as web_err:
            _log_error("[check_counts] 无法获取网站数据，仅返回本地统计", web_err)

        differences = []
        all_cats = set(list(local_counts.keys()) + list(website_counts.keys()))

        for cat in all_cats:
            local = local_counts.get(cat, 0)
            web = website_counts.get(cat, 0)
            if local != web:
                differences.append({
                    'category': cat,
                    'local_count': local,
                    'website_count': web,
                    'diff': web - local
                })

        return jsonify({
            'success': True,
            'differences': differences,
            'has_differences': len(differences) > 0,
            'local_counts': local_counts,
            'website_counts': website_counts
        })
    except Exception as e:
        _log_error("[check_counts] 整体异常", e)
        return jsonify({'success': False, 'error': str(e)}), 500


@scrape_bp.route('/api/check-db-freshness', methods=['POST'])
def check_db_freshness():
    """检查数据库是否与网站同步（基于日期比对）
    
    每次打开软件都连接网站查询，不使用当日缓存。
    """
    try:
        from utils import get_cma_session
        import urllib.parse

        REQUEST_HEADERS = {
            'Referer': 'https://cma.caqit.org.cn/cma-admin/',
        }

        # 扫描最近7天找网站上最新文件日期
        SCAN_DAYS = 7
        latest_website_date = None
        for offset in range(SCAN_DAYS):
            check_date = (datetime.date.today() - datetime.timedelta(days=offset)).strftime('%Y-%m-%d')
            filename = f"能力项目库 {check_date}.xlsx"
            url = "https://cma.caqit.org.cn/cma-admin/profile/" + urllib.parse.quote(filename)
            try:
                resp = get_cma_session().get(url, timeout=15, allow_redirects=True,
                                             headers=REQUEST_HEADERS, stream=True)
                resp.close()
                if resp.status_code in (200, 206):
                    latest_website_date = check_date
                    break
            except Exception:
                continue

        # 获取本地数据库日期
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT batch_date FROM upload_batches WHERE is_current = 1 ORDER BY id DESC LIMIT 1")
        row = c.fetchone()
        conn.close()
        current_db_date = row[0][:10] if row and row[0] else ''

        now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        set_setting('last_freshness_check', now)

        if latest_website_date is None:
            return jsonify({
                'success': True,
                'is_fresh': True,  # 无网上新数据证据 → 视为最新
                'last_checked': now,
                'offline': True,
                'message': '无法连接网站，数据库状态未知'
            })

        is_fresh = (current_db_date == latest_website_date)
        set_setting('db_is_fresh', '1' if is_fresh else '0')

        return jsonify({
            'success': True,
            'is_fresh': is_fresh,
            'last_checked': now,
            'offline': False,
            'current_db_date': current_db_date,
            'latest_website_date': latest_website_date,
            'message': '数据库已是最新' if is_fresh else f'数据库已过期（本地{current_db_date}，网站{latest_website_date}）'
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@scrape_bp.route('/api/check-today-update', methods=['POST'])
def check_today_update():
    """
    启动时检查：扫描最近 N 天，找到网站上最新的可用 Excel
    返回 { available, update_needed, latest_available_date, today, current_db_date, ... }
    
    每次打开软件都联网查询，不使用当日缓存。
    """
    from utils import get_cma_session
    try:
        today = datetime.date.today().strftime('%Y-%m-%d')
        import urllib.parse

        REQUEST_HEADERS = {
            'Referer': 'https://cma.caqit.org.cn/cma-admin/',
        }

        # 扫描最近 7 天，找到网站上最新的可用文件
        SCAN_DAYS = 7
        latest_available_date = None
        website_has_today = False

        for offset in range(SCAN_DAYS):
            check_date = (datetime.date.today() - datetime.timedelta(days=offset)).strftime('%Y-%m-%d')
            filename = f"能力项目库 {check_date}.xlsx"
            url = "https://cma.caqit.org.cn/cma-admin/profile/" + urllib.parse.quote(filename)

            try:
                resp = get_cma_session().get(url, timeout=15, allow_redirects=True,
                                             headers=REQUEST_HEADERS, stream=True)
                resp.close()
                code = resp.status_code
                print(f"[Check] {check_date} http_code: {code}")
                if code in (200, 206):
                    latest_available_date = check_date
                    if offset == 0:
                        website_has_today = True
                    break  # 找到最新日期即停止
            except Exception as e:
                print(f"[Check] {check_date} Exception: {type(e).__name__}: {e}")
                continue

        # 获取当前数据库日期
        conn = get_db()
        c = conn.cursor()
        c.execute('''SELECT b.batch_name, b.batch_date, b.filename,
                    (SELECT COUNT(*) FROM data_snapshots WHERE batch_id = b.id) as cnt
                    FROM upload_batches b WHERE b.is_current = 1 ORDER BY b.id DESC LIMIT 1''')
        row = c.fetchone()
        conn.close()

        current_db_date = ''
        current_count = 0
        if row:
            current_db_date = row['batch_date'][:10] if row['batch_date'] else ''
            current_count = row['cnt'] or 0

        # 判断是否需要更新：纯日期比对，网站最新日期 != 本地日期 → 才更新
        update_needed = (latest_available_date is not None and current_db_date != latest_available_date)

        # 将日期比对结果持久化到 system_settings
        now_dt = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        if update_needed:
            set_setting('db_is_fresh', '0')
        elif latest_available_date and current_db_date == latest_available_date:
            set_setting('db_is_fresh', '1')
        set_setting('last_freshness_check', now_dt)

        return jsonify({
            'success': True,
            'available': website_has_today,
            'latest_available_date': latest_available_date or '',
            'update_needed': update_needed,
            'today': today,
            'current_db_date': current_db_date,
            'current_count': current_count,
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@scrape_bp.route('/api/db-freshness-status', methods=['GET'])
def get_db_freshness_status():
    """获取上次检查的新鲜度状态（含数据库日期用于前端双重校验）"""
    # 同时读取当前数据库日期，确保即使 db_is_fresh 缓存异常也能发现过期
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT batch_date FROM upload_batches WHERE is_current = 1 ORDER BY id DESC LIMIT 1")
    row = c.fetchone()
    conn.close()
    current_db_date = row[0][:10] if row and row[0] else ''

    db_is_fresh = get_setting('db_is_fresh', '0') == '1'

    return jsonify({
        'is_fresh': db_is_fresh,
        'last_checked': get_setting('last_freshness_check', ''),
        'website_count': get_setting('website_total_count', '0'),
        'current_db_date': current_db_date,
    })


@scrape_bp.route('/api/db-version', methods=['GET'])
def get_db_version():
    """获取当前数据库版本标识（用于前端轮询检测更新）"""
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT batch_date, total_rows FROM upload_batches WHERE is_current = 1 ORDER BY id DESC LIMIT 1")
    row = c.fetchone()
    conn.close()
    if row:
        return jsonify({'version': row[0], 'total_rows': row[1]})
    return jsonify({'version': '', 'total_rows': 0})
