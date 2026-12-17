<div align="center">
  <img src="./resources/icon.png" alt="Agent Desk" width="76" />
  <h1>Agent Desk</h1>
  <p><strong>基于 Electron、Python LangGraph、C++ MCP 与企业知识库服务端的本地 Agent 桌面工作台</strong></p>
  <p>从一次提问出发，完整呈现 Electron、本地 Agent、模型 API、Function Calling、Skill、MCP、Markdown RAG 与企业知识库服务端的协作链路。</p>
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
      src="https://img.shields.io/badge/LangGraph-LangChain-176B52?style=flat-square"
      alt="LangGraph and LangChain"
    />
    <img
      src="https://img.shields.io/badge/FastAPI-Celery-009688?style=flat-square&logo=fastapi&logoColor=white"
      alt="FastAPI and Celery"
    />
    <img
      src="https://img.shields.io/badge/Milvus-Hybrid%20Search-00A1EA?style=flat-square"
      alt="Milvus Hybrid Search"
    />
    <img
      src="https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white"
      alt="Docker Compose"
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
  <sub>Agent 工作台 · Function Calling · Skill · MCP · Markdown RAG · 企业知识库服务端 · Docker Compose</sub>
</p>

## 项目简介

Agent Desk 是一个面向学习和工程实践的本地 Agent 工程，同时具备一套可独立部署的企业知识库服务端。

当前工程分为两个相互协作的运行侧：

1. **本地客户端侧**
   - Electron 桌面工作台与 Light/Dark 主题。
   - TypeScript 主进程负责窗口、IPC、会话、任务、配置和 Agent 子进程生命周期。
   - 本地 Python Agent 使用 LangGraph 编排对话工作流，使用 LangChain 调用 OpenAI 兼容模型接口。
   - ToolHub 统一管理本地 MCP、远程 MCP、Skill、Function Calling 和知识检索工具。
   - 本地知识库使用 SQLite + sqlite-vec，支持 Markdown 文档切片、向量化和检索。

2. **企业服务端侧 `server/`**
   - `platform-api`：FastAPI 提供上传、文档版本、导入任务、固定 RAG 检索和任务进度接口。
   - `platform-worker`：Celery Worker 执行 Markdown 解析、切片、Embedding、Milvus 入库和发布状态机。
   - `inference-service`：第一期必需的统一推理服务，提供 Embedding 和 Reranker 接口。
   - 数据基础设施：PostgreSQL、Redis、Milvus、etcd、MinIO，通过 Docker Compose 部署。

第一期边界很清晰：**客户端保留唯一对话主 Agent，服务端提供固定导入流水线和固定 RAG 检索能力；工具的选择、调用循环和最终回答始终由本地 Agent 负责。**

## 核心能力

| 模块             | 已实现能力                                                                                                                          |
| ---------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| 桌面界面         | 左侧会话栏、右侧聊天工作区、快捷示例、知识库入口、深浅主题、窄屏左侧抽屉、会话搜索与二次确认                                        |
| 会话交互         | 新建、切换、搜索、清空、删除会话；草稿保留；`/clear`；答案复制；工具执行过程折叠                                                    |
| 流式任务         | 流式分片渲染、步骤事件、停止生成、取消传播、任务状态、请求隔离、超时与迟到事件处理                                                  |
| Agent 编排       | 本地 Python LangGraph：上下文准备、模型决策、工具执行、反思、最终回答和最大轮次保护                                                 |
| Function Calling | 模型返回工具调用参数，由本地 Python 执行并按照 `tool_call_id` 配对结果；支持本地函数和 Skill 专属工具                               |
| Skill 系统       | Markdown 操作说明、按需激活、纯指令 Skill、Python 函数型 Skill、受信任目录加载                                                      |
| MCP 集成         | 本地 C++ MCP Server 通过 JSON-RPC over stdio 通信；可选远程 MCP HTTP 端点                                                           |
| 本地知识库 RAG   | Markdown 上传、UTF-8 校验、切片、词频向量化、SQLite + sqlite-vec 索引；提问时自动召回来源片段                                       |
| 企业知识库 RAG   | 服务端 Markdown 上传、文档版本、异步导入状态机、Milvus 稠密/稀疏混合检索、RRF、Reranker、断崖检测、引用返回                         |
| 任务可靠性       | 导入任务阶段记录、重试、取消、Outbox 补偿、幂等键、SSE 进度事件                                                                     |
| 模型推理         | `inference-service` 统一封装本地 BGE、远端模型 API 和开发期确定性后端；`platform-api` 与 `platform-worker` 不直接拼接模型供应商请求 |
| 部署与治理       | Docker Compose、健康检查、结构化日志、Docker 命名卷、`/v1` API、基础 Bearer 鉴权、Problem Details 与 `traceId`                      |
| 工程规范         | TypeScript 分层、Python 包组织、清晰模块边界、自动化测试、联合调试配置、安装包配置、详细文档和调用链分析                            |

