"""数据看板：总览统计、入职/离职趋势、组织与公司分布。

全部实时计算，图表用纯 CSS 渲染，不依赖任何外部图表库（离线可用）。
"""
from collections import defaultdict
from datetime import date, timedelta

from flask import Blueprint, render_template

from app.enums import (
    ACTIVE_STATUSES,
    STATUS_EMPLOYED,
    STATUS_PROBATION,
    STATUS_RESIGNED,
)
from app.extensions import get_db
from app.models import Employee, OrgNode

bp = Blueprint("dashboard", __name__)

TREND_MONTHS = 12          # 趋势图月数
RECENT_DAYS = 30           # "近期"统计窗口
BAR_MAX_PERCENT = 85       # 柱状图最高柱占图区高度（给数值标签留空间）


def _month_key(d: date) -> tuple[int, int]:
    return (d.year, d.month)


def _last_n_months(today: date, n: int) -> list[tuple[int, int]]:
    """最近 n 个月（含当月），按从旧到新返回。"""
    months = []
    y, m = today.year, today.month
    for _ in range(n):
        months.append((y, m))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    months.reverse()
    return months


def collect_dashboard(db=None) -> dict:
    """计算看板全部数据。"""
    if db is None:
        db = get_db()
    today = date.today()
    employees = db.query(Employee).all()

    # ---- 总览 ----
    active = [e for e in employees if e.status in ACTIVE_STATUSES]
    employed = sum(1 for e in employees if e.status == STATUS_EMPLOYED)
    probation = sum(1 for e in employees if e.status == STATUS_PROBATION)
    resigned = sum(1 for e in employees if e.status == STATUS_RESIGNED)
    since = today - timedelta(days=RECENT_DAYS)
    recent_hired = sum(1 for e in employees if e.hire_date and e.hire_date > since)
    recent_resigned = sum(1 for e in employees if e.leave_date and e.leave_date > since)

    # ---- 近 12 个月入职/离职趋势 ----
    hired_map: dict = defaultdict(int)
    resigned_map: dict = defaultdict(int)
    for e in employees:
        if e.hire_date is not None:
            hired_map[_month_key(e.hire_date)] += 1
        if e.leave_date is not None:
            resigned_map[_month_key(e.leave_date)] += 1
    trend = []
    for y, m in _last_n_months(today, TREND_MONTHS):
        trend.append({
            "label": f"{y}-{m:02d}",
            "month": m,
            "hired": hired_map.get((y, m), 0),
            "resigned": resigned_map.get((y, m), 0),
        })
    trend_max = max([t["hired"] for t in trend] + [t["resigned"] for t in trend] + [1])

    # ---- 组织人数分布（在职，按子树汇总） ----
    nodes = db.query(OrgNode).order_by(OrgNode.sort_order, OrgNode.id).all()
    children_map: dict = defaultdict(list)
    for n in nodes:
        children_map[n.parent_id].append(n)
    direct: dict = defaultdict(int)
    for e in active:
        if e.org_node_id is not None:
            direct[e.org_node_id] += 1
    subtree: dict = {}

    def _count(nid: int) -> int:
        if nid not in subtree:
            subtree[nid] = direct.get(nid, 0) + sum(
                _count(c.id) for c in children_map.get(nid, [])
            )
        return subtree[nid]

    for n in nodes:
        _count(n.id)
    roots = children_map.get(None, [])
    # 唯一顶级节点时展示其下一级（否则只有一根柱子没意义）
    dist_nodes = children_map.get(roots[0].id, []) if len(roots) == 1 else roots
    org_dist = sorted(
        ({"name": n.path_label() or n.name, "count": subtree.get(n.id, 0)}
         for n in dist_nodes),
        key=lambda d: (-d["count"], d["name"]),
    )
    org_dist_max = max([d["count"] for d in org_dist] + [1])

    # ---- 公司主体分布（在职） ----
    comp_map: dict = defaultdict(int)
    for e in active:
        comp_map[e.company.name if e.company else "未填公司主体"] += 1
    company_dist = sorted(
        ({"name": k, "count": v} for k, v in comp_map.items()),
        key=lambda d: (-d["count"], d["name"]),
    )
    company_dist_max = max([d["count"] for d in company_dist] + [1])

    return {
        "total": len(employees),
        "employed": employed,
        "probation": probation,
        "resigned": resigned,
        "recent_hired": recent_hired,
        "recent_resigned": recent_resigned,
        "recent_days": RECENT_DAYS,
        "trend": trend,
        "trend_max": trend_max,
        "bar_max_percent": BAR_MAX_PERCENT,
        "org_dist": org_dist,
        "org_dist_max": org_dist_max,
        "company_dist": company_dist,
        "company_dist_max": company_dist_max,
        "today": today,
    }


@bp.route("/")
def index():
    d = collect_dashboard()
    return render_template("dashboard/index.html", d=d)
