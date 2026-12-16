# 工具调用与 Skill 激活

模型通过 Function Calling 返回工具名和参数，Python 决定怎样执行，再按原调用 ID 把结果交回模型。Skill 提供操作说明，并可在激活后公开专属函数。

| 模型看到的名称    | 能力                       | 实际执行位置                             |
| ----------------- | -------------------------- | ---------------------------------------- |
| `activate-skill`  | 激活指定 Skill             | `ToolSession._activate()`                |
| `loan-calculator` | 计算月供、还款总额与总利息 | Python 的 `calculate_loan()`，激活后可见 |
| `meeting-summary` | 按说明整理会议纪要         | 激活后由模型按 Markdown 说明整理         |
| `calculator`      | 四则运算                   | C++ MCP Server，发现后可见               |

## 为什么先激活，再调用

第一次模型请求会带上已发现的基础工具、`activate-skill` 和技能摘要。假设模型首轮只返回 `activate-skill(name="loan-calculator")`，Python 会加载说明和参数结构。第二轮模型才能结合问题给出本金、年利率和期限。

```mermaid
sequenceDiagram
    participant A as Agent
    participant D as DeepSeek
    participant T as ToolSession
    participant F as Python 贷款函数
    A->>D: 问题、技能摘要、首轮工具定义
    D-->>A: activate-skill 请求
    A->>T: execute → _activate
    T-->>A: Skill 说明，注册贷款函数
    A->>D: 说明和更新后的工具定义
    D-->>A: loan-calculator 及计算参数
    A->>T: execute → _execute_one
    T->>F: calculate_loan
    F-->>T: 月供、总额、利息
    T-->>A: 按调用 ID 配对的工具结果
```

首轮只有激活时，`ToolSession.execute()` 中等待执行普通工具的 `ordinary` 列表为空。若模型同一轮明确给出激活和工具调用两条请求，Python 会先处理激活，再执行普通工具，最后按原始调用顺序返回。每次提问创建独立的 `ToolSession`，已激活的工具只在当前请求内有效。

## 代码调用树

```text
Agent.run → ToolHub.open_session
├─ McpClient.discover → 获取基础工具
└─ ToolSession(...) → 加入 activate-skill，创建本次激活表

nodes.ask → DeepSeekModel.complete → bind_tools(session.schemas)
└─ 模型返回 AIMessage.tool_calls

nodes.execute → ToolSession.execute
├─ _activate → 返回 Skill 说明，登记专属工具与参数
└─ asyncio.gather → _execute_one
   ├─ Skill 专属工具 → LocalTool.handler
   └─ MCP 工具 → McpClient.call
返回 nodes.execute → 构造 ToolMessage，对齐 tool_call_id
```

想看首轮有没有计算请求，在 `_activate()` 和 `_execute_one()` 下断点。实际的贷款口径与参数约束在 Python 计算函数中。 [session.py](../python/desktop_agent/tools/session.py) · [loan_calculator.py](../python/desktop_agent/tools/loan_calculator.py)

## 新增 Skill

1. 在 `python/skills/` 添加 UTF-8 Markdown。文件头填写唯一的 `name`、简短的 `description` 和 `tools`，正文写操作步骤。文本整理类用 `tools: []`。 [纯 Markdown 示例](../python/skills/meeting-summary.md)
2. 需要确定性计算时，编写参数模型与函数，在 `REGISTRY` 显式注册，再把工具名写入 Markdown 的 `tools`。默认贷款工具名是 `loan-calculator`，已有自定义 Skill 可继续使用登记过的 `calculate-loan-payment`。 [注册表](../python/desktop_agent/tools/skill_catalog.py)
3. 完整重启客户端后，在 `session.catalog` 检查新技能。文件头无效、名称重复或工具未注册时，执行过程会显示跳过提示。安装版从 `resources/skills` 加载内置技能，也可通过 `SKILLS_DIR` 指定受信任的技能目录。 [贷款 Skill](../python/skills/loan-calculator.md)

知识库上传的 Markdown 用于检索；Skill 加载器读取的是单独配置的技能目录。 [知识库导入链路](50-knowledge-and-services.md#上传与检索)
