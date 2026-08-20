"""员工档案：列表、新增、详情、编辑、转正、离职、删除。

规则：
- 新员工录入后初始状态固定为「试用期」；
- 状态变更只通过「转正」「离职」操作完成，不提供手动改状态的入口；
- 离职员工档案保留；仅在详情页提供物理删除入口（用于误录/清理），不可恢复。
"""
import re
from collections import defaultdict
from datetime import date

from flask import (
    Blueprint,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from sqlalchemy import or_

from app.enums import (
    ACTIVE_STATUSES,
    CONTRACT_TYPE_OPTIONS,
    DICT_CATEGORIES,
    EDUCATION_OPTIONS,
    GENDER_OPTIONS,
    MARITAL_OPTIONS,
    STATUS_EMPLOYED,
    STATUS_LABELS,
    STATUS_PROBATION,
    STATUS_RESIGNED,
)
from app.extensions import get_db
from app.models import DictItem, Employee, OrgNode
from app.services.validation import employee_quality_warnings

bp = Blueprint("employees", __name__, url_prefix="/employees")

PAGE_SIZE = 20

# 可排序字段白名单
SORTABLE = {"emp_no", "name", "hire_date", "birth_date"}

# ---- 表单字段分组（用于解析与校验） ----
TEXT_FIELDS = [
    "emp_no", "name", "ethnicity", "native_place",
    "phone", "id_card_no", "id_card_address", "current_address",
    "emergency_contact", "emergency_relation", "emergency_phone",
    "leave_reason", "school", "major",
    "social_security_no", "social_security_location", "bank_name", "bank_account",
    "work_city", "political_status", "recruit_channel", "assessment_type",
]
ENUM_FIELDS = {
    "gender": GENDER_OPTIONS,
    "marital_status": MARITAL_OPTIONS,
    "education": EDUCATION_OPTIONS,
    "contract_type": CONTRACT_TYPE_OPTIONS,
}
DATE_FIELDS = [
    "birth_date", "hire_date", "regularize_date", "leave_date",
    "contract_renew_start", "contract_start", "contract_end",
]
# 表单字段名 -> 员工表外键列名（字典类，不含组织节点）
DICT_FIELDS = {
    "company": "company_id",
    "region": "region_id",
    "position": "position_id",
    "job_grade": "job_grade_id",
}

ID_CARD_RE = re.compile(r"^\d{17}[\dXx]$")
PHONE_RE = re.compile(r"^[\d\-+ ]{5,25}$")


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------
def get_employee_or_404(emp_id: int) -> Employee:
    employee = get_db().get(Employee, emp_id)
    if employee is None:
        abort(404)
    return employee


def dict_options(category: str, current_id: int | None = None) -> list[DictItem]:
    """某分类的下拉选项：全部启用项；当前员工选中的停用项也带上。"""
    db = get_db()
    items = (
        db.query(DictItem)
        .filter(DictItem.category == category, DictItem.is_active.is_(True))
        .order_by(DictItem.created_at, DictItem.id)
        .all()
    )
    if current_id:
        selected = db.get(DictItem, current_id)
        if selected and selected.id not in [it.id for it in items]:
            items.insert(0, selected)
    return items


def all_dict_options(employee: Employee | None = None) -> dict[str, list[DictItem]]:
    """给表单准备七个字典的选项。"""
    return {
        form_name: dict_options(form_name, getattr(employee, col, None) if employee else None)
        for form_name, col in DICT_FIELDS.items()
    }


def parse_date(value: str) -> date | None:
    value = (value or "").strip()
    if not value:
        return None
    return date.fromisoformat(value)  # 非法格式抛 ValueError


def parse_employee_form(form, employee: Employee | None) -> tuple[dict, list[str]]:
    """解析并校验员工表单，返回 (字段字典, 错误列表)。"""
    db = get_db()
    data: dict = {}
    errors: list[str] = []

    # 文本字段
    for f in TEXT_FIELDS:
        value = (form.get(f) or "").strip()
        data[f] = value or None

    # 必填
    if not data.get("emp_no"):
        errors.append("工号不能为空")
    if not data.get("name"):
        errors.append("姓名不能为空")

    # 工号唯一
    if data.get("emp_no"):
        q = db.query(Employee).filter(Employee.emp_no == data["emp_no"])
        if employee is not None:
            q = q.filter(Employee.id != employee.id)
        if q.first() is not None:
            errors.append(f"工号「{data['emp_no']}」已存在，请换一个")

    # 格式校验（宽松）
    if data.get("id_card_no") and not ID_CARD_RE.match(data["id_card_no"]):
        errors.append("身份证号格式不正确（应为 18 位，末位可为 X）")
    if data.get("phone") and not PHONE_RE.match(data["phone"]):
        errors.append("联系电话格式不正确")
    if data.get("emergency_phone") and not PHONE_RE.match(data["emergency_phone"]):
        errors.append("紧急联系人电话格式不正确")

    # 内置枚举
    for f, options in ENUM_FIELDS.items():
        value = (form.get(f) or "").strip()
        if value and value not in options:
            errors.append(f"「{value}」不是有效的选项")
            value = None
        data[f] = value or None

    # 日期字段
    for f in DATE_FIELDS:
        try:
            data[f] = parse_date(form.get(f))
        except ValueError:
            errors.append(f"日期格式不正确：{f}")
            data[f] = None

    # 数字字段
    salary_raw = (form.get("salary") or "").strip()
    if salary_raw:
        try:
            data["salary"] = float(salary_raw)
        except ValueError:
            errors.append("薪资必须是数字")
            data["salary"] = None
    else:
        data["salary"] = None

    count_raw = (form.get("contract_sign_count") or "").strip()
    if count_raw:
        try:
            data["contract_sign_count"] = int(count_raw)
        except ValueError:
            errors.append("合同签署次数必须是整数")
            data["contract_sign_count"] = None
    else:
        data["contract_sign_count"] = None

    # 字典字段
    for form_name, col in DICT_FIELDS.items():
        raw = (form.get(form_name) or "").strip()
        if not raw:
            data[col] = None
            continue
        try:
            item_id = int(raw)
        except ValueError:
            errors.append(f"{DICT_CATEGORIES[form_name]}选项无效")
            data[col] = None
            continue
        item = db.get(DictItem, item_id)
        if item is None or item.category != form_name:
            errors.append(f"{DICT_CATEGORIES[form_name]}选项不存在")
            data[col] = None
        elif not item.is_active and (employee is None or getattr(employee, col) != item_id):
            errors.append(f"{DICT_CATEGORIES[form_name]}「{item.name}」已停用，请选择其他项")
            data[col] = None
        else:
            data[col] = item_id

    # 组织节点（事业群/中心/部门合一的树形归属）
    raw = (form.get("org_node") or "").strip()
    if not raw:
        data["org_node_id"] = None
    elif not raw.isdigit() or db.get(OrgNode, int(raw)) is None:
        errors.append("所属组织不存在，请重新选择")
        data["org_node_id"] = None
    else:
        data["org_node_id"] = int(raw)

    return data, errors


def org_select_options() -> list[tuple[int, str]]:
    """员工表单"所属组织"下拉：全部节点按树序展开，用缩进表示层级。"""
    db = get_db()
    nodes = db.query(OrgNode).order_by(OrgNode.sort_order, OrgNode.id).all()
    children: dict[int | None, list[OrgNode]] = defaultdict(list)
    for n in nodes:
        children[n.parent_id].append(n)
    options: list[tuple[int, str]] = []

    def walk(node: OrgNode, depth: int) -> None:
        options.append((node.id, "\u3000" * depth + node.name))
        for child in children.get(node.id, []):
            walk(child, depth + 1)

    for root in children.get(None, []):
        walk(root, 0)
    return options


def subtree_node_ids(root_id: int) -> list[int]:
    """某组织节点及其全部下级节点的 id 列表（用于筛选）。"""
    db = get_db()
    rows = db.query(OrgNode.id, OrgNode.parent_id).all()
    children: dict[int | None, list[int]] = defaultdict(list)
    for nid, pid in rows:
        children[pid].append(nid)
    result: list[int] = []
    stack = [root_id]
    while stack:
        current = stack.pop()
        result.append(current)
        stack.extend(children.get(current, []))
    return result


def employee_to_form(employee: Employee) -> dict:
    """把员工对象转成表单字符串字典（用于编辑页初始值）。"""
    d: dict = {}
    for f in TEXT_FIELDS:
        d[f] = getattr(employee, f) or ""
    for f in ENUM_FIELDS:
        d[f] = getattr(employee, f) or ""
    for f in DATE_FIELDS:
        v = getattr(employee, f)
        d[f] = v.isoformat() if v else ""
    for form_name, col in DICT_FIELDS.items():
        v = getattr(employee, col)
        d[form_name] = str(v) if v else ""
    d["org_node"] = str(employee.org_node_id) if employee.org_node_id else ""
    d["salary"] = str(employee.salary) if employee.salary is not None else ""
    d["contract_sign_count"] = (
        str(employee.contract_sign_count) if employee.contract_sign_count is not None else ""
    )
    return d


# ---------------------------------------------------------------------------
# 列表
# ---------------------------------------------------------------------------
@bp.route("/")
def list_view():
    db = get_db()
    tab = request.args.get("tab", "active")
    if tab not in ("active", "resigned", "all"):
        tab = "active"
    q = (request.args.get("q") or "").strip()
    sort = request.args.get("sort", "emp_no")
    if sort not in SORTABLE:
        sort = "emp_no"
    direction = request.args.get("dir", "asc")
    if direction not in ("asc", "desc"):
        direction = "asc"

    def _int_arg(name: str) -> int | None:
        raw = request.args.get(name, "").strip()
        return int(raw) if raw.isdigit() else None

    company_id = _int_arg("company")
    business_group_id = _int_arg("business_group")
    department_id = _int_arg("department")
    org_node_id = _int_arg("org_node")

    query = db.query(Employee)
    if tab == "active":
        query = query.filter(Employee.status.in_(ACTIVE_STATUSES))
    elif tab == "resigned":
        query = query.filter(Employee.status == STATUS_RESIGNED)
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(Employee.name.like(like), Employee.emp_no.like(like), Employee.phone.like(like))
        )
    if company_id:
        query = query.filter(Employee.company_id == company_id)
    if business_group_id:
        query = query.filter(Employee.org_node_id.in_(subtree_node_ids(business_group_id)))
    if department_id:
        query = query.filter(Employee.org_node_id.in_(subtree_node_ids(department_id)))
    if org_node_id:
        query = query.filter(Employee.org_node_id.in_(subtree_node_ids(org_node_id)))

    # 页签计数
    count_all = db.query(Employee).count()
    count_active = db.query(Employee).filter(Employee.status.in_(ACTIVE_STATUSES)).count()
    count_resigned = db.query(Employee).filter(Employee.status == STATUS_RESIGNED).count()

    total = query.count()
    column = getattr(Employee, sort)
    query = query.order_by(column.desc() if direction == "desc" else column.asc(), Employee.id)

    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    try:
        page = max(1, min(int(request.args.get("page", 1)), pages))
    except ValueError:
        page = 1
    employees = query.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE).all()

    org_node_label = None
    if org_node_id:
        node = db.get(OrgNode, org_node_id)
        if node is None:
            org_node_id = None
        else:
            org_node_label = node.path_label() or node.name

    return render_template(
        "employees/list.html",
        employees=employees,
        tab=tab, q=q, sort=sort, direction=direction, page=page, pages=pages, total=total,
        company_id=company_id, business_group_id=business_group_id, department_id=department_id,
        org_node_id=org_node_id, org_node_label=org_node_label,
        counts={"all": count_all, "active": count_active, "resigned": count_resigned},
        companies=dict_options("company"),
        org_options=org_select_options(),
        status_labels=STATUS_LABELS,
    )