## 一次提问的完整链路

```text
用户提问
  → Electron Renderer
  → Preload 受控 window.api
  → Electron Main / ChatService / TaskManager
  → Python Agent stdio JSON 协议
  → LangGraph prepare
  → 本机知识库检索 / 企业知识服务工具调用
  → LangChain 模型 API
  → Function Calling / Skill / MCP 工具执行
  → 反思与最终回答
  → 流式事件回传 Electron
  → 写入本地会话历史
```

### 知识检索的两条路径

```text
本机模式：
Electron → 本地 Python Agent → KnowledgeBase → SQLite + sqlite-vec

企业模式：
Electron → 本地 Python Agent → RemoteDocuments → platform-api /v1/search
                                      └─ Milvus + RRF + Reranker → 证据与引用
```

企业模式下，模型根据问题决定是否调用 `knowledge_search`；最终回答仍由本地 Agent 生成。

## 界面展示

### Agent 对话与过程追踪

左侧管理会话，右侧展示回答、工具执行过程和引用来源。输入区支持自动增高、发送和流式停止。

![Agent 回答、可展开执行过程与左侧会话列表](./docs/images/agent-conversation.png)

### 知识库上传

知识库面板支持 Markdown 上传和文档管理。当前只接受 `.md` / `.markdown`，UTF-8 编码，单文件最大 2 MiB；同名文档按内容摘要更新索引。

![知识库 Markdown 上传界面](./docs/images/knowledge-import.png)

### 深色主题

浅色和深色主题共享语义变量，切换结果保存在本机。

![Agent Desk 深色主题](./docs/images/workspace-dark.png)

## 技术架构

```mermaid
flowchart LR
    subgraph Desktop["Electron 桌面端"]
        UI["Renderer<br/>左侧会话栏 · 右侧聊天工作区"]
        Preload["Preload<br/>受控 API"]
        Main["Main Process<br/>IPC · Session · Task"]
        Config["app.config.local.json<br/>模型与知识库连接配置"]
        UI --> Preload --> Main
        Main --> Config
    end

    subgraph Runtime["Python Agent Runtime agent/"]
        Stdio["Stdio Server<br/>JSON Lines"]
        Graph["LangGraph<br/>Agent Workflow"]
        Model["LangChain<br/>Model Adapter"]
        Tools["ToolHub<br/>Skill · Function Calling · knowledge_search"]
        Rag["Knowledge Base<br/>RemoteDocuments / LocalDocuments"]
    end

    subgraph Local["本地能力"]
        LLM["DeepSeek / OpenAI-compatible API"]
        MCP["C++ MCP Server<br/>stdio JSON-RPC"]
        Store["SQLite + sqlite-vec"]
        Skills["内置 Skill 与 Python 函数"]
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
    Tools --> Skills
    Tools --> MCP
    Tools -->|"knowledge_search"| Rag
    Graph --> Rag
    Rag --> Store
    Rag -.->|"企业模式 /v1"| API
```

### 架构分层说明

