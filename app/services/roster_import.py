"""花名册 Excel 导入服务。

流程：解析文件 → 校验并生成导入计划（预览）→ 确认后写库。
- 列按表头名识别，顺序不限；支持 .xlsx 与 .xls。
- 工号已存在：默认跳过，可选"更新已有员工"。
- 字典（公司主体/地区/岗位名称/职级）与组织节点（事业群/中心/部门）自动创建。
- 出错行不阻断整体导入，逐行报告原因。
"""
import io
from datetime import date, datetime

import openpyxl
import xlrd

from app.enums import (
    CONTRACT_TYPE_OPTIONS,
    EDUCATION_OPTIONS,
    GENDER_OPTIONS,
    MARITAL_OPTIONS,
    STATUS_EMPLOYED,
    STATUS_LABELS,
    STATUS_PROBATION,
    STATUS_RESIGNED,
)

# ---------------------------------------------------------------------------
# 模板列定义：(表头, 字段名, 类型)
# 类型：text / date / number / dict / org / status
# ---------------------------------------------------------------------------
COLUMNS = [
    ("工号", "emp_no", "text"),
    ("姓名", "name", "text"),
    ("性别", "gender", "text"),
    ("出生日期", "birth_date", "date"),
    ("民族", "ethnicity", "text"),
    ("籍贯", "native_place", "text"),
    ("婚姻状况", "marital_status", "text"),
    ("联系电话", "phone", "text"),
    ("身份证号", "id_card_no", "text"),
    ("身份证地址", "id_card_address", "text"),
    ("现居住地址", "current_address", "text"),
    ("紧急联系人", "emergency_contact", "text"),
    ("与紧急联系人关系", "emergency_relation", "text"),
    ("紧急联系人电话", "emergency_phone", "text"),
    ("公司主体", "company", "dict"),
    ("地区", "region", "dict"),
    ("事业群", "business_group", "org"),
    ("中心", "center", "org"),
    ("部门", "department", "org"),
    ("岗位名称", "position", "dict"),
    ("职级", "job_grade", "dict"),
    ("入职日期", "hire_date", "date"),
    ("转正日期", "regularize_date", "date"),
    ("状态", "status", "status"),
    ("离职日期", "leave_date", "date"),
    ("离职原因", "leave_reason", "text"),
    ("续签合同起始时间", "contract_renew_start", "date"),
    ("合同起始时间", "contract_start", "date"),
    ("合同终止时间", "contract_end", "date"),
    ("合同类型", "contract_type", "text"),
    ("合同签署次数", "contract_sign_count", "number"),
    ("最高学历", "education", "text"),
    ("毕业院校", "school", "text"),
    ("专业", "major", "text"),
    ("工作城市", "work_city", "text"),
    ("薪资", "salary", "number"),
    ("社保电脑号", "social_security_no", "text"),
    ("社保购买地", "social_security_location", "text"),
    ("开户银行", "bank_name", "text"),
    ("银行账号", "bank_account", "text"),
    ("政治面貌", "political_status", "text"),
    ("应聘渠道", "recruit_channel", "text"),
    ("考核类型", "assessment_type", "text"),
]
HEADER_TO_FIELD = {header: (field, kind) for header, field, kind in COLUMNS}
FIELD_LABELS = {field: header for header, field, _ in COLUMNS}

# 表头别名 -> 标准表头（兼容不同花名册的列名写法）
HEADER_ALIASES = {
    # 公司主体
    "单位名称": "公司主体",
    "所属公司": "公司主体",
    "公司名称": "公司主体",
    "所属单位": "公司主体",
    "签约主体": "公司主体",
    "用人单位": "公司主体",
    "公司主体名称": "公司主体",
    "单位": "公司主体",
    "公司": "公司主体",
    # 岗位名称
    "岗位": "岗位名称",
    "职位": "岗位名称",
    "职位名称": "岗位名称",
    # 部门
    "所属部门": "部门",
    # 职级
    "职等": "职级",
    # 地区
    "区域": "地区",
    "所在地区": "地区",
}

DICT_FIELDS = {  # 字段 -> 字典分类
    "company": "company",
    "region": "region",
    "position": "position",
    "job_grade": "job_grade",
}
ORG_FIELDS = ("business_group", "center", "department")

DATE_FIELDS = {field for _, field, kind in COLUMNS if kind == "date"}
NUMBER_FIELDS = {"salary": float, "contract_sign_count": int}

