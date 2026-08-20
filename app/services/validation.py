"""数据格式校验工具（Excel 导入与员工详情页共用）。

格式类问题（电话/身份证/枚举值等）一律不阻断保存与导入，
只在员工详情页以"待完善"提示的形式提醒用户修改。
"""
import re

from app.enums import (
    CONTRACT_TYPE_OPTIONS,
    EDUCATION_OPTIONS,
    GENDER_OPTIONS,
    MARITAL_OPTIONS,
)

ID_CARD_RE = re.compile(r"^\d{17}[\dXx]$")
PHONE_RE = re.compile(r"^[\d\-+ ]{5,25}$")


def employee_quality_warnings(emp) -> list[str]:
    """返回员工档案中的格式类问题清单（空则无问题）。"""
    w: list[str] = []
    if emp.id_card_no and not ID_CARD_RE.match(str(emp.id_card_no)):
        w.append("身份证号格式不正确（应为 18 位，末位可为 X）")
    if emp.phone and not PHONE_RE.match(str(emp.phone)):
        w.append("联系电话格式不正确")
    if emp.emergency_phone and not PHONE_RE.match(str(emp.emergency_phone)):
        w.append("紧急联系人电话格式不正确")
    if emp.gender and emp.gender not in GENDER_OPTIONS:
        w.append(f"性别『{emp.gender}』不在常用选项中")
    if emp.marital_status and emp.marital_status not in MARITAL_OPTIONS:
        w.append(f"婚姻状况『{emp.marital_status}』不在常用选项中")
    if emp.education and emp.education not in EDUCATION_OPTIONS:
        w.append(f"最高学历『{emp.education}』不在常用选项中")
    if emp.contract_type and emp.contract_type not in CONTRACT_TYPE_OPTIONS:
        w.append(f"合同类型『{emp.contract_type}』不在常用选项中")
    return w