| 层级           | 目录                                 | 职责                                                              |
| -------------- | ------------------------------------ | ----------------------------------------------------------------- |
| 桌面展示层     | `src/renderer/`                      | 会话、聊天、知识库、快捷操作、主题和响应式布局                    |
| 桌面桥接层     | `src/preload/`、`src/shared/`        | `contextBridge` 安全 API、IPC 通道和共享类型                      |
| 桌面应用层     | `src/main/application/`              | 聊天、会话、知识库、任务服务，不直接依赖 Electron 与文件系统      |
| 桌面临界层     | `src/main/interfaces/`               | IPC 参数校验、调用应用服务、转换返回值                            |
| 桌面基础设施层 | `src/main/infrastructure/`           | Agent 子进程、SessionStore、Markdown 读取、配置加载               |
| 本地 Agent 层  | `agent/desktop_agent/`               | LangGraph 节点、模型适配、ToolHub、Skill、MCP、知识库、stdio 协议 |
| 本地 RAG 层    | `agent/knowledge_core/`              | Markdown 校验与切片、SQLite 向量索引和检索                        |
| 本地 MCP 层    | `native/mcp-server/`                 | C++ stdio JSON-RPC 服务、工具实现、协议和传输                     |
| 服务端 API 层  | `server/apps/platform_api/`          | FastAPI、鉴权、REST/SSE、上传、文档、任务、固定 RAG               |
| 服务端 Worker  | `server/apps/platform_worker/`       | Celery、Markdown 解析、切片、Embedding、Milvus 入库与发布         |
| 服务端推理层   | `server/services/inference_service/` | 统一的 Embedding 与 Reranker 推理服务                             |
| 服务端算法层   | `server/packages/rag_core/`          | 标题切片、表格线性化、RRF、Sigmoid、断崖检测                      |
| 服务端基础设施 | `server/packages/platform_infra/`    | PostgreSQL、MinIO、Milvus、推理 HTTP 客户端、日志                 |

## 技术栈

| 领域         | 技术                                                                |
| ------------ | ------------------------------------------------------------------- |
| 桌面框架     | Electron 45、electron-vite、electron-builder                        |
| 桌面语言     | TypeScript 5.9、Vite、原生 HTML/CSS/ES Modules                      |
| 本地 Agent   | Python 3.13、LangGraph、LangChain、OpenAI SDK、uv                   |
| 本地密钥存储 | Windows 用户目录/操作系统配置、`app.config.local.json`              |
| 本地知识库   | SQLite 3、sqlite-vec、Markdown 切片                                 |
| 本地 MCP     | C++、CMake、JSON-RPC over stdio                                     |
| 服务端 API   | FastAPI、Pydantic v2、Uvicorn、httpx                                |
| 异步任务     | Celery + Redis                                                      |
| 关系数据库   | PostgreSQL 16                                                       |
| 向量数据库   | Milvus 2.5.x + etcd                                                 |
| 对象存储     | MinIO                                                               |
| 模型推理     | BGE-M3、BGE-Reranker、远端 Embedding/Reranker API、开发期确定性后端 |
| 部署         | Docker Desktop、Docker Compose、Docker 命名卷                       |

## 快速开始

### 环境要求

| 依赖           | 说明                                                              |
| -------------- | ----------------------------------------------------------------- |
| Node.js        | 22.12 或更高版本，npm 11                                          |
| Python / uv    | Python 3.13，依赖由 `agent/uv.lock` 和 `server/uv.lock` 锁定      |
| C++ 工具链     | CMake、Visual Studio 2022 C++ 工作负载（仅构建本地 C++ MCP 需要） |
| Docker Desktop | 运行企业知识库服务端需要；Windows 建议启用 WSL 2 引擎             |
| 模型 API       | DeepSeek 或其他 OpenAI 兼容模型接口                               |
| 本地推理模型   | 可选；使用 BGE-M3 / BGE-Reranker 时需要准备模型权重或配置远端 API |

### 模式一：只启动客户端和本地 Agent

适合学习 LangGraph、Function Calling、Skill、本地 MCP 和本机 Markdown RAG，不需要 Docker。

```powershell
npm ci
npm run agent:sync
npm run native:build
npm run dev
```

没有 C++ 编译环境时可以跳过 `npm run native:build`，本地 Skill、模型聊天和本机 Markdown 知识库仍可运行。

### 模式二：启动完整开发环境

适合验证 Electron + 本地 Agent + 企业知识库服务端完整链路。

首次使用时准备 Compose 配置：

```powershell
Set-Location server\compose
Copy-Item .env.example .env
# 按注释修改数据库密码、服务 Token、推理后端和模型路径
Set-Location ..\..
```

然后执行一键启动：

```powershell
npm run dev:full
```

`npm run dev:full` 会自动：

1. 检查 Docker 引擎，未运行时启动 Docker Desktop 并等待引擎就绪。
2. 进入 `server/compose` 执行 `docker compose up -d`。
3. 等待 `platform-api /v1/ready` 返回 PostgreSQL、Milvus、推理全部就绪。
4. 确保 Attu 图形界面容器运行。
5. 启动 Electron 开发客户端。

