# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""基础路由：首页、数据管理"""

from flask import Blueprint, render_template, request, jsonify
from database import get_db

main_bp = Blueprint('main', __name__)


@main_bp.route('/')
def index():
    return render_template('index.html')


@main_bp.route('/api/categories', methods=['GET'])
def get_categories():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT DISTINCT category FROM data_snapshots WHERE is_current=1 ORDER BY category")
    categories = [row[0] for row in c.fetchall()]
    conn.close()
    return jsonify({'categories': categories})


@main_bp.route('/api/data', methods=['GET'])
def get_data():
    category = request.args.get('category', '')
    page = int(request.args.get('page', 1))
    per_page = int(request.args.get('per_page', 50))
    search = request.args.get('search', '')

    conn = get_db()
    c = conn.cursor()
    where_clause = "WHERE is_current = 1"
    params = []
    if category:
        where_clause += " AND category = ?"
        params.append(category)
    if search:
        where_clause += " AND (standard_name LIKE ? OR standard_code LIKE ?)"
        params.extend([f'%{search}%', f'%{search}%'])

    c.execute(f"SELECT COUNT(*) FROM data_snapshots {where_clause}", params)
    total = c.fetchone()[0]
    offset = (page - 1) * per_page
    c.execute(
        f"SELECT * FROM data_snapshots {where_clause} ORDER BY category, standard_name LIMIT ? OFFSET ?",
        params + [per_page, offset]
    )
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify({
        'data': rows, 'total': total, 'page': page,
        'per_page': per_page, 'total_pages': (total + per_page - 1) // per_page
    })


@main_bp.route('/api/snapshot-dates', methods=['GET'])
def get_snapshot_dates():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT DISTINCT snapshot_date FROM data_snapshots ORDER BY snapshot_date DESC")
    dates = [row[0] for row in c.fetchall()]
    conn.close()
    return jsonify({'dates': dates})


@main_bp.route('/api/current-snapshot-date', methods=['GET'])
def get_current_snapshot_date():
    conn = get_db()
    c = conn.cursor()
    c.execute('''
        SELECT b.*, (SELECT COUNT(*) FROM data_snapshots WHERE batch_id = b.id) as data_count
        FROM upload_batches b
        WHERE b.is_current = 1
        ORDER BY b.id DESC LIMIT 1
    ''')
    row = c.fetchone()
    conn.close()
    if row:
        return jsonify({
            'date': row['batch_date'], 'batch_id': row['id'],
            'batch_name': row['batch_name'], 'filename': row['filename'],
            'total_rows': row['total_rows'], 'data_count': row['data_count']
        })
    return jsonify({'date': None, 'batch_id': None, 'batch_name': None})


@main_bp.route('/api/counts', methods=['GET'])
def get_counts():
    conn = get_db()
    c = conn.cursor()
    c.execute('''
        SELECT category, COUNT(*) as cnt
        FROM data_snapshots
        WHERE is_current = 1
        GROUP BY category
        ORDER BY category
    ''')
    counts = [{'category': row[0], 'count': row[1]} for row in c.fetchall()]
    conn.close()
    return jsonify({'counts': counts})