# ---------------------------------------------------------------------------
# 新增 / 编辑
# ---------------------------------------------------------------------------
@bp.route("/new", methods=["GET", "POST"])
def new_view():
    db = get_db()
    if request.method == "POST":
        data, errors = parse_employee_form(request.form, employee=None)
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template(
                "employees/form.html",
                employee=None, form=request.form, options=all_dict_options(),
                enum_options=ENUM_FIELDS, action=url_for("employees.new_view"),
                title="新增员工", org_options=org_select_options(),
            )
        employee = Employee(**data, status=STATUS_PROBATION)
        db.add(employee)
        db.commit()
        flash(f"已添加员工「{employee.name}」（工号 {employee.emp_no}），初始状态为试用期", "success")
        return redirect(url_for("employees.detail_view", emp_id=employee.id))
    return render_template(
        "employees/form.html",
        employee=None, form={}, options=all_dict_options(),
        enum_options=ENUM_FIELDS, action=url_for("employees.new_view"),
        title="新增员工", org_options=org_select_options(),
    )


@bp.route("/<int:emp_id>/edit", methods=["GET", "POST"])
def edit_view(emp_id: int):
    db = get_db()
    employee = get_employee_or_404(emp_id)
    if request.method == "POST":
        data, errors = parse_employee_form(request.form, employee=employee)
        # 离职信息：仅离职员工可在编辑页维护
        if employee.status != STATUS_RESIGNED:
            data.pop("leave_date", None)
            data.pop("leave_reason", None)
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template(
                "employees/form.html",
                employee=employee, form=request.form,
                options=all_dict_options_from_form(request.form, employee),
                enum_options=ENUM_FIELDS,
                action=url_for("employees.edit_view", emp_id=emp_id),
                title=f"编辑员工 - {employee.name}",
                org_options=org_select_options(),
            )
        for key, value in data.items():
            setattr(employee, key, value)
        db.commit()
        flash("保存成功", "success")
        return redirect(url_for("employees.detail_view", emp_id=employee.id))
    return render_template(
        "employees/form.html",
        employee=employee, form=employee_to_form(employee), options=all_dict_options(employee),
        enum_options=ENUM_FIELDS,
        action=url_for("employees.edit_view", emp_id=emp_id),
        title=f"编辑员工 - {employee.name}",
        org_options=org_select_options(),
    )