from app.services.validation import ID_CARD_RE, PHONE_RE
SKIP_VALUES = {"", "/", "／", "-", "—"}
STATUS_BY_LABEL = {v: k for k, v in STATUS_LABELS.items()}


class ImportError_(Exception):
    """文件级错误（无法解析等）。"""


# ---------------------------------------------------------------------------
# 工作簿读取（统一 .xls / .xlsx 接口）
# ---------------------------------------------------------------------------
def _load_sheets(stream: io.BytesIO, filename: str):
    """返回 [(sheet名, 行读取器)]，行读取器提供 rows()（每行为单元格列表）。"""
    lower = filename.lower()
    data = stream.read()
    if lower.endswith(".xls"):
        book = xlrd.open_workbook(file_contents=data)
        return [(sh.name, _XlsSheet(sh, book.datemode)) for sh in book.sheets()]
    if lower.endswith(".xlsx"):
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        return [(ws.title, _XlsxSheet(ws)) for ws in wb.worksheets]
    raise ImportError_("不支持的文件类型，请上传 .xlsx 或 .xls 文件")


class _XlsSheet:
    def __init__(self, sheet, datemode):
        self.sheet = sheet
        self.datemode = datemode

    def rows(self):
        sh = self.sheet
        for r in range(sh.nrows):
            row = []
            for c in range(sh.ncols):
                ctype = sh.cell_type(r, c)
                value = sh.cell_value(r, c)
                if ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR):
                    row.append(None)
                elif ctype == xlrd.XL_CELL_DATE:
                    row.append(xlrd.xldate_as_datetime(value, self.datemode).date())
                elif ctype == xlrd.XL_CELL_NUMBER:
                    row.append(value)
                else:
                    row.append(str(value))
            yield row


class _XlsxSheet:
    def __init__(self, ws):
        self.ws = ws

    def rows(self):
        for row in self.ws.iter_rows(values_only=True):
            out = []
            for v in row:
                if v is None:
                    out.append(None)
                elif isinstance(v, datetime):
                    out.append(v.date())
                elif isinstance(v, date):
                    out.append(v)
                else:
                    out.append(v)
            yield out


def _clean(value) -> str | None:
    if value is None:
        return None
    s = str(value).replace("\n", " ").strip()
    return None if s in SKIP_VALUES else s


# ---------------------------------------------------------------------------
# 解析与校验
# ---------------------------------------------------------------------------
def parse_workbook(stream: io.BytesIO, filename: str) -> tuple[list[dict], int]:
    """解析上传文件，返回 (记录列表, 各工作表数据行总数)。

    每条记录：{"row_no", "sheet", "fields", "problems", "resigned_sheet"}。
    扫描**所有**工作表，凡含「工号」「姓名」表头行的都导入（可同时导入
    在职花名册 + 离职花名册）；表名含「离职」的工作表，其中未显式填写
    状态的行默认按离职处理。
    """
    sheets = _load_sheets(stream, filename)
    all_records: list[dict] = []
    total_data_rows = 0
    matched_any = False

    for sheet_name, reader in sheets:
        header_cols: dict[int, tuple[str, str]] | None = None
        header_row_no = -1
        all_rows = list(reader.rows())
        for idx, row in enumerate(all_rows[:15]):
            cols = {}
            for c, value in enumerate(row):
                header = _clean(value)
                if not header:
                    continue
                canonical = HEADER_ALIASES.get(header, header)  # 兼容别名表头
                if canonical in HEADER_TO_FIELD:
                    cols[c] = HEADER_TO_FIELD[canonical]
            field_names = {f for f, _ in cols.values()}
            if "emp_no" in field_names and "name" in field_names:
                header_cols = cols
                header_row_no = idx
                break
        if header_cols is None:
            continue

        matched_any = True
        resigned_sheet = "离职" in sheet_name
        for offset, row in enumerate(all_rows[header_row_no + 1:]):
            fields: dict = {}
            for c, (field, kind) in header_cols.items():
                value = row[c] if c < len(row) else None
                fields[field] = _parse_cell(value, kind, field)
            if not any(v is not None and v != "" for v in fields.values()):
                continue  # 空行
            all_records.append({
                "row_no": header_row_no + offset + 2,  # Excel 习惯的 1 基行号
                "sheet": sheet_name,
                "fields": fields,
                "problems": [],
                "resigned_sheet": resigned_sheet,
            })
        total_data_rows += len(all_rows) - header_row_no - 1

    if not matched_any:
        raise ImportError_("未找到包含「工号」和「姓名」列的工作表，请检查文件")
    return all_records, total_data_rows


