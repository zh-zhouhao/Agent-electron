# Agent 智能体整体技术架构总结

读代码时先分清三个问题。谁负责接收按钮事件？下一步由哪个节点决定？真正的计算在哪个进程执行？下面从一次发送开始梳理。

## 1. 启动时注册，点击时执行

[主入口](../src/main/index.ts) 在 `app.whenReady()` 里调用 [createServices](../src/main/bootstrap/create-services.ts)，组装聊天、知识库、会话服务，注册 IPC 后再打开窗口。此时主进程等待用户操作。首次聊天或打开知识库才会启动 Python，首次发现本地工具才会启动 C++。后续提问复用两个子进程。

```mermaid
sequenceDiagram
    actor U as 用户
    participant W as Renderer 与 Preload
    participant E as Electron 主进程
    participant P as Python StdioServer
    participant G as LangGraph
    participant K as 知识库
    participant L as DeepSeek
    participant T as ToolSession
    U->>W: 输入问题并点击发送
    W->>E: chat(message, sessionId)
    E->>E: ChatService.send → TaskManager.run → SessionService.history
    E->>P: chat 帧，带独立 requestId
    P->>G: Agent.run / graph.ainvoke
    G->>K: 检索文档、召回记忆
    K-->>G: 来源、片段和相关事实
    loop 最多六次决策
        G->>L: 消息和本轮工具定义
        alt 模型请求工具
            L-->>G: tool_calls
            G->>T: 执行技能激活或普通调用
            T-->>G: 按 tool_call_id 对齐的结果
            opt 普通工具且已开启反思
                G->>L: 单独请求 JSON 反思
                L-->>G: 是否继续、已知事实、追问方向
                G->>K: 本地保存提炼的事实
            end
        else 模型直接答复
            L-->>G: 流式文字并结束决策
        end
    end
    opt 反思认为资料足够
        G->>L: 关闭工具生成最终回答
        L-->>G: 流式文字
    end
    G-->>P: 最终回答、执行步骤与指标
    P-->>E: done
    E->>E: SessionService.recordTurn 保存完整问答
    E-->>W: 返回 ChatReply
```

图中省略了两类实时事件。模型每生成一段正文，Python 都可发出 `token`。发现工具、命中文档、激活技能和执行工具时发出 `step`。两者都在 `done` 之前到达。反思 JSON 留在工作流内部。

## 2. 对照这棵调用树打断点

```text
src/renderer/src/features/chat/chat-controller.ts · initChat → send
└─ window.api.chat(message, sessionId)
   └─ src/preload/index.ts · invoke('chat', ...) → ipcRenderer.invoke(IPC.chat, ...)
      └─ chat-handlers.ts · handleRequest('chat', ...) 登记的回调
         └─ ChatService.send → TaskManager.run(sessionId, operation)
            ├─ /clear → SessionService.clear → 直接返回
            └─ 普通问题 → ChatService.askAgent
               ├─ SessionService.history → SessionStore.getHistory
               ├─ AgentProcess.chat → request('chat', ...)
               │  ├─ start → 首次 spawn → 写入 JSON 行
               │  └─ python/desktop_agent/__main__.py · main
               │     └─ StdioServer.serve → accept → _run → dispatch
               │        └─ workflow/graph.py · Agent.run
               │           ├─ ToolHub.open_session → 发现工具、创建独立技能状态
               │           └─ graph.ainvoke → 执行各个节点
               └─ signal.throwIfAborted → SessionService.recordTurn → SessionStore.saveHistory
```

**调试一轮问答时，建议依次设置三个断点。**

1. 在 [send](../src/renderer/src/features/chat/chat-controller.ts) 的 `window.api.chat` 处查看问题和当前会话 ID。此时页面已经订阅正文和执行步骤。
2. 在 [聊天处理器](../src/main/interfaces/ipc/chat-handlers.ts) 的 `chat.send` 处查看主进程收到的参数。`registerChatHandlers` 只在启动时执行，后续提问会进入它注册的回调。
3. 在 [ChatService.askAgent](../src/main/application/chat/chat-service.ts) 的 `this.agent.chat` 处查看送往 Python 的历史。在 `recordTurn` 处查看最终答复。发送 `/clear` 或中途停止时不会写入这一轮问答。

流式事件走另一条返回路径。`AgentProcess.dispatch` 通过 `requestId` 找回请求回调，`ChatService` 忽略取消后到达的文字，主进程向原页面发送 `chat-token` 和 `chat-step`。渲染进程的 [createChatTurn](../src/renderer/src/features/chat/chat-turn.ts) 负责局部渲染与终态校准。

## 3. LangGraph 如何决定下一步

先打开 [build_graph](../python/desktop_agent/workflow/graph.py) 看边，再打开 [nodes.py](../python/desktop_agent/workflow/nodes.py) 看每一步如何改变状态。图只编译一次，每次提问创建独立的 `RunContext`。

```mermaid
flowchart TD
    A[prepare 召回上下文] --> B[ask 请求模型]
    B -->|无工具| END1[返回正文]
    B -->|有工具| C[execute 执行与配对]
    C -->|只有激活或关闭反思| E{还有决策轮次吗}
    C -->|已执行普通工具且开启反思| D[reflect 反思]
    D -->|信息不足或反思失败| E
    D -->|信息足够| F[finalize 流式收尾]
    E -->|有| B
    E -->|无| X[exhausted 返回上限提示]
```

- [State](../python/desktop_agent/workflow/state.py) 包含原始问题、历史、消息、已知事实、工具结果和决策轮数。节点返回发生变化的字段。
- `RunContext` 持有本轮回调、工具会话、知识库及模型连接。`metrics.rounds` 仅统计 `ask`，反思与收尾另行调用模型。`duplicateToolCalls` 统计重复的工具名，不比较参数。
- 普通问答通常调用模型一次。典型房贷流程包含两次 `ask`、一次 `reflect` 和一次 `finalize`，共四次请求。只请求激活的那轮不会触发反思。
- [DeepSeekModel.complete](../python/desktop_agent/deepseek_model.py) 使用 `ChatDeepSeek.bind_tools` 和 `astream`。LangChain 合并分片，应用校验参数完整性，再把 `AIMessage.tool_calls` 交给工具层。模型请求在收到首个分片前对连接错误、429 和 5xx 最多退避重试两次。已收到分片时中断就报告失败，防止重放。

## 4. 停止、超时与故障

```text
点击停止 → window.api.cancelChat → cancel-chat → ChatService.cancel → TaskManager.cancel(sessionId)
  → AbortController.abort()
  → AgentProcess 结束本地等待 + 向 Python 发送同一 requestId 的 cancel
  → StdioServer.accept → asyncio.Task.cancel()
  → 中断模型流、部分工具的等待与后续图节点
```

聊天总时限由 Python 的 330 秒与 Electron 的 360 秒保护，文档操作分别为 75 秒与 90 秒。工具有单独的超时和重试策略。停止不会撤回已发生的写入，也不能保证远端业务停止执行。中断同步文件或数据库线程的等待时，已开始的事务仍可能完成。

`TaskManager` 保留最后的 `queued / running / succeeded / failed / cancelled` 快照。已取消的部分答复仅显示在本次页面。聊天历史保留最近 20 条消息，反思记忆在不同会话之间共享。清空或删除会话都不会删除知识库。

**继续阅读** [工具调用与 Skill](agent-tools-and-skills.md) · [Python 到 C++](agent-to-mcp-server.md) · [检索实现](knowledge-and-services.md) · [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api) · [LangChain DeepSeek](https://docs.langchain.com/oss/python/integrations/chat/deepseek)
