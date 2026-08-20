import json

import win32com.client as w

path = r"D:\STUDY\py\pythonProject1\Human_Resources\人力资源管理系统.xls"
out = r"D:\STUDY\py\pythonProject1\Human_Resources\data\xls_export.json"

x = w.DispatchEx("Excel.Application")
x.Visible = False
x.DisplayAlerts = False

try:
    wb = x.Workbooks.Open(path, ReadOnly=True)
    result = {}
    for ws in wb.Worksheets:
        ur = ws.UsedRange
        rows = ur.Rows.Count
        cols = ur.Columns.Count
        sheet = []
        for r in range(1, rows + 1):
            row = []
            for c in range(1, cols + 1):
                row.append(str(ur.Cells(r, c).Text).replace("\n", " "))
            sheet.append(row)
        result[ws.Name] = sheet
        print(f"{ws.Name}: {rows} rows x {cols} cols")

    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False)
    print("exported:", out)
finally:
    wb.Close(False)
    x.Quit()
