# 一次聊天请求的完整链路

从窗口点击「发送」开始，可以分三段跟踪。渲染进程把问题交给 Electron 主进程，主进程把请求写入 Python 子进程的标准输入，Python 用 LangGraph 执行后把事件写回标准输出。

## 从发送到回复

```mermaid
sequenceDiagram
    actor U as 用户
    participant W as Renderer 与 Preload
    participant E as Electron 主进程
    participant P as Python StdioServer
    participant G as LangGraph
    U->>W: 点击发送
    W->>E: chat(message, sessionId)
    E->>E: 启动任务并读取会话历史
    E->>P: stdin · chat 请求
    P->>G: Agent.run → graph.ainvoke
    loop 执行工作流
        G-->>P: token 文本、step 执行记录
        P-->>E: stdout · 带 requestId 的事件
        E-->>W: chat-token / chat-step
    end
    G-->>P: reply、steps、metrics
    P-->>E: stdout · done
    E->>E: 保存完整问答
    E-->>W: 返回最终结果
```

主进程启动时注册 IPC 回调，窗口的首次聊天或知识库操作按需启动 Python。聊天历史随 `chat` 发送，`/clear` 由主进程直接处理。Python 的 `serve()` 在线程池阻塞读取一行标准输入，读到数据后回到 Python 主线程。`accept()` 在该线程的事件循环登记协程，随后返回读下一条命令。

### 代码调用树

```text
渲染进程  chat-controller.ts · send()
└─ window.api.chat(message, sessionId)
   └─ preload/index.ts · ipcRenderer.invoke
      └─ Electron 主进程 · chat-handlers.ts
         └─ ChatService.send → TaskManager.run
            ├─ /clear → SessionService.clear
            └─ 普通聊天 → ChatService.askAgent
               ├─ SessionService.history
               ├─ AgentProcess.request → child.stdin.write(frame)
               │  └─ Python · StdioServer.serve → accept
               │     └─ asyncio.create_task(_run(request))
               │        └─ _run → dispatch → Agent.run
               │           ├─ ToolHub.open_session
               │           └─ graph.ainvoke → 运行图节点
               └─ 收到最终答复后 → SessionService.recordTurn
```

### 跟着断点走

| 想看的信息                  | 断点与变量                                                                                                                                             |
| --------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 页面发送了什么              | `window.api.chat(...)`，看 `text` 和 `sessionId`。 [chat-controller.ts](../src/renderer/src/features/chat/chat-controller.ts)                          |
| Electron 写给 Python 的数据 | `child.stdin.write(frame, ...)`，看 `frame` 和 `requestId`。 [agent-process.ts](../src/main/infrastructure/agent/agent-process.ts)                     |
| Python 是否收到、在哪分流   | `self.accept(line)` 看原始行，聊天分支的 `Chat.model_validate(data)` 查看解析后的数据。 [stdio_server.py](../python/desktop_agent/ipc/stdio_server.py) |
| Agent 选择了哪个节点        | `graph.ainvoke` 看初始状态，`_after_model()` 看工具请求，`_after_tools()` 看是否进入反思。 [graph.py](../python/desktop_agent/workflow/graph.py)       |
| 最终结果何时返回            | Python `send(key, "done", result)` 返回结果。Electron 的 `AgentProcess.dispatch()` 用 `requestId` 找回对应请求。                                       |

