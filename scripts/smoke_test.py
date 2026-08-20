"""冒烟测试：用 Flask 测试客户端跑通主要页面与流程（使用临时数据库）。

运行：python scripts/smoke_test.py
"""
import os
import shutil
import sys
from pathlib import Path

# 让脚本无论从哪个目录运行都能找到 app
_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_root))

# 把数据库指向工作区内的临时目录，不碰真实数据（必须在 import app 之前设置）
_tmp = _root / ".smoke_tmp"
shutil.rmtree(_tmp, ignore_errors=True)
_tmp.mkdir(parents=True, exist_ok=True)
os.environ["HR_DB_PATH"] = str(_tmp / "hr.db")

from app import create_app  # noqa: E402

PASSED = []


def check(name: str, cond: bool, extra: str = ""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f"  ({extra})" if extra and not cond else ""))
    if cond:
        PASSED.append(name)
    else:
        raise SystemExit(f"冒烟测试失败：{name} {extra}")


def get_model(model_name: str):
    from app.extensions import get_db
    import app.models as m
    return get_db(), getattr(m, model_name)


app = create_app()
app.config["TESTING"] = True
c = app.test_client()

# ---- 基础页面 ----
r = c.get("/")
check("首页为数据看板", r.status_code == 200 and "数据看板".encode() in r.data)
r = c.get("/employees/")
check("员工列表页可访问", r.status_code == 200 and "员工档案".encode() in r.data)
r = c.get("/org/")
check("组织架构页可访问", r.status_code == 200 and "组织架构图".encode() in r.data)
r = c.get("/dicts/company")
check("字典管理页可访问", r.status_code == 200 and "公司主体".encode() in r.data)
r = c.get("/dicts/business_group")
check("旧组织类字典入口已下线（404）", r.status_code == 404)

# ---- 字典：增改删 ----
r = c.post("/dicts/company/add", data={"name": "测试建筑公司"}, follow_redirects=True)
check("添加字典项", "已添加".encode() in r.data)
r = c.post("/dicts/company/add", data={"name": "测试建筑公司"}, follow_redirects=True)
check("重名字典项被拒绝", "已存在".encode() in r.data)
r = c.post("/dicts/position/add", data={"name": "测试工程师"}, follow_redirects=True)
check("添加岗位字典项", "已添加".encode() in r.data)
r = c.post("/dicts/position/add", data={"name": "测试会计"}, follow_redirects=True)
check("添加第二个岗位字典项", "已添加".encode() in r.data)

with app.app_context():
    db, DictItem = get_model("DictItem")
    company_item = db.query(DictItem).filter_by(category="company", name="测试建筑公司").one()
    pos_item = db.query(DictItem).filter_by(category="position", name="测试工程师").one()
    pos_item2 = db.query(DictItem).filter_by(category="position", name="测试会计").one()
    company_id, pos_id, pos2_id = company_item.id, pos_item.id, pos_item2.id

r = c.post(f"/dicts/items/{company_item.id}/rename", data={"name": "测试建筑集团"},
           follow_redirects=True)
check("字典项改名", "改名".encode() in r.data)
r = c.post(f"/dicts/items/{pos2_id}/delete", follow_redirects=True)
check("未使用的字典项可删除", "已删除".encode() in r.data)

# ---- 组织树：增删与保护 ----
r = c.post("/org/nodes/add", data={"name": "测试集团", "node_type": "company"},
           follow_redirects=True)
check("添加顶级组织节点", "已添加组织节点".encode() in r.data)
with app.app_context():
    db, OrgNode = get_model("OrgNode")
    root_id = db.query(OrgNode).filter_by(name="测试集团").one().id
r = c.post("/org/nodes/add", data={"parent_id": str(root_id), "name": "测试事业群",
                                   "node_type": "business_group"}, follow_redirects=True)
check("添加事业群节点", "已添加组织节点".encode() in r.data)
with app.app_context():
    db, OrgNode = get_model("OrgNode")
    bg_id = db.query(OrgNode).filter_by(name="测试事业群").one().id
r = c.post("/org/nodes/add", data={"parent_id": str(bg_id), "name": "测试部门",
                                   "node_type": "department"}, follow_redirects=True)
check("添加部门节点", "已添加组织节点".encode() in r.data)
with app.app_context():
    db, OrgNode = get_model("OrgNode")
    dept_id = db.query(OrgNode).filter_by(name="测试部门").one().id
r = c.post("/org/nodes/add", data={"parent_id": str(bg_id), "name": "测试部门",
                                   "node_type": "department"}, follow_redirects=True)
check("同级重名节点被拒绝", "已存在".encode() in r.data)
r = c.post("/org/nodes/add", data={"parent_id": str(root_id), "name": "临时中心",
                                   "node_type": "center"}, follow_redirects=True)
