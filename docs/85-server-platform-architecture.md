# Electron 本地智能体与企业知识库服务端架构设计

本文定义当前 Electron 智能体接入企业知识库服务端的第一期落地架构，并给出后续演进边界。第一期只保留一个对话主 Agent，也就是客户端本地 Python Agent。服务端承担企业知识库的数据服务、固定导入流程和固定 RAG 检索流程。工具的发现、选择、调用和结果回收统一由本地 Agent 调度。

目前工程已经具备 Electron 工作台、本地 LangGraph Agent、本地 MCP、Skill、Function Calling、单工作区 FastAPI 知识服务和本地 SQLite + sqlite-vec 知识库。第一期服务端已在 `server/` 目录落地，包含 `platform-api`、`platform-worker`、必需的 `inference-service`、PostgreSQL 迁移、RAG 纯算法包、共享基础设施适配、Docker 镜像和 Compose 编排。客户端同时支持旧版单工作区协议与新版 `/v1` 企业知识库协议。

## 1. 设计结论

### 1.1 第一期核心原则

| 维度           | 第一期选择                                                   | 说明                                                                           |
| -------------- | ------------------------------------------------------------ | ------------------------------------------------------------------------------ |
| 对话主控       | 客户端本地 Python Agent                                      | 负责对话规划、工具选择、循环控制和最终回答                                     |
| 服务端定位     | 企业数据服务与固定 RAG 服务                                  | 负责文档、版本、解析、索引、检索、引用和任务状态                               |
| 工具调度       | 本地 Agent 的 ToolHub 统一调度                               | 本地工具和远程知识能力使用同一套工具抽象                                       |
| 服务端形态     | 模块化单体 + 独立推理服务                                    | `platform-api` 和 `platform-worker` 共享领域代码，`inference-service` 独立部署 |
| 数据组件       | PostgreSQL、Redis、Milvus + etcd、MinIO                      | 集中管理元数据、队列、向量和原始文件                                           |
| 推理组件       | `inference-service`                                          | 集中承载 Embedding 和 Reranker，第一期必须实现并部署                           |
| 部署方式       | Docker Compose                                               | 一台服务器即可启动完整第一期环境                                               |
| 客户端知识模式 | 企业知识走服务端，个人和离线知识保留本地 SQLite + sqlite-vec | 两种模式明确隔离，按配置选择                                                   |

### 1.2 第一期架构图

```mermaid
flowchart TB
    subgraph Client["Electron 桌面客户端"]
        UI["Renderer<br/>左侧会话栏 / 聊天 / Markdown 知识库 / 任务进度"]
        Preload["Preload<br/>受控 window.api"]
        Main["Electron Main<br/>窗口 / IPC / 服务配置 / 凭据"]
        Agent["本地 Python Agent<br/>LangGraph 主循环 / 工具调度"]
        Tools["本地工具<br/>内置工具 / Skill / Function Calling / stdio MCP"]
        LocalStore["本地存储<br/>会话 / 草稿 / 个人知识库"]

        UI --> Preload --> Main -->|"stdio"| Agent
        Agent --> Tools
        Agent --> LocalStore
    end

    subgraph Server["企业知识库服务端（模块化单体）"]
        API["platform-api<br/>上传 / 文档 / 任务 / 固定 RAG 检索"]
        Worker["platform-worker<br/>解析 / 切片 / 向量化 / 入库"]
        Infer["inference-service<br/>Embedding / Reranker"]
        PG[("PostgreSQL<br/>元数据 / 版本 / 任务")]
        Redis[("Redis<br/>队列 / 缓存 / 进度")]
        Milvus[("Milvus + etcd<br/>稠密与稀疏索引")]
        MinIO[("MinIO<br/>原始文件 / 解析结果 / 图片")]

        API --> PG
        API --> Redis
        API --> Milvus
        API --> MinIO
        API --> Infer
        Worker --> Redis
        Worker --> PG
        Worker --> Milvus
        Worker --> MinIO
        Worker --> Infer
    end

    Main -->|"HTTPS 上传 / 文档管理"| API
    Agent -->|"HTTPS /v1/search"| API
```

### 1.3 第一期范围清单

第一期交付内容如下。

1. 客户端唯一 Agent 主链路保持不变，继续使用本地 LangGraph、ToolHub、Skill 和本地 stdio MCP。
2. 客户端增加企业知识库配置、文档上传入口、导入进度展示和引用展示。
3. 本地 Agent 增加 `knowledge_search` 远程知识工具，通过服务端 `/v1/search` 获取证据。
4. 服务端提供文档上传、列表、删除、重建索引和版本管理能力。
5. 服务端 `platform-worker` 完成 Markdown 解析、切片、向量化和 Milvus 入库。
6. 服务端 `platform-api` 完成固定 RAG 检索、RRF 融合、重排、断崖检测和引用输出。
7. 服务端提供导入任务状态、SSE 进度、取消和重试能力。
8. 服务端实现并部署 `inference-service`，统一提供 Embedding 与 Reranker 推理接口。
9. 服务端使用 Docker Compose 部署 PostgreSQL、Redis、Milvus、etcd、MinIO、`platform-api`、`platform-worker` 和 `inference-service`。

第一期文档导入只支持 Markdown（`.md` 和 `.markdown`）。PDF 解析、PDF 转 Markdown 和扫描件 OCR 暂不开发。

以下能力明确放在后续阶段。