def all_dict_options_from_form(form, employee: Employee) -> dict[str, list[DictItem]]:
    """表单校验失败重新渲染时，下拉选项要包含用户刚选中的项。"""
    result = {}
    for form_name, col in DICT_FIELDS.items():
        raw = (form.get(form_name) or "").strip()
        current = int(raw) if raw.isdigit() else getattr(employee, col, None)
        result[form_name] = dict_options(form_name, current)
    return result


# ---------------------------------------------------------------------------
# 详情 / 转正 / 离职
# ---------------------------------------------------------------------------
@bp.route("/<int:emp_id>")
def detail_view(emp_id: int):
    employee = get_employee_or_404(emp_id)
    led_nodes = (
        get_db()
        .query(OrgNode)
        .filter(OrgNode.leader_employee_id == employee.id)
        .order_by(OrgNode.id)
        .all()
    )
    quality_warnings = employee_quality_warnings(employee)
    return render_template(
        "employees/detail.html",
        employee=employee,
        led_nodes=led_nodes,
        quality_warnings=quality_warnings,
    )


@bp.route("/<int:emp_id>/regularize", methods=["POST"])
def regularize(emp_id: int):
    db = get_db()
    employee = get_employee_or_404(emp_id)
    if employee.status != STATUS_PROBATION:
        flash("只有试用期员工可以办理转正", "error")
        return redirect(url_for("employees.detail_view", emp_id=emp_id))
    try:
        regularize_date = parse_date(request.form.get("regularize_date"))
    except ValueError:
        regularize_date = None
    if not regularize_date:
        flash("请填写有效的转正日期", "error")
        return redirect(url_for("employees.detail_view", emp_id=emp_id))
    employee.regularize_date = regularize_date
    employee.status = STATUS_EMPLOYED
    db.commit()
    flash(f"「{employee.name}」已转正", "success")
    return redirect(url_for("employees.detail_view", emp_id=emp_id))


