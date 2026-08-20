"""内置枚举与字典分类定义。

规则（来自需求文档确认）：
- 公司主体、地区、岗位名称、职级用字典下拉（后台可维护）。
- 事业群、中心、部门升级为组织架构树（OrgNode），不再使用扁平字典。
- 性别、婚姻状况、最高学历、合同类型等小枚举用内置固定选项（本文件），不可后台修改。
- 其余字段（民族、籍贯、专业、毕业院校等）自由填写。
"""

# ---------------------------------------------------------------------------
# 字典分类（code -> 中文名），顺序即管理页面的展示顺序
# ---------------------------------------------------------------------------
DICT_CATEGORIES = {
    "company": "公司主体",
    "region": "地区",
    "position": "岗位名称",
    "job_grade": "职级",
}

# ---------------------------------------------------------------------------
# 组织架构节点类型（层级：公司 > 事业群 > 中心 > 部门）
# 注意：以下为内置常用类型；实际节点的 node_type 允许任意自定义文本
# （见 normalize_node_type），以适配不同客户的组织架构叫法。
# ---------------------------------------------------------------------------
NODE_TYPES = {
    "company": "公司",
    "business_group": "事业群",
    "center": "中心",
    "department": "部门",
}

# 新增子节点时的默认类型建议
DEFAULT_CHILD_TYPE = {
    None: "company",
    "company": "business_group",
    "business_group": "center",
    "center": "department",
    "department": "department",
}

# 节点类型输入建议（前四个为内置标准类型，其余为常见叫法，也可输入任意文字）
NODE_TYPE_SUGGESTIONS = [
    "公司", "事业群", "中心", "部门",
    "集团", "子公司", "事业部", "大区", "门店", "项目组", "工厂", "班组",
]

_LABEL_TO_CODE = {label: code for code, label in NODE_TYPES.items()}


def normalize_node_type(value: str) -> str:
    """把用户输入的类型规范化：标准中文名转内部代码，其余原样保留。"""
    v = (value or "").strip()
    return _LABEL_TO_CODE.get(v, v)


def node_type_default_child_label(parent_type: str | None) -> str:
    """根据父节点类型给出子节点类型的默认建议（中文）。"""
    code = DEFAULT_CHILD_TYPE.get(parent_type)
    if code is None:
        code = "department" if parent_type else "company"
    return NODE_TYPES.get(code, "部门")

# ---------------------------------------------------------------------------
# 排班（编制表用）
# ---------------------------------------------------------------------------
SHIFT_OPTIONS = ["正常班", "三班倒", "二班倒", "无排班"]

# ---------------------------------------------------------------------------
# 内置固定枚举
# ---------------------------------------------------------------------------
GENDER_OPTIONS = ["男", "女"]

MARITAL_OPTIONS = ["未婚", "已婚未育", "已婚已育", "离婚", "丧偶"]

EDUCATION_OPTIONS = [
    "大专以下",
    "大专",
    "非全日制本科",
    "全日制本科",
    "本科",
    "硕士",
    "博士",
    "其他",
]

CONTRACT_TYPE_OPTIONS = ["劳动合同", "劳务合同", "实习协议", "其他"]

# ---------------------------------------------------------------------------
# 员工状态
# ---------------------------------------------------------------------------
STATUS_PROBATION = "probation"  # 试用期
STATUS_EMPLOYED = "employed"    # 在职
STATUS_RESIGNED = "resigned"    # 离职

STATUS_LABELS = {
    STATUS_PROBATION: "试用期",
    STATUS_EMPLOYED: "在职",
    STATUS_RESIGNED: "离职",
}

# 列表页默认显示的状态（在职名单）
ACTIVE_STATUSES = (STATUS_PROBATION, STATUS_EMPLOYED)

# 员工状态字段允许的值（仅用于校验，页面上不提供手动修改状态的入口）
ALL_STATUSES = tuple(STATUS_LABELS.keys())