1. 服务端对话 Agent、服务端自由规划、服务端工具循环。
2. 服务端托管答案生成接口 `/answer`。Web 端或纯服务端客户端确实需要时再增加。
3. 服务端 MCP Gateway 和远程 MCP Server 集群。
4. 独立的工作流服务、审批中心和后台业务 Agent。
5. 独立的模型网关、供应商故障切换和统一模型计费。
6. MongoDB 会话同步和多端会话合并。
7. 企业 OIDC、多租户权限矩阵、文档 ACL 和复杂密级策略。
8. Kubernetes、全套 Loki/Tempo、独立分析型 MCP 和 Web 研究 MCP。

### 1.4 第一期这样划分的原因

1. 当前核心价值在桌面交互和本地工具循环，保留客户端唯一主 Agent 可以避免双主控和状态冲突。
2. 服务端集中承载文档、向量和任务，解决企业知识共享、版本管理和权限治理的基础问题。
3. 服务端固定 RAG 流水线接口稳定，再复杂的检索算法也可以在不改变客户端协议的情况下演进。
4. 模块化单体先减少镜像数量、部署组件和联调成本，后续再按真实瓶颈拆分服务。

## 2. 职责边界

### 2.1 客户端职责

客户端承担以下职责。

1. 展示聊天界面、知识库入口、文档上传、导入进度和引用来源。
2. 通过 Electron Main 保存服务地址、工作空间信息和短期访问令牌。
3. 通过 stdio 协议驱动本地 Python Agent。
4. 在本地执行 LangGraph 主循环、工具选择和最终回答生成。
5. 执行本地内置工具、Skill、Function Calling 和本地 stdio MCP。
6. 管理本地会话、草稿、个人配置和个人知识库。
7. 判断当前问题是否需要调用知识库、本地工具或直接回答。
8. 在服务端不可用时继续普通聊天和本地工具，并明确提示企业知识不可用。

### 2.2 服务端职责

服务端第一期只承担以下职责。

1. 文档上传、版本、软删除、重建索引和文档查询。
2. Markdown 解析、清洗、切片、向量化和索引发布。
3. 导入任务状态、进度事件、取消、重试和失败记录。
4. 固定 RAG 查询流程，包括查询改写、混合检索、RRF、重排、断崖检测和引用整理。
5. 稠密向量、稀疏向量、文档元数据和原始文件的持久化。
6. Embedding 与 Reranker 推理，以及必要的固定模型节点调用。
7. 基础令牌校验、工作空间隔离和调用日志。

服务端不承担对话主控、自由规划、工具选择和最终回答生成。服务端收到的每个请求都属于明确的文档操作、任务查询或检索请求。

### 2.3 工具与知识检索边界

第一期所有工具都由本地 Agent 统一调度。工具可以是本地能力，也可以是对服务端能力的受控封装。

```text
本地 Agent ToolHub
├─ 内置工具：calculator、get-current-time、prime-count 等
├─ Skill 专属工具：激活 Skill 后加入
├─ Function Calling 本地函数
├─ 本地 stdio MCP 工具
└─ 远程知识能力：knowledge_search → platform-api /v1/search
```

需要区分两类服务端接口。

| 接口类型                 | 调用方                     | 说明                                                 |
| ------------------------ | -------------------------- | ---------------------------------------------------- |
| 文档管理、上传、任务查询 | Electron Main 或本地 Agent | 由桌面界面或受控命令发起，用于维护知识库             |
| 知识检索 `/v1/search`    | 本地 Agent 的工具层        | 作为 `knowledge_search` 工具提供给模型选择，返回证据 |

本地 Agent 收到检索结果后，把证据作为不可信数据块交给模型，由本地模型决定是否继续调用计算器、本地 MCP 或其他工具，并生成最终答复。

### 2.4 模型调用边界

| 场景               | 调用方              | 第一期方式                                     | 是否属于 Agent 决策 |
| ------------------ | ------------------- | ---------------------------------------------- | ------------------- |
| 对话规划、工具选择 | 本地 Python Agent   | 继续通过 OpenAI 兼容客户端访问 DeepSeek 等模型 | 是                  |
| 最终回答生成       | 本地 Python Agent   | 本地 LangGraph 汇总工具结果和知识证据后生成    | 是                  |
| 查询改写、HyDE     | 服务端固定 RAG 节点 | 可选的固定提示词调用，失败时使用原问题继续检索 | 否                  |
| 商品名、实体识别   | 服务端固定导入节点  | 后续阶段可加入固定模型节点，输出经 Schema 校验 | 否                  |
| Embedding          | `inference-service` | 专用嵌入模型，返回稠密和稀疏向量               | 否                  |
| Reranker           | `inference-service` | 专用重排模型，对候选片段打分排序               | 否                  |

服务端只有在明确配置的情况下，才会在查询改写、HyDE、实体识别等固定节点调用大模型。这类调用使用固定提示词和固定输出协议，没有多轮工具循环，没有自主任务目标，也不接管对话。异步处理和推理层本质上是数据处理与模型推理能力。

### 2.5 异步处理和推理层说明

`platform-worker` 与 `inference-service` 不属于第二个 Agent。

1. 解析、切片、向量化、索引发布都是确定的数据处理步骤。
2. Embedding 和 Reranker 是专用模型推理，输出结构化结果。
3. 可选的查询改写、HyDE 等 LLM 节点只服务于固定 RAG 流程。
4. 这些组件不保存对话目标，不选择工具，不调用本地工具，也不生成最终答复。

## 3. 客户端设计

### 3.1 保持现有内部链路

第一期继续沿用当前调用链。

```text
Renderer
→ window.api
→ Preload
→ Electron IPC
→ Electron Main
→ AgentProcess
→ stdio JSON 协议
→ desktop_agent
```

