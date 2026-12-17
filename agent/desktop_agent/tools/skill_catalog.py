"""扫描受信任的 Skill 目录。知识库上传的 Markdown 不经过这里，也不能注册函数。"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from .loan_calculator import LoanTerms, calculate_loan

ACTIVATE = "activate-skill"


@dataclass(frozen=True)
class LocalTool:
    description: str
    parameters: type[BaseModel]
    handler: Callable[[dict], str]


# 添加本地实现时在这里显式注册，禁止根据 Markdown 中的字符串动态加载代码。
# 旧名称仅为已有的自定义 Skill 保留，默认 Markdown 只使用 loan-calculator。
_loan = LocalTool("按等额本息方式计算贷款月供、总利息、还款总额", LoanTerms, calculate_loan)
REGISTRY = {"loan-calculator": _loan, "calculate-loan-payment": _loan}


class Skill(BaseModel):
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    tools: list[str] = Field(default_factory=list)
    instructions: str = Field(min_length=1)


def _parse_skill(path: Path) -> Skill:
    """解析 YAML 文件头和操作说明。tools 为空时，激活只会返回正文。"""
    # 1. read_text 统一处理换行，utf-8-sig 同时兼容 Windows 编辑器写入的 BOM。
    document = path.read_text(encoding="utf-8-sig")
    if not document.startswith("---\n"):
        raise ValueError("缺少 YAML 文件头")
    header, separator, body = document[4:].partition("\n---\n")
    metadata = yaml.safe_load(header)
    if not separator or not isinstance(metadata, dict):
        raise ValueError("无效的技能文件")

    # 2. 在加载阶段发现拼写错误，防止向模型承诺不存在的函数。
    skill = Skill.model_validate({**metadata, "instructions": body.strip()})
    if any(name not in REGISTRY for name in skill.tools):
        raise ValueError("未知的本地工具")
    return skill


def load_skills(directory: Path) -> tuple[dict[str, Skill], list[str]]:
    """一个技能配置错误时，其他技能仍可正常使用。"""
    skills: dict[str, Skill] = {}
    warnings: list[str] = []
    if not directory.is_dir():
        return skills, ["未找到 Skill 目录，本轮不加载技能"]
    for file in sorted(directory.glob("*.md")):
        try:
            skill = _parse_skill(file)
            if skill.name in skills:
                raise ValueError("技能名称重复")
            skills[skill.name] = skill
        except (OSError, ValueError, yaml.YAMLError):
            warnings.append(f"跳过技能 {file.name}，请检查文件头、工具名与重复名称")
    return skills, warnings


def activation_schema(skills: dict[str, Skill]) -> dict:
    """首轮仅公布激活入口。技能说明和专属函数在命中后再提供。"""
    return {
        "name": ACTIVATE,
        "description": "用户请求匹配某个专业技能时，先激活该技能以获取操作步骤和专属工具。",
        "parameters": {
            "type": "object",
            "properties": {"name": {"type": "string", "enum": list(skills)}},
            "required": ["name"],
        },
    }