Electron 停在写管道处时按 F5 继续，再看 Python 的断点。`create_task()` 把任务交给事件循环，可直接在 `_run()` 下断点继续。 [联合调试的启动方式](70-development-and-debugging.md#vs-code-联合调试)

## LangGraph 节点如何跳转

`build_graph()` 在 Agent 初始化时编译。每次提问使用新的 `State` 和 `RunContext`。`State` 保存问题、历史、模型消息和轮数，各节点返回更新后的字段。`RunContext` 保存模型、知识库、本次工具会话和推送回调。 [state.py](../python/desktop_agent/workflow/state.py)

```mermaid
flowchart TD
    S([开始]) --> P["prepare · 检索并组装上下文"]
    P --> A["ask · 请求模型"]
    A -->|"无工具请求"| Z([结束])
    A -->|"有工具请求"| X["execute · 执行并配对"]
    X -->|"有普通工具结果且开启反思"| R["reflect · 判断信息是否足够"]
    X -->|"其他情况"| N{"还有决策轮次吗"}
    R -->|"需要继续或反思失败"| N
    R -->|"信息足够"| F["finalize · 生成最终回答"]
    N -->|"有"| A
    N -->|"无"| L["exhausted · 返回上限提示"]
    F --> Z
    L --> Z
```

- `metrics.rounds` 只统计 `ask`，最多六轮。`reflect` 和 `finalize` 各自调用模型。普通问答通常请求一次模型，典型房贷流程会经过两次 `ask`、一次 `reflect` 和一次 `finalize`。
- `DeepSeekModel.complete()` 用 LangChain 的 `bind_tools()` 与 `astream()` 合并流式文字和工具参数。收到首个分片前，连接错误、HTTP 429 和 5xx 可退避重试两次。收到分片后发生中断会返回错误，避免重复输出或重放请求。 [deepseek_model.py](../python/desktop_agent/deepseek_model.py)
- `steps` 记录界面可见的执行事件。一个节点可以写多条日志，比如激活 Skill 时分别记录激活和加载工具。 [工具激活过程](30-agent-tools-and-skills.md)

## Electron 与 Python 的 stdio 消息

请求和事件都是 UTF-8 JSON，每行一条。Electron 写 stdin，Python 写 stdout，诊断走 stderr。下面是一次问候的简化消息。

```jsonl
{"v":1,"requestId":"r1","command":"chat","payload":{"message":"你好","history":[]}}
{"v":1,"requestId":"r1","type":"step","data":"发现 0 个基础工具：无"}
{"v":1,"requestId":"r1","type":"token","data":"您好"}
{"v":1,"requestId":"r1","type":"done","data":{"reply":"您好","steps":["发现 0 个基础工具：无"],"metrics":{"rounds":1}}}
```

| 命令               | payload                    | 正常结果                       |
| ------------------ | -------------------------- | ------------------------------ |
| `chat`             | `message`、`history`       | `reply`、`steps`、`metrics`    |
| `knowledge.list`   | 空对象                     | `mode`、`documents`            |
| `knowledge.import` | `name`、`text`             | 导入后的知识库快照             |
| `knowledge.delete` | `id`                       | 删除后的知识库快照             |
| `cancel`           | 沿用目标请求的 `requestId` | 已运行的目标任务结束并报告取消 |

`sessionId` 由 Electron 用于定位会话和任务，`requestId` 由 `AgentProcess` 为每次跨进程请求生成。完整字段与限制见协议定义。 [protocol.py](../python/desktop_agent/ipc/protocol.py)

## 停止、超时和重启

点击「停止」时，`TaskManager.cancel(sessionId)` 触发取消信号。`AgentProcess` 释放本地等待，并用目标 `requestId` 向 Python 发 `cancel`。`StdioServer.accept()` 找到协程后调用 `task.cancel()`。Electron 会忽略迟到的事件，已显示的部分答复留在页面，取消的问答不会写入历史。

| 范围     | Python 执行时限 | Electron 等待时限 |
| -------- | --------------- | ----------------- |
| 聊天     | 330 秒          | 360 秒            |
| 文档操作 | 75 秒           | 90 秒             |

进程异常退出时，未完成请求会收到错误，下一次请求重新启动 Python。取消和重启不会回滚已经写入的文件或事务。会话、记忆和文档的保存位置见 [数据边界](50-knowledge-and-services.md#数据保存与共享范围)。

`TaskManager` 保存最近一次任务的状态快照，状态为 `queued`、`running`、`succeeded`、`failed` 或 `cancelled`。 [task-manager.ts](../src/main/application/tasks/task-manager.ts)