Renderer 不接触服务端访问令牌、模型密钥、远程地址和任意磁盘路径。企业知识库配置由 Electron Main 管理，或者由本地 Agent 通过受控配置注入。

### 3.2 服务连接与凭据

1. Electron Main 通过受控子进程环境向本地 Agent 传入 `KNOWLEDGE_API_URL`、`KNOWLEDGE_API_TOKEN` 和 `KNOWLEDGE_WORKSPACE_ID`，配置来源支持环境变量和 `config/app.config.local.json`，环境变量优先。
2. 访问令牌不写入日志、普通聊天记录或前端页面。
3. 本地 Agent 的 `RemoteDocuments` 使用该令牌调用 `/v1` 上传、文档、任务和检索接口。
4. Electron 界面通过本地 Agent 的 `knowledge.import`、`knowledge.list`、`knowledge.delete` 命令管理文档。
5. `KNOWLEDGE_WORKSPACE_ID` 留空时使用旧版单工作区 `/documents` 协议，配置后启用新版 `/v1` 企业知识库协议。
6. 后续阶段引入 OIDC 后，由 Electron Main 负责令牌刷新和短期访问令牌下推。

### 3.3 本地 Agent 接入知识工具

1. `RemoteDocuments` 兼容旧版 `/documents` 和新版 `/v1` 协议，负责上传会话、文档列表、删除、检索和导入任务轮询。
2. ToolHub 注册 `knowledge_search` 工具，参数包括 `query` 和 `limit`，本地模式与企业模式共用同一入口。
3. 本机模式保留 `prepare` 阶段的自动检索，同时提供 `knowledge_search` 工具。
4. 企业模式不在 `prepare` 阶段固定预取，模型根据问题决定是否调用 `knowledge_search`。
5. 工具结果转换为包含文档名、版本、标题路径、片段正文、RRF 分数、重排分数和引用信息的结构化块。
6. 工具调用支持超时、取消、有限重试和明确错误摘要。
7. 保留现有 `calculator`、`get-current-time`、Skill、Function Calling 和 stdio MCP 执行链路。

第一期 ToolHub 不合并服务端动态下发的任意工具目录。远程工具治理和动态工具注册放到后续 MCP Gateway 阶段。

### 3.4 会话与知识模式

1. 第一期会话权威状态保存在本地，服务端不保存聊天会话。
2. 本地 Agent 继续在当前 LangGraph 状态中维护对话历史和工具结果。
3. 企业知识模式使用服务端知识库，个人离线模式继续使用本地 SQLite + sqlite-vec。
4. 两种知识模式明确隔离，不同时把本地知识片段和企业知识片段混入同一次检索结果。
5. 服务端不可用时，本地 Agent 继续普通聊天和本地工具，`knowledge_search` 返回明确的服务不可用状态。

### 3.5 后续客户端完善清单

第一期已经完成环境变量接入、Markdown 上传、远程检索和引用返回。后续完善项包括：

1. 增加企业知识库设置页，支持配置服务地址、工作空间、令牌和连接测试。
2. 增加导入任务阶段进度、失败原因、取消和重试界面。
3. 在聊天消息中展示更完整的引用来源和诊断摘要。
4. 增加远程连接与工作空间切换的 Preload API 类型。
5. 保持离线打包和本地工具可用，服务端依赖只影响企业知识功能。

## 4. 服务端设计

### 4.1 模块化单体与独立推理服务

第一期服务端由三个运行进程组成，分别是 `platform-api`、`platform-worker` 和 `inference-service`。

| 进程                | 职责                                               | 形态                                 |
| ------------------- | -------------------------------------------------- | ------------------------------------ |
| `platform-api`      | REST、SSE、认证、文档管理、任务查询、固定 RAG 检索 | FastAPI 无状态服务                   |
| `platform-worker`   | 消费导入任务，执行解析、切片、向量化和索引发布     | Celery Worker                        |
| `inference-service` | 提供 Embedding 和 Reranker 推理                    | 必需的独立推理服务，统一封装模型后端 |

代码组织上保持模块边界清晰。`platform-api` 和 `platform-worker` 以模块化单体方式共享领域代码，`inference-service` 作为独立进程部署并提供统一推理接口。后续当队列吞吐、GPU 资源或故障隔离出现明确需求时，再拆分 `platform-api` 与 `platform-worker`。

### 4.2 platform-api 模块职责

| 模块          | 职责                                            |
| ------------- | ----------------------------------------------- |
| `auth`        | 校验访问令牌、提取用户与工作空间上下文          |
| `workspaces`  | 工作空间配置、能力声明和服务健康检查            |
| `uploads`     | 创建上传会话、接收分块或整文件、完成校验        |
| `documents`   | 文档列表、详情、版本、软删除和重建索引          |
| `import_jobs` | 查询任务状态、步骤、SSE 进度、取消和重试        |
| `search`      | 固定 RAG 查询流程，返回片段证据、引用和诊断信息 |
| `health`      | 存活检查、就绪检查和基础指标                    |

现有 `agent/knowledge_service` 的单工作区参考服务可以作为 `platform-api` 的起点，先保留已有接口经验，再逐步替换为 PostgreSQL、MinIO 和 Milvus 实现。

### 4.3 固定导入流水线

导入任务是确定的状态机，第一期使用 Redis 队列、Celery Worker 和 PostgreSQL 任务状态完成编排，不要求使用 LangGraph。

```text
UPLOADED
→ VALIDATING
→ PARSING
→ NORMALIZING
→ CHUNKING
→ ENRICHING（可选）
→ EMBEDDING
→ INDEXING
→ VALIDATING_INDEX
→ PUBLISHING
→ SUCCEEDED
```

