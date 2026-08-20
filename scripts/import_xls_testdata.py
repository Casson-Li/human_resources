"""【开发/测试专用】把 人力资源管理系统.xls 中的测试数据灌入本地数据库。

⚠️ 警告：
- 本脚本仅用于作者本地试用系统界面，不是产品功能，打包 exe 时不会包含。
- Excel 中的是假数据；正式交付时系统数据库应为空（删掉 data/hr.db 重新启动即可还原）。
- 为防止误操作，如果数据库里已有员工数据，脚本会拒绝执行。

运行：python scripts/import_xls_testdata.py
还原空库：关闭系统后删除 data/hr.db，下次启动自动重建空库。
"""
import sys
from datetime import date, datetime
from pathlib import Path

import xlrd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app  # noqa: E402
from app.enums import STATUS_EMPLOYED, STATUS_PROBATION, STATUS_RESIGNED  # noqa: E402
from app.extensions import get_db  # noqa: E402
from app.models import DictItem, Employee, OrgNode  # noqa: E402

XLS_PATH = Path(__file__).resolve().parent.parent / "人力资源管理系统.xls"

# Excel 表头名 -> 员工表字段
HEADER_TO_FIELD = {
    "单位名称": "company",
    "地区": "region",
    "事业群": "business_group",
    "中心": "center",
    "工号": "emp_no",
    "姓名": "name",
    "岗位名称": "position",
    "部门": "department",
    "联系电话": "phone",
    "入职日期": "hire_date",
    "转正日期": "regularize_date",
    "离职时间": "leave_date",
    "离职原因": "leave_reason",
    "身份证号": "id_card_no",
    "出生日期": "birth_date",
    "性别": "gender",
    "续签合同起始时间": "contract_renew_start",
    "合同起始时间": "contract_start",
    "合同终止时间": "contract_end",
    "合同类型": "contract_type",
    "合同签署类型": "contract_type",
    "合同签署次数": "contract_sign_count",
    "民族": "ethnicity",
    "籍贯": "native_place",
    "开户银行": "bank_name",
    "银行账号": "bank_account",
    "薪资": "salary",
    "最高学历": "education",
    "毕业院校": "school",
    "专业": "major",
    "工作城市": "work_city",
    "社保电脑号": "social_security_no",
    "社保购买地": "social_security_location",
    "婚姻状况": "marital_status",
    "政治面貌": "political_status",
    "身份证地址": "id_card_address",
    "紧急联系人": "emergency_contact",
    "与紧急联系人关系": "emergency_relation",
    "紧急联系人电话": "emergency_phone",
    "应聘渠道": "recruit_channel",
    "现居详细地址": "current_address",
    "考核类型": "assessment_type",
}
DICT_FIELDS = {"company", "region", "position"}
DATE_FIELDS = {
    "hire_date", "regularize_date", "birth_date", "contract_renew_start",
    "contract_start", "contract_end", "leave_date",
}
SKIP_VALUES = {"", "/", "／", "-", "—"}


def clean(value) -> str | None:
    if value is None:
        return None
    s = str(value).replace("\n", " ").strip()
    if s in SKIP_VALUES:
        return None
    return s


def cell_text(sheet, r: int, c: int) -> str | None:
    """读文本；数字做防丢精度处理（身份证、银行卡等长数字）。"""
    ctype = sheet.cell_type(r, c)
    if ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR):
        return None
    value = sheet.cell_value(r, c)
    if ctype == xlrd.XL_CELL_NUMBER:
        if value == int(value):
            return str(int(value))
        return str(value)
    return clean(value)


def cell_date(sheet, r: int, c: int, datemode: int) -> date | None:
    ctype = sheet.cell_type(r, c)
    value = sheet.cell_value(r, c)
    if ctype == xlrd.XL_CELL_DATE:
        return xlrd.xldate_as_datetime(value, datemode).date()
    if ctype == xlrd.XL_CELL_NUMBER and 20000 < value < 80000:
        # 未按日期格式存储的序列号，兜底转换
        return xlrd.xldate_as_datetime(value, datemode).date()
    if ctype == xlrd.XL_CELL_TEXT:
        s = clean(value)
        if not s:
            return None
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y年%m月%d日"):
            try:
                return datetime.strptime(s, fmt).date()
            except ValueError:
                continue
    return None


def find_header_row(sheet, max_scan: int = 12) -> tuple[int, dict[int, str]]:
    """在前若干行中找到含「工号」和「姓名」的表头行，返回 (行号, {列号: 字段名})。"""
    for r in range(max_scan):
        names = {}
        for c in range(sheet.ncols):
            header = clean(sheet.cell_value(r, c))
            if header and header in HEADER_TO_FIELD:
                names[c] = HEADER_TO_FIELD[header]
        if "emp_no" in names.values() and "name" in names.values():
            return r, names
    raise RuntimeError(f"在 sheet「{sheet.name}」中找不到表头行")


def parse_sheet(sheet) -> list[dict]:
    """把一个花名册 sheet 解析成 [{字段: 值}, ...]。"""
    header_row, col_map = find_header_row(sheet)
    rows = []
    for r in range(header_row + 1, sheet.nrows):
        record: dict = {}
        for c, field in col_map.items():
            if field in DATE_FIELDS:
                record[field] = cell_date(sheet, r, c, sheet.book.datemode)
            else:
                record[field] = cell_text(sheet, r, c)
        if not record.get("emp_no") and not record.get("name"):
            continue  # 空行
        rows.append(record)
    return rows


def to_number(raw: str | None, as_int: bool = False):
    if raw is None:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    if as_int:
        return int(value)
    return value


