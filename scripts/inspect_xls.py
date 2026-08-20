import win32com.client as w

path = r"D:\STUDY\py\pythonProject1\Human_Resources\人力资源管理系统.xls"
x = w.DispatchEx("Excel.Application")
x.Visible = False
x.DisplayAlerts = False

try:
    wb = x.Workbooks.Open(path, ReadOnly=True)
    for ws in wb.Worksheets:
        ur = ws.UsedRange
        rows = ur.Rows.Count
        cols = ur.Columns.Count
        print("=" * 80)
        print(f"SHEET: {ws.Name} | rows={rows} cols={cols}")
        for r in range(1, min(rows, 120) + 1):
            vals = []
            for c in range(1, min(cols, 30) + 1):
                v = ur.Cells(r, c).Text
                vals.append(str(v).replace("\n", "\\n"))
            if any(vals):
                print(r, "|", " || ".join(vals))
    wb.Close(False)
finally:
    x.Quit()
