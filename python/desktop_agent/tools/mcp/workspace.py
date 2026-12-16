"""限制 C++ 文件工具可访问的目录。上传知识库与 Skill 加载使用各自独立的路径。"""

import os
from pathlib import Path

from .transports import ToolError

FILE_TOOLS = {"read-file", "write-file", "list-dir"}
MAX_FILE_BYTES = 1024 * 1024


def prepare_workspace(configured: str) -> Path | None:
    """未配置或无法创建工作目录时，关闭文件工具，计算工具仍可用。"""
    if not configured:
        return None
    try:
        workspace = Path(configured).resolve()
        workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
        return workspace
    except (OSError, ValueError):
        return None


def file_arguments(root: Path | None, name: str, args: dict) -> dict:
    """校验模型提供的路径并转为子进程工作目录下的相对路径。"""
    # 1. 首先排除无效路径，避免在检查边界前访问外部网络共享或设备。
    raw = args.get("path")
    if root is None or not isinstance(raw, str) or not raw.strip() or "\0" in raw:
        raise ToolError("请提供文件工作目录内的有效路径")
    path = Path(raw)
    if path.anchor and not path.is_relative_to(root):
        raise ToolError("禁止访问文件工作目录以外的路径")
    if ".." in path.parts or (os.name == "nt" and os.path.isreserved(raw)):
        raise ToolError("不支持上级目录或设备路径")

    # 2. 解析符号链接，再次校验最终位置。避免对设备、管道和硬链接执行文件操作。
    target = (root / path).resolve()
    if not target.is_relative_to(root):
        raise ToolError("禁止访问指向文件工作目录以外的链接")
    if name != "list-dir" and target.exists():
        if not target.is_file() or target.stat().st_nlink > 1:
            raise ToolError("只支持普通文件")
        if name == "read-file" and target.stat().st_size > MAX_FILE_BYTES:
            raise ToolError("读取的文件不能超过 1 MiB")

    # 3. 阻止缺少 content 的调用被 C++ 当作空字符串，意外覆盖已有文件。
    if name == "write-file":
        content = args.get("content")
        if not isinstance(content, str) or len(content.encode()) > MAX_FILE_BYTES:
            raise ToolError("请提供不超过 1 MiB 的文本内容")
    return {**args, "path": str(target.relative_to(root))}