只启动服务端环境：

```powershell
npm run platform:start
```

### 配置模型与企业知识库

开发版默认读取 `config/app.config.local.json`，环境变量优先级更高：

```json
{
  "mcpCppExe": "",
  "deepseekApiKey": "",
  "knowledgeApiUrl": "http://127.0.0.1:8000",
  "knowledgeApiToken": "与 server/compose/.env 中 PLATFORM_SERVICE_TOKEN 相同",
  "knowledgeWorkspaceId": "default"
}
```

可以使用环境变量覆盖：

```powershell
$env:DEEPSEEK_API_KEY = '你的模型密钥'
$env:DEEPSEEK_MODEL = 'deepseek-flash'
$env:KNOWLEDGE_API_URL = 'http://127.0.0.1:8000'
$env:KNOWLEDGE_API_TOKEN = '服务端访问令牌'
$env:KNOWLEDGE_WORKSPACE_ID = 'default'
npm run dev
```

- `KNOWLEDGE_API_URL` 留空时使用本机 SQLite 知识库。
- 配置 `KNOWLEDGE_API_URL`、令牌和工作空间后启用服务端 `/v1` 协议。
- 当前本机联调时使用 `INFERENCE_BACKEND=hash_dev` 完成全链路验证；正式语义检索需要切换为 `local` BGE 模型或 `remote` 远端推理 API。
- `hash_dev` 仅用于开发联调，不具备真实语义理解能力，禁止用于生产。

> [!IMPORTANT]
> 即使使用本地知识库，命中的文档片段仍会随问题发送给模型。连接企业知识服务后，文档和检索问题也会发送到配置的服务地址。`config/app.config.local.json`、`server/compose/.env` 已被 `.gitignore` 忽略，不要提交真实密钥、数据库密码或访问令牌。

## 企业知识库服务端

服务端位于 [server](./server/)，第一期以模块化单体方式部署，包含：

```text
server/
├─ apps/
│  ├─ platform_api/          FastAPI REST/SSE、上传、文档、任务、固定 RAG
│  └─ platform_worker/       Celery Worker、Markdown 解析、切片、向量化
├─ services/
│  └─ inference_service/     Embedding 与 Reranker 推理服务（第一期必需）
├─ packages/
│  ├─ rag_core/              纯 RAG 算法
│  ├─ contracts/             API 与推理服务契约
│  └─ platform_infra/        PostgreSQL、MinIO、Milvus、推理客户端
├─ migrations/               PostgreSQL 迁移
├─ compose/                  Compose 编排与环境模板
└─ tests/                    服务端测试
```

### Compose 服务

| 服务                | 职责                                                 | 对外端口                |
| ------------------- | ---------------------------------------------------- | ----------------------- |
| `platform-api`      | FastAPI API、上传会话、文档版本、任务、检索          | `8000`                  |
| `platform-worker`   | Celery 导入状态机、Markdown 解析、切片、向量化和发布 | 内部使用                |
| `inference-service` | Embedding 与 Reranker 统一推理入口                   | 内部 `8002`             |
| `postgres`          | 文档元数据、版本、导入任务、幂等键、Outbox           | 内部 `5432`             |
| `redis`             | Celery Broker、队列和短期缓存                        | 内部 `6379`             |
| `milvus`            | 稠密/稀疏向量索引与混合检索（Standalone）            | 内部 `19530`            |
| `etcd`              | Milvus 集群元数据存储                                | 内部 `2379`             |
| `minio`             | 原始 Markdown、规范化 Markdown、资源对象             | 内部 `9000`（可选映射） |
| Attu                | Milvus 图形界面（Compose `tools` Profile 服务）      | `127.0.0.1:7000`        |

### Docker Desktop 环境部署

企业知识库服务端使用 Docker Desktop 运行，Windows 建议启用 WSL 2 后端。

#### 1. 安装并启动 Docker Desktop

1. 安装 Docker Desktop，确认 Windows 虚拟化和 WSL 2 已启用。
2. 从开始菜单启动 Docker Desktop，等待界面显示 `Engine running`。
3. 在 PowerShell 中确认 Docker 引擎可用：

```powershell
docker desktop status
docker info
docker compose version
```

`docker info` 必须出现 `Server` 信息；如果提示连接 `dockerDesktopLinuxEngine` 失败，说明 Docker Engine 尚未启动。

