<div align="center">
  <img src="./resources/icon.png" alt="Agent Desk" width="76" />
  <h1>Agent Desk</h1>
  <p><strong>基于 Electron、Python LangGraph 与 C++ MCP 的本地 Agent 桌面工作台</strong></p>
  <p>从用户提问到流式回答，完整呈现模型、工具、Skill、MCP 与 RAG 的协作过程。</p>
  <p>
    <img
      src="https://img.shields.io/badge/Electron-45-242424?style=flat-square&logo=electron&logoColor=9FEAF9"
      alt="Electron 45"
    />
    <img
      src="https://img.shields.io/badge/TypeScript-5.9-3178C6?style=flat-square&logo=typescript&logoColor=white"
      alt="TypeScript 5.9"
    />
    <img
      src="https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white"
      alt="Python 3.13"
    />
    <img
      src="https://img.shields.io/badge/LangGraph-Agent-176B52?style=flat-square"
      alt="LangGraph Agent"
    />
    <img
      src="https://img.shields.io/badge/MCP-stdio-32363A?style=flat-square"
      alt="MCP stdio"
    />
    <img
      src="https://img.shields.io/badge/RAG-Markdown-0F766E?style=flat-square"
      alt="Markdown RAG"
    />
  </p>
</div>

<p align="center">
  <img
    src="./docs/images/workspace-light.png"
    alt="Agent Desk 桌面工作台：左侧会话列表、顶部快捷示例与居中输入区"
    width="100%"
  />
</p>

<p align="center">
  <sub>现代化的 Agent 桌面工作台 · 快捷示例 · 会话管理 · 知识库 · 深浅主题</sub>
</p>

## 项目定位

Agent Desk 是一个可以直接运行、便于调试、适合继续扩展的本地 Agent 工程。它覆盖一条完整链路：用户在 Electron 窗口发送问题，主进程创建可取消任务，Python 子进程通过 LangGraph 编排工作流，LangChain 连接大模型，Skill 与工具提供确定性能力，C++ MCP Server 通过 stdio 提供本机工具，知识库则为回答补充可追溯的 Markdown 上下文。

工程同时包含客户端工作台、Agent Runtime、MCP 工具服务、知识库与共享服务、打包配置、调用链文档和端到端测试。

## 核心能力

| 模块             | 已实现能力                                                                                       |
| ---------------- | ------------------------------------------------------------------------------------------------ |
| 桌面前端         | 左侧会话列表、右侧聊天工作区、快捷示例、知识库入口、主动画、深浅主题与窄屏抽屉                   |
| 会话交互         | 新建、切换、搜索、删除、清空、草稿保留、`/clear`、Markdown 回复、答案复制与执行过程折叠          |
| 流式任务         | 分片渲染、步骤事件、停止生成、任务状态、超时控制、请求隔离与迟到事件处理                         |
| Agent 编排       | Python LangGraph 工作流，包含检索、模型决策、工具执行、反思、最终生成和轮数上限                  |
| Function Calling | 本地函数工具与 Skill 专属工具，按模型返回的工具参数执行，并按调用 ID 配对结果                    |
| Skill 系统       | Markdown 操作说明、按需激活、纯指令 Skill 与 Python 函数型 Skill，支持受信任目录扩展             |
| MCP 集成         | Python MCP Client 发现并调用 C++ MCP Server 工具，跨进程通信采用 JSON Lines over stdio           |
| 知识库与 RAG     | 页面直接上传 Markdown，自动切片、建立 SQLite 与 sqlite-vec 索引，提问时召回来源片段              |
| 服务化扩展       | 可切换本机知识库或远程知识服务，支持共享知识 API、服务端索引与远程检索                           |
| 工程质量         | TypeScript 分层、Python 包组织、统一错误边界、自动化测试、联合调试配置、原生构建与桌面安装包配置 |

一次完整请求会依次经过以下阶段：

```text
用户提问 → Electron Renderer → Preload → Main Process → Python stdio
        → LangGraph 工作流 → 模型 / Skill / MCP / RAG → 流式事件 → 会话持久化
```

## 界面展示

### Agent 对话与过程追踪

回答正文与工具执行过程分层展示。用户可以展开步骤查看 Skill 激活、工具调用和知识库来源，输入区支持自动增高与流式停止。

![Agent 回答、可展开执行过程与左侧会话列表](./docs/images/agent-conversation.png)

### 深色主题

