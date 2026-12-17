# Markdown 知识库与 RAG

RAG 即检索增强生成。上传 Markdown 时，系统把文档分段并建立索引。提问时，系统从索引里找到相关片段，把原文、来源和问题一起交给模型。

当前工程保留两种知识模式。未配置企业服务时使用本机 SQLite + sqlite-vec，适合离线演示。配置 `KNOWLEDGE_API_URL`、`KNOWLEDGE_API_TOKEN` 和 `KNOWLEDGE_WORKSPACE_ID` 后使用 `server/` 中的第一期企业知识库平台，支持 Markdown 导入、Milvus 混合检索、RRF、Reranker、断崖检测和引用返回。远程模式下本地 Agent 通过 `knowledge_search` 工具按需检索，完整实现与运行方式见 [企业知识库服务端实现与运行指南](86-server-platform-implementation.md)。

## 上传与检索

在聊天窗口打开「知识库」，查看存储位置后点击「上传 Markdown」。可以用访客手册验证。上传后提问「青松馆访客需要提前几天预约？」，展开「执行过程」核对文件来源。 [访客手册](90-sample-visitor-guide.md)

![本机知识库列表，显示文件名、片段数和更新时间](images/knowledge-import.png)

```mermaid
sequenceDiagram
    actor U as 用户
    participant E as Electron
    participant K as Python KnowledgeBase
    participant D as 本机索引或远程知识服务
    participant G as LangGraph
    participant M as DeepSeek
    U->>E: 上传 Markdown
    E->>E: 原生选择文件，校验类型、大小与编码
    E->>K: knowledge.import(name, text)
    K->>D: 保存文档、片段与向量
    D-->>K: 最新文档列表
    K-->>E: mode 和 documents
    U->>E: 输入问题并发送
    E->>G: chat
    alt 本机模式
        G->>K: prepare → search
        K->>D: SQLite 向量查询
        D-->>K: 来源与片段
    else 企业模式
        G->>K: 模型按需调用 knowledge_search
        K->>D: POST /v1/workspaces/{id}/search
        D-->>K: 片段、引用与诊断
    end
    K-->>G: source、text 与引用信息
    G->>M: 带文档片段的消息
```

### 代码调用树

```text
上传
└─ window.api.importKnowledge() → knowledge-handlers.ts
   └─ KnowledgeService.importFile → readMarkdown
      └─ AgentProcess.importKnowledge → StdioServer.dispatch
         └─ KnowledgeBase.import_document
            ├─ 校验 MarkdownDocument
            ├─ 本机 → LocalDocuments.import_document
            └─ 企业 → RemoteDocuments.import_document
               └─ POST /v1/.../uploads → PUT content → POST complete → 轮询导入任务

提问
└─ workflow/nodes.py · prepare
   ├─ 本机模式自动检索 → KnowledgeBase.search → LocalDocuments.search
   ├─ 企业模式向模型提供 knowledge_search 工具
   │  └─ 模型按需调用 RemoteDocuments.search → POST /v1/.../search
   ├─ KnowledgeBase.recall(question, limit=5) → 本地反思记忆
   └─ prompts.conversation → 组装来源、原文与引用 → ask
```

导入时，Electron 只把文件名和 Markdown 正文交给 Python。选文件后没有上传时，先看 `KnowledgeService.importFile()`。本机模式提问没有命中时，看 `prepare()` 中的 `matches`；企业模式没有检索结果时，检查模型是否正确调用了 `knowledge_search`。 [知识库应用服务](../src/main/application/knowledge/knowledge-service.ts) · [检索入口](../agent/desktop_agent/workflow/nodes.py)

## 文档如何进入向量索引

| 阶段          | 实现                                                                                                                                                         |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 校验与文档 ID | 接收 UTF-8（含 BOM）的 `.md` 和 `.markdown`，单份最多 2 MiB，拒绝空文本和二进制内容。文件名经 NFC 规范化、去除首尾空白并忽略大小写后，用 SHA-256 生成文档 ID |
| 切片          | 每段最多 800 个字符，优先在段落、换行或句末断开，相邻段重叠 100 字。文件名也参与索引                                                                         |
| 向量化        | 取中文连续双字、英文单词与数字，用稳定哈希将词频映射为 1024 维浮点向量，SQLite 的 `vec0` 表按余弦距离查询                                                    |
| 更新          | 同名且内容相同则跳过。不同目录的同名文件共享文档 ID，内容变化后一次事务替换文档、片段和向量                                                                  |
| 检索          | 过滤常见问句词元，默认取最多 32 个候选，去重并检查词元交集，最多返回 4 段给工作流                                                                            |