def _parse_cell(value, kind: str, field: str):
    if value is None:
        return None
    if kind == "date":
        if isinstance(value, date):
            return value
        if isinstance(value, (int, float)) and 20000 < value < 80000:
            # 未按日期格式存储的序列号（仅 .xls 可能出现）
            return xlrd.xldate_as_datetime(value, 0).date()
        s = _clean(value)
        if not s:
            return None
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y年%m月%d日"):
            try:
                return datetime.strptime(s, fmt).date()
            except ValueError:
                continue
        return s  # 留给校验器报错
    if kind == "number":
        if isinstance(value, (int, float)):
            return value
        s = _clean(value)
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            return s
    return _clean(value)


def build_plan(records: list[dict], db, update_existing: bool) -> dict:
    """校验记录并生成导入计划（不写库）。"""
    from app.models import DictItem, Employee, OrgNode

    plan = {
        "total": len(records),
        "create": [],          # 新增员工记录
        "update": [],          # 更新员工记录
        "skip": [],            # 跳过（工号已存在且不更新）
        "errors": [],          # 出错行
        "new_dicts": {},       # 分类 -> [名称]
        "new_org_nodes": [],   # [完整路径]
    }

    existing = {e.emp_no: e.id for e in db.query(Employee.emp_no, Employee.id).all()}
    existing_dict_names = {
        (d.category, d.name) for d in db.query(DictItem.category, DictItem.name).all()
    }
    # 组织树现有节点：(parent_id, name) -> id；根节点 parent_id=None
    org_rows = db.query(OrgNode.id, OrgNode.parent_id, OrgNode.name).all()
    existing_nodes: dict[tuple, int] = {(pid, name): nid for nid, pid, name in org_rows}
    root_ids = [nid for nid, pid, _ in org_rows if pid is None]

    seen_emp_nos: dict[str, int] = {}
    new_dict_names: dict[str, set] = {cat: set() for cat in DICT_FIELDS.values()}
    new_node_paths: list[str] = []
    # 组织树模拟：在现有树上叠加文件中的新节点
    sim_nodes = dict(existing_nodes)
    sim_root_id = root_ids[0] if root_ids else ("virtual_root",)

    for rec in records:
        f = rec["fields"]
        problems: list[str] = []
        emp_no = f.get("emp_no")
        name = f.get("name")

        # ---- 必填 ----
        if not emp_no:
            problems.append("工号为空")
        if not name:
            problems.append("姓名为空")

        # ---- 文件内重复工号 ----
        if emp_no:
            if emp_no in seen_emp_nos:
                problems.append(f"工号与文件第 {seen_emp_nos[emp_no]} 行重复")
            else:
                seen_emp_nos[emp_no] = rec["row_no"]

        # ---- 格式校验 ----
        # 硬性错误（阻断导入）：日期、数字
        for dfield in DATE_FIELDS:
            v = f.get(dfield)
            if v is not None and not isinstance(v, date):
                problems.append(f"「{FIELD_LABELS[dfield]}」日期格式不正确：{v}")
                f[dfield] = None
        for nfield, caster in NUMBER_FIELDS.items():
            v = f.get(nfield)
            if v is not None and not isinstance(v, (int, float)):
                problems.append(f"「{FIELD_LABELS[nfield]}」必须是数字：{v}")
                f[nfield] = None
            elif isinstance(v, float) and caster is int:
                f[nfield] = int(v)
        if f.get("salary") == 0:
            f["salary"] = None  # 0 视为未填写
        # 软性警告（不阻断导入，原样保存；导入后在员工详情页提示修改）
        warnings: list[str] = []
        if f.get("id_card_no") and not ID_CARD_RE.match(str(f["id_card_no"])):
            warnings.append("身份证号格式不正确（应为 18 位，末位可为 X）")
        if f.get("phone") and not PHONE_RE.match(str(f["phone"])):
            warnings.append("联系电话格式不正确")
        if f.get("emergency_phone") and not PHONE_RE.match(str(f["emergency_phone"])):
            warnings.append("紧急联系人电话格式不正确")
        for efield, options in (
            ("gender", GENDER_OPTIONS),
            ("marital_status", MARITAL_OPTIONS),
            ("education", EDUCATION_OPTIONS),
            ("contract_type", CONTRACT_TYPE_OPTIONS),
        ):
            v = f.get(efield)
            if v and v not in options:
                warnings.append(f"「{FIELD_LABELS[efield]}」值『{v}』不在常用选项中（已原样保存）")

        # ---- 状态 ----
        status_raw = f.get("status")
        if status_raw:
            if status_raw not in STATUS_BY_LABEL:
                problems.append(f"「状态」值『{status_raw}』无效，应为 试用期/在职/离职")
                status = None
            else:
                status = STATUS_BY_LABEL[status_raw]
        else:
            if f.get("leave_date"):
                status = STATUS_RESIGNED
            elif rec.get("resigned_sheet"):
                status = STATUS_RESIGNED  # 离职花名册中的行默认按离职
            elif f.get("regularize_date"):
                status = STATUS_EMPLOYED
            else:
                status = STATUS_PROBATION
        if status == STATUS_RESIGNED and not f.get("leave_date"):
            # 降为警告：照常按离职导入，导入后请补填离职日期
            warnings.append("状态为离职但未填离职日期，请导入后补填")

        # ---- 字典与组织（收集待创建项） ----
        for dfield, category in DICT_FIELDS.items():
            v = f.get(dfield)
            if v and (category, v) not in existing_dict_names:
                new_dict_names[category].add(v)
        bg, ct, dp = f.get("business_group"), f.get("center"), f.get("department")
        if any([bg, ct, dp]):
            parent = sim_root_id
            path_parts = []
            for value, ntype in ((bg, "business_group"), (ct, "center"), (dp, "department")):
                if not value:
                    continue
                key = (parent, value)
                if key not in sim_nodes:
                    sim_nodes[key] = f"new-{len(sim_nodes)}"
                    path_parts.append(value)
                    new_node_paths.append(" / ".join(path_parts) if path_parts else value)
                parent = sim_nodes[key]

        # ---- 分流 ----
        if warnings:
            rec["warnings"] = warnings
        if problems:
            rec["problems"] = problems
            plan["errors"].append(rec)
            continue
        if emp_no in existing:
            if update_existing:
                rec["resolved_status"] = status
                plan["update"].append(rec)
            else:
                plan["skip"].append(rec)
            continue
        rec["resolved_status"] = status
        plan["create"].append(rec)

    plan["new_dicts"] = {cat: sorted(names) for cat, names in new_dict_names.items() if names}
    plan["new_org_nodes"] = new_node_paths
    plan["warning_rows"] = [
        rec for rec in plan["create"] + plan["update"] if rec.get("warnings")
    ]
    return plan