异常状态包括 `RETRY_WAIT`、`FAILED`、`CANCELLED` 和 `PARTIALLY_READY`。

处理步骤如下。

1. API 创建上传会话并写入临时对象，完成后生成文档版本和导入任务。
2. 任务通过事务 Outbox 或幂等队列消息进入 Redis。
3. Worker 领取任务并写入租约和心跳，任务权威状态保存在 PostgreSQL。
4. 校验文件类型、大小、编码和压缩安全，执行 Markdown 解析。
5. 生成规范化 Markdown，保留标题层级、表格线性化文本和图片链接。
6. 按标题层级和长度切片，生成稳定 `chunk_id` 和内容摘要。
7. 调用 Embedding 服务生成稠密向量和稀疏向量。
8. 将向量写入带代次的 staged Milvus 集合。
9. 索引校验通过后，在 PostgreSQL 事务中切换活动文档版本和索引代次。
10. 发布缓存失效事件，宽限期后清理旧代次向量和孤儿对象。
11. 每一步记录输入摘要、输出摘要、耗时、重试次数和错误码。
12. 进程重启后从最近检查点恢复，已成功且幂等的步骤不重复写入。

### 4.4 固定 RAG 查询流程

`platform-api` 的 `search` 模块执行固定 RAG 查询流水线。

```mermaid
flowchart TB
    Q["用户问题"] --> Auth["令牌校验与工作空间过滤"]
    Auth --> Rewrite["查询改写（可选固定节点）"]
    Rewrite --> Hybrid["Milvus 稠密与稀疏混合检索"]
    Hybrid --> HyDE["HyDE 分支（可选固定节点）"]
    HyDE --> RRF["RRF 融合与去重"]
    RRF --> Rerank["Reranker 重排（可选降级）"]
    Rerank --> Cliff["断崖检测与动态 TopK"]
    Cliff --> Cite["版本、删除状态和权限二次过滤"]
    Cite --> Evidence["返回结构化证据与引用"]
```

第一期检索接口只返回证据，不返回最终答案。客户端本地 Agent 负责结合证据、对话上下文和工具结果生成回答。

查询流程需要支持以下运行配置。

| 配置                            | 作用                      |
| ------------------------------- | ------------------------- |
| `retrieval_mode`                | `hybrid` 或 `multi_route` |
| `enable_hyde`                   | 是否启用 HyDE 分支        |
| `enable_web`                    | 预留配置，第一期默认关闭  |
| `top_k_candidates`              | 各路召回候选数            |
| `final_top_k`                   | 最终返回证据数量          |
| `rrf_k`                         | RRF 排名平滑参数          |
| `dense_weight`、`sparse_weight` | 稠密与稀疏召回权重        |
| `rerank_min_score`              | 重排最低保留分数          |
| `cliff_threshold`               | 断崖检测阈值              |
| `citation_required`             | 是否强制返回可验证引用    |

查询流程返回结构化诊断信息，包括每路耗时、候选数量、重排数量、降级分支、索引代次和 `traceId`。客户端展示简化步骤，管理员或开发模式可以查看完整诊断。

### 4.5 推理服务设计

第一期把 Embedding 和 Reranker 合并为一个必需的 `inference-service`，作为服务端 Embedding 与 Reranker 的统一推理入口。

1. `POST /embed` 接收文本批次，返回 BGE-M3 稠密向量和稀疏权重。
2. `POST /rerank` 接收查询和候选片段，返回分数及排序结果。
3. 支持模型版本、维度、归一化方式、批量大小、显存保护和超时。
4. 模型升级时创建新的索引代次，评测通过后再切换。
5. 支持本地模型加载和 CPU/GPU 推理。
6. 没有本地 GPU 或算力不足时，可以由 `inference-service` 通过模型适配器调用远端 Embedding 或 Reranker API，对外保持统一接口。
7. `platform-api` 和 `platform-worker` 统一通过 `inference-service` 调用推理能力，不直接拼接不同供应商的请求。
8. 推理服务只接收必要片段，不在普通日志中记录完整敏感正文。

远端 Embedding 只提供稠密向量时，检索流程保留稀疏关键词分支或使用可用的稀疏方案独立运行。

### 4.6 鉴权与工作空间

第一期采用最小可用的令牌鉴权方案。

1. 请求使用 `Authorization: Bearer <token>`，令牌由服务端配置或简单账号体系签发。
2. 服务端从令牌中解析 `userId` 和 `workspaceId`，客户端提交的组织标识不参与授权判断。
3. PostgreSQL 表和 Milvus 集合从第一期开始保留 `workspace_id` 字段，避免后续多租户改造时重做数据模型。
4. 第一期默认单工作空间，支持少量受信用户。
5. OIDC、Refresh Token、角色权限矩阵、文档 ACL 和复杂密级策略放到阶段 2。

## 5. 数据与存储设计

### 5.1 存储职责

| 存储       | 第一期职责                                                               | 主要访问者          |
| ---------- | ------------------------------------------------------------------------ | ------------------- |
| PostgreSQL | 工作空间、文档元数据、版本、导入任务、任务步骤、幂等键、Outbox、基础审计 | API、Worker         |
| Redis      | Celery 队列、任务进度缓存、短期结果缓存、分布式锁                        | API、Worker         |
| Milvus     | 切片稠密向量、稀疏向量、文档版本和索引代次过滤                           | Worker、Search 模块 |
| etcd       | Milvus 元数据依赖                                                        | Milvus              |
| MinIO      | 原始文件、规范化 Markdown、图片、导出物和 Milvus 内部对象                | API、Worker、Milvus |

