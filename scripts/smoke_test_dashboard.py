"""数据看板专项冒烟测试（临时数据库）。

运行：python scripts/smoke_test_dashboard.py
"""
import os
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_root))

_tmp = _root / ".smoke_tmp_dash"
shutil.rmtree(_tmp, ignore_errors=True)
_tmp.mkdir(parents=True, exist_ok=True)
os.environ["HR_DB_PATH"] = str(_tmp / "hr.db")

from app import create_app  # noqa: E402
from app.enums import STATUS_EMPLOYED, STATUS_PROBATION, STATUS_RESIGNED  # noqa: E402

PASSED = []


def check(name: str, cond: bool):
    print(f"[{'PASS' if cond else 'FAIL'}] {name}")
    if not cond:
        raise SystemExit(f"失败：{name}")
    PASSED.append(name)


app = create_app()
app.config["TESTING"] = True
today = date.today()

with app.app_context():
    from app.extensions import get_db
    from app.models import DictItem, Employee, OrgNode
    db = get_db()
    comp_a = DictItem(category="company", name="甲公司")
    comp_b = DictItem(category="company", name="乙公司")
    db.add_all([comp_a, comp_b])
    db.flush()
    root = OrgNode(name="集团", node_type="company", parent_id=None)
    db.add(root)
    db.flush()
    bg_a = OrgNode(name="事业群A", node_type="business_group", parent_id=root.id)
    bg_b = OrgNode(name="事业群B", node_type="business_group", parent_id=root.id)
    db.add_all([bg_a, bg_b])
    db.flush()
    db.add_all([
        Employee(emp_no="D001", name="近期入职甲", status=STATUS_EMPLOYED,
                 hire_date=today - timedelta(days=5), org_node_id=bg_a.id,
                 company_id=comp_a.id),
        Employee(emp_no="D002", name="近期入职乙", status=STATUS_PROBATION,
                 hire_date=today - timedelta(days=5), org_node_id=bg_b.id,
                 company_id=comp_a.id),
        Employee(emp_no="D003", name="近期离职", status=STATUS_RESIGNED,
                 hire_date=today - timedelta(days=90),
                 leave_date=today - timedelta(days=3), org_node_id=bg_a.id,
                 company_id=comp_b.id),
        Employee(emp_no="D004", name="老员工", status=STATUS_EMPLOYED,
                 hire_date=today - timedelta(days=400), org_node_id=bg_b.id,
                 company_id=comp_b.id),
    ])
    db.commit()

c = app.test_client()

r = c.get("/")
html = r.data.decode("utf-8")
check("看板页可访问", r.status_code == 200 and "数据看板".encode() in r.data)
check("总览：员工总数", '<div class="num">4</div>' in html)
check("总览：在职人数", '<div class="num">2</div>' in html)
check("总览：试用期人数", '<div class="num">1</div>' in html)
check("总览：累计离职", '<div class="num" style="color:var(--muted)">1</div>' in html)
check("近30天入职 2 人", "近 30 天入职" in html and '<div class="num" style="color:#16a34a">2</div>' in html)
check("近30天离职 1 人", "近 30 天离职" in html and '<div class="num" style="color:var(--danger)">1</div>' in html)
check("趋势含当月入职数", "入职 2 人".encode() in r.data)
check("趋势含当月离职数", "离职 1 人".encode() in r.data)
check("组织分布显示事业群", "事业群A".encode() in r.data and "事业群B".encode() in r.data)
check("公司分布显示两家公司", "甲公司".encode() in r.data and "乙公司".encode() in r.data)
check("导航含看板入口", '数据看板'.encode() in c.get("/employees/").data)

print(f"\n数据看板冒烟测试全部通过：{len(PASSED)} 项")

from app.extensions import engine  # noqa: E402

engine.dispose()
shutil.rmtree(_tmp, ignore_errors=True)
