"""VS Code 联合调试使用的 Python 开发入口。"""

# ruff: noqa: T100

import sys

import debugpy


def run_debug_agent() -> None:
    # 1. 只监听本机。桌面端保留原有 stdin/stdout 管道收发业务消息。
    host, port = "127.0.0.1", 5678
    debugpy.listen((host, port))

    # 2. 监听成功后通知 VS Code 自动附加。就绪消息写入 stderr，避免混入协议。
    print(f"Python Agent debugpy listening on {host}:{port}", file=sys.stderr, flush=True)
    debugpy.wait_for_client()

    # 3. 调试器已设置断点，进入普通 Agent 的启动流程。
    from desktop_agent.__main__ import main

    main()


if __name__ == "__main__":
    run_debug_agent()