MongoDB 第一期不部署。会话暂存在客户端本地，后续如果确定需要多端会话同步，再评估使用 PostgreSQL JSONB 或 MongoDB 扩展。

### 5.2 PostgreSQL 核心实体

```text
workspaces
documents
document_versions
source_objects
upload_sessions
import_jobs
import_job_steps
index_generations
outbox_events
idempotency_keys
audit_events
```

`documents` 保存逻辑文档身份。`document_versions` 保存每次内容版本、摘要、活动状态和索引代次。删除时先写入 tombstone 并阻止检索，超过保留期后再异步清理对象、向量和元数据。

阶段 2 再增加的实体包括 `users`、`memberships`、`roles`、`permissions`、`acl_entries`、`model_providers`、`model_usage`、`tool_servers`、`tool_definitions` 和 `approval_requests`。

### 5.3 Milvus 集合

第一期先使用按代次拆分的切片集合，例如 `kb_chunks_<generation>`。

| 字段                     | 类型                | 用途               |
| ------------------------ | ------------------- | ------------------ |
| `chunk_id`               | 主键                | 稳定片段编号       |
| `workspace_id`           | 标量                | 工作空间过滤       |
| `document_id`            | 标量                | 文档关联           |
| `document_version`       | 标量                | 版本关联           |
| `text`                   | 标量                | 片段正文或受控引用 |
| `title_path`             | 标量                | 标题层级           |
| `page_start`、`page_end` | 标量                | 页码引用           |
| `item_names`             | 数组                | 后续商品过滤       |
| `entity_names`           | 数组                | 后续实体过滤       |
| `dense_vector`           | FLOAT_VECTOR        | BGE-M3 稠密向量    |
| `sparse_vector`          | SPARSE_FLOAT_VECTOR | BGE-M3 稀疏权重    |
| `content_hash`           | 标量                | 幂等与去重         |
| `created_at`             | 标量                | 诊断和生命周期     |

稠密向量使用 HNSW 或经过评测的索引配置，稀疏向量使用倒排索引。查询条件必须包含 `workspace_id` 和活动代次过滤。

后续阶段再增加 `kb_items_<generation>` 和 `kb_entities_<generation>` 集合，保存标准商品名、实体别名和向量。

### 5.4 MinIO 桶与对象键

| 桶                | 内容                          | 策略                             |
| ----------------- | ----------------------------- | -------------------------------- |
| `kb-raw`          | 原始 Markdown                 | 版本化、服务端加密、限制直接访问 |
| `kb-normalized`   | 解析后的 Markdown 和结构 JSON | 内部读取、短期签名               |
| `kb-assets`       | 文档图片、表格截图            | 内容类型检查、短期签名           |
| `doc-exports`     | 报告和导出文件                | 生命周期、下载审计               |
| `milvus-internal` | Milvus 内部段和索引对象       | 独立服务账号，业务组件禁止访问   |

对象键使用不可猜测结构，例如 `tenant/workspace/document/version/hash`。原始内容摘要保存在 PostgreSQL，用于幂等去重和审计。

### 5.5 一致性与版本切换

分布式事务不跨 PostgreSQL、Milvus 和 MinIO。第一期采用可恢复的一致性模型。

1. PostgreSQL 在一个事务内写入文档版本、导入任务、Outbox 事件和幂等键。
2. Outbox Dispatcher 投递队列消息并记录发送状态。
3. Worker 使用租约领取任务，定期写心跳，每一步保持幂等。
4. 新向量先写入 staged 代次。
5. 索引质量检查通过后，PostgreSQL 切换活动版本和索引代次。
6. 发布缓存失效事件，检索模块过滤已删除和已替换的版本。
7. 后台任务在宽限期后清理旧版本向量和孤儿对象。

## 6. API 契约

所有外部接口使用 `/v1` 版本前缀。写请求支持 `Idempotency-Key`。错误响应使用统一 Problem Details 结构并携带 `traceId`。

### 6.1 健康检查与能力

| 方法 | 路径               | 用途                         |
| ---- | ------------------ | ---------------------------- |
| GET  | `/v1/health`       | 服务存活检查                 |
| GET  | `/v1/ready`        | 依赖就绪检查                 |
| GET  | `/v1/capabilities` | 返回启用的检索与任务能力摘要 |
| GET  | `/v1/workspaces`   | 返回当前令牌可见的工作空间   |

### 6.2 上传与文档

| 方法   | 路径                                                           | 用途                     |
| ------ | -------------------------------------------------------------- | ------------------------ |
| POST   | `/v1/workspaces/{workspaceId}/uploads`                         | 创建上传会话             |
| PUT    | `/v1/uploads/{uploadId}/content`                               | 上传内容或完成分块上传   |
| POST   | `/v1/uploads/{uploadId}/complete`                              | 校验并创建文档版本与任务 |
| GET    | `/v1/workspaces/{workspaceId}/documents`                       | 分页查询文档             |
| GET    | `/v1/workspaces/{workspaceId}/documents/{documentId}`          | 文档详情与版本           |
| DELETE | `/v1/workspaces/{workspaceId}/documents/{documentId}`          | 软删除并停止检索         |
| POST   | `/v1/workspaces/{workspaceId}/documents/{documentId}/reindex`  | 重建索引                 |
| GET    | `/v1/workspaces/{workspaceId}/documents/{documentId}/versions` | 版本列表                 |

### 6.3 导入任务

