# 本地开发、联合调试与测试

## 启动开发版

需要 Node.js 22.12 或更高版本、npm、uv 和 Python 3.13。开发本机 C++ MCP 工具还需要 CMake、Visual Studio 2022 的 C++ 桌面开发工作负载和 Windows SDK。 [原生构建要求](../native/mcp-server/README.md)

在仓库根目录安装依赖。`agent:sync` 按 `python/uv.lock` 创建 `python/.venv`。缺少对应解释器时，可先执行 `uv python install 3.13`。

```powershell
npm ci
npm run agent:sync
```

要在聊天中使用本地 C++ 工具，执行 `npm run native:build`。已有预编译文件时可通过 `MCP_CPP_EXE` 指定。普通问答、内置 Skill 和文档管理可以独立运行。 [MCP 可执行文件的查找顺序](40-agent-to-mcp-server.md#c-程序从哪里启动)

### 配置模型并打开窗口

聊天生成需要可用的模型密钥。可设置 `DEEPSEEK_API_KEY`，也可用默认模板创建本地配置并填写 `deepseekApiKey`。项目已忽略本地配置文件。

```powershell
if (-not (Test-Path -LiteralPath config/app.config.local.json)) {
  Copy-Item -LiteralPath config/app.config.default.json -Destination config/app.config.local.json
}
```

填好密钥后，从同一个终端启动窗口。其他运行选项见 [配置项](80-deployment.md#客户端配置)。

```powershell
npm run dev
```

开发页默认监听 `127.0.0.1:3100`。可以先打开「知识库」确认本地文档列表可用，再发送问题。修改 Python、Skill 或环境变量后，完整退出并重启客户端，让常驻 Agent 加载修改。

## VS Code 联合调试

1. 用 VS Code 打开仓库根目录，安装 Python Debugger 扩展。运行 `npm run agent:sync` 安装项目锁定的 `debugpy`。已有开发窗口占用 3100 时，先结束那次运行。
2. 选择 **Electron 主进程 + Python Agent** 并按 F5。需要同时停在渲染进程时，选择 **Debug All**。 [launch.json](../.vscode/launch.json)
3. 打开「知识库」启动 Python。看到「调用堆栈」中的 **附加 Python Agent (debugpy)** 后，回到窗口发送问题。`debugpy` 在开发时监听 `127.0.0.1:5678`，连接后继续 Python 初始化。
4. 停在 TypeScript 的管道写入处时按 F5 继续，再切到 Python 调用堆栈。可以在 `Chat.model_validate(data)` 验证业务入口，在 `ask()`、`execute()` 查看模型和工具。 [完整断点顺序](20-agent-workflow.md#跟着断点走)

只调试 Python 工作流时，选择 **Python Agent · 调试 LangGraph 工作流测试**。它启动 `pytest`，可用本地模拟响应观察节点跳转。想验证跨进程的 JSON 消息，可运行 `test_process.py`。 [工作流测试](../python/tests/test_workflow.py) · [跨进程测试](../python/tests/test_process.py)

### 导入警告与断点排查

VS Code 需要选择 Python 可执行文件，并能在 `python/` 下解析本地模块。Windows 选择 `python/.venv/Scripts/python.exe`，macOS 和 Linux 选择 `python/.venv/bin/python`。从仓库根目录验证依赖。

```powershell
uv run --project python --locked --no-sync python -c "import sys, langgraph, langchain_deepseek, sqlite_vec, fastapi; print(sys.executable)"
```

- 命令能运行但编辑器提示找不到包时，比较上面的解释器路径和「输出 → Python Language Server」中的 `pythonPath`。若不同，用 **Python: Select Interpreter** 重新选择。
- 命令提示缺包时，运行 `npm run agent:sync` 恢复锁定依赖。
- TypeScript 断点能命中但 Python 断点没有效果时，查看「调用堆栈」是否有 debugpy 会话。若 VS Code 调试的是重启前的旧进程，停止当前会话，用联合调试配置重新启动。

## 测试与验收

| 场景                                                     | 命令                   |
| -------------------------------------------------------- | ---------------------- |
| 日常提交前的静态检查、主进程和 Python 测试               | `npm run verify`       |
| 只查 TypeScript 类型与 ESLint                            | `npm run check`        |
| 只测主进程应用服务                                       | `npm run test:main`    |
| 只查 Python lint、格式和测试                             | `npm run agent:check`  |
| 用隐藏窗口联调上传、检索、流式回复、取消、清空和会话隔离 | `npm run test:desktop` |
| 验证 C++ 工具发现和执行                                  | `npm run mcp:cpp`      |

桌面联调使用临时用户目录和本机模拟模型。独立 Electron 实验、Worker 验证和 MCP 性能基准见 [示例说明](../examples/README.md)。打包和安装验收见 [发行包](80-deployment.md#打包与安装)。

## 维护依赖

在仓库根目录用 `uv add --project python 包名` 添加运行时依赖，用 `uv add --project python --dev 包名` 添加开发依赖。共享服务和打包依赖分别放在 `service` 和 `packaging` 组。提交时同时更新清单与锁文件，并运行对应测试。 [Python 依赖清单](../python/pyproject.toml)
