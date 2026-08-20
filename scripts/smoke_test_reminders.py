"""待办提醒专项冒烟测试（临时数据库）。

运行：python scripts/smoke_test_reminders.py
"""
import os
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_root))

_tmp = _root / ".smoke_tmp_rem"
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
    from app.models import Employee
    db = get_db()
    db.add_all([
        Employee(emp_no="R001", name="合同将到期", status=STATUS_EMPLOYED,
                 contract_end=today + timedelta(days=20)),
        Employee(emp_no="R002", name="合同已过期", status=STATUS_EMPLOYED,
                 contract_end=today - timedelta(days=10)),
        Employee(emp_no="R003", name="合同六十天内", status=STATUS_EMPLOYED,
                 contract_end=today + timedelta(days=45)),
        Employee(emp_no="R004", name="待转正", status=STATUS_PROBATION,
                 hire_date=today - timedelta(days=80),
                 regularize_date=today + timedelta(days=3)),
        Employee(emp_no="R005", name="未填转正日期", status=STATUS_PROBATION,
                 hire_date=today - timedelta(days=30)),
        Employee(emp_no="R006", name="今日生日", status=STATUS_EMPLOYED,
                 birth_date=date(1995, today.month, today.day)),
        Employee(emp_no="R007", name="离职不计入", status=STATUS_RESIGNED,
                 contract_end=today - timedelta(days=5)),
        Employee(emp_no="R008", name="生日将至", status=STATUS_EMPLOYED,
                 birth_date=date(1993, (today + timedelta(days=15)).month,
                                 (today + timedelta(days=15)).day)),
        Employee(emp_no="R009", name="生日尚远", status=STATUS_EMPLOYED,
                 birth_date=date(1996, (today + timedelta(days=45)).month,
                                 (today + timedelta(days=45)).day)),
    ])
    db.commit()

c = app.test_client()

r = c.get("/reminders/")
html = r.data.decode("utf-8")
check("提醒页可访问", r.status_code == 200 and "待办提醒".encode() in r.data)
check("合同已过期分组", "已过期未处理" in html and "合同已过期" in html and "10 天" in html)
check("30天内到期分组", "30 天内到期" in html and "合同将到期" in html and "20 天" in html)
check("60天内到期分组", "60 天内到期" in html and "合同六十天内" in html)
check("转正提醒", "待转正" in html and "还剩 3 天" in html)
check("未填转正日期提示", "未填转正日期" in html)
check("今日生日", "今日生日" in html and "🎂" in html)
check("30天内生日提醒", "生日将至" in html and "未来 30 天内生日" in html and "15 天" in html)
check("超过30天不提醒", "生日尚远" not in html)
check("离职员工不出现", "离职不计入" not in html)
check("索引导航存在", 'href="#sec-contract"' in html and 'href="#sec-birthday"' in html)
check("栏目锚点存在", 'id="sec-contract"' in html and 'id="sec-regularize"' in html)

# 导航角标：6 条（过期1 + 30天1 + 60天1 + 转正1 + 今日生日1 + 30天内生日1）
r = c.get("/employees/")
html = r.data.decode("utf-8")
check("导航角标显示", 'class="badge-dot">6<' in html)

print(f"\n待办提醒冒烟测试全部通过：{len(PASSED)} 项")

from app.extensions import engine  # noqa: E402

engine.dispose()
shutil.rmtree(_tmp, ignore_errors=True)