# ---------------------------------------------------------------------------
# 写库
# ---------------------------------------------------------------------------
def commit_plan(plan: dict, db) -> dict:
    """按导入计划写库，返回结果统计。"""
    from app.models import DictItem, Employee, OrgNode

    # 1) 字典项
    dict_ids: dict[tuple[str, str], int] = {
        (d.category, d.name): d.id for d in db.query(DictItem).all()
    }
    for category, names in plan["new_dicts"].items():
        for name in names:
            if (category, name) in dict_ids:
                continue
            item = DictItem(category=category, name=name)
            db.add(item)
            db.flush()
            dict_ids[(category, name)] = item.id

    # 2) 组织树
    root = db.query(OrgNode).filter(OrgNode.parent_id.is_(None)).first()
    if root is None:
        root = OrgNode(name="公司", node_type="company")
        db.add(root)
        db.flush()
    node_ids: dict[tuple[int, str], int] = {
        (pid, name): nid
        for nid, pid, name in db.query(OrgNode.id, OrgNode.parent_id, OrgNode.name).all()
    }

    def get_org_node(parent_id: int, name: str, node_type: str) -> int:
        key = (parent_id, name)
        if key not in node_ids:
            node = OrgNode(parent_id=parent_id, name=name, node_type=node_type)
            db.add(node)
            db.flush()
            node_ids[key] = node.id
        return node_ids[key]

    def resolve_org(f: dict) -> int | None:
        bg, ct, dp = f.get("business_group"), f.get("center"), f.get("department")
        if not any([bg, ct, dp]):
            return None
        parent = root.id
        node_id = None
        if bg:
            node_id = get_org_node(parent, bg, "business_group")
            parent = node_id
        if ct:
            node_id = get_org_node(parent, ct, "center")
            parent = node_id
        if dp:
            node_id = get_org_node(parent, dp, "department")
        return node_id

    # 3) 员工
    def build_kwargs(rec: dict, for_update: bool) -> dict:
        f = rec["fields"]
        kwargs: dict = {}
        for field in (
            "name", "gender", "ethnicity", "native_place", "marital_status",
            "phone", "id_card_no", "id_card_address", "current_address",
            "emergency_contact", "emergency_relation", "emergency_phone",
            "hire_date", "regularize_date", "leave_date", "leave_reason",
            "contract_renew_start", "contract_start", "contract_end",
            "contract_type", "contract_sign_count",
            "education", "school", "major",
            "salary", "social_security_no", "social_security_location",
            "bank_name", "bank_account",
            "work_city", "political_status", "recruit_channel", "assessment_type",
        ):
            kwargs[field] = f.get(field)
        for dfield, column in (
            ("company", "company_id"),
            ("region", "region_id"),
            ("position", "position_id"),
            ("job_grade", "job_grade_id"),
        ):
            v = f.get(dfield)
            kwargs[column] = dict_ids.get((dfield, v)) if v else None
        kwargs["org_node_id"] = resolve_org(f)
        if not for_update or rec.get("resolved_status") is not None:
            kwargs["status"] = rec["resolved_status"]
        return kwargs

    created = updated = 0
    for rec in plan["create"]:
        emp = Employee(emp_no=rec["fields"]["emp_no"], **build_kwargs(rec, for_update=False))
        db.add(emp)
        created += 1
    if plan["update"]:
        existing_map = {
            e.emp_no: e
            for e in db.query(Employee).filter(
                Employee.emp_no.in_([r["fields"]["emp_no"] for r in plan["update"]])
            ).all()
        }
        for rec in plan["update"]:
            emp = existing_map.get(rec["fields"]["emp_no"])
            if emp is None:
                continue
            for key, value in build_kwargs(rec, for_update=True).items():
                setattr(emp, key, value)
            updated += 1
    db.commit()
    return {
        "created": created,
        "updated": updated,
        "skipped": len(plan["skip"]),
        "errors": len(plan["errors"]),
        "new_dicts": sum(len(v) for v in plan["new_dicts"].values()),
        "new_org_nodes": len(plan["new_org_nodes"]),
    }


