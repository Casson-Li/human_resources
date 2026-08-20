"""待办提醒：合同到期、转正到期、生日。

所有提醒在打开页面时基于员工数据实时计算，无后台任务。
规则（需求文档 6.3）：
- 合同到期：到期前 60 天、30 天提醒；已过期未处理的单独标出。
- 转正：试用期员工的「转正日期」字段视为计划转正日，到期前 7 天提醒。
- 生日：当天提醒，且提前 30 天开始提醒。
"""
from datetime import date

from flask import Blueprint, render_template

from app.enums import ACTIVE_STATUSES, STATUS_PROBATION
from app.extensions import get_db
from app.models import Employee

bp = Blueprint("reminders", __name__, url_prefix="/reminders")

CONTRACT_WARN_DAYS = 60
CONTRACT_URGENT_DAYS = 30
REGULARIZE_WARN_DAYS = 7
BIRTHDAY_WARN_DAYS = 30


def _next_birthday(birth: date, today: date) -> date:
    """计算下一次生日日期（今年或明年），处理 2 月 29 日与跨年。"""
    try:
        cand = date(today.year, birth.month, birth.day)
    except ValueError:  # 2 月 29 日出生且今年非闰年
        cand = date(today.year, 2, 28)
    if cand < today:
        try:
            cand = date(today.year + 1, birth.month, birth.day)
        except ValueError:
            cand = date(today.year + 1, 2, 28)
    return cand


def collect_reminders(db=None) -> dict:
    """计算全部提醒，返回分组结果（供页面与导航角标共用）。"""
    if db is None:
        db = get_db()
    today = date.today()
    employees = (
        db.query(Employee).filter(Employee.status.in_(ACTIVE_STATUSES)).all()
    )

    contract_expired = []   # 已过期
    contract_urgent = []    # 30 天内到期
    contract_soon = []      # 31~60 天到期
    regularize_due = []     # 7 天内到转正日（含已过期待转正）
    regularize_no_date = [] # 试用期但未填转正日期
    birthdays = []          # 今日生日
    birthdays_upcoming = [] # 未来 30 天内生日：(员工, 今年生日日期, 剩余天数)

    for e in employees:
        # 合同
        if e.contract_end is not None:
            days = (e.contract_end - today).days
            if days < 0:
                contract_expired.append((e, days))
            elif days <= CONTRACT_URGENT_DAYS:
                contract_urgent.append((e, days))
            elif days <= CONTRACT_WARN_DAYS:
                contract_soon.append((e, days))
        # 转正
        if e.status == STATUS_PROBATION:
            if e.regularize_date is not None:
                days = (e.regularize_date - today).days
                if days <= REGULARIZE_WARN_DAYS:
                    regularize_due.append((e, days))
            else:
                regularize_no_date.append(e)
        # 生日：当天 + 提前 30 天
        if e.birth_date is not None:
            nxt = _next_birthday(e.birth_date, today)
            days = (nxt - today).days
            if days == 0:
                birthdays.append(e)
            elif days <= BIRTHDAY_WARN_DAYS:
                birthdays_upcoming.append((e, nxt, days))

    contract_expired.sort(key=lambda t: t[0].contract_end)
    contract_urgent.sort(key=lambda t: t[0].contract_end)
    contract_soon.sort(key=lambda t: t[0].contract_end)
    regularize_due.sort(key=lambda t: t[0].regularize_date)
    birthdays_upcoming.sort(key=lambda t: t[2])

    return {
        "contract_expired": contract_expired,
        "contract_urgent": contract_urgent,
        "contract_soon": contract_soon,
        "regularize_due": regularize_due,
        "regularize_no_date": regularize_no_date,
        "birthdays": birthdays,
        "birthdays_upcoming": birthdays_upcoming,
    }


def reminder_count() -> int:
    """导航角标用的提醒总数（不含"未填转正日期"提示）。"""
    r = collect_reminders()
    return (
        len(r["contract_expired"])
        + len(r["contract_urgent"])
        + len(r["contract_soon"])
        + len(r["regularize_due"])
        + len(r["birthdays"])
        + len(r["birthdays_upcoming"])
    )


@bp.route("/")
def list_view():
    r = collect_reminders()
    return render_template("reminders/list.html", r=r, today=date.today())
