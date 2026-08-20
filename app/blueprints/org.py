"""组织架构与人员编制。

- 组织树：公司 > 事业群 > 中心 > 部门，可增删改；
  有子节点、挂靠员工或编制行的节点不能删除。
- 编制表：某组织节点 + 职级/职位 + 编制人数；在岗人数由员工表实时统计，
  与编制对比得出满编/缺编/超编。
"""
from collections import defaultdict

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func

from app.enums import (
    ACTIVE_STATUSES,
    DICT_CATEGORIES,
    NODE_TYPE_SUGGESTIONS,
    SHIFT_OPTIONS,
    node_type_default_child_label,
    normalize_node_type,
)
from app.extensions import get_db
from app.models import DictItem, Employee, OrgNode, PositionPlan

bp = Blueprint("org", __name__, url_prefix="/org")


# ---------------------------------------------------------------------------
# 统计
# ---------------------------------------------------------------------------
def _tree_stats():
    """返回 (nodes, 子节点映射, 各节点子树在职人数, 编制行及在岗人数)。"""
    db = get_db()
    nodes: list[OrgNode] = (
        db.query(OrgNode).order_by(OrgNode.sort_order, OrgNode.id).all()
    )
    children_map: dict[int | None, list[OrgNode]] = defaultdict(list)
    for n in nodes:
        children_map[n.parent_id].append(n)

    # 在职（含试用期）员工的节点分布与岗位分布
    active_rows = (
        db.query(Employee.org_node_id, Employee.position_id)
        .filter(Employee.status.in_(ACTIVE_STATUSES))
        .all()
    )
    node_by_id = {n.id: n for n in nodes}

    # 子树人数：先把员工计到所在节点，再逐级向上累加
    # 注意必须按 id 倒序（先子后父），子节点的累计值才能完整传给祖先
    headcount: dict[int, int] = defaultdict(int)
    for org_node_id, _pos in active_rows:
        if org_node_id is None:
            continue
        headcount[org_node_id] += 1
    for n in sorted(nodes, key=lambda x: x.id, reverse=True):
        if n.parent_id is not None and headcount.get(n.id):
            headcount[n.parent_id] += headcount[n.id]

    # 编制行与在岗人数
    plans: list[PositionPlan] = db.query(PositionPlan).order_by(PositionPlan.id).all()
    plan_stats = []
    for plan in plans:
        actual = 0
        for org_node_id, position_id in active_rows:
            if org_node_id != plan.org_node_id:
                continue
            if plan.position_id is not None and position_id != plan.position_id:
                continue
            actual += 1
        if actual > plan.headcount:
            state = "over"  # 超编
        elif actual < plan.headcount:
            state = "short"  # 缺编
        else:
            state = "full"  # 满编
        plan_stats.append({"plan": plan, "actual": actual, "state": state})

    return nodes, children_map, headcount, plan_stats


# ---------------------------------------------------------------------------
# 组织树页面
# ---------------------------------------------------------------------------
@bp.route("/")
def overview():
    db = get_db()
    nodes, children_map, headcount, plan_stats = _tree_stats()
    plans = [s["plan"] for s in plan_stats]
    node_employee_count = dict(
        db.query(Employee.org_node_id, func.count(Employee.id))
        .filter(Employee.org_node_id.isnot(None))
        .group_by(Employee.org_node_id)
        .all()
    )
    node_plan_count = dict(
        db.query(PositionPlan.org_node_id, func.count(PositionPlan.id))
        .group_by(PositionPlan.org_node_id)
        .all()
    )
    # 节点管理区用的扁平列表（按树序，带层级深度）
    flat_nodes: list[tuple[OrgNode, int]] = []

    def walk(node: OrgNode, depth: int) -> None:
        flat_nodes.append((node, depth))
        for child in children_map.get(node.id, []):
            walk(child, depth + 1)

    for root in children_map.get(None, []):
        walk(root, 0)

    # 负责人候选：在职（含试用期）员工
    leader_candidates = (
        db.query(Employee)
        .filter(Employee.status.in_(ACTIVE_STATUSES))
        .order_by(Employee.emp_no)
        .all()
    )

    # 架构图默认隐藏"整个分支在职人数为 0"的节点；勾选 show_empty 显示全部
    show_empty = request.args.get("show_empty") == "1"

    def _visible(n: OrgNode) -> bool:
        return headcount.get(n.id, 0) > 0

    if show_empty:
        chart_roots = children_map.get(None, [])
        chart_children = children_map
    else:
        chart_roots = [n for n in children_map.get(None, []) if _visible(n)]
        chart_children = defaultdict(list)
        for pid, kids in children_map.items():
            kept = [n for n in kids if _visible(n)]
            if kept:
                chart_children[pid] = kept

    return render_template(
        "org/manage.html",
        nodes=nodes,
        roots=children_map.get(None, []),
        chart_roots=chart_roots,
        chart_children=chart_children,
        show_empty=show_empty,
        children_map=children_map,
        flat_nodes=flat_nodes,
        headcount=headcount,
        plan_stats=plan_stats,
        node_employee_count=node_employee_count,
        node_plan_count=node_plan_count,
        node_type_suggestions=NODE_TYPE_SUGGESTIONS,
        shift_options=SHIFT_OPTIONS,
        job_grades=_dict_items_including_referenced(
            "job_grade", {p.job_grade_id for p in plans}
        ),
        positions=_dict_items_including_referenced(
            "position", {p.position_id for p in plans}
        ),
        all_nodes=nodes,
        leader_candidates=leader_candidates,
    )


