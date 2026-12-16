# Markdown 知识库、RAG 与共享服务

RAG 即检索增强生成。先从资料中找到和问题相关的片段，再把片段连同来源交给模型生成回答。导入文档不会训练模型，也不会安装 Skill。

## 1. 从上传到回答

点击聊天窗口上方的「知识库」，先确认标题旁的存储位置，再点击「上传 Markdown」。下图是桌面集成测试导入访客手册后的实际界面。

![上传后的本地知识库面板，显示文件名、片段数和更新时间](images/knowledge-import.png)

```mermaid
sequenceDiagram
    actor U as 用户
    participant E as Electron
    participant K as KnowledgeBase
    participant H as 可选 FastAPI 服务
    participant D as 所选存储的 SQLite
    participant G as LangGraph
    participant M as DeepSeek
    U->>E: 知识库 → 上传 Markdown
    E->>E: 原生选文件，检查格式和字节数
    E->>K: knowledge.import(name, text)
    alt 配置了知识服务
        K->>H: PUT /documents/{id}
        H->>D: 事务替换文档与向量
        H->>H: 清空共享检索缓存
        H-->>K: 最新列表
    else 本机存储
        K->>D: 事务替换文档与向量
    end
    K-->>E: mode 和 documents
    U->>E: 输入问题
    E->>G: chat
    G->>K: prepare → search
    alt 远程模式
        K->>H: POST /search
        H-->>K: 缓存命中或重新查询
    else 本机模式
        K->>D: 近邻检索与候选过滤
    end
    K-->>G: source 与 text
    G->>M: 附带文档片段的问题
    M-->>G: 流式回复或工具请求
```

### 上传调用树

```text
src/renderer/src/features/knowledge/knowledge-controller.ts · initKnowledge
└─ window.api.importKnowledge → ipcRenderer.invoke(IPC.importKnowledge)
   └─ main/interfaces/ipc/knowledge-handlers.ts · 导入回调
      ├─ dialog.showOpenDialog → 取消时返回 null
      └─ KnowledgeService.importFile
         ├─ readMarkdown → 检查类型、大小和 UTF-8 编码
         └─ AgentProcess.importKnowledge → request('knowledge.import', {name, text})
            └─ StdioServer.dispatch → KnowledgeBase.import_document
               ├─ MarkdownDocument.parse → 文件名标准化、大小和正文校验
               ├─ 本机 → LocalDocuments.import_document
               │  ├─ split_markdown → tokenize → vectorize
               │  └─ 写入 documents、chunks、vectors，返回最新列表
               └─ 企业 → RemoteDocuments.import_document
                  └─ PUT /documents/{id} → Workspace.import_document → LocalDocuments
```

排查导入问题时，先看[文件选择结果](../src/main/interfaces/ipc/knowledge-handlers.ts)，再跟进 [KnowledgeService.importFile](../src/main/application/knowledge/knowledge-service.ts)。[readMarkdown](../src/main/infrastructure/filesystem/markdown-reader.ts) 读取成功后只返回文件名和正文。绝对路径留在 Electron 主进程。

### 提问调用树

```text
workflow/nodes.py · prepare
├─ KnowledgeBase.search(question, limit=4)
│  ├─ 本机 → LocalDocuments.search → vec0 余弦距离排序 → 过滤误命中
│  └─ 企业 → POST /search → Workspace.search → 共享缓存或向量库
├─ KnowledgeBase.recall(question, limit=5) → 本地反思记忆
└─ prompts.conversation → 组装来源与片段 → ask → DeepSeekModel.complete
```

## 2. 本地向量数据库如何工作

桌面端通过 [KnowledgeBase](../python/desktop_agent/knowledge/knowledge_base.py) 选择存储位置。本机模式和参考知识服务都复用 [knowledge_core](../python/knowledge_core)。若要更改文档切片策略，在这里修改一次即可。企业 API 请求封装在 [remote_client.py](../python/desktop_agent/knowledge/remote_client.py)，本机反思记忆保存在 [reflection_memory.py](../python/desktop_agent/knowledge/reflection_memory.py)。

