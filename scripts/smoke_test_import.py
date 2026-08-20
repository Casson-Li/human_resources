"""Excel 导入功能专项冒烟测试（临时数据库，不碰真实数据）。

运行：python scripts/smoke_test_import.py
"""
import io
import os
import re
import shutil
import sys
from pathlib import Path

import openpyxl

_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_root))

_tmp = _root / ".smoke_tmp_import"
shutil.rmtree(_tmp, ignore_errors=True)
_tmp.mkdir(parents=True, exist_ok=True)
os.environ["HR_DB_PATH"] = str(_tmp / "hr.db")

from app import create_app  # noqa: E402

PASSED = []


def check(name: str, cond: bool):
    print(f"[{'PASS' if cond else 'FAIL'}] {name}")
    if not cond:
        raise SystemExit(f"失败：{name}")
    PASSED.append(name)


def make_xlsx(rows: list[list]) -> io.BytesIO:
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return out


HEADERS = ["工号", "姓名", "性别", "入职日期", "事业群", "中心", "部门", "岗位名称",
           "状态", "身份证号", "薪资", "最高学历"]
ROWS = [
    HEADERS,
    ["C001", "测试导入甲", "男", "2024-01-05", "导入测试事业群", "", "导入测试部门",
     "导入测试岗", "在职", "440923199005200011", "6000", ""],
    ["C002", "测试导入乙", "女", "2024-02-01", "导入测试事业群", "", "导入测试部门",
     "", "", "", "", "全日制本科"],       # 状态留空 → 试用期；学历在选项中 → 无警告
    ["C001", "重复工号行", "男", "2024-03-01", "", "", "", "", "", "", "", ""],
    ["", "无工号行", "男", "", "", "", "", "", "", "", "", ""],
    ["C003", "格式警告行", "男", "", "", "", "", "", "", "123", "", "中专"],
]

app = create_app()
app.config["TESTING"] = True
c = app.test_client()

# ---- 页面与模板 ----
r = c.get("/data/import")
check("导入页可访问", r.status_code == 200 and "下载导入模板".encode() in r.data)
r = c.get("/data/import/template")
check("模板下载", r.status_code == 200 and r.data[:2] == b"PK")

# ---- 预览 ----
buf = make_xlsx(ROWS)
r = c.post("/data/import/preview",
           data={"file": (buf, "测试花名册.xlsx")},
           content_type="multipart/form-data", follow_redirects=True)
html = r.data.decode("utf-8")
check("预览页渲染", r.status_code == 200 and "导入预览".encode() in r.data)
check("预览：新增 3 人（警告行也导入）", "确认导入 3 名员工".encode() in r.data)
check("预览：出错 2 行", "出错行（2）".encode() in r.data)
check("预览：带警告 1 行", "带格式警告的行（1）".encode() in r.data)
check("预览：自动创建字典", "导入测试岗".encode() in r.data)
check("预览：自动创建组织节点", "导入测试事业群".encode() in r.data)
m = re.search(r'name="key" value="([0-9a-f]+)"', html)
check("预览含暂存 key", m is not None)
key = m.group(1)

# ---- 确认导入 ----
r = c.post("/data/import/confirm", data={"key": key}, follow_redirects=True)
html = r.data.decode("utf-8")
check("结果页：新增 3", "新增员工：<strong>3</strong>" in html)
check("结果页：出错 2", "出错未导入：<strong>2</strong>" in html)
check("结果页：警告统计", "带格式警告导入" in html)

with app.app_context():
    from app.extensions import get_db
    from app.models import Employee, OrgNode, DictItem
    db = get_db()
    e1 = db.query(Employee).filter_by(emp_no="C001").one()
    e2 = db.query(Employee).filter_by(emp_no="C002").one()
    e3 = db.query(Employee).filter_by(emp_no="C003").one()
    check("C001 状态为在职", e1.status == "employed")
    check("C002 推导为试用期", e2.status == "probation")
    check("C003 带警告也已导入", e3.id_card_no == "123" and e3.education == "中专")
    check("组织节点已建", db.query(OrgNode).filter_by(name="导入测试部门").count() == 1)
    check("岗位字典已建", db.query(DictItem).filter_by(category="position", name="导入测试岗").count() == 1)
    check("C001 挂到部门节点", e1.org_node is not None and e1.org_node.name == "导入测试部门")
    c003_id = e3.id
    c002_id = e2.id

# ---- 详情页格式提示 ----
r = c.get(f"/employees/{c003_id}")
html = r.data.decode("utf-8")
check("警告行详情页显示待完善提示", "该档案有待完善项" in html and "身份证号格式不正确" in html and "『中专』" in html)
r = c.get(f"/employees/{c002_id}")
check("正常档案无待完善提示", "该档案有待完善项" not in r.data.decode("utf-8"))

# ---- 重复工号：默认跳过 ----
buf = make_xlsx(ROWS)
r = c.post("/data/import/preview", data={"file": (buf, "again.xlsx")},
           content_type="multipart/form-data", follow_redirects=True)