def _dict_items(category: str) -> list[DictItem]:
    return (
        get_db()
        .query(DictItem)
        .filter(DictItem.category == category, DictItem.is_active.is_(True))
        .order_by(DictItem.created_at, DictItem.id)
        .all()
    )


def _dict_items_including_referenced(category: str, referenced_ids) -> list[DictItem]:
    """启用项 + 已被编制行引用的停用项（保证编辑时下拉里能看到当前值）。"""
    db = get_db()
    items = _dict_items(category)
    known = {it.id for it in items}
    for rid in referenced_ids:
        if rid and rid not in known:
            item = db.get(DictItem, rid)
            if item is not None:
                items.insert(0, item)
                known.add(rid)
    return items


def _node_or_404(node_id: int) -> OrgNode:
    node = get_db().get(OrgNode, node_id)
    if node is None:
        abort(404)
    return node


def _node_sibling_exists(parent_id: int | None, name: str, exclude_id: int | None = None) -> bool:
    q = get_db().query(OrgNode).filter(OrgNode.parent_id == parent_id, OrgNode.name == name)
    if exclude_id is not None:
        q = q.filter(OrgNode.id != exclude_id)
    return q.first() is not None


# ---------------------------------------------------------------------------
# 节点增删改
# ---------------------------------------------------------------------------
@bp.route("/nodes/add", methods=["POST"])
def add_node():
    db = get_db()
    name = (request.form.get("name") or "").strip()
    node_type = normalize_node_type(request.form.get("node_type", ""))
    parent_raw = (request.form.get("parent_id") or "").strip()

    parent = None
    if parent_raw.isdigit():
        parent = db.get(OrgNode, int(parent_raw))
        if parent is None:
            flash("上级节点不存在", "error")
            return redirect(url_for("org.overview"))
    if not name:
        flash("节点名称不能为空", "error")
    elif not node_type:
        flash("节点类型不能为空", "error")
    elif len(node_type) > 30:
        flash("节点类型名称过长（最多 30 字）", "error")
    elif _node_sibling_exists(parent.id if parent else None, name):
        flash(f"同级下已存在「{name}」", "error")
    else:
        node = OrgNode(
            name=name,
            node_type=node_type,
            parent_id=parent.id if parent else None,
        )
        db.add(node)
        db.commit()
        flash(f"已添加组织节点「{name}」", "success")
    return redirect(url_for("org.overview"))


@bp.route("/nodes/<int:node_id>/rename", methods=["POST"])
def rename_node(node_id: int):
    db = get_db()
    node = _node_or_404(node_id)
    new_name = (request.form.get("name") or "").strip()
    # 类型选填：提交了非空值才修改（标准中文名自动转为内部代码）
    new_type = normalize_node_type(request.form.get("node_type", ""))
    if not new_name:
        flash("节点名称不能为空", "error")
    elif new_type and len(new_type) > 30:
        flash("节点类型名称过长（最多 30 字）", "error")
    elif _node_sibling_exists(node.parent_id, new_name, exclude_id=node.id):
        flash(f"同级下已存在「{new_name}」", "error")
    else:
        old_name = node.name
        node.name = new_name
        if new_type:
            node.node_type = new_type
        db.commit()
        flash(f"已将「{old_name}」改名为「{new_name}」", "success")
    return redirect(url_for("org.overview"))


@bp.route("/nodes/<int:node_id>/delete", methods=["POST"])
def delete_node(node_id: int):
    db = get_db()
    node = _node_or_404(node_id)
    child_count = db.query(func.count(OrgNode.id)).filter(OrgNode.parent_id == node.id).scalar()
    emp_count = db.query(func.count(Employee.id)).filter(Employee.org_node_id == node.id).scalar()
    plan_count = db.query(func.count(PositionPlan.id)).filter(
        PositionPlan.org_node_id == node.id
    ).scalar()
    if child_count or emp_count or plan_count:
        flash(
            f"「{node.name}」不能删除：下级节点 {child_count} 个、"
            f"挂靠员工 {emp_count} 人、编制行 {plan_count} 条，请先处理",
            "error",
        )
    else:
        db.delete(node)
        db.commit()
        flash(f"已删除组织节点「{node.name}」", "success")
    return redirect(url_for("org.overview"))