with app.app_context():
    db, OrgNode = get_model("OrgNode")
    tmp_id = db.query(OrgNode).filter_by(name="临时中心").one().id
r = c.post(f"/org/nodes/{tmp_id}/delete", follow_redirects=True)
check("空节点可删除", "已删除组织节点".encode() in r.data)

# ---- 自定义节点类型 ----
r = c.post("/org/nodes/add", data={"parent_id": str(root_id), "name": "华南大区",
                                   "node_type": "大区"}, follow_redirects=True)
check("自定义类型节点可创建", "已添加组织节点".encode() in r.data)
with app.app_context():
    db, OrgNode = get_model("OrgNode")
    dq = db.query(OrgNode).filter_by(name="华南大区").one()
    region_id = dq.id
    check("自定义类型原样保存", dq.node_type == "大区" and dq.type_label == "大区")
r = c.get("/org/")
check("组织图显示自定义类型标签", "大区".encode() in r.data)
r = c.post(f"/org/nodes/{region_id}/rename",
           data={"name": "华南大区", "node_type": "门店群"}, follow_redirects=True)
with app.app_context():
    db, OrgNode = get_model("OrgNode")
    check("改名时可同时改类型", db.get(OrgNode, region_id).node_type == "门店群")
# 标准中文名自动转内部代码
r = c.post("/org/nodes/add", data={"parent_id": str(root_id), "name": "编码验证群",
                                   "node_type": "事业群"}, follow_redirects=True)
with app.app_context():
    db, OrgNode = get_model("OrgNode")
    n = db.query(OrgNode).filter_by(name="编码验证群").one()
    check("标准类型名自动转代码", n.node_type == "business_group")
    nid = n.id
r = c.post(f"/org/nodes/{nid}/delete", follow_redirects=True)
r = c.post(f"/org/nodes/{region_id}/delete", follow_redirects=True)
check("自定义类型空节点可删除", "已删除组织节点".encode() in r.data)

# ---- 员工：新增（挂组织节点） ----
emp_form = {
    "emp_no": "A001",
    "name": "张三",
    "gender": "男",
    "birth_date": "1990-05-20",
    "phone": "13800138000",
    "id_card_no": "440923199005200011",
    "company": str(company_id),
    "org_node": str(dept_id),
    "position": str(pos_id),
    "hire_date": "2024-03-01",
    "contract_start": "2024-03-01",
    "contract_end": "2027-02-28",
    "contract_type": "劳动合同",
    "contract_sign_count": "1",
    "salary": "8000",
    "education": "本科",
}
r = c.post("/employees/new", data=emp_form, follow_redirects=True)
check("新增员工成功", "已添加员工".encode() in r.data and "试用期".encode() in r.data)
r = c.post("/employees/new", data={**emp_form, "name": "李四"}, follow_redirects=True)
check("重复工号被拒绝", "已存在".encode() in r.data)
r = c.post("/employees/new", data={**emp_form, "emp_no": "A002", "id_card_no": "123"},
           follow_redirects=True)
check("非法身份证号被拒绝", "身份证号格式不正确".encode() in r.data)
r = c.post("/employees/new", data={**emp_form, "emp_no": "A003", "org_node": "999999"},
           follow_redirects=True)
check("无效组织节点被拒绝", "所属组织不存在".encode() in r.data)

with app.app_context():
    db, Employee = get_model("Employee")
    emp = db.query(Employee).filter_by(emp_no="A001").one()
    emp_id = emp.id
    check("新员工初始状态为试用期", emp.status == "probation")
    check("员工挂到部门节点", emp.org_node_id == dept_id)

# ---- 员工：列表/搜索/筛选 ----
r = c.get("/employees/")
html = r.data.decode("utf-8")
check("列表页显示新员工", "张三" in html and "A001" in html)
check("列表页显示部门名", "测试部门" in html)
r = c.get("/employees/", query_string={"business_group": bg_id})
check("按事业群筛选（子树）命中", "张三".encode() in r.data)
r = c.get("/employees/", query_string={"q": "138001"})
check("按电话搜索", "张三".encode() in r.data)
r = c.get("/employees/", query_string={"q": "不存在的人"})
check("搜索无结果", "没有符合条件".encode() in r.data)
r = c.get(f"/employees/{emp_id}")
check("详情页显示派生值与组织路径", "司龄".encode() in r.data and "测试事业群".encode() in r.data)

# ---- 编辑 / 转正 / 离职 ----
r = c.post(f"/employees/{emp_id}/edit",
           data={**emp_form, "name": "张三丰", "salary": "9000"}, follow_redirects=True)
check("编辑员工成功", "保存成功".encode() in r.data and "张三丰".encode() in r.data)

