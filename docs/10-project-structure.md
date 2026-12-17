# 工程架构与代码目录

Electron 管理界面、会话和任务。Python Agent 用 LangGraph 编排问答，通过 LangChain 调用 DeepSeek，并按需访问工具与知识库。C++ MCP Server 是 Python 按需启动的本地程序。`server/` 保存第一期企业知识库服务端，提供固定导入流水线、Milvus 检索与必需的 `inference-service`。

```mermaid
flowchart TD
    UI["Renderer · 界面"] -->|"window.api"| P["Preload · 受控接口"]
    P -->|"Electron IPC"| E["Electron 主进程 · 会话与任务"]
    E -->|"stdio · Agent 请求与事件"| A["Python Agent · LangGraph"]
    A -->|"模型请求与流式回复"| M["DeepSeek"]
    A --> T["ToolSession · 工具路由"]
    A --> K["KnowledgeBase · 检索与记忆"]
    T --> S["内置 Skill 与 Python 函数"]
    T -->|"stdio · JSON-RPC"| C["C++ MCP Server"]
    T -->|"HTTP POST"| R["远程 MCP"]
    T --> KT["knowledge_search 本地工具"]
    KT --> K
    K --> L[("本机 SQLite 向量库")]
    K -->|"HTTPS /v1"| H["企业知识库平台 · server/"]
```

## 代码目录

```text
electron-app/
├── src/
│   ├── renderer/                   聊天窗口与知识库界面
│   ├── preload/                    暴露 window.api
│   ├── shared/                     IPC 通道、参数与返回值类型
│   └── main/
│       ├── index.ts                应用生命周期入口
│       ├── bootstrap/              组装服务、创建窗口
│       ├── interfaces/ipc/         参数校验、调用应用层、返回结果
│       ├── application/            聊天、会话、知识库与任务管理
│       └── infrastructure/         Agent 子进程、会话文件与配置
├── python/
│   ├── desktop_agent/
│   │   ├── ipc/                     stdio 读写、命令分发
│   │   ├── workflow/                LangGraph 节点和跳转
│   │   ├── tools/                   ToolSession、Skill、MCP 客户端
│   │   └── knowledge/               知识库接入和反思记忆
│   ├── knowledge_core/              Markdown 切片、向量化与 SQLite
│   ├── knowledge_service/           可独立运行的 FastAPI 服务
│   ├── skills/                      随客户端分发的 Markdown 技能
│   └── tests/                       Python 单元与进程联调
├── server/                          第一期企业知识库服务端
│   ├── apps/platform_api/           上传、文档、任务、固定 RAG 检索
│   ├── apps/platform_worker/        解析、切片、Embedding、Milvus 入库
│   ├── services/inference_service/  Embedding 与 Reranker 推理服务
│   ├── packages/rag_core/           服务端切片、RRF 与断崖检测算法
│   ├── packages/platform_infra/     PostgreSQL、MinIO、Milvus 与推理客户端
│   ├── compose/                     Docker Compose 与环境模板
│   └── tests/                       服务端单元与集成测试
├── native/mcp-server/               C++ MCP 服务、原生传输与基准
├── config/                          客户端默认配置与本地覆盖
├── tests/main/                      TypeScript 应用层测试
├── examples/                        独立运行的 Electron 与 MCP 示例
├── scripts/                         构建、桌面联调和打包验收
└── docs/                            架构、调用链、开发与部署
```

## 按需求找入口

| 想改什么                             | 从哪里开始                                                                                                                                                                                                             |
| ------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 窗口启动和服务组装                   | [主进程入口](../src/main/index.ts) → [createServices](../src/main/bootstrap/create-services.ts)                                                                                                                        |
| 增加页面能调用的主进程功能           | [DesktopRequests](../src/shared/ipc/desktop-api.ts) 定义参数和返回值，[channels.ts](../src/shared/ipc/channels.ts) 定义通道。更新 [Preload](../src/preload/index.ts) 和对应的 [IPC 处理器](../src/main/interfaces/ipc) |
| 更改聊天任务、会话标题或历史保留规则 | [主进程应用层](../src/main/application) 的 `chat/`、`tasks/`、`sessions/`                                                                                                                                              |
| 调整模型或工作流                     | [模型适配器](../python/desktop_agent/deepseek_model.py) 负责请求与流式响应，[工作流](../python/desktop_agent/workflow) 定义节点和跳转                                                                                  |
| 增加工具或 Skill                     | [Python 工具层](../python/desktop_agent/tools)、[技能目录](../python/skills)、[C++ 工具实现](../native/mcp-server/src/tools/builtin_tools.cpp)                                                                         |
| 修改文档分块、检索或共享缓存         | [knowledge_core](../python/knowledge_core) 保存共享算法，[knowledge_service](../python/knowledge_service) 管理 HTTP 接口与工作区缓存                                                                                   |
| 修改企业知识库与固定 RAG 服务        | [platform_api](../server/apps/platform_api)、[platform_worker](../server/apps/platform_worker)、[inference_service](../server/services/inference_service)                                                              |

## 分层与协作约定

- 主进程的应用层通过 `ChatAgent`、`SessionRepository` 等接口依赖基础设施，由 `createServices()` 注入实现。IPC 处理器负责传递数据和返回事件，具体任务、会话规则放在应用层。
- Python 工作流负责执行顺序。纯计算、文档校验与切片规则放在对应模块。桌面本机知识库使用 `knowledge_core`，企业服务端使用 `server/packages/rag_core`，两边各自保持算法独立可测试。
- TypeScript 文件用小写短横线，应用服务用 `-service.ts`，IPC 处理器用 `-handlers.ts`。Python 模块用下划线。C++ 的程序入口放在 `src/apps/*_main.cpp`，具体功能放在协议、传输和工具模块。
- 修改窗口 API 时同步检查契约、Preload 和处理器。修改 Agent stdio 时同步检查 Electron 的 `AgentProcess`、Python 的 `protocol.py` 和跨进程测试。破坏兼容的协议调整需要升级版本号。
- 更新依赖时同时提交对应的清单和锁文件，提交前按修改范围运行验收。 [测试命令](70-development-and-debugging.md#测试与验收)