@bp.route("/nodes/<int:node_id>/leader", methods=["POST"])
def set_leader(node_id: int):
    """设置节点负责人。

    单一输入框：内容能匹配到员工（"工号 姓名"、工号或唯一姓名）则关联员工，
    匹配不上按文字保存（如"待定"），留空则清除。
    """
    db = get_db()
    node = _node_or_404(node_id)
    raw = (request.form.get("leader") or "").strip()
    emp_id, text = _resolve_leader(raw)
    node.leader_employee_id = emp_id
    node.leader_text = text
    db.commit()
    shown = node.leader_display or "（未设置）"
    flash(f"「{node.name}」负责人已更新为：{shown}", "success")
    return redirect(url_for("org.overview"))


def _resolve_leader(raw: str) -> tuple[int | None, str | None]:
    """把负责人输入解析为 (员工id, 文字)，二选一或都为 None（清除）。"""
    raw = (raw or "").strip()
    if not raw:
        return None, None
    db = get_db()
    candidates = (
        db.query(Employee).filter(Employee.status.in_(ACTIVE_STATUSES)).all()
    )
    by_no = {e.emp_no: e for e in candidates}
    # 1) 建议项格式"工号 姓名"或纯工号
    first_token = raw.split()[0]
    if first_token in by_no:
        return by_no[first_token].id, None
    # 2) 姓名唯一精确匹配
    name_hits = [e for e in candidates if e.name == raw]
    if len(name_hits) == 1:
        return name_hits[0].id, None
    # 3) 匹配不上 → 按文字保存
    return None, raw[:50]


# ---------------------------------------------------------------------------
# 编制行增删改
# ---------------------------------------------------------------------------
def _parse_plan_form(form) -> tuple[dict, list[str]]:
    db = get_db()
    errors: list[str] = []
    data: dict = {}

    # 组织节点（必填）
    raw = (form.get("org_node_id") or "").strip()
    if not raw.isdigit() or db.get(OrgNode, int(raw)) is None:
        errors.append("请选择组织节点")
        data["org_node_id"] = None
    else:
        data["org_node_id"] = int(raw)

    # 职级 / 职位（字典，可空；当前为停用项的编辑场景放行）
    for field, category in (("job_grade_id", "job_grade"), ("position_id", "position")):
        raw = (form.get(field) or "").strip()
        if not raw:
            data[field] = None
            continue
        if not raw.isdigit():
            errors.append(f"{DICT_CATEGORIES[category]}选项无效")
            data[field] = None
            continue
        item = db.get(DictItem, int(raw))
        if item is None or item.category != category:
            errors.append(f"{DICT_CATEGORIES[category]}选项不存在")
            data[field] = None
        else:
            data[field] = item.id

    # 编制人数
    raw = (form.get("headcount") or "").strip()
    try:
        value = int(raw)
        if value < 0:
            raise ValueError
        data["headcount"] = value
    except ValueError:
        errors.append("编制人数必须是 0 或正整数")
        data["headcount"] = 0

    # 排班
    shift = (form.get("shift_type") or "").strip()
    data["shift_type"] = shift if shift in SHIFT_OPTIONS else None

    data["duties"] = (form.get("duties") or "").strip() or None
    data["notes"] = (form.get("notes") or "").strip() or None
    return data, errors


def _plan_duplicate(org_node_id, position_id, exclude_id: int | None = None) -> bool:
    """同一节点下，相同职位（或都为空职位）的编制行视为重复。"""
    db = get_db()
    q = db.query(PositionPlan).filter(PositionPlan.org_node_id == org_node_id)
    if position_id is None:
        q = q.filter(PositionPlan.position_id.is_(None))
    else:
        q = q.filter(PositionPlan.position_id == position_id)
    if exclude_id is not None:
        q = q.filter(PositionPlan.id != exclude_id)
    return q.first() is not None


@bp.route("/plans/add", methods=["POST"])
def add_plan():
    db = get_db()
    data, errors = _parse_plan_form(request.form)
    if not errors and _plan_duplicate(data["org_node_id"], data["position_id"]):
        errors.append("该节点下已存在相同职位的编制行")
    if errors:
        for e in errors:
            flash(e, "error")
    else:
        db.add(PositionPlan(**data))
        db.commit()
        flash("已添加编制行", "success")
    return redirect(url_for("org.overview"))


@bp.route("/plans/<int:plan_id>/edit", methods=["POST"])
def edit_plan(plan_id: int):
    db = get_db()
    plan = db.get(PositionPlan, plan_id)
    if plan is None:
        abort(404)
    data, errors = _parse_plan_form(request.form)
    if not errors and _plan_duplicate(data["org_node_id"], data["position_id"], exclude_id=plan.id):
        errors.append("该节点下已存在相同职位的编制行")
    if errors:
        for e in errors:
            flash(e, "error")
    else:
        for key, value in data.items():
            setattr(plan, key, value)
        db.commit()
        flash("编制行已保存", "success")
    return redirect(url_for("org.overview"))


@bp.route("/plans/<int:plan_id>/delete", methods=["POST"])
def delete_plan(plan_id: int):
    db = get_db()
    plan = db.get(PositionPlan, plan_id)
    if plan is None:
        abort(404)
    db.delete(plan)
    db.commit()
    flash("已删除编制行", "success")
    return redirect(url_for("org.overview"))