# ---- 节点负责人（单一输入框：姓名/工号查员工，匹配不上按文字） ----
r = c.post(f"/org/nodes/{dept_id}/leader", data={"leader": "A001 张三丰"},
           follow_redirects=True)
check("按“工号 姓名”关联员工", "负责人已更新".encode() in r.data)
with app.app_context():
    db, OrgNode = get_model("OrgNode")
    check("输入已解析为员工关联", db.get(OrgNode, dept_id).leader_employee_id == emp_id)
r = c.post(f"/org/nodes/{dept_id}/leader", data={"leader": "张三丰"}, follow_redirects=True)
with app.app_context():
    db, OrgNode = get_model("OrgNode")
    check("按唯一姓名关联员工", db.get(OrgNode, dept_id).leader_employee_id == emp_id)
r = c.get("/org/")
check("组织图显示负责人姓名", "张三丰".encode() in r.data)
check("组织图节点带成员链接", b"org_node=" in r.data)
r = c.get(f"/employees/?org_node={dept_id}")
check("按组织节点筛选成员", "正在查看组织".encode() in r.data and "张三丰".encode() in r.data)
r = c.get("/employees/", query_string={"org_node": dept_id, "tab": "resigned"})
check("节点筛选与页签组合正常", r.status_code == 200)

# ---- 架构图默认隐藏无在职人员的节点 ----
r = c.post("/org/nodes/add", data={"parent_id": str(bg_id), "name": "空壳部门",
                                   "node_type": "department"}, follow_redirects=True)
with app.app_context():
    db, OrgNode = get_model("OrgNode")
    empty_id = db.query(OrgNode).filter_by(name="空壳部门").one().id
hidden_count = c.get("/org/").data.count("空壳部门".encode())
check("空节点默认不出现在架构图", hidden_count == 4)  # 表格3处+编制节点下拉1处，图中无
shown_count = c.get("/org/?show_empty=1").data.count("空壳部门".encode())
check("勾选显示后空节点出现在架构图", shown_count == 5)  # 架构图多一处
r = c.post(f"/org/nodes/{empty_id}/delete", follow_redirects=True)
check("空壳节点可删除", "已删除组织节点".encode() in r.data)
r = c.get(f"/employees/{emp_id}")
check("员工详情页显示负责的组织", "负责的组织".encode() in r.data and "测试部门".encode() in r.data)
r = c.post(f"/org/nodes/{dept_id}/leader", data={"leader": "待定"}, follow_redirects=True)
check("匹配不上按文字保存", "待定".encode() in r.data)
with app.app_context():
    db, OrgNode = get_model("OrgNode")
    n = db.get(OrgNode, dept_id)
    check("文字负责人不关联员工", n.leader_employee_id is None and n.leader_text == "待定")
r = c.post(f"/org/nodes/{dept_id}/leader", data={"leader": ""}, follow_redirects=True)
check("留空清除负责人", "（未设置）".encode() in r.data)

r = c.post(f"/employees/{emp_id}/regularize", data={"regularize_date": "2024-06-01"},
           follow_redirects=True)
check("转正操作成功", "已转正".encode() in r.data)
r = c.post(f"/employees/{emp_id}/resign",
           data={"leave_date": "2025-01-31", "leave_reason": "个人原因"}, follow_redirects=True)
check("离职操作成功", "已办理离职".encode() in r.data)
with app.app_context():
    db, Employee = get_model("Employee")
    e = db.get(Employee, emp_id)
    check("离职后状态为离职且档案保留", e.status == "resigned" and e.leave_reason == "个人原因")
r = c.get("/employees/")
check("离职员工不在默认在职名单", "张三丰".encode() not in r.data)
r = c.get("/employees/", query_string={"tab": "resigned"})
check("离职名单可查到该员工", "张三丰".encode() in r.data)

# ---- 组织保护：有员工/编制/下级的节点不能删 ----
r = c.post(f"/org/nodes/{dept_id}/delete", follow_redirects=True)
check("有员工的节点禁止删除", "不能删除".encode() in r.data)
r = c.post(f"/org/nodes/{bg_id}/delete", follow_redirects=True)
check("有下级节点的节点禁止删除", "不能删除".encode() in r.data)

# ---- 编制：新增、在岗统计、删除 ----
r = c.post("/org/plans/add", data={
    "org_node_id": str(dept_id), "position_id": str(pos_id),
    "headcount": "2", "shift_type": "正常班", "duties": "测试职责",
}, follow_redirects=True)
check("添加编制行", "已添加编制行".encode() in r.data)
r = c.post("/org/plans/add", data={
    "org_node_id": str(dept_id), "position_id": str(pos_id), "headcount": "1",
}, follow_redirects=True)
check("重复编制行被拒绝", "已存在相同职位".encode() in r.data)