#### 2. 准备服务端配置

```powershell
Set-Location server\compose
Copy-Item .env.example .env
```

至少修改 `.env` 中的：

1. `POSTGRES_PASSWORD`：PostgreSQL 密码。
2. `MINIO_SECRET_KEY`：MinIO 密码。
3. `PLATFORM_SERVICE_TOKEN`：Electron 调用平台 API 的访问令牌。
4. `INFERENCE_SERVICE_TOKEN`：平台内部调用推理服务的令牌。
5. `INFERENCE_BACKEND`：`hash_dev`（开发联调）、`local`（本地 BGE 模型）或 `remote`（远端模型 API）。
6. 使用本地模型时设置 `INSTALL_LOCAL_MODELS=1`，并准备 BGE-M3 与 BGE-Reranker 权重目录。

本地模型目录默认挂载到容器 `/models`：

```text
server/models/bge-m3/
server/models/bge-reranker-large/
```

#### 3. 校验并启动 Compose

```powershell
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

首次启动会依次拉取 PostgreSQL、Redis、etcd、MinIO、Milvus，并构建 `inference-service`、`platform-api` 和 `platform-worker` 镜像。容器依赖关系保证数据服务健康后再启动 API 和 Worker。

#### 4. 验证服务

```powershell
Invoke-RestMethod http://127.0.0.1:8000/v1/health
Invoke-RestMethod http://127.0.0.1:8000/v1/ready
docker compose logs --tail=100 platform-api
docker compose logs --tail=100 platform-worker
```

正常结果：

```text
/v1/health → status = ok
/v1/ready  → postgres = true, milvus = true, inference = true
```

Swagger 文档地址：

```text
http://127.0.0.1:8000/docs
```

Docker Desktop 的 **Containers** 页面应显示 `desktop-agent-platform` Compose 分组，包含 PostgreSQL、Redis、etcd、MinIO、Milvus、inference-service、platform-api、platform-worker 和 Attu：

![Docker Desktop 中的 desktop-agent-platform 服务端容器列表](./docs/images/server-docker-desktop.png)

#### 5. 下次重启与停止

Docker Desktop 关闭后，下次可以执行：

```powershell
npm run dev:full
```

只启动服务端：

```powershell
npm run platform:start
```

手动停止并保留数据：

```powershell
docker compose stop
# 或
docker compose down
```

注意：`docker compose down -v` 会删除 PostgreSQL、Redis、Milvus、etcd 和 MinIO 的命名卷数据。

### Milvus 部署与检查

企业知识库使用 Milvus 作为向量数据库，容器镜像为 `milvusdb/milvus:v2.5.5`，采用 Standalone 模式，并由 `etcd` 保存 Milvus 元数据、`minio` 保存 Milvus 内部对象。

Milvus 在第一期承担：

1. 文档切片稠密向量检索（`dense_vector`，BGE-M3，维度默认 1024）。
2. 文档切片稀疏向量检索（`sparse_vector`）。
3. 稠密与稀疏混合召回（Hybrid Search）。
4. 按 `workspace_id`、`document_id`、`document_version` 和 `is_active` 过滤。
5. 查询按索引代次（默认 `v1`）选择集合。

当前集合名为 `kb_chunks_v1`，主要字段包括：

```text
chunk_id             VARCHAR 主键
workspace_id         工作空间过滤
document_id          文档编号
document_version     文档版本
chunk_index          切片序号
document_name        文档名称
title / parent_title 标题路径
text                 切片正文
content_hash         内容摘要
is_active            是否为当前发布版本
dense_vector         1024 维稠密向量（COSINE）
sparse_vector        稀疏向量（SPARSE_INVERTED_INDEX / IP）
```

#### 查看 Milvus 状态

```powershell
docker compose ps milvus etcd minio
docker compose logs --tail=100 milvus
```

Milvus 默认只在 Docker 内部网络提供 `19530` 端口，宿主机不需要直接连接；`platform-api` 和 `platform-worker` 通过 `http://milvus:19530` 访问它。

#### 使用 Attu 查看 Milvus

Attu 是 Milvus 的图形管理界面，已纳入 `server/compose/compose.yaml` 的 `tools` Profile，与其他容器同属 `desktop-agent-platform` Compose 项目：