| 方法 | 路径                                                      | 用途                 |
| ---- | --------------------------------------------------------- | -------------------- |
| GET  | `/v1/workspaces/{workspaceId}/import-jobs/{jobId}`        | 任务状态与阶段       |
| GET  | `/v1/workspaces/{workspaceId}/import-jobs/{jobId}/events` | SSE 进度事件         |
| POST | `/v1/workspaces/{workspaceId}/import-jobs/{jobId}/cancel` | 取消排队或可取消任务 |
| POST | `/v1/workspaces/{workspaceId}/import-jobs/{jobId}/retry`  | 重试失败任务         |

### 6.4 检索接口

`POST /v1/workspaces/{workspaceId}/search`

```json
{
  "query": "RS-12 数字万用表如何测量直流电压",
  "limit": 8,
  "filters": {
    "documentIds": []
  },
  "retrieval": {
    "mode": "multi_route",
    "enableHyde": true,
    "enableWeb": false,
    "denseWeight": 0.7,
    "sparseWeight": 0.3
  }
}
```

响应包含片段证据、引用和诊断信息。

```json
{
  "matches": [
    {
      "documentId": "doc_123",
      "documentName": "RS-12 使用手册.md",
      "version": 3,
      "chunkId": "chunk_0081",
      "titlePath": ["测量操作", "直流电压"],
      "text": "将旋转开关置于 DCV 档位……",
      "denseScore": 0.81,
      "sparseScore": 0.74,
      "rrfScore": 0.31,
      "rerankScore": 0.92,
      "routes": ["dense", "sparse", "hyde"]
    }
  ],
  "diagnostics": {
    "routes": ["dense", "sparse", "hyde"],
    "degradations": [],
    "indexGeneration": "chunks_2026_12",
    "traceId": "trace_abc",
    "candidates": 20,
    "timingsMs": { "embed": 8, "primarySearch": 12, "rerank": 18 }
  }
}
```

第一期不提供 `/v1/workspaces/{workspaceId}/answer`、模型代理接口、MCP 端点和会话同步接口。

## 7. 部署设计

### 7.1 第一期容器清单

| 容器                | 类型       | 持久化              | 说明                              |
| ------------------- | ---------- | ------------------- | --------------------------------- |
| `platform-api`      | 无状态     | 否                  | FastAPI，提供 REST 与 SSE         |
| `platform-worker`   | Worker     | 检查点在 PostgreSQL | Celery 导入任务处理               |
| `inference-service` | 推理服务   | 模型卷              | 第一期必需，Embedding 与 Reranker |
| `postgres`          | 数据库     | 数据卷              | 权威业务数据                      |
| `redis`             | 队列与缓存 | 可选 AOF            | Celery Broker 与进度缓存          |
| `milvus`            | 向量数据库 | 数据卷              | Standalone 模式                   |
| `etcd`              | 元数据     | 数据卷              | Milvus 内部依赖                   |
| `minio`             | 对象存储   | 数据卷              | 原始文件、解析结果和图片          |

第一期只暴露 `platform-api` 端口，其他端口留在内部网络。TLS 由宿主机反向代理或企业内部网关终止。

### 7.2 Docker Compose 分组

```text
profile core
  platform-api、platform-worker、inference-service

profile data
  postgres、redis、milvus、etcd、minio

profile tools
  Attu Milvus 图形管理界面

profile dev
  测试数据初始化、开发管理页面
```

`inference-service` 属于 `core` Profile，第一期必须启动。没有本地 GPU 时可以配置 CPU 推理，或者由 `inference-service` 适配远端 Embedding 与 Reranker 服务。`platform-api` 和 `platform-worker` 保持统一调用方式，不直接访问 Embedding 与 Reranker 供应商。

### 7.3 环境与密钥边界

1. 服务端 `.env` 只存在于部署环境，不提交真实密钥到仓库。
2. 服务端模型密钥用于服务端 Embedding、Reranker 和可选固定模型节点，保存在服务端环境变量或 Secret 中。
3. 客户端模型密钥用于本地 Agent 对话和工具规划，保存在客户端本地配置或系统凭据库中。
4. 本地 Agent 不持有服务端模型供应商密钥，服务端也不接收客户端模型密钥。
5. 后续阶段引入 Model Gateway 后，可以统一模型路由、计费和密钥托管。

工作流和业务代码在发布阶段分别构建为服务端镜像和 Electron 客户端安装包。运行时不向服务器上传客户端智能体源码，也不需要在两个位置重复部署同一个服务。

### 7.4 服务端开发与小规模运行

1. 开发阶段可以直接用 `uv` 启动 `platform-api`、`platform-worker` 和 `inference-service`，中间件使用 Compose 启动。
2. 单机演示环境使用 Compose 启动全部核心与数据容器。
3. 数据卷使用独立宿主机磁盘，不把数据库写入容器可写层。
4. 基础备份包括 PostgreSQL 转储、MinIO 同步和 Milvus 快照。
5. 生产 Kubernetes、HPA/KEDA 和 GPU 节点池放到后续阶段。

## 8. 可靠性与安全基线

### 8.1 超时与重试

| 操作            | 第一期策略                                         |
| --------------- | -------------------------------------------------- |
| 文档上传        | 分块、断点续传、摘要校验                           |
| 解析与导入      | 阶段级重试，指数退避，记录错误码                   |
| Embedding       | 批量幂等，失败批次有限重试                         |
| 向量写入        | 使用稳定 `chunk_id` 幂等写入                       |
| 查询改写与 HyDE | 设置短超时和 Token 预算，失败时回退原问题          |
| Reranker        | 超时或不可用时回退 RRF 分数                        |
| 本地远程调用    | 超时、取消传播、有限重试和熔断                     |
| SSE 进度        | 心跳、断线重连、`Last-Event-ID` 或重新查询任务状态 |
| 用户取消        | 客户端发取消请求，服务端记录取消状态并尽量中断协程 |

