# -*- coding: utf-8 -*-
# 防伪标记: W W J
"""能力库更新历史路由"""

from flask import Blueprint, request, jsonify, send_file
from database import get_db
from config import DIFF_DIR

history_bp = Blueprint('history', __name__)


@history_bp.route('/api/comparison-history', methods=['GET'])
def get_comparison_history():
    conn = get_db()
    c = conn.cursor()
    c.execute('''
        SELECT DISTINCT ch.curr_batch_id, ch.prev_batch_id,
               ch.snapshot_date, ch.prev_snapshot_date,
               cb.batch_name as curr_name, pb.batch_name as prev_name
        FROM comparison_history ch
        LEFT JOIN upload_batches cb ON ch.curr_batch_id = cb.id
        LEFT JOIN upload_batches pb ON ch.prev_batch_id = pb.id
        ORDER BY ch.snapshot_date DESC
    ''')
    date_pairs = [{
        'curr': row[2], 'prev': row[3],
        'curr_batch_id': row[0], 'prev_batch_id': row[1],
        'curr_name': row[4], 'prev_name': row[5]
    } for row in c.fetchall()]
    conn.close()
    return jsonify({'date_pairs': date_pairs})


@history_bp.route('/api/comparison-detail', methods=['GET'])
def get_comparison_detail():
    prev_date = request.args.get('prev_date', '')
    curr_date = request.args.get('curr_date', '')
    curr_batch_id = request.args.get('curr_batch_id', '')
    prev_batch_id = request.args.get('prev_batch_id', '')
    filter_category = request.args.get('category', '')
    filter_type = request.args.get('type', '')

    conn = get_db()
    c = conn.cursor()
    base_sql = 'SELECT * FROM comparison_history'
    params = []

    if curr_batch_id and prev_batch_id:
        base_sql += ' WHERE curr_batch_id = ? AND prev_batch_id = ?'
        params = [curr_batch_id, prev_batch_id]
    elif curr_date and prev_date:
        base_sql += ' WHERE snapshot_date = ? AND prev_snapshot_date = ?'
        params = [curr_date, prev_date]
    else:
        conn.close()
        return jsonify({'all': [], 'added': [], 'deleted': [], 'modified': [],
                        'added_count': 0, 'deleted_count': 0, 'modified_count': 0,
                        'categories': []})

    if filter_category:
        base_sql += ' AND category = ?'
        params.append(filter_category)
    if filter_type:
        base_sql += ' AND change_type = ?'
        params.append(filter_type)

    base_sql += ' ORDER BY category, change_type, standard_name'
    c.execute(base_sql, params)
    rows = [dict(r) for r in c.fetchall()]
    all_categories = sorted(set(r['category'] for r in rows))
    conn.close()

    added = [r for r in rows if r['change_type'] == '\u65b0\u589e']
    deleted = [r for r in rows if r['change_type'] == '\u5220\u9664']
    modified = [r for r in rows if r['change_type'] == '\u4fee\u6539']

    return jsonify({
        'all': rows, 'added': added, 'deleted': deleted, 'modified': modified,
        'added_count': len(added), 'deleted_count': len(deleted),
        'modified_count': len(modified), 'categories': all_categories
    })


@history_bp.route('/api/download-diff/<filename>', methods=['GET'])
def download_diff(filename):
    filepath = DIFF_DIR / filename
    if filepath.exists():
        return send_file(str(filepath), as_attachment=True)
    return jsonify({'error': '\u6587\u4ef6\u4e0d\u5b58\u5728'}), 404