```powershell
docker compose --profile data --profile tools up -d attu
```

浏览器访问：

```text
浏览器打开：http://127.0.0.1:7000
Milvus 地址：milvus:19530
用户名/密码：留空
```

执行 `npm run platform:start` 时会自动启动该服务。

进入 Attu 后选择 `kb_chunks_v1`：

- `Schema`：查看字段、向量维度和索引。
- `数据`：查看切片记录，筛选 `is_active == true`。
- `向量搜索`：测试向量召回。

没有 Attu 时可以通过 `pymilvus` 检查：

```powershell
docker compose exec platform-api python -c "from pymilvus import MilvusClient; c=MilvusClient('http://milvus:19530'); print(c.list_collections()); print(c.query(collection_name='kb_chunks_v1', filter='is_active == true', output_fields=['chunk_id','document_name','text'], limit=5))"
```

#### Milvus 数据卷

```text
desktop-agent-platform_milvus_data   Milvus 向量引擎数据
desktop-agent-platform_etcd_data     Milvus 元数据
```

删除命名卷会同时丢失 Milvus 索引和文档向量，升级或重建嵌入模型前应先备份或确认可以重新导入文档。

### 导入流水线

```text
上传 Markdown
  → platform-api 创建上传会话
  → MinIO 保存原始文件
  → platform-worker 消费任务
  → VALIDATING → PARSING → NORMALIZING → CHUNKING
  → EMBEDDING → INDEXING → VALIDATING_INDEX → PUBLISHING
  → PostgreSQL 切换活动版本
  → Milvus 激活新版本向量
  → 记录任务步骤、进度、耗时与错误码
```

### 固定 RAG 检索链路

```text
问题
  → 活动索引代次校验
  → Embedding（inference-service）
  → Milvus 稠密 + 稀疏混合召回
  → 可选查询改写 / HyDE（固定节点，不是 Agent）
  → RRF 多路融合
  → Reranker 重排
  → 文档活动版本二次过滤
  → 断崖检测与动态 TopK
  → 返回证据、引用和诊断信息
  → 本地 Agent 生成最终回答
```

### 主要 API

| 方法   | 路径                                                          | 说明                           |
| ------ | ------------------------------------------------------------- | ------------------------------ |
| GET    | `/v1/health`                                                  | 服务存活检查                   |
| GET    | `/v1/ready`                                                   | PostgreSQL/Milvus/推理就绪检查 |
| GET    | `/v1/capabilities`                                            | 服务能力声明                   |
| GET    | `/v1/workspaces`                                              | 工作空间列表                   |
| POST   | `/v1/workspaces/{workspaceId}/uploads`                        | 创建上传会话                   |
| PUT    | `/v1/uploads/{uploadId}/content`                              | 上传 Markdown 原始内容         |
| POST   | `/v1/uploads/{uploadId}/complete`                             | 完成上传并创建导入任务         |
| GET    | `/v1/workspaces/{workspaceId}/documents`                      | 文档列表                       |
| GET    | `/v1/workspaces/{workspaceId}/documents/{documentId}`         | 文档版本详情                   |
| DELETE | `/v1/workspaces/{workspaceId}/documents/{documentId}`         | 软删除文档                     |
| POST   | `/v1/workspaces/{workspaceId}/documents/{documentId}/reindex` | 重建索引                       |
| GET    | `/v1/workspaces/{workspaceId}/import-jobs/{jobId}`            | 导入任务状态                   |
| GET    | `/v1/workspaces/{workspaceId}/import-jobs/{jobId}/events`     | SSE 任务进度                   |
| POST   | `/v1/workspaces/{workspaceId}/import-jobs/{jobId}/cancel`     | 取消任务                       |
| POST   | `/v1/workspaces/{workspaceId}/import-jobs/{jobId}/retry`      | 重试任务                       |
| POST   | `/v1/workspaces/{workspaceId}/search`                         | 固定 RAG 检索                  |

Swagger 文档：`http://127.0.0.1:8000/docs`

详细启动、配置、接口和验证见 [企业知识库服务端实现与运行指南](docs/86-server-platform-implementation.md) 与 [服务端架构设计](docs/85-server-platform-architecture.md)。

## Skill、工具与数据流

### Agent 工具调用

