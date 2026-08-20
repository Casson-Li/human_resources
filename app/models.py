"""数据模型。

员工表字段为现有 Excel 两份花名册（在职/离职）字段的全量并集。
约定：
- 工号手动录入、唯一；
- 年龄、司龄、合同剩余天数等派生值不落库，实时计算；
- 公司主体、地区、岗位名称、职级四个字段引用字典表（可停用、不硬删）；
- 事业群/中心/部门归属由组织树节点（org_node）表达；
- 员工离职为状态变更，档案保留。
"""
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.enums import DICT_CATEGORIES, NODE_TYPES, STATUS_LABELS, STATUS_PROBATION
from app.extensions import Base


class OrgNode(Base):
    """组织架构节点（公司 > 事业群 > 中心 > 部门 的树形结构）。"""

    __tablename__ = "org_nodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    parent_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("org_nodes.id"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    node_type: Mapped[str] = mapped_column(String(30), nullable=False)  # 标准代码或自定义文本
    leader_employee_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("employees.id"), nullable=True
    )  # 负责人（关联员工）
    leader_text: Mapped[str | None] = mapped_column(String(50), nullable=True)  # 负责人文字（如"待定"）
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    parent = relationship("OrgNode", remote_side=[id])
    leader = relationship("Employee", foreign_keys=[leader_employee_id])

    @property
    def leader_display(self) -> str | None:
        """负责人显示名：优先关联员工（带岗位），其次文字。"""
        if self.leader is not None:
            if self.leader.position is not None:
                return f"{self.leader.name}（{self.leader.position.name}）"
            return self.leader.name
        return self.leader_text or None

    @property
    def type_label(self) -> str:
        return NODE_TYPES.get(self.node_type, self.node_type)

    def ancestor_of_type(self, node_type: str) -> "OrgNode | None":
        """向上查找指定类型的祖先节点（含自身）。"""
        node: OrgNode | None = self
        while node is not None:
            if node.node_type == node_type:
                return node
            node = node.parent
        return None

    def path_label(self, include_root: bool = False) -> str:
        """从根到自身的名称路径，如「事业群 / 中心 / 部门」。"""
        names: list[str] = []
        node: OrgNode | None = self
        while node is not None:
            if include_root or node.parent_id is not None:
                names.append(node.name)
            node = node.parent
        return " / ".join(reversed(names))


class PositionPlan(Base):
    """职位及人员编制（一行 = 某组织节点下的一个职位编制）。"""

    __tablename__ = "position_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_node_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("org_nodes.id"), nullable=False, index=True
    )
    job_grade_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dict_items.id"))  # 职级
    position_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dict_items.id"))  # 职位
    headcount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 编制人数
    duties: Mapped[str | None] = mapped_column(String(500))  # 简要职责
    shift_type: Mapped[str | None] = mapped_column(String(20))  # 排班（内置枚举）
    notes: Mapped[str | None] = mapped_column(String(500))  # 备注（含编制变化、拟到岗时间等）
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    org_node = relationship("OrgNode", foreign_keys=[org_node_id])
    job_grade = relationship("DictItem", foreign_keys=[job_grade_id])
    position = relationship("DictItem", foreign_keys=[position_id])