def main():
    app = create_app()
    with app.app_context():
        db = get_db()

        if db.query(Employee).count() > 0:
            print("数据库里已有员工数据，拒绝重复导入。")
            print("如需重新导入：关闭系统后删除 data/hr.db，再运行本脚本。")
            return

        wb = xlrd.open_workbook(str(XLS_PATH))
        active_rows = parse_sheet(wb.sheet_by_name("在职员工花名册"))
        resigned_rows = parse_sheet(wb.sheet_by_name("离职员工花名册"))
        print(f"解析完成：在职册 {len(active_rows)} 行，离职册 {len(resigned_rows)} 行")

        # ---- 先收集并创建字典项 ----
        dict_values: dict[str, set[str]] = {f: set() for f in DICT_FIELDS}
        for record in active_rows + resigned_rows:
            for f in DICT_FIELDS:
                if record.get(f):
                    dict_values[f].add(record[f])
        dict_ids: dict[tuple[str, str], int] = {}
        for field, names in dict_values.items():
            for name in sorted(names):
                item = DictItem(category=field, name=name)
                db.add(item)
                db.flush()
                dict_ids[(field, name)] = item.id
        print(f"字典项创建：{sum(len(v) for v in dict_values.values())} 个")

        # ---- 建组织树：事业群 > 中心 > 部门，从花名册数据自动推导层级 ----
        root = OrgNode(name="公司", node_type="company")
        db.add(root)
        db.flush()
        org_node_ids: dict[tuple[int, str], int] = {}

        def get_org_node(parent_id: int, name: str, node_type: str) -> int:
            key = (parent_id, name)
            if key not in org_node_ids:
                node = OrgNode(parent_id=parent_id, name=name, node_type=node_type)
                db.add(node)
                db.flush()
                org_node_ids[key] = node.id
            return org_node_ids[key]

        def resolve_org(record: dict) -> int | None:
            bg = record.get("business_group")
            ct = record.get("center")
            dp = record.get("department")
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

        # ---- 导入员工 ----
        seen_emp_nos: set[str] = set()
        imported = skipped_dup = skipped_no_empno = 0

        def add_employee(record: dict, status: str) -> None:
            nonlocal imported, skipped_dup, skipped_no_empno
            emp_no = record.get("emp_no")
            if not emp_no:
                skipped_no_empno += 1
                return
            if emp_no in seen_emp_nos:
                skipped_dup += 1
                print(f"  跳过的重复工号：{emp_no}（{record.get('name')}）")
                return
            seen_emp_nos.add(emp_no)

            salary = to_number(record.get("salary"))
            if salary == 0:
                salary = None  # 测试表中 0 视为未填写
            employee = Employee(
                emp_no=emp_no,
                name=record.get("name") or "(未填姓名)",
                status=status,
                gender=record.get("gender"),
                birth_date=record.get("birth_date"),
                ethnicity=record.get("ethnicity"),
                native_place=record.get("native_place"),
                marital_status=record.get("marital_status"),
                phone=record.get("phone"),
                id_card_no=record.get("id_card_no"),
                id_card_address=record.get("id_card_address"),
                current_address=record.get("current_address"),
                emergency_contact=record.get("emergency_contact"),
                emergency_relation=record.get("emergency_relation"),
                emergency_phone=record.get("emergency_phone"),
                org_node_id=resolve_org(record),
                company_id=dict_ids.get(("company", record["company"])) if record.get("company") else None,
                region_id=dict_ids.get(("region", record["region"])) if record.get("region") else None,
                position_id=dict_ids.get(("position", record["position"])) if record.get("position") else None,
                hire_date=record.get("hire_date"),
                regularize_date=record.get("regularize_date"),
                leave_date=record.get("leave_date"),
                leave_reason=record.get("leave_reason"),
                contract_renew_start=record.get("contract_renew_start"),
                contract_start=record.get("contract_start"),
                contract_end=record.get("contract_end"),
                contract_type=record.get("contract_type"),
                contract_sign_count=to_number(record.get("contract_sign_count"), as_int=True),
                education=record.get("education"),
                school=record.get("school"),
                major=record.get("major"),
                salary=salary,
                social_security_no=record.get("social_security_no"),
                social_security_location=record.get("social_security_location"),
                bank_name=record.get("bank_name"),
                bank_account=record.get("bank_account"),
                work_city=record.get("work_city"),
                political_status=record.get("political_status"),
                recruit_channel=record.get("recruit_channel"),
                assessment_type=record.get("assessment_type"),
            )
            db.add(employee)
            imported += 1

        for record in active_rows:
            # 有转正日期记为「在职」，否则「试用期」
            status = STATUS_EMPLOYED if record.get("regularize_date") else STATUS_PROBATION
            add_employee(record, status)
        for record in resigned_rows:
            add_employee(record, STATUS_RESIGNED)

        db.commit()

        n_prob = db.query(Employee).filter_by(status=STATUS_PROBATION).count()
        n_emp = db.query(Employee).filter_by(status=STATUS_EMPLOYED).count()
        n_res = db.query(Employee).filter_by(status=STATUS_RESIGNED).count()
        n_org = db.query(OrgNode).count()
        print("-" * 50)
        print(f"导入完成：共 {imported} 人")
        print(f"  试用期 {n_prob} 人 / 在职 {n_emp} 人 / 离职 {n_res} 人")
        print(f"  组织树节点：{n_org} 个（含根节点）")
        if skipped_dup:
            print(f"  跳过的重复工号：{skipped_dup} 条")
        if skipped_no_empno:
            print(f"  跳过的无工号行：{skipped_no_empno} 条")
        print("提示：这是测试数据。还原空库 = 关闭系统后删除 data/hr.db。")


if __name__ == "__main__":
    main()