@bp.route("/<int:emp_id>/resign", methods=["POST"])
def resign(emp_id: int):
    db = get_db()
    employee = get_employee_or_404(emp_id)
    if employee.status not in ACTIVE_STATUSES:
        flash("该员工已离职，无需重复操作", "error")
        return redirect(url_for("employees.detail_view", emp_id=emp_id))
    try:
        leave_date = parse_date(request.form.get("leave_date"))
    except ValueError:
        leave_date = None
    if not leave_date:
        flash("请填写有效的离职日期", "error")
        return redirect(url_for("employees.detail_view", emp_id=emp_id))
    employee.leave_date = leave_date
    employee.leave_reason = (request.form.get("leave_reason") or "").strip() or None
    employee.status = STATUS_RESIGNED
    db.commit()
    flash(f"「{employee.name}」已办理离职，档案保留", "success")
    return redirect(url_for("employees.detail_view", emp_id=emp_id))


@bp.route("/<int:emp_id>/delete", methods=["POST"])
def delete(emp_id: int):
    """物理删除员工档案（不可恢复）。

    若该员工是某些组织节点的负责人，先清除这些关联（节点本身保留）。
    """
    db = get_db()
    employee = get_employee_or_404(emp_id)
    led_count = (
        db.query(OrgNode)
        .filter(OrgNode.leader_employee_id == employee.id)
        .update({OrgNode.leader_employee_id: None}, synchronize_session=False)
    )
    name, emp_no = employee.name, employee.emp_no
    db.delete(employee)
    db.commit()
    extra = f"，其负责的 {led_count} 个组织节点负责人已清空" if led_count else ""
    flash(f"员工「{name}」（{emp_no}）的档案已删除{extra}", "success")
    return redirect(url_for("employees.list_view"))


@bp.route("/batch-delete", methods=["POST"])
def batch_delete():
    """批量物理删除所选员工档案（不可恢复）。

    表单字段 emp_ids（多选）；back 携带当前筛选参数，删除后回到原列表视图。
    """
    db = get_db()
    ids = [int(v) for v in request.form.getlist("emp_ids") if v.isdigit()]
    back = request.form.get("back") or ""
    target = url_for("employees.list_view") + (f"?{back}" if back else "")
    if not ids:
        flash("未选择任何员工", "warning")
        return redirect(target)
    employees = db.query(Employee).filter(Employee.id.in_(ids)).all()
    led_total = 0
    for emp in employees:
        led_total += (
            db.query(OrgNode)
            .filter(OrgNode.leader_employee_id == emp.id)
            .update({OrgNode.leader_employee_id: None}, synchronize_session=False)
        )
        db.delete(emp)
    db.commit()
    extra = f"，相关 {led_total} 个组织节点的负责人关联已清空" if led_total else ""
    flash(f"已批量删除 {len(employees)} 名员工的档案{extra}", "success")
    return redirect(target)
