"""贷款 Skill 的本地函数。与模型共享同一份入参定义，避免校验与 schema 漂移。"""

import json
import math

from pydantic import BaseModel, ConfigDict, Field


class LoanTerms(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False, extra="forbid")

    principal: float = Field(gt=0, description="贷款本金（元）")
    annualRate: float = Field(ge=0, description="年利率（百分比，如 3.25 表示 3.25%）")
    years: float = Field(gt=0, description="贷款年限（年）")


def calculate_loan(args: dict) -> str:
    """按等额本息计算月供。先用未舍入的月供计算总额，最后统一保留两位小数。"""
    # 1. 检查三个必填参数，将百分比年利率和期限换算成月度单位。
    terms = LoanTerms.model_validate(args)
    rate = terms.annualRate / 1200
    months = terms.years * 12

    # 2. 零利率均摊本金。非零时用等价公式 1 - (1+r)^(-n)，降低小利率下的精度损失。
    if rate == 0:
        return f"无息贷款，每月需还 {terms.principal / months:.2f} 元"
    monthly = terms.principal * rate / -math.expm1(-months * math.log1p(rate))
    total = monthly * months

    # 3. 返回与原有界面一致的中文 JSON，拒绝输出无效的 Infinity 或 NaN。
    amounts = {"月供": monthly, "还款总额": total, "总利息": total - terms.principal}
    return json.dumps(
        {key: round(value, 2) for key, value in amounts.items()},
        ensure_ascii=False,
        allow_nan=False,
        indent=2,
    )
