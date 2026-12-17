# 企业知识库服务端实现与运行指南

本文对应 [服务端架构设计](85-server-platform-architecture.md) 的第一期落地实现，说明 `server/` 中已经完成的模块、运行方式、客户端接入配置和验证命令。

## 1. 实现范围

第一期实现坚持客户端唯一对话主 Agent 的边界。

```text
Electron / 本地 Python Agent
├─ 对话规划、工具选择、最终答复
├─ 本地 MCP、Skill、Function Calling
└─ knowledge_search → platform-api /v1/search

服务端
├─ platform-api：文档、上传、任务、固定 RAG
├─ platform-worker：固定导入状态机
├─ inference-service：Embedding 与 Reranker
└─ PostgreSQL、Redis、Milvus + etcd、MinIO
```

服务端不包含第二套对话 Agent、托管答案生成、MCP Gateway 或工作流服务。

## 2. 目录与模块

| 路径                                | 职责                                                               |
| ----------------------------------- | ------------------------------------------------------------------ |
| `server/apps/platform_api`          | FastAPI 入口、Bearer 鉴权、Problem Details、上传、文档、任务、检索 |
| `server/apps/platform_worker`       | Celery Worker、Markdown 解析、切片、向量化、Milvus 入库和发布      |
| `server/services/inference_service` | 必需的推理服务，提供 `/v1/embed` 与 `/v1/rerank`                   |
| `server/packages/rag_core`          | 标题切片、表格线性化、RRF、Sigmoid、断崖检测等纯算法               |
| `server/packages/contracts`         | 平台 API 与推理服务的 Pydantic 契约                                |
| `server/packages/platform_infra`    | PostgreSQL 连接池、MinIO、Milvus、推理 HTTP 客户端和结构化日志     |
| `server/migrations`                 | PostgreSQL 初始迁移                                                |
| `server/compose`                    | 第一期 Docker Compose 与 `.env.example`                            |
| `server/tests`                      | 内存适配器集成测试、算法测试和接口契约测试                         |

## 3. 启动前准备

服务端依赖使用 `uv` 管理，锁定文件为 `server/uv.lock`。

```powershell
uv sync --project server --group dev
```

### 3.1 推理服务模型来源

`inference-service` 是第一期必须启动的组件，支持三种后端：

| 后端       | 适用场景                     | 配置方式                                               |
| ---------- | ---------------------------- | ------------------------------------------------------ |
| `local`    | 服务器有 GPU 或足够 CPU 内存 | 挂载 BGE-M3 与 BGE-Reranker 模型目录                   |
| `remote`   | 无本地模型，调用企业模型 API | 配置 `INFERENCE_REMOTE_EMBEDDING_URL` 等远端地址       |
| `hash_dev` | 无模型时开发联调             | 只产生确定性向量，不具备真实语义理解，禁止用于生产环境 |

即使采用 `remote` 后端，`platform-api` 与 `platform-worker` 仍然统一调用 `inference-service`，不直接拼接模型供应商请求。

## 4. Docker Compose 启动

### 4.1 Docker Desktop 准备

Windows 环境需要安装并启动 Docker Desktop，使用 WSL 2 引擎。确认 Docker 引擎和 Compose 可用：

```powershell
docker desktop status
docker info
docker compose version
```

`docker info` 必须显示 `Server` 信息；如果出现 `dockerDesktopLinuxEngine` 连接失败，先启动 Docker Desktop 并等待 Engine running。仓库的一键脚本会自动完成这一步：

```powershell
npm run platform:start
```

### 4.2 配置与启动

进入 `server/compose`，复制配置并修改凭据：

```powershell
Set-Location server/compose
Copy-Item .env.example .env
```

编辑 `.env`，至少修改以下配置：

1. `PLATFORM_SERVICE_TOKEN`：客户端调用平台 API 的 Bearer Token。
2. `INFERENCE_SERVICE_TOKEN`：平台内部调用推理服务的 Token。
3. `POSTGRES_PASSWORD` 和 `MINIO_SECRET_KEY`。
4. 按实际模型方案设置 `INFERENCE_BACKEND`。
5. 使用本地模型时把 BGE-M3 和 BGE-Reranker 放到 `MODEL_CACHE_DIR` 指向的目录。

启动第一期全部所需容器：

```powershell
docker compose up -d --build
docker compose ps
```

Compose 默认启用 `core` 与 `data` 两个 Profile：