# ---------------------------------------------------------------------------
# 模板生成
# ---------------------------------------------------------------------------
def build_template() -> io.BytesIO:
    """生成导入模板（表头 + 填写说明）。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "花名册"
    for i, (header, _, _) in enumerate(COLUMNS, start=1):
        ws.cell(row=1, column=i, value=header)
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = 16

    notes = wb.create_sheet("填写说明")
    rows = [
        ("列名", "说明"),
        ("工号", "必填，唯一；重复的工号会被跳过（或勾选『更新已有员工』后覆盖）"),
        ("姓名", "必填"),
        ("性别", "可选值：男、女"),
        ("出生日期/入职日期等日期列", "格式：2000-01-31（年-月-日）"),
        ("状态", "可留空；可填 试用期/在职/离职。留空时：有离职日期按离职，在离职花名册中按离职，有转正日期按在职，否则按试用期"),
        ("多工作表", "支持同时导入多个工作表（如在职花名册+离职花名册），每个工作表都要有工号、姓名列；表名含离职的按离职册处理"),
        ("离职日期/离职原因", "离职员工填写"),
        ("公司主体/地区/岗位名称/职级", "直接填名称，系统里没有的会自动创建；公司主体也可写成 单位名称/所属公司/公司名称"),
        ("事业群/中心/部门", "直接填名称，系统自动建立组织层级"),
        ("薪资", "数字（元），可留空"),
        ("身份证号", "18 位，末位可为 X"),
        ("婚姻状况", "常用值：未婚、已婚未育、已婚已育、离婚、丧偶"),
        ("最高学历", "常用值：大专以下、大专、非全日制本科、本科、硕士、博士、其他"),
        ("合同类型", "常用值：劳动合同、劳务合同、实习协议、其他"),
        ("其余列", "可留空；斜杠等占位符号会被当作空值"),
    ]
    for r, (a, b) in enumerate(rows, start=1):
        notes.cell(row=r, column=1, value=a)
        notes.cell(row=r, column=2, value=b)
    notes.column_dimensions["A"].width = 28
    notes.column_dimensions["B"].width = 80

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return out