```text
Electron 提问
  → 本地 Python Agent
  → LangChain 模型 API
  → 模型返回 tool_calls（如 calculator、activate-skill、knowledge_search）
  → ToolHub 选择本地函数、本地 MCP、远程 MCP 或知识库
  → 执行结果写入 ToolMessage
  → 模型根据工具结果继续决策或生成最终回答
```

MCP Server 在本地通过 stdio JSON-RPC 通信，不开放额外网络端口。远程 MCP 通过配置 `MCP_REMOTE_URL` / `MCP_REMOTE_TOKEN` 接入。

### Skill 与 Function Calling

- Skill 是保存在 `agent/skills/` 的 Markdown 操作说明，可带 `tools: []` 只作为纯指令 Skill。
- Python 函数型工具在 `agent/desktop_agent/tools/skill_catalog.py` 显式注册，模型先调用 `activate-skill`，再按说明调用专属工具。
- Function Calling 由模型返回结构化工具参数，Python 执行并配对结果；模型决定调用，程序负责实际执行。
- `knowledge_search` 是本地 Agent 统一注册的知识检索工具，企业模式下由模型按需调用，服务端只返回 RAG 证据。

### 本地知识库与企业知识库

| 对比项   | 本地模式                     | 企业模式                                   |
| -------- | ---------------------------- | ------------------------------------------ |
| 存储     | SQLite + sqlite-vec          | PostgreSQL + Milvus + MinIO                |
| 文档输入 | Markdown `.md/.markdown`     | Markdown `.md/.markdown`                   |
| 上传方式 | Electron → 本地 Python Agent | Electron → 本地 Agent → `/v1` 上传会话     |
| 检索方式 | 本地词频向量 + sqlite-vec    | Embedding → Milvus 混合检索 → RRF → Rerank |
| 会话     | 本地 `chat-sessions.json`    | 客户端本地；服务端不保存聊天会话           |
| 工具调度 | 本地 Agent ToolHub           | 本地 Agent ToolHub                         |
| 离线能力 | 可用（依赖模型 API 可用性）  | 服务端不可用时本地聊天与本地工具继续运行   |

## 工程结构

```text
electron-app/
├─ src/                                  Electron 桌面客户端
│  ├─ main/                              主进程、bootstrap、应用服务、IPC、基础设施
│  ├─ preload/                           contextBridge 受控 API
│  ├─ renderer/                          Agent Desk 页面、组件、样式
│  └─ shared/                            IPC 通道与共享类型
├─ agent/                                本地 Python Agent
│  ├─ desktop_agent/                     LangGraph、模型、ToolHub、Skill、MCP、知识库
│  ├─ knowledge_core/                    Markdown 切片、SQLite 向量索引
│  ├─ knowledge_service/                 旧版单工作区 FastAPI 参考服务（兼容保留）
│  ├─ skills/                            随客户端分发的 Markdown Skill
│  ├─ tests/                             Python 单元与进程联调测试
│  ├─ pyproject.toml
│  └─ uv.lock
├─ server/                               第一期企业知识库服务端
│  ├─ apps/platform_api/                 上传、文档、任务、固定 RAG API
│  ├─ apps/platform_worker/              Celery 导入状态机
│  ├─ services/inference_service/        Embedding / Reranker 推理
│  ├─ packages/rag_core/                 切片、RRF、断崖检测算法
│  ├─ packages/contracts/                API 与推理契约
│  ├─ packages/platform_infra/           PostgreSQL、MinIO、Milvus、推理客户端
│  ├─ migrations/                        PostgreSQL 迁移
│  ├─ compose/                           Docker Compose 与 `.env.example`
│  ├─ tests/                             服务端测试
│  ├─ pyproject.toml
│  └─ uv.lock
├─ native/mcp-server/                    C++ MCP Server 与 stdio 工具实现
├─ config/                               客户端默认配置与本地覆盖配置
├─ tests/main/                           TypeScript 应用层测试
├─ examples/                             独立 Tool、MCP、Electron 示例
├─ scripts/                              构建、启动、打包、桌面联调与验证脚本
├─ docs/                                 架构、调用链、部署和实现文档
├─ resources/                            应用图标与随包发布的资源
├─ package.json
├─ electron-builder.yml
└─ electron.vite.config.ts
```

更完整的目录职责、依赖方向和工程约定见 [工程结构与分层](docs/10-project-structure.md)。

## 开发、调试与测试