浅色与深色主题共享同一套语义变量，切换结果保存在本机。

![Agent Desk 深色主题](./docs/images/workspace-dark.png)

## 技术架构

```mermaid
flowchart LR
    subgraph Desktop["Electron 桌面端"]
        UI["Renderer<br/>左侧会话栏 · 右侧聊天工作区"]
        Preload["Preload<br/>受控 API"]
        Main["Main Process<br/>IPC · Session · Task"]
        UI --> Preload --> Main
    end

    subgraph Runtime["Python Agent Runtime"]
        Stdio["Stdio Server<br/>JSON Lines"]
        Graph["LangGraph<br/>Agent Workflow"]
        Model["LangChain<br/>Model Adapter"]
        Tools["ToolHub<br/>Skill · Function Calling · knowledge_search"]
        Rag["Knowledge Base<br/>RAG"]
    end

    subgraph External["外部能力"]
        LLM["DeepSeek / OpenAI-compatible API"]
        MCP["C++ MCP Server<br/>stdio"]
        Store["SQLite + sqlite-vec"]
    end

    subgraph Server["企业知识库服务端 server/"]
        API["platform-api<br/>上传 · 文档 · 任务 · 固定 RAG"]
        Worker["platform-worker<br/>Markdown 解析 · 切片 · 向量化"]
        Infer["inference-service<br/>Embedding · Reranker"]
        Data["PostgreSQL · Redis · Milvus · MinIO"]
        API --> Data
        Worker --> Data
        API --> Infer
        Worker --> Infer
    end

    Main <-->|"stdin / stdout"| Stdio
    Stdio --> Graph
    Graph --> Model --> LLM
    Graph --> Tools
    Tools --> MCP
    Tools -->|"knowledge_search"| Rag
    Graph --> Rag
    Rag --> Store
    Rag -.->|"企业模式 /v1"| API
```

- **Electron 与 TypeScript** 负责桌面窗口、会话视图、IPC 安全边界、任务状态和用户交互。
- **Python、LangGraph 与 LangChain** 负责 Agent 状态机、模型调用、流式事件、工具决策和反思。
- **Skill 与 Function Calling** 负责操作说明和确定性计算，模型决定调用，程序负责执行。
- **MCP** 让 Agent 通过统一协议连接 C++ 外部工具，工具通信使用 stdio，不开放额外端口。
- **RAG** 负责 Markdown 文档切片、向量检索、来源回传，以及本机 SQLite 与企业服务端的切换。

每个模块的职责、调用内容和调试断点都可以沿文档继续深入。

## 快速开始

### 环境要求

- Node.js 22.12 或更高版本、npm 11
- uv，用于创建和维护 Python 3.13 环境
- CMake 与 Visual Studio 2022 C++ 工作负载，用于构建本地 C++ MCP Server

### 启动开发环境

在仓库根目录执行：

```powershell
npm ci
npm run agent:sync
npm run native:build
npm run dev
```

没有 C++ 编译环境时，可以暂时跳过 `npm run native:build`。本地 Skill、模型聊天和 Markdown 知识库仍可运行。

### 配置模型