- `data`：PostgreSQL、Redis、etcd、MinIO、Milvus。
- `core`：`inference-service`、`platform-api`、`platform-worker`。
- `tools`：`attu`（Milvus 图形管理界面，生产环境可以移除）。

只有 `platform-api` 暴露对应端口，默认 `8000`。数据库、Milvus、MinIO 和推理服务留在内部网络。

### 4.3 Milvus 与 Attu 检查

Milvus 使用 `milvusdb/milvus:v2.5.5` Standalone 镜像，依赖 `etcd` 保存元数据、`minio` 保存内部对象。它只向 Compose 内部网络提供 `19530`，由 `platform-api` 和 `platform-worker` 通过 `http://milvus:19530` 访问。

检查容器：

```powershell
docker compose ps milvus etcd minio
docker compose logs --tail=100 milvus
```

Attu 作为 `tools` Profile 中的 `attu` 服务交给 Compose 管理，与其他容器同属 `desktop-agent-platform` 项目，默认监听 `127.0.0.1:7000`，连接地址为 `milvus:19530`。启动或重建 Attu：

```powershell
docker compose --profile data --profile tools up -d attu
```

进入集合 `kb_chunks_v1` 后：

1. `Schema` 查看 `dense_vector`、`sparse_vector` 及过滤字段。
2. `数据` 查看切片实体，建议筛选 `is_active == true`。
3. `向量搜索` 验证召回结果。

Milvus 和 etcd 分别持久化在 `desktop-agent-platform_milvus_data` 与 `desktop-agent-platform_etcd_data` 命名卷中。执行 `docker compose down` 保留卷，执行 `docker compose down -v` 会删除 Milvus 向量和全部数据卷。

## 5. 客户端接入配置

在启动 Electron 的终端设置以下环境变量：

```powershell
$env:KNOWLEDGE_API_URL = 'http://127.0.0.1:8000'
$env:KNOWLEDGE_API_TOKEN = '与 PLATFORM_SERVICE_TOKEN 相同的凭据'
$env:KNOWLEDGE_WORKSPACE_ID = 'default'
npm run dev
```

`KNOWLEDGE_WORKSPACE_ID` 留空时继续使用旧版 `/documents` 单工作区参考服务。设置后使用新版 `/v1` 企业知识库协议。

上述三个变量也可以写入 `config/app.config.local.json` 的 `knowledgeApiUrl`、`knowledgeApiToken`、`knowledgeWorkspaceId` 字段。需要一键启动 Docker Desktop、服务端、Attu 和 Electron 时，在仓库根目录执行 `npm run dev:full`；只启动服务端环境执行 `npm run platform:start`。

接入后的行为：

1. Electron 知识库面板可上传 Markdown。
2. Electron Main 读取 Markdown 文件名和正文，通过 stdio 交给本地 Python Agent。
3. 本地 Agent 通过 `/v1/workspaces/default/uploads` 完成三步上传并轮询导入任务。
4. 远程模式下，知识库不作为 `prepare` 阶段的固定前置检索，模型根据问题决定是否调用 `knowledge_search`。
5. `knowledge_search` 通过 `/v1/workspaces/default/search` 返回片段、来源和引用信息，最终答案仍由本地 Agent 生成。

## 6. 服务端流程说明

### 6.1 上传与导入

```text
POST /v1/workspaces/{workspaceId}/uploads
→ PUT /v1/uploads/{uploadId}/content
→ POST /v1/uploads/{uploadId}/complete
→ 生成文档版本与导入任务
→ Outbox / Redis 队列
→ platform-worker 固定状态机
→ PostgreSQL 切换活动版本
→ Milvus 激活新版本向量
```

导入阶段依次为：

```text
VALIDATING → PARSING → NORMALIZING → CHUNKING
→ EMBEDDING → INDEXING → VALIDATING_INDEX → PUBLISHING
```

每个阶段都会在 `import_job_steps` 记录状态、尝试次数、耗时和错误码。临时故障进入 Celery 退避重试，超过重试上限后标记失败。用户取消后 Worker 在下个阶段检查点停止。

### 6.2 固定 RAG 检索

```text
query
→ 活动索引代次校验
→ 可选查询改写（固定节点）
→ 查询 Embedding
→ Milvus 稠密 + 稀疏混合召回
→ 可选 HyDE 分支
→ RRF 多路融合
→ Reranker 重排
→ 活动版本二次过滤
→ 断崖检测与动态 TopK
→ 返回证据和诊断
```