```powershell
# 一键启动 Docker Desktop、服务端、Attu 和 Electron
npm run dev:full

# 只启动 Docker 服务端环境
npm run platform:start

# 同步 Agent Python 依赖
npm run agent:sync

# 构建本地 C++ MCP Server
npm run native:build

# 启动 Electron 开发版
npm run dev
```

### 验证命令

```powershell
# 全量检查：ESLint、TypeScript、主进程测试、Agent、Server
npm run verify

# 单独检查主进程
npm run check
npm run test:main

# 单独检查 Python Agent
npm run agent:check

# 单独检查企业知识库服务端
npm run server:check

# 构建并运行真实 Electron 桌面端集成测试
npm run test:desktop

# 只构建 Electron 产物
npm run build
```

当前验证覆盖：

- Electron 左侧会话栏、右侧聊天布局、窄屏抽屉、会话管理和滚动行为。
- Markdown 上传、验证、检索、删除、流式回复、取消和任务状态。
- LangGraph 节点跳转、Skill 激活、Function Calling、本地 MCP、stdio 协议和异常恢复。
- 服务端上传、Markdown 解析、切片、Embedding、Milvus 入库流程、RRF/Rerank、幂等和降级。

VS Code 联合调试、断点和日志说明见 [本地开发、联合调试与测试](docs/70-development-and-debugging.md)。

## 打包与部署

```powershell
# Windows 安装包
npm run package:win

# macOS / Linux 安装包
npm run package:mac
npm run package:linux
```

桌面安装包输出到 `dist/`，安装资源位于 `resources/agent`、`resources/native`、`resources/skills`。服务端使用 `server/compose/compose.yaml` 单独部署，不随桌面安装包发布。

## 当前限制与后续规划

第一期已经完成本地 Agent、本地 MCP、Markdown 知识库和企业知识库服务端。

当前暂不包含或后续阶段建设：

1. PDF 解析、PDF 转 Markdown、扫描件 OCR（当前文档导入只支持 Markdown）。
2. 服务端对话 Agent、托管答案生成 `/answer` 和 SSE 流式答案。
3. 服务端 MCP Gateway 与远程企业 MCP Server。
4. 服务端工作流、审批中心和后台业务 Agent。
5. OIDC、Refresh Token、多租户 RBAC、文档 ACL 和密级策略。
6. MongoDB 会话同步和多端合并。
7. Kubernetes、全量 OpenTelemetry、Loki、Tempo、独立分析型 MCP。
8. 当前 `hash_dev` 仅用于开发联调；正式部署需配置本地 BGE 模型或远端 Embedding/Reranker API。

完整演进边界见 [服务端平台架构设计](docs/85-server-platform-architecture.md)。

## 文档导航

| 文档                                                                  | 可以查到什么                                  |
| --------------------------------------------------------------------- | --------------------------------------------- |
| [阅读指南](docs/00-reading-guide.md)                                  | 推荐阅读顺序与代码入口                        |
| [工程结构与分层](docs/10-project-structure.md)                        | 目录、依赖方向、界面布局与工程约定            |
| [聊天请求完整链路](docs/20-agent-workflow.md)                         | 从点击发送到流式回复的时序图和代码调用树      |
| [工具调用与 Skill 激活](docs/30-agent-tools-and-skills.md)            | Function Calling、Skill、工具注册与扩展       |
| [Agent 到 MCP 调用链路](docs/40-agent-to-mcp-server.md)               | Electron、Python、C++ 跨进程协作              |
| [Markdown 知识库与 RAG](docs/50-knowledge-and-services.md)            | 本机与企业知识库、切片、向量检索、数据边界    |
| [开发、调试与测试](docs/70-development-and-debugging.md)              | 安装依赖、VS Code 联合调试、断点和验收命令    |
| [打包与服务部署](docs/80-deployment.md)                               | 桌面安装包、服务端配置、部署与远程接入        |
| [企业知识库服务端架构设计](docs/85-server-platform-architecture.md)   | 第一期架构、职责边界、数据/安全设计和演进路线 |
| [企业知识库服务端实现指南](docs/86-server-platform-implementation.md) | 服务端目录、Compose 启动、API 契约和验证方法  |
| [访客手册示例](docs/90-sample-visitor-guide.md)                       | 用于验证 RAG 检索的 Markdown 文档             |

更多独立实验与性能基准见 [示例说明](examples/README.md)。