开发版读取 `config/app.config.local.json` 中的 `deepseekApiKey`，也可以使用环境变量 `DEEPSEEK_API_KEY`。默认模型为 `deepseek-flash`，可通过 `DEEPSEEK_MODEL` 覆盖。模型接口兼容 OpenAI Chat Completions 协议，详细格式见 [DeepSeek 接口文档](https://api-docs.deepseek.com/)。

> [!IMPORTANT]
> 即使知识库保存在本机，命中的文档片段仍会随问题发送给模型。连接企业知识服务后，文档和检索问题也会发送到配置的服务地址。

## 体验这些场景

| 操作                                                           | 可以观察到                                                    |
| -------------------------------------------------------------- | ------------------------------------------------------------- |
| 上传 [访客手册](docs/90-sample-visitor-guide.md)，询问预约天数 | 执行过程显示召回来源，最终回答引用手册中的 17 天              |
| 发送“请调用 calculator 计算 6 × 7”                             | 本地 MCP 可用时，模型请求 `calculator`，程序执行并返回 42     |
| 点击顶部「房贷计算」并发送                                     | 观察 `activate-skill`、`loan-calculator`、函数计算和反思步骤  |
| 提问“请整理会议纪要，会议决定周五发布，负责人小陈”             | `meeting-summary` 是纯 Markdown Skill，激活后由模型按说明整理 |
| 生成期间点击停止按钮                                           | 已显示内容保留在页面，取消的请求不写入会话历史                |
| 在左侧会话栏新建、搜索、切换、清空或删除会话                   | 草稿和消息按会话隔离，删除与清空操作经过确认                  |

模型会自行决定是否需要工具。需要稳定的 `Activate → Execute → Reflect` 结果时，可以运行 `npm run agent:test` 查看固定模型响应覆盖的全部分支。

## 工程结构

```text
electron-app/
├─ src/
│  ├─ main/                 Electron 主进程、IPC、应用服务、任务与基础设施
│  ├─ preload/              contextBridge 安全 API 与类型声明
│  ├─ renderer/             Agent Desk 页面、组件、样式与交互控制器
│  └─ shared/               主进程、预加载与渲染进程共享的数据契约
├─ agent/
│  ├─ desktop_agent/        LangGraph 工作流、模型适配、Skill、工具、MCP 与 RAG
│  ├─ knowledge_core/       Markdown 切片、SQLite 向量索引与检索
│  ├─ knowledge_service/    旧版单工作区知识服务（兼容保留）
│  └─ tests/                Python 单元与集成测试
├─ server/                  企业知识库服务端
│  ├─ apps/platform_api/    上传、文档、任务、固定 RAG API
│  ├─ apps/platform_worker/ Markdown 解析、切片、向量化与入库
│  ├─ services/inference_service/ Embedding 与 Reranker 推理
│  ├─ packages/rag_core/    切片、RRF、断崖检测算法
│  ├─ packages/platform_infra/ PostgreSQL、MinIO、Milvus 与推理适配
│  ├─ compose/              Docker Compose 与环境模板
│  └─ migrations/           PostgreSQL 迁移
├─ native/mcp-server/       C++ MCP Server 与 stdio 工具实现
├─ scripts/                 原生构建、Agent 打包、安装包验证与桌面端测试
├─ docs/                    架构、调用链、调试、部署与示例文档
├─ examples/                独立 Tool、MCP 与 Electron 示例
└─ resources/               应用图标与随包发布的资源
```

更完整的目录职责见 [工程结构与分层](docs/10-project-structure.md)。

## 调试与验证

```powershell
# ESLint、TypeScript 类型检查、主进程测试和 Python 测试
npm run verify

# 构建后启动真实 Electron 桌面端集成测试
npm run test:desktop

# 单独运行 Python 静态检查与测试
npm run agent:check
```

桌面端集成测试会使用隔离的用户目录和本地 Mock 模型，覆盖知识库导入、检索、删除、流式回复、取消、会话管理、滚动布局和窄屏抽屉。

Electron 与 Python 支持联合调试。完整步骤、断点和常用命令见 [本地开发、联合调试与测试](docs/70-development-and-debugging.md)。

## 文档导航

| 文档                                                                  | 内容                                          |
| --------------------------------------------------------------------- | --------------------------------------------- |
| [阅读指南](docs/00-reading-guide.md)                                  | 推荐阅读顺序与代码入口                        |
| [工程结构与分层](docs/10-project-structure.md)                        | 主要目录、依赖方向和模块职责                  |
| [聊天请求完整链路](docs/20-agent-workflow.md)                         | 从点击发送到流式回复的时序图和代码调用树      |
| [工具调用与 Skill 激活](docs/30-agent-tools-and-skills.md)            | Function Calling、专属工具与 Skill 扩展       |
| [Agent 到 MCP 调用链路](docs/40-agent-to-mcp-server.md)               | Electron、Python、C++ 的跨进程协作            |
| [知识库与共享服务](docs/50-knowledge-and-services.md)                 | Markdown RAG、向量索引与远程知识服务          |
| [开发、调试与测试](docs/70-development-and-debugging.md)              | VS Code 联合调试、日志与测试                  |
| [打包与服务部署](docs/80-deployment.md)                               | 桌面安装包、知识服务与远程工具部署            |
| [企业知识库服务端架构设计](docs/85-server-platform-architecture.md)   | 第一期本地 Agent 与服务端固定 RAG、部署与演进 |
| [企业知识库服务端实现指南](docs/86-server-platform-implementation.md) | 服务端启动、客户端接入、接口与验证命令        |
| [访客手册示例](docs/90-sample-visitor-guide.md)                       | 用于验证 RAG 检索的 Markdown 文档             |

更多独立实验与性能基准见 [示例说明](examples/README.md)。