查询改写与 HyDE 只在配置了 `PLATFORM_LLM_*` 且请求开启对应选项时运行。任一步失败都会记录降级原因并回退，不影响本地 Agent 继续生成回答。

### 6.3 版本与一致性

1. PostgreSQL 是文档版本和任务状态的权威来源。
2. 新版本向量先写入 `is_active=false`，再发布数据库版本。
3. 检索结果回到 PostgreSQL 二次校验活动版本，防止并发删除或切换返回旧内容。
4. 旧版本向量在发布后清理，清理失败只记录告警，数据库过滤仍然生效。
5. Outbox 负责在入队失败时补偿投递导入任务。

## 7. 已实现 API

接口统一使用 `/v1` 前缀，除健康检查外都需要 `Authorization: Bearer <token>`。

| 方法   | 路径                                                          | 说明                         |
| ------ | ------------------------------------------------------------- | ---------------------------- |
| GET    | `/v1/health`                                                  | 存活检查                     |
| GET    | `/v1/ready`                                                   | 数据库、Milvus、推理就绪检查 |
| GET    | `/v1/capabilities`                                            | 能力声明                     |
| GET    | `/v1/workspaces`                                              | 工作空间列表                 |
| POST   | `/v1/workspaces/{workspaceId}/uploads`                        | 创建上传会话                 |
| PUT    | `/v1/uploads/{uploadId}/content`                              | 写入原始文件                 |
| POST   | `/v1/uploads/{uploadId}/complete`                             | 完成上传并创建导入任务       |
| GET    | `/v1/workspaces/{workspaceId}/documents`                      | 文档列表                     |
| GET    | `/v1/workspaces/{workspaceId}/documents/{documentId}`         | 文档版本详情                 |
| DELETE | `/v1/workspaces/{workspaceId}/documents/{documentId}`         | 软删除文档                   |
| POST   | `/v1/workspaces/{workspaceId}/documents/{documentId}/reindex` | 重建索引                     |
| GET    | `/v1/workspaces/{workspaceId}/import-jobs/{jobId}`            | 导入任务状态                 |
| GET    | `/v1/workspaces/{workspaceId}/import-jobs/{jobId}/events`     | SSE 任务事件                 |
| POST   | `/v1/workspaces/{workspaceId}/import-jobs/{jobId}/cancel`     | 取消任务                     |
| POST   | `/v1/workspaces/{workspaceId}/import-jobs/{jobId}/retry`      | 重试任务                     |
| POST   | `/v1/workspaces/{workspaceId}/search`                         | 固定 RAG 检索                |

错误响应统一为 Problem Details，带 `traceId`，非法输入不会回显原始请求内容。

上传完成 `/uploads/{uploadId}/complete` 与重建索引接口支持 `Idempotency-Key` 请求头，同一凭据下重复提交返回首次结果，避免网络重试创建多个导入任务。

## 8. 验证命令

### 8.1 服务端测试与静态检查

```powershell
uv run --project server ruff check server
uv run --project server ruff format --check server
uv run --project server pytest server/tests -q
```

### 8.2 客户端回归

```powershell
npm run agent:check
npm run check
npm run test:main
```

### 8.3 Compose 配置检查

```powershell
docker compose -f server/compose/compose.yaml --env-file server/compose/.env.example config --quiet
```

### 8.4 基础接口检查

```powershell
$headers = @{ Authorization = "Bearer $env:KNOWLEDGE_API_TOKEN" }
Invoke-RestMethod -Uri "http://127.0.0.1:8000/v1/health"
Invoke-RestMethod -Uri "http://127.0.0.1:8000/v1/workspaces" -Headers $headers
```

## 9. 第一期暂未实现的能力

以下能力保留在后续阶段，当前代码不会提供对应路由或容器：

1. 服务端对话 Agent、托管 `/v1/workspaces/{workspaceId}/answer` 和流式答案生成。
2. MCP Gateway、远程 MCP Server 和远程工具动态目录。
3. Workflow Service、审批流和后台业务 Agent。
4. OIDC、多租户权限矩阵、文档 ACL 和复杂密级策略。
5. MongoDB 会话同步。
6. 商品名、实体名识别集合以及扫描件 OCR 解析器。
7. Kubernetes、全量 OpenTelemetry、Loki 与 Tempo。

现有 `agent/knowledge_service` 旧版单工作区参考服务仍保留，用于本机演示和兼容旧协议。