html = r.data.decode("utf-8")
check("重复上传：跳过 3 行", "将跳过的行（3）".encode() in r.data)
m = re.search(r'name="key" value="([0-9a-f]+)"', html)
r = c.post("/data/import/confirm", data={"key": m.group(1)}, follow_redirects=True)
check("重复上传：新增 0", "新增员工：<strong>0</strong>" in r.data.decode("utf-8"))

# ---- 重复工号：勾选更新 ----
ROWS2 = [HEADERS, ["C001", "测试导入甲改", "男", "2024-01-05", "", "", "", "", "在职", "", "8888"]]
buf = make_xlsx(ROWS2)
r = c.post("/data/import/preview", data={"file": (buf, "upd.xlsx"), "update_existing": "1"},
           content_type="multipart/form-data", follow_redirects=True)
html = r.data.decode("utf-8")
check("更新模式预览：更新 1 人", "确认导入 1 名员工".encode() in r.data)
m = re.search(r'name="key" value="([0-9a-f]+)"', html)
r = c.post("/data/import/confirm", data={"key": m.group(1)}, follow_redirects=True)
check("更新模式结果：更新 1", "更新员工：<strong>1</strong>" in r.data.decode("utf-8"))
with app.app_context():
    from app.extensions import get_db
    from app.models import Employee
    db = get_db()
    e = db.query(Employee).filter_by(emp_no="C001").one()
    check("C001 已被更新", e.name == "测试导入甲改" and e.salary == 8888)

# ---- 多工作表：在职册 + 离职册 ----
wb = openpyxl.Workbook()
ws1 = wb.active
ws1.title = "在职员工花名册"
ws1.append(["工号", "姓名", "入职日期", "转正日期"])
ws1.append(["D001", "在职册员工", "2024-01-01", "2024-04-01"])
ws2 = wb.create_sheet("离职员工花名册")
ws2.append(["工号", "姓名", "入职日期", "离职日期", "离职原因"])
ws2.append(["D002", "离职册员工", "2023-01-01", "2024-05-31", "个人原因"])
ws2.append(["D003", "离职无日期", "2023-02-01", "", ""])
buf = io.BytesIO()
wb.save(buf)
buf.seek(0)
r = c.post("/data/import/preview", data={"file": (buf, "两册.xlsx")},
           content_type="multipart/form-data", follow_redirects=True)
html = r.data.decode("utf-8")
check("两册预览：新增 3 人", "确认导入 3 名员工".encode() in r.data)
check("两册预览：离职无日期为警告", "未填离职日期".encode() in r.data)
m = re.search(r'name="key" value="([0-9a-f]+)"', html)
r = c.post("/data/import/confirm", data={"key": m.group(1)}, follow_redirects=True)
check("两册确认导入成功", "新增员工：<strong>3</strong>" in r.data.decode("utf-8"))
with app.app_context():
    from app.extensions import get_db
    from app.models import Employee
    db = get_db()
    d1 = db.query(Employee).filter_by(emp_no="D001").one()
    d2 = db.query(Employee).filter_by(emp_no="D002").one()
    d3 = db.query(Employee).filter_by(emp_no="D003").one()
    check("在职册员工状态在职", d1.status == "employed")
    check("离职册员工状态离职", d2.status == "resigned" and d2.leave_reason == "个人原因")
    check("离职册无日期默认离职", d3.status == "resigned" and d3.leave_date is None)

# ---- 表头别名兼容（单位名称→公司主体 等） ----
buf = make_xlsx([
    ["工号", "姓名", "单位名称", "岗位", "所属部门"],
    ["E001", "别名测试", "别名公司", "别名岗", "别名部门"],
])
r = c.post("/data/import/preview", data={"file": (buf, "别名.xlsx")},
           content_type="multipart/form-data", follow_redirects=True)
html = r.data.decode("utf-8")
check("别名列识别为公司主体并自动创建", "别名公司".encode() in r.data)
m = re.search(r'name="key" value="([0-9a-f]+)"', html)
r = c.post("/data/import/confirm", data={"key": m.group(1)}, follow_redirects=True)
with app.app_context():
    from app.extensions import get_db
    from app.models import Employee
    db = get_db()
    e = db.query(Employee).filter_by(emp_no="E001").one()
    check("别名列映射到公司主体", e.company is not None and e.company.name == "别名公司")
    check("别名列映射到岗位名称", e.position is not None and e.position.name == "别名岗")
    check("别名列映射到部门", e.org_node is not None and e.org_node.name == "别名部门")

# ---- 取消与过期 key ----
buf = make_xlsx(ROWS2)
r = c.post("/data/import/preview", data={"file": (buf, "x.xlsx")},
           content_type="multipart/form-data", follow_redirects=True)
m = re.search(r'name="key" value="([0-9a-f]+)"', r.data.decode("utf-8"))
r = c.post("/data/import/cancel", data={"key": m.group(1)}, follow_redirects=True)
check("取消导入", "已取消".encode() in r.data)
r = c.post("/data/import/confirm", data={"key": m.group(1)}, follow_redirects=True)
check("过期 key 被拒绝", "已过期".encode() in r.data)

print(f"\n导入功能冒烟测试全部通过：{len(PASSED)} 项")

from app.extensions import engine  # noqa: E402

engine.dispose()
shutil.rmtree(_tmp, ignore_errors=True)
