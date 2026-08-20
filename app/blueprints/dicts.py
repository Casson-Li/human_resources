"""字典管理：公司主体、地区、岗位名称、职级。

规则：
- 字典项可新增、改名、停用/启用；
- 已被员工档案或编制表引用的字典项不允许删除（只能停用），未引用的可以删除；
- 停用的字典项不出现在下拉框中，但历史数据不受影响。
- 事业群/中心/部门已升级为组织架构树，不在此管理。
"""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.enums import DICT_CATEGORIES
from app.extensions import get_db
from app.models import DictItem, Employee, PositionPlan

bp = Blueprint("dicts", __name__, url_prefix="/dicts")

# 字典分类 -> 引用该分类的 (员工表列, 编制表列或None)
DICT_USAGE_COLUMNS = {
    "company": (Employee.company_id, None),
    "region": (Employee.region_id, None),
    "position": (Employee.position_id, PositionPlan.position_id),
    "job_grade": (Employee.job_grade_id, PositionPlan.job_grade_id),
}


def _usage_counts(category: str) -> dict[int, int]:
    """返回 {字典项id: 引用数}（员工引用 + 编制表引用）。"""
    emp_col, plan_col = DICT_USAGE_COLUMNS[category]
    db = get_db()
    totals: dict[int, int] = {}
    for column in (emp_col, plan_col):
        if column is None:
            continue
        rows = (
            db.query(column, func.count())
            .filter(column.isnot(None))
            .group_by(column)
            .all()
        )
        for value, count in rows:
            totals[value] = totals.get(value, 0) + count
    return totals


@bp.route("/<category>")
def category_view(category: str):
    if category not in DICT_CATEGORIES:
        abort(404)
    db = get_db()
    items = (
        db.query(DictItem)
        .filter(DictItem.category == category)
        .order_by(DictItem.is_active.desc(), DictItem.created_at, DictItem.id)
        .all()
    )
    usage = _usage_counts(category)
    return render_template(
        "dicts/manage.html",
        category=category,
        categories=DICT_CATEGORIES,
        items=items,
        usage=usage,
    )


@bp.route("/<category>/add", methods=["POST"])
def add_item(category: str):
    if category not in DICT_CATEGORIES:
        abort(404)
    name = (request.form.get("name") or "").strip()
    db = get_db()
    if not name:
        flash("名称不能为空", "error")
    elif len(name) > 100:
        flash("名称过长（最多 100 字）", "error")
    else:
        db.add(DictItem(category=category, name=name))
        try:
            db.commit()
            flash(f"已添加「{name}」", "success")
        except IntegrityError:
            db.rollback()
            flash(f"「{name}」已存在", "error")
    return redirect(url_for("dicts.category_view", category=category))


@bp.route("/items/<int:item_id>/rename", methods=["POST"])
def rename_item(item_id: int):
    db = get_db()
    item = db.get(DictItem, item_id)
    if item is None:
        abort(404)
    new_name = (request.form.get("name") or "").strip()
    if not new_name:
        flash("名称不能为空", "error")
    else:
        old_name = item.name
        item.name = new_name
        try:
            db.commit()
            flash(f"已将「{old_name}」改名为「{new_name}」", "success")
        except IntegrityError:
            db.rollback()
            flash(f"「{new_name}」已存在，改名失败", "error")
    return redirect(url_for("dicts.category_view", category=item.category))


@bp.route("/items/<int:item_id>/toggle", methods=["POST"])
def toggle_item(item_id: int):
    db = get_db()
    item = db.get(DictItem, item_id)
    if item is None:
        abort(404)
    item.is_active = not item.is_active
    db.commit()
    state = "启用" if item.is_active else "停用"
    flash(f"已{state}「{item.name}」", "success")
    return redirect(url_for("dicts.category_view", category=item.category))


@bp.route("/items/<int:item_id>/delete", methods=["POST"])
def delete_item(item_id: int):
    db = get_db()
    item = db.get(DictItem, item_id)
    if item is None:
        abort(404)
    used = _usage_counts(item.category).get(item.id, 0)
    if used:
        flash(f"「{item.name}」正被 {used} 处引用（员工档案或编制），不能删除，请改用停用", "error")
    else:
        db.delete(item)
        db.commit()
        flash(f"已删除「{item.name}」", "success")
    return redirect(url_for("dicts.category_view", category=item.category))