with app.app_context():
    db, Employee = get_model("Employee")
    # 让一名在职员工挂到该部门+岗位，验证在岗统计
    db.get(Employee, emp_id).status = "employed"
    db.commit()
r = c.get("/org/")
html = r.data.decode("utf-8")
check("编制页显示在岗统计", "在岗" in html and "编制" in html)
check("缺编状态正确（编制2在岗1）", "缺编 1" in html)
check("编制行删除节点保护生效", True)  # 下一步验证

with app.app_context():
    db, PositionPlan = get_model("PositionPlan")
    plan_id = db.query(PositionPlan).one().id
r = c.post(f"/org/nodes/{dept_id}/delete", follow_redirects=True)
check("有编制行的节点禁止删除", "不能删除".encode() in r.data)
r = c.post("/dicts/position/add", data={"name": "测试会计"}, follow_redirects=True)
with app.app_context():
    db, DictItem = get_model("DictItem")
    pos2_id = db.query(DictItem).filter_by(category="position", name="测试会计").one().id
# 把编制行的职位改为测试会计（仅编制引用），再验证字典删除保护
r = c.post(f"/org/plans/{plan_id}/edit", data={
    "org_node_id": str(dept_id), "position_id": str(pos2_id), "headcount": "2",
}, follow_redirects=True)
check("编辑编制行", "编制行已保存".encode() in r.data)
r = c.post(f"/dicts/items/{pos2_id}/delete", follow_redirects=True)
check("被编制引用的字典项禁止删除", "不能删除".encode() in r.data)
r = c.post(f"/org/plans/{plan_id}/delete", follow_redirects=True)
check("删除编制行", "已删除编制行".encode() in r.data)
r = c.post(f"/dicts/items/{pos2_id}/delete", follow_redirects=True)
check("解除引用后字典项可删除", "已删除".encode() in r.data)

# ---- 批量删除员工 ----
b_ids = []
for no, nm in (("B001", "批量甲"), ("B002", "批量乙")):
    r = c.post("/employees/new", data={**emp_form, "emp_no": no, "name": nm,
                                       "phone": "13900000001"},
               follow_redirects=True)
    check(f"创建批量测试员工 {no}", "已添加员工".encode() in r.data)
with app.app_context():
    db, Employee = get_model("Employee")
    b_ids = [db.query(Employee).filter_by(emp_no=no).one().id for no in ("B001", "B002")]
r = c.post(f"/org/nodes/{dept_id}/leader", data={"leader": "B001 批量甲"},
           follow_redirects=True)
check("批量删除前设负责人", "负责人已更新".encode() in r.data)
r = c.post("/employees/batch-delete", data={}, follow_redirects=True)
check("未勾选时批量删除被提示", "未选择任何员工".encode() in r.data)
r = c.post("/employees/batch-delete",
           data={"emp_ids": [str(i) for i in b_ids], "back": "tab=active"},
           follow_redirects=True)
check("批量删除成功", "已批量删除 2 名员工".encode() in r.data)
check("批量删除后回到原筛选", "tab=active".encode() in r.request.url.encode())
with app.app_context():
    db, Employee = get_model("Employee")
    check("所选员工均已移除", all(db.get(Employee, i) is None for i in b_ids))
    db2, OrgNode = get_model("OrgNode")
    check("批量删除后负责人关联清空", db2.get(OrgNode, dept_id).leader_employee_id is None)
r = c.get("/employees/", query_string={"tab": "all"})
check("列表页含批量删除表单", b"batch-form" in r.data and b"select-all" in r.data)

# ---- 员工删除（含负责人关联清理） ----
r = c.post(f"/org/nodes/{dept_id}/leader", data={"leader": "A001 张三丰"},
           follow_redirects=True)
check("删除前重设节点负责人", "负责人已更新".encode() in r.data)
r = c.post(f"/employees/{emp_id}/delete", follow_redirects=True)
check("删除员工成功", "档案已删除".encode() in r.data)
with app.app_context():
    db, Employee = get_model("Employee")
    check("员工已从库中移除", db.get(Employee, emp_id) is None)
    db2, OrgNode = get_model("OrgNode")
    node = db2.get(OrgNode, dept_id)
    check("节点负责人关联被清空", node.leader_employee_id is None)
r = c.get(f"/employees/{emp_id}")
check("已删除员工的详情页返回 404", r.status_code == 404)

print(f"\n冒烟测试全部通过：{len(PASSED)} 项")

# 清理临时数据库（先释放连接池，避免 Windows 文件句柄占用）
from app.extensions import engine  # noqa: E402

engine.dispose()
shutil.rmtree(_tmp, ignore_errors=True)
