# 人事管理系统

一套**本地单机运行**的人事管理系统：浏览器打开即用，数据存在本地 SQLite，
无需联网、无需安装数据库，适合中小团队的人事档案日常管理，也方便打包成 exe 分发给客户。

当前版本：v0.1.0

---

## 一、功能一览

| 模块 | 说明 |
| --- | --- |
| 数据看板（首页） | 总览卡片（总人数/在职/试用期/累计离职/近 30 天入离职）、近 12 个月入职与离职趋势图、组织人数分布、公司主体分布 |
| 员工档案 | 员工信息的增删改查；列表支持搜索、多条件筛选、排序、分页；状态流转（试用期 → 转正 / 离职），离职档案保留 |
| 组织架构 | 任意层级的组织树（公司 / 事业群 / 中心 / 部门 / 自定义层级）；可视化架构图；节点负责人（可关联员工或填文字）；人员编制与满编/缺编判定 |
| 待办提醒 | 合同到期（60 / 30 天、已过期）、转正到期（7 天内）、生日（当天 + 提前 30 天）；导航栏实时角标 |
| Excel 导入 | 两步式导入（预览 → 确认），支持 .xlsx / .xls、多工作表（在职册 + 离职册）、列名别名、字典与组织自动创建、错误/警告分级报告、模板下载 |
| 字典管理 | 公司主体、地区、岗位名称、职级四类字典的维护 |
| 批量删除 | 员工列表勾选多选，一次性删除（含组织负责人关联清理） |

---


<img width="1180" height="960" alt="IMG_20260820_172011" src="https://github.com/user-attachments/assets/d28175d2-3230-4bf8-9ca5-d78eda3706e6" />
<img width="1172" height="720" alt="IMG_20260820_172305" src="https://github.com/user-attachments/assets/3e157991-e08d-40dc-8b89-f64798751d5d" />
<img width="1192" height="1000" alt="IMG_20260820_172245" src="https://github.com/user-attachments/assets/8f2584ea-d313-4617-abf2-330239caedf6" />
<img width="1220" height="984" alt="IMG_20260820_172212" src="https://github.com/user-attachments/assets/27cd4aaf-1e4b-4b6d-938a-2fdeebd1a8b2" />
<img width="1196" height="988" alt="IMG_20260820_172147" src="https://github.com/user-attachments/assets/c26d653e-67c9-457e-be23-692dc04fde7f" />


## 二、快速开始（源码运行）

### 1. 环境要求

- Python **3.10+**（Windows / macOS / Linux 均可）
- 依赖库见 `requirements.txt`

### 2. 安装依赖

```bash
python -m venv .venv          # 可选：建虚拟环境
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

### 3. 启动

```bash
python run.py
```

启动后自动打开浏览器，访问地址：**http://127.0.0.1:5000**

- 首次启动会自动在 `data/` 目录创建空数据库 `hr.db`
- 关闭命令行窗口即停止系统
- 加参数 `python run.py --no-browser` 可禁止自动打开浏览器

---

## 三、使用要点

### 导入现有花名册

1. 「Excel 导入」页先**下载模板**，参考模板里的"填写说明"工作表；
2. 文件里所有含「工号、姓名」表头的工作表都会导入（在职册、离职册可放同一文件）；
3. 上传后先**预览**：系统列出将新增/更新/跳过/报错的行，确认后才会写入；
4. 列名兼容常见别名（如"单位名称 / 所属公司"都认作公司主体）；
5. 导入后若某些字段格式有警告（如身份证号位数不对），数据照常导入，
   打开对应员工详情页会看到黄色提示，补填即可。

### 数据备份与迁移

所有数据都在 **`data/hr.db`** 一个文件里。备份 = 拷走 `data` 文件夹；
迁移 = 把 `data` 文件夹放到新机器程序的同一位置。

### 组织架构图

- 架构图默认**隐藏整个分支都没有在职人员的节点**，勾选"显示无在职人员的节点"可看完整架构；
- 层级名称不限于公司/事业群/中心/部门，可按自己公司的架构输入任意名称。

---

## 四、项目结构

```
human_resources/
├── run.py                  # 启动入口（waitress 优先，自动回退 Flask 开发服务器）
├── requirements.txt        # 依赖清单
├── 需求文档.md              # 完整需求与设计说明
├── app/
│   ├── __init__.py         # Flask 应用工厂
│   ├── config.py           # 配置（数据目录规则，兼容打包后路径）
│   ├── extensions.py       # SQLAlchemy 引擎 / 会话 / get_db
│   ├── models.py           # 数据模型（员工、组织节点、编制、字典项）
│   ├── enums.py            # 状态、字典分类、选项枚举
│   ├── blueprints/         # 路由：看板 / 员工 / 组织 / 字典 / 导入 / 提醒
│   ├── services/           # 导入解析校验、数据质量检查
│   ├── templates/          # Jinja2 模板
│   └── static/css/         # 样式（原生 CSS，无前端框架）
├── data/                   # 运行数据（hr.db；首次启动自动创建）
└── scripts/                # 开发辅助脚本（冒烟测试等，与产品运行无关）
```

---

## 五、开发说明

### 技术栈

Flask + SQLAlchemy（直接使用，未用 Flask-SQLAlchemy）+ SQLite + 原生 HTML/CSS/JS，
Excel 读写用 openpyxl / xlrd。图表为纯 CSS 渲染，**无任何外部前端依赖**，离线可用。

### 冒烟测试

四套测试均使用独立的临时数据库（`HR_DB_PATH` 环境变量隔离），不影响正式数据：

```bash
python scripts/smoke_test.py            # 主功能（80 项）
python scripts/smoke_test_import.py     # Excel 导入（37 项）
python scripts/smoke_test_reminders.py  # 待办提醒（13 项）
python scripts/smoke_test_dashboard.py  # 数据看板（12 项）
```

### 打包 exe（PyInstaller）

1. `pip install pyinstaller`
2. 以 `run.py` 为入口打包，把 `app/`（含 templates / static）作为资源一并收集；
3. 打包产物与 `data/` 文件夹放在一起即为完整系统；
   升级 = 替换 exe 与程序文件，`data/` 数据保留。

---

## 六、常见问题

| 问题 | 处理 |
| --- | --- |
| 提示端口 5000 被占用 | 关掉占用 5000 端口的其他程序，或修改 `run.py` 里的 `PORT` |
| 浏览器没有自动打开 | 手动访问 http://127.0.0.1:5000 |
| 上传 .xls 报错 | 确认安装了 `xlrd`（requirements 已包含）；只支持 .xls / .xlsx |
| 导入时某行报错 | 预览页会列出每行的具体原因；错误行不导入，其余行正常导入 |
| 删除了 hr.db | 重启程序会自动重建空库；如有备份，把备份的 hr.db 放回 `data/` 即可 |