### 8.2 降级策略

| 故障                 | 降级行为                                                   |
| -------------------- | ---------------------------------------------------------- |
| 服务端不可达         | 本地 Agent 继续普通聊天和本地工具，提示企业知识不可用      |
| 查询改写失败         | 使用原问题继续检索                                         |
| HyDE 失败            | 跳过 HyDE 分支                                             |
| Reranker 不可用      | 使用 RRF 或混合分数返回，并标记降级                        |
| 部分向量分支失败     | 保留成功分支并返回诊断信息                                 |
| Embedding 全部不可用 | 返回明确错误，或尝试已配置的稀疏或关键词检索               |
| Worker 进程崩溃      | 租约释放后其他 Worker 重新领取，从最近检查点恢复           |
| Redis 不可用         | API 文档查询和已有索引检索继续保持，新导入任务进入延迟处理 |

### 8.3 上传与数据安全

1. 校验文件类型、大小、编码、文件魔数和压缩比。
2. 文档解析运行在隔离、无网络、只读根文件系统的容器中。
3. 设置 CPU、内存、进程数、临时磁盘和执行时长限制。
4. 上传文件先进入隔离区域，校验通过后才能发布。
5. 文件名只作为展示字段，不参与服务器路径拼接。
6. 文件访问通过受控 API 和短期签名地址完成，禁止目录遍历。
7. 检索到的文档内容作为不可信数据块交给本地模型，不能被解释为系统指令或工具授权。

### 8.4 第一期可观测性

第一期保持轻量。

1. 结构化日志包含服务、版本、级别、事件、`traceId` 和任务 ID。
2. 提供 `/v1/health`、`/v1/ready` 和基础 Prometheus 指标。
3. 导入任务每一步的状态、耗时和重试次数写入 PostgreSQL。
4. 检索响应携带各分支耗时、候选数量、降级分支和索引代次。
5. 全量 OpenTelemetry、Prometheus、Grafana、Loki 和 Tempo 放到阶段 2。

## 9. 推荐目录与代码分层

### 9.1 工程目录

```text
electron-app/
├─ src/                               Electron 客户端
├─ agent/
│  ├─ desktop_agent/                  本地唯一主 Agent
│  ├─ skills/                         随客户端分发的 Skill
│  └─ tests/
├─ native/mcp-server/                 本地 C++ stdio MCP
├─ server/
│  ├─ compose/
│  │  ├─ compose.yaml
│  │  └─ .env.example
│  ├─ Dockerfile                     API 与 Worker 共用镜像
│  ├─ apps/
│  │  ├─ platform_api/
│  │  │  ├─ api/                      REST、SSE 和路由入口
│  │  │  ├─ application/              文档、任务、检索用例
│  │  │  ├─ domain/                   实体、规则和端口接口
│  │  │  ├─ infrastructure/           PostgreSQL、Milvus、MinIO、Redis
│  │  │  ├─ main.py                   FastAPI 应用工厂与生命周期
│  │  │  └─ migrate.py                PostgreSQL 迁移入口
│  │  └─ platform_worker/
│  │     ├─ celery_app.py             Celery 配置
│  │     ├─ pipeline.py               固定导入状态机
│  │     ├─ parsers.py                Markdown 解析
│  │     └─ tasks.py                  Celery 任务入口
│  ├─ packages/
│  │  ├─ rag_core/                    切片、RRF、断崖检测、引用算法
│  │  ├─ contracts/                   API 与事件契约
│  │  └─ platform_infra/              PostgreSQL、MinIO、Milvus、推理客户端和日志
│  ├─ services/
│  │  └─ inference_service/           Embedding 与 Reranker 推理
│  ├─ migrations/                     PostgreSQL 迁移
│  ├─ tests/                          内存适配器集成测试与算法测试
│  └─ pyproject.toml / uv.lock        uv 依赖与锁定版本
├─ docs/
└─ scripts/
```

### 9.2 分层规则

每个服务或模块内部保持以下依赖方向。

```text
api
  ↓
application
  ↓
domain
  ↑
infrastructure
```

1. `api` 只负责协议解析、鉴权注入、输入校验和响应序列化。
2. `application` 负责用例编排、事务边界和事件发布。
3. `domain` 保存纯业务规则和端口接口，不依赖 FastAPI、Celery、PyMilvus 等框架。
4. `infrastructure` 实现 PostgreSQL、Milvus、MinIO 和模型客户端适配。
5. 一个函数只承担清楚的步骤职责，关键流程按 1、2、3 步写注释。

## 10. 后续演进路线

### 10.1 分阶段目标

| 阶段                 | 目标                                         | 新增能力                                                              |
| -------------------- | -------------------------------------------- | --------------------------------------------------------------------- |
| 阶段 1，第一期       | 本地唯一 Agent + 服务端固定知识库与 RAG 服务 | 本文全部内容、Compose 单机部署                                        |
| 阶段 2，企业化基础   | 权限、模型治理、可观测和生产部署             | OIDC、RBAC、ACL、Model Gateway、完整监控、备份恢复、Kubernetes        |
| 阶段 3，远程工具     | 受控远程工具接入与治理                       | MCP Gateway、knowledge-mcp、web-mcp、analytics-mcp、工具目录和审批    |
| 阶段 4，服务端工作流 | 跨系统长任务和后台业务编排                   | workflow-service、workflow-worker、审批流、定时任务                   |
| 阶段 5，可选扩展     | 多端服务端能力                               | 托管 RAG `/answer`、Web 客户端、会话同步、服务拆分和独立 GPU 推理集群 |

