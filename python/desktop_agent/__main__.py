"""开发与打包共用的 Python 进程入口。"""

import asyncio
import os
from pathlib import Path

from desktop_agent.ipc.stdio_server import StdioServer


def main() -> None:
    # 数据目录由 Electron 明确传入，避免误把用户数据保存在安装目录。
    data_dir = Path(os.environ["AGENT_DATA_DIR"])
    asyncio.run(StdioServer(data_dir).serve())


if __name__ == "__main__":
    main()