class DictItem(Base):
    """字典项（公司主体、地区、事业群、中心、部门、岗位名称、职级）。"""

    __tablename__ = "dict_items"
    __table_args__ = (UniqueConstraint("category", "name", name="uq_dict_cat_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    @property
    def category_label(self) -> str:
        return DICT_CATEGORIES.get(self.category, self.category)


def _dict_fk() -> Mapped[int | None]:
    """组织任职字段 -> 字典项的可空外键。"""
    return mapped_column(Integer, ForeignKey("dict_items.id"), nullable=True)


class Employee(Base):
    """员工档案（在职/试用期/离职共用一张表）。"""

    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    # ---- 基本信息 ----
    emp_no: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)  # 工号
    name: Mapped[str] = mapped_column(String(50), nullable=False, index=True)  # 姓名
    gender: Mapped[str | None] = mapped_column(String(10))  # 性别（内置枚举）
    birth_date: Mapped[date | None] = mapped_column(Date)  # 出生日期
    ethnicity: Mapped[str | None] = mapped_column(String(50))  # 民族（自由填写）
    native_place: Mapped[str | None] = mapped_column(String(100))  # 籍贯（自由填写）
    marital_status: Mapped[str | None] = mapped_column(String(20))  # 婚姻状况（内置枚举）

    # ---- 联系与身份 ----
    phone: Mapped[str | None] = mapped_column(String(30))  # 联系电话
    id_card_no: Mapped[str | None] = mapped_column(String(18))  # 身份证号
    id_card_address: Mapped[str | None] = mapped_column(String(200))  # 身份证地址
    current_address: Mapped[str | None] = mapped_column(String(200))  # 现居详细地址
    emergency_contact: Mapped[str | None] = mapped_column(String(50))  # 紧急联系人
    emergency_relation: Mapped[str | None] = mapped_column(String(50))  # 与紧急联系人关系
    emergency_phone: Mapped[str | None] = mapped_column(String(30))  # 紧急联系人电话

    # ---- 任职信息 ----
    org_node_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("org_nodes.id"), nullable=True, index=True
    )  # 所属组织节点（一般为部门，也允许挂中心/事业群）
    company_id: Mapped[int | None] = _dict_fk()  # 公司主体
    region_id: Mapped[int | None] = _dict_fk()  # 地区
    position_id: Mapped[int | None] = _dict_fk()  # 岗位名称
    job_grade_id: Mapped[int | None] = _dict_fk()  # 职级

    org_node = relationship("OrgNode", foreign_keys=[org_node_id])
    company = relationship("DictItem", foreign_keys=[company_id])
    region = relationship("DictItem", foreign_keys=[region_id])
    position = relationship("DictItem", foreign_keys=[position_id])
    job_grade = relationship("DictItem", foreign_keys=[job_grade_id])

    # ---- 时间与合同 ----
    hire_date: Mapped[date | None] = mapped_column(Date)  # 入职日期
    regularize_date: Mapped[date | None] = mapped_column(Date)  # 转正日期
    leave_date: Mapped[date | None] = mapped_column(Date)  # 离职日期
    leave_reason: Mapped[str | None] = mapped_column(String(500))  # 离职原因
    contract_renew_start: Mapped[date | None] = mapped_column(Date)  # 续签合同起始时间
    contract_start: Mapped[date | None] = mapped_column(Date)  # 合同起始时间
    contract_end: Mapped[date | None] = mapped_column(Date)  # 合同终止时间
    contract_type: Mapped[str | None] = mapped_column(String(20))  # 合同类型（内置枚举）
    contract_sign_count: Mapped[int | None] = mapped_column(Integer)  # 合同签署次数
    status: Mapped[str] = mapped_column(
        String(16), default=STATUS_PROBATION, nullable=False, index=True
    )  # 试用期/在职/离职

    # ---- 教育与经历 ----
    education: Mapped[str | None] = mapped_column(String(30))  # 最高学历（内置枚举）
    school: Mapped[str | None] = mapped_column(String(100))  # 毕业院校（自由填写）
    major: Mapped[str | None] = mapped_column(String(100))  # 专业（自由填写）

    # ---- 薪资与账户 ----
    salary: Mapped[float | None] = mapped_column(Float)  # 薪资
    social_security_no: Mapped[str | None] = mapped_column(String(50))  # 社保电脑号
    social_security_location: Mapped[str | None] = mapped_column(String(100))  # 社保购买地
    bank_name: Mapped[str | None] = mapped_column(String(100))  # 开户银行
    bank_account: Mapped[str | None] = mapped_column(String(50))  # 银行账号

    # ---- 其他 ----
    work_city: Mapped[str | None] = mapped_column(String(50))  # 工作城市
    political_status: Mapped[str | None] = mapped_column(String(30))  # 政治面貌
    recruit_channel: Mapped[str | None] = mapped_column(String(100))  # 应聘渠道
    assessment_type: Mapped[str | None] = mapped_column(String(50))  # 考核类型

    # ---- 元数据 ----
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    # ------------------------------------------------------------------
    # 派生属性（不落库，实时计算）
    # ------------------------------------------------------------------
    @property
    def status_label(self) -> str:
        return STATUS_LABELS.get(self.status, self.status)

    def ancestor_name(self, node_type: str) -> str | None:
        """所属组织链上某类型节点的名称（如 business_group -> 事业群名）。"""
        if self.org_node is None:
            return None
        node = self.org_node.ancestor_of_type(node_type)
        return node.name if node else None

    @property
    def age(self) -> int | None:
        if not self.birth_date:
            return None
        today = date.today()
        years = today.year - self.birth_date.year
        if (today.month, today.day) < (self.birth_date.month, self.birth_date.day):
            years -= 1
        return years

    @property
    def tenure_years(self) -> float | None:
        """司龄（年，保留一位小数）。"""
        if not self.hire_date:
            return None
        days = (date.today() - self.hire_date).days
        if days < 0:
            return 0.0
        return round(days / 365.25, 1)

    @property
    def contract_remaining_days(self) -> int | None:
        if not self.contract_end:
            return None
        return (self.contract_end - date.today()).days
