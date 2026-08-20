import os, shutil, sys
from pathlib import Path
_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_root))
_tmp = _root / ".dbg_tmp"
shutil.rmtree(_tmp, ignore_errors=True)
_tmp.mkdir(parents=True, exist_ok=True)
os.environ["HR_DB_PATH"] = str(_tmp / "hr.db")
from app import create_app
app = create_app()
app.config["TESTING"] = True
c = app.test_client()
c.post("/org/nodes/add", data={"name": "根公司", "node_type": "company"})
c.post("/org/nodes/add", data={"parent_id": "1", "name": "事业群", "node_type": "business_group"})
c.post("/org/nodes/add", data={"parent_id": "2", "name": "有人部门", "node_type": "department"})
c.post("/org/nodes/add", data={"parent_id": "2", "name": "空壳部门", "node_type": "department"})
c.post("/employees/new", data={"emp_no": "A001", "name": "张三", "org_node": "3", "hire_date": "2024-01-01"})
data = c.get("/org/").data.decode("utf-8")
needle = "空壳部门"
idx = 0
n = 0
while True:
    i = data.find(needle, idx)
    if i < 0:
        break
    n += 1
    print(f"--- 出现 {n} @{i} ---")
    print(data[max(0, i-120):i+60].replace("\n", " "))
    idx = i + 1
print("total:", n)
from app.extensions import engine
engine.dispose()
shutil.rmtree(_tmp, ignore_errors=True)