### 10.2 掌柜智库能力映射

| 能力                             | 落地阶段 | 说明                                               |
| -------------------------------- | -------- | -------------------------------------------------- |
| 上传、解析、语义切片             | 阶段 1   | 支持 Markdown 文本解析                             |
| 图片提取与对象存储               | 阶段 1/2 | 阶段 1 保存基础资源，阶段 2 完善图片清洗和页面引用 |
| BGE-M3 稠密与稀疏嵌入            | 阶段 1   | 由 `inference-service` 统一提供                    |
| Milvus 混合检索、RRF、Reranker   | 阶段 1   | 断崖检测和引用校验同期实现                         |
| 查询改写与 HyDE                  | 阶段 1/2 | 阶段 1 可作为固定可选节点，失败自动降级            |
| 商品名与实体识别                 | 阶段 2   | 导入增强节点，写入实体索引                         |
| Web 搜索与外部研究               | 阶段 3   | 通过受控 web-mcp 或服务端外部检索分支提供          |
| Analytics MCP 只读分析           | 阶段 3   | 基于受控视图、只读副本和脱敏策略                   |
| Workflow Service 与审批          | 阶段 4   | 面向长任务、跨系统集成和后台报告                   |
| 托管 RAG 答案与 SSE              | 阶段 5   | 面向 Web 端或明确需要服务端生成答案的入口          |
| 会话同步与 MongoDB               | 阶段 5   | 确有跨设备同步需求后再确定是否引入                 |
| 多租户 ACL、Kubernetes、全量监控 | 阶段 2/4 | 随企业规模和生产要求推进                           |

### 10.3 后续演进对第一期的约束

1. 从第一期开始保留 `workspace_id`、`document_id`、`document_version`、`generation` 和 `traceId` 字段。
2. `/v1` 接口保持契约稳定，查询响应只扩展字段，尽量避免破坏已有客户端。
3. 本地 Agent 通过 `RemoteKnowledgeProvider` 和工具适配层访问远程能力，后续切换 MCP 或模型网关时不影响本地工具循环。
4. 服务端 `rag_core` 保持纯算法和清晰接口，后续查询编排升级到 LangGraph 或拆分服务时可直接复用。
5. 检索流程中的模型节点通过端口接口注入，后续接入 Model Gateway 时只替换适配器。

## 11. 第一期验收标准

1. 客户端在服务端关闭时可以正常聊天、使用计算器和本地 MCP。
2. 客户端可以配置服务地址与令牌，完成连接测试。
3. 通过 Electron 界面可以上传 Markdown 到服务端知识库。
4. 上传后可以看到解析、切片、向量化和入库进度。
5. Worker 强制退出后任务可以从最近检查点重试，不产生重复索引。
6. 同一文件重复上传命中幂等规则，文档版本和索引代次保持一致。
7. 本地 Agent 能在一次回答中同时使用 `knowledge_search`、`calculator` 和本地 MCP。
8. `/v1/search` 返回片段、页码或章节引用、分数、索引代次和诊断信息。
9. 删除文档或切换版本后，检索结果立即过滤旧内容。
10. 服务端不可用时，客户端明确提示企业知识不可用，本地功能继续运行。
11. `inference-service` 可以独立启动，提供 `/embed` 和 `/rerank` 接口，并支持健康检查。
12. `docker compose` 可以启动第一期完整环境，数据卷重启后保持一致。

## 12. 关键设计决策

| 决策              | 第一期选择                                      | 原因                                             |
| ----------------- | ----------------------------------------------- | ------------------------------------------------ |
| 对话主 Agent 位置 | 仅客户端本地 Python Agent                       | 保留桌面交互、本地工具和离线能力，避免双主控     |
| 服务端角色        | 数据服务与固定 RAG 服务                         | 集中管理企业文档、向量、任务和检索质量           |
| 工具调度          | 本地 Agent ToolHub 统一调度                     | 工具入口单一，便于调试、扩展和权限控制           |
| 服务端运行形态    | FastAPI + Celery 模块化单体                     | 降低部署和联调成本，后续按瓶颈拆分               |
| 导入任务编排      | Redis 队列 + Celery + PostgreSQL 状态机         | 固定 ETL 流程清晰、可重试、可恢复                |
| RAG 查询编排      | 固定步骤流水线                                  | 行为确定、可评测，客户端保留最终回答权           |
| 向量数据库        | Milvus + etcd                                   | 支持稠密与稀疏混合检索                           |
| 权威元数据        | PostgreSQL                                      | 文档、版本、任务和幂等关系清晰                   |
| 缓存与队列        | Redis                                           | 支撑 Celery 队列、进度和短期缓存                 |
| 文件存储          | MinIO                                           | 原始文档、解析结果和图片集中管理                 |
| 会话数据          | 客户端本地存储                                  | 第一期没有多端同步需求，保持链路简单             |
| 本地模型调用      | 沿用现有 OpenAI 兼容客户端                      | 保留当前可用链路，后续由 Model Gateway 接管      |
| 服务端推理        | `inference-service`（第一期必需）               | 统一承载 Embedding/Reranker，支持本地或远端模型  |
| 远程工具协议      | 后续阶段引入 MCP Streamable HTTP 与 MCP Gateway | 第一期用稳定 REST 契约，避免提前建设工具治理平台 |
| 容器编排          | Docker Compose                                  | 一台服务器可完整运行，满足第一阶段交付           |

这份设计以第一期可落地为优先，把企业知识库的数据处理、固定 RAG 检索和本地智能体工具调度放在主链路。完整智库能力保留在后续演进阶段中，通过稳定契约和清晰模块边界逐步扩展。
