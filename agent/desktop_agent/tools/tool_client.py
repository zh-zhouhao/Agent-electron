"""ToolHub 内部统一客户端协议，本地 MCP、远程 MCP 和本地知识检索都实现它。"""

from typing import Protocol


class ToolClient(Protocol):
    local: bool

    async def discover(self) -> list[dict]: ...

    async def call(self, name: str, args: dict) -> str: ...

    async def close(self) -> None: ...
