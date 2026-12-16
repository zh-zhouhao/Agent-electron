# Electron Learning · 本地 Agent

这个工程用一个可运行的桌面聊天应用演示 Agent 开发。Electron 和 TypeScript 负责窗口、会话、任务与停止按钮，Python 用 LangGraph 编排多轮工作流，通过 LangChain 调用 DeepSeek。C++ 提供本机 MCP 工具。

**建议先试一次知识库问答，再沿调用链读代码。** 点击「知识库」即可上传 Markdown。默认使用本地 SQLite 和 sqlite-vec，配置地址后可接入共享知识库服务。管理本地文档无需模型密钥，生成回答需要可用的模型服务。

## 在 Windows 开发环境启动

准备 Node.js 22.12 以上版本、npm、uv，构建本地 C++ 工具还需要 CMake 和 Visual Studio 2022 的 C++ 工作负载。在仓库根目录执行以下命令。

```powershell
npm ci
npm run agent:sync
npm run native:build
npm run dev
```

- `agent:sync` 使用 `python/uv.lock` 创建 Python 3.13 虚拟环境。无 C++ 环境时可以暂时跳过 `native:build`，本地 Skill 和文档管理仍可运行。
- 开发版使用 `config/app.config.local.json` 的 `deepseekApiKey` 或环境变量 `DEEPSEEK_API_KEY`。已有配置可以继续使用。默认模型为 `deepseek-flash`，可用 `DEEPSEEK_MODEL` 覆盖。参见 [DeepSeek 接口文档](https://api-docs.deepseek.com/)。
- 内置 Skill 随应用发布。可点击「房贷示例」再发送，展开「执行过程」观察技能激活和函数计算。
- 本地保存文档时，**命中的片段仍会随问题发送给模型**。连接企业服务后，文档和查询也会发送到配置的知识服务。

## 先跑这几个例子

| 操作                                                                              | 观察结果                                                |
| --------------------------------------------------------------------------------- | ------------------------------------------------------- |
| 上传 [访客手册](docs/sample-visitor-guide.md)，提问“青松馆访客需要提前几天预约？” | 执行过程显示文件名，模型可引用手册中的 17 天            |
| 发送“请调用 calculator 计算 6 × 7”                                                | 本地 MCP 可用时，查看是否执行了 calculator 并返回 42    |
| 点击「房贷示例」并发送                                                            | 查看 activate-skill、loan-calculator 和反思步骤         |
| 提问“请整理会议纪要，会议决定周五发布，负责人小陈”                                | meeting-summary 是纯 Markdown Skill，激活后没有专属函数 |
| 生成期间点击「停止」                                                              | 保留已显示的文字，该轮不加入会话历史                    |

模型会自行决定是否请求工具。可执行 `npm run agent:test` 查看用固定模型响应复现的分支。

## 从哪里开始读

```text
electron-app/
├── src/                       Electron 客户端
│   ├── main/                  启动装配、IPC、业务用例和基础设施
│   ├── preload/               窗口可调用的 API
│   ├── renderer/              聊天与知识库界面
│   └── shared/                IPC 通道、接口和跨进程数据类型
├── python/                    同一个 uv 项目
│   ├── desktop_agent/         本地 Agent、工作流、模型与工具
│   ├── knowledge_core/        共享文档处理、SQLite 向量索引
│   ├── knowledge_service/     可独立部署的 FastAPI 知识服务
│   ├── skills/                随客户端分发的 Markdown 技能
│   └── tests/                 Python 单元测试与进程联调
├── native/mcp-server/         C++ MCP 服务和传输基准
├── config/                    配置模板与本地覆盖
├── scripts/                   构建、桌面测试与发布验证
├── tests/main/                桌面应用服务和文件读写测试
├── examples/                  Electron 线程实验与 MCP 联调示例
└── docs/                      开发、调用链与部署手册
```

跟踪一次提问，建议先看 [页面发送](src/renderer/src/features/chat/chat-controller.ts)，再看 [聊天 IPC](src/main/interfaces/ipc/chat-handlers.ts) 和 [ChatService.send](src/main/application/chat/chat-service.ts)。前者把分片送回窗口，后者控制任务、读取历史、调用 Agent 并保存结果。进入 Python 后继续读 [请求分发](python/desktop_agent/ipc/stdio_server.py)、[LangGraph 路由](python/desktop_agent/workflow/graph.py) 和 [节点实现](python/desktop_agent/workflow/nodes.py)。

| 目的                                 | 入口                                                          |
| ------------------------------------ | ------------------------------------------------------------- |
| 看模块边界和目录分工                 | [工程结构与协作](docs/project-structure.md)                   |
| 从点击发送跟到 LangGraph             | [Agent 架构与图节点](docs/agent-workflow.md)                  |
| 了解模型如何激活 Skill 和调度工具    | [工具与 Skill 时序图、调用树](docs/agent-tools-and-skills.md) |
| 跟踪 Python 如何调用 C++             | [MCP 协议与调用链](docs/agent-to-mcp-server.md)               |
| 理解 Markdown 分块、向量库、共享缓存 | [知识库与服务协议](docs/knowledge-and-services.md)            |
| 开发、配置、测试、安装与故障排查     | [部署手册](docs/deployment.md)                                |
| 运行 Worker 实验，比较主进程与子线程 | [Electron 独立示例](examples/electron/README.md)              |
| 独立运行 TS/C++ 对比实验             | [MCP 联调示例](examples/README.md)                            |

## 验证和交付

```powershell
npm run verify
npm run test:desktop
npm run package:win
```

`verify` 检查代码和类型，运行主进程与 Python 测试。`test:desktop` 启动隐藏的 Electron 窗口，用临时目录和本机模拟模型完成离线联调。`package:win` 生成 Windows x64 安装包，并在解包目录中联合验证 Python、向量库和 C++。