本机和参考知识服务共用这一套逻辑。词频向量适合人名、编号和关键词，缺乏共同词元的同义改写可能漏检。若以后升级语义向量，应按模型名、版本和维度重建索引，验证后再切换。命中文档表示片段已进入模型上下文，回答内容仍需核对。 [切片与向量化](../agent/knowledge_core/documents.py) · [SQLite 检索](../agent/knowledge_core/sqlite_store.py)

## 数据保存与共享范围

| 数据             | 位置                                      | 影响范围                                       |
| ---------------- | ----------------------------------------- | ---------------------------------------------- |
| 聊天记录         | `userData/chat-sessions.json`             | 每个会话最多保留 20 条消息，清空只影响当前会话 |
| 反思事实         | `userData/knowledge.json`                 | 最多保留 200 条，在同一用户的多个会话间召回    |
| 本机文档与向量   | `userData/knowledge.sqlite3`              | 删除后清理索引，原始文件保留                   |
| 企业知识库服务端 | PostgreSQL、MinIO、Milvus                 | 文档元数据、原始 Markdown、解析结果与向量索引  |
| 旧版参考服务     | `KNOWLEDGE_SERVICE_DIR/knowledge.sqlite3` | 单工作区兼容模式，删除影响该工作区所有客户端   |
| 远程检索缓存     | 知识服务进程内存                          | 最多 128 项，60 秒过期，导入或删除后失效       |

命中的片段、聊天历史和反思记忆可能随请求发送给模型。远程检索还会向知识服务发送用户问题。删除索引后，已有聊天和反思事实仍按各自的生命周期保存。本机和远程索引独立维护，切换模式时需要在目标位置导入资料。远端故障时保留原模式，检索失败会在「执行过程」提示，本轮仍可继续聊天。

## 旧版单工作区参考服务 HTTP 契约

第一期企业知识库使用 `/v1` 协议，包含上传会话、导入任务、文档版本和固定 RAG 检索，完整接口见 [服务端实现与运行指南](86-server-platform-implementation.md)。以下契约仅用于兼容 `agent/knowledge_service` 旧版参考服务。

`KNOWLEDGE_API_URL` 填服务根地址。请求使用 Bearer 凭据，JSON 写入和检索请求带 `Content-Length`。客户端拒绝重定向，总时限为 20 秒，响应上限为 4 MiB。 [服务入口](../agent/knowledge_service/app.py) · [远程客户端](../agent/desktop_agent/knowledge/remote_client.py)

| 方法   | 路径              | 请求                                   | 成功响应                                               |
| ------ | ----------------- | -------------------------------------- | ------------------------------------------------------ |
| GET    | `/documents`      | 无                                     | `{"documents":[...]}`                                  |
| PUT    | `/documents/{id}` | `{"name":"手册.md","text":"预约说明"}` | 更新后的列表                                           |
| DELETE | `/documents/{id}` | 无                                     | 更新后的列表                                           |
| POST   | `/search`         | `{"query":"青松馆预约","limit":4}`     | `{"matches":[{"source":"手册.md","text":"预约说明"}]}` |

文档摘要包含 `id`、`name`、非负整数 `chunks` 和含时区的 `updatedAt`。服务检查文件名推导出的 64 位十六进制 ID。认证失败返回 401，文件名与 ID 不一致返回 409，格式错误返回 422。

`Workspace` 用规范化查询的摘要和返回条数作为缓存键。查询、回填、写入和失效共用一把锁，避免旧查询在删除后重新填入缓存。参考服务按单工作区、单进程部署，客户端与服务各用自己的数据库目录。 [workspace.py](../agent/knowledge_service/workspace.py) · [启动和验证](80-deployment.md#共享知识服务)

## 企业接入待办

- [ ] 增加按组织、用户和文档集合授权，补齐审计、限流、数据保留和备份恢复。
- [ ] 多实例部署时接入共享缓存，按租户、权限范围、索引版本和查询摘要隔离，验证权限回收与更新失效。
- [ ] 建立检索评测，比较词频向量、语义嵌入、混合检索和重排。
- [ ] 补齐目标 MCP 服务的握手、会话和鉴权，高影响工具增加审批与幂等键。
- [ ] 接入企业模型网关、短期凭据与密钥托管，配置文档出域规则，并提供记忆清理入口。