1. **校验与身份**。允许 UTF-8 的 `.md` 和 `.markdown`，兼容 BOM，单份上限 2 MiB。不接收空文件和二进制内容。文件名经 NFC 规范化、去除首尾空白、忽略大小写后，用 SHA-256 计算文档 ID。不同目录中的同名文档会互相更新，上传前请检查文件名。
2. **切片**。每段最多 800 个字符，优先在段落、换行或句末断开，相邻段重叠 100 字。文件名也参与索引。同名同内容跳过重复导入。替换时一次事务更新文档、片段和向量，失败时保留旧版。
3. **向量化**。[documents.py](../python/knowledge_core/documents.py) 取中文连续双字、英文单词与数字，使用稳定的带符号哈希把词频映射为 1024 维浮点向量。SQLite 的 `vec0` 虚拟表保存向量，使用余弦距离检索。无需下载嵌入模型，也没有额外的嵌入 API 费用。
4. **检索与引用**。[sqlite_store.py](../python/knowledge_core/sqlite_store.py) 过滤常见问句词元，取最多 32 个候选，去重并检查原文词元交集，返回最多 4 段。界面的执行过程列出命中的文档名，模型被要求引用真实来源。检索命中只证明材料已提供给模型，回答仍需核对。
5. **局限**。离线词频向量适合名称、编号和关键词检索。无共同词元的同义改写可能漏检。若升级语义嵌入，需要给索引记录模型名、版本和维度，用新模型重新向量化全部文档，验证后整体切换。不要混用两套向量空间。

## 3. 资料与记忆的边界

| 数据             | 保存方式                                  | 删除与共享范围                                      |
| ---------------- | ----------------------------------------- | --------------------------------------------------- |
| 聊天记录         | Electron `userData/chat-sessions.json`    | 每个会话最多 20 条消息，清空只影响当前会话          |
| 反思产生的事实   | 本机 `userData/knowledge.json`            | 兼容旧版，最多 200 条，在同一用户的多个会话之间召回 |
| 本机文档与向量   | `userData/knowledge.sqlite3`              | 删除清理文档和向量，原始文件保留                    |
| 服务端文档与向量 | `KNOWLEDGE_SERVICE_DIR/knowledge.sqlite3` | 同一工作区所有客户端共享，删除影响其他成员          |
| 共享检索缓存     | 工作区服务进程内存                        | 最多 128 项、有效 60 秒，写入或删除立即失效         |

删除索引不会抹去已有聊天内容或已保存的反思事实。文档片段、历史和记忆可能被发送到模型。服务模式还会把用户问题传给知识服务。切换模式不会自动同步之前的文件，企业服务故障时也不会偷偷写回本地。检索失败会在执行过程中提示，本轮仍可进行普通聊天。

## 4. 企业服务的最小 HTTP 契约

示例服务 [knowledge_service/app.py](../python/knowledge_service/app.py) 使用 Bearer 凭据，所有请求和响应均为 JSON。写入和查询请求应带 `Content-Length`。`KNOWLEDGE_API_URL` 填服务根地址。客户端拒绝跳转，限制 20 秒总时长和 4 MiB 响应。

| 方法   | 路径              | 请求                                               | 成功响应                                                           |
| ------ | ----------------- | -------------------------------------------------- | ------------------------------------------------------------------ |
| GET    | `/documents`      | 无                                                 | `{"documents":[...]}`                                              |
| PUT    | `/documents/{id}` | `{"name":"手册.md","text":"青松馆提前 17 天预约"}` | 更新后列表                                                         |
| DELETE | `/documents/{id}` | 无                                                 | 更新后列表                                                         |
| POST   | `/search`         | `{"query":"青松馆预约","limit":4}`                 | `{"matches":[{"source":"手册.md","text":"青松馆提前 17 天预约"}]}` |

文档摘要包含 `id`、`name`、非负整数 `chunks`、带时区的 ISO 时间 `updatedAt`。示例服务检查文件名推导的 64 位十六进制 ID。认证失败返回 401，文件名与 ID 不一致返回 409，格式错误返回 422。

[Workspace](../python/knowledge_service/workspace.py) 用规范化问题的摘要和返回上限作为缓存键。查询、回填、写入和失效共享一把锁，避免旧查询在删除后把数据写回缓存。服务仅适用于单工作区、单进程和互信用户。客户端和服务不得同时直接修改同一份数据库。

## 5. 后续企业接入 TODO

- [ ] 按组织、用户和文档集合做鉴权，区分上传、检索和删除权限。加入审计、限流、备份恢复和数据保留策略。
- [ ] 多实例时将缓存迁往 Redis 等共享服务，键包含租户、权限范围、索引版本与查询摘要。验证权限回收和更新失效。
- [ ] 以真实业务问题建立召回评测，比较现有向量、语义嵌入、关键词混合检索和重排。大规模文档改用合适的服务端向量索引。
- [ ] 对接目标企业的 MCP 服务并补齐其握手、会话和鉴权约定。对高影响工具增加审批和幂等键。当前远程适配器仅实现本工程的简化工具协议。
- [ ] 接入企业模型网关、短期凭据和密钥托管。配置文档出域策略，决定哪些片段允许发往外部模型，补充用户可控的记忆清理入口。

启动方式见 [部署手册](deployment.md)。
