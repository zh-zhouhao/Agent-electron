# Agent 的工具调用与 Skill 激活链路

**Skill 定义做事步骤，Tool 执行函数，MCP 连接外部工具。** 在这个工程里，Skill 的激活入口也以函数形式提供给模型，因此要通过调用名判断发生了什么。

| 名字              | 来源                           | 实际执行位置                               |
| ----------------- | ------------------------------ | ------------------------------------------ |
| `activate-skill`  | Python 构造的函数定义          | `ToolSession._activate` 加载说明并公开函数 |
| `loan-calculator` | 同名 Markdown 与本地函数注册表 | `calculate_loan` 根据固定公式计算          |
| `meeting-summary` | 只包含 Markdown 的 Skill       | 激活后模型读取说明并总结，无同名函数       |
| `calculator`      | C++ 返回的基础工具             | Python 发起 MCP 请求，C++ 求值             |

## 1. 时序图

```mermaid
sequenceDiagram
    participant A as Agent
    participant S as ToolSession
    participant D as DeepSeek
    participant F as Python 贷款函数
    participant C as MCP 服务
    A->>S: ToolHub.open_session
    S->>C: tools/list（未命中缓存）
    C-->>S: calculator 等
    A->>D: 首轮 tools 和技能目录
    alt 直接使用基础工具
        D-->>A: calculator(a=6,b=7,op=mul)
        A->>S: execute
        S->>C: tools/call
        C-->>S: 42
        S-->>A: 工具结果
    else 房贷请求
        D-->>A: activate-skill(name=loan-calculator)
        A->>S: _activate
        S-->>A: 操作说明，增加专属函数
        A->>D: 说明和更新后的 tools
        D-->>A: loan-calculator(principal, annualRate, years)
        A->>S: execute
        S->>F: calculate_loan
        F-->>S: 月供、总额、利息
        S-->>A: 工具结果
    end
    A->>D: 可选反思与最终答复
    D-->>A: 回答
```

## 2. 代码调用树

```text
desktop_agent/workflow/graph.py · Agent.run
├─ tools/hub.py · ToolHub.open_session
│  ├─ McpClient.discover → 提取 MCP 工具的参数和描述
│  └─ ToolSession(...) → 加入 activate-skill，初始化本次请求的空激活表
└─ workflow/nodes.py
   ├─ prepare → conversation → 将技能摘要加入初始提示
   ├─ ask → DeepSeekModel.complete → bind_tools(session.schemas) → astream
   ├─ execute → tools/session.py · ToolSession.execute
   │  ├─ _activate → 读取 skill.instructions，按名称注册本地工具
   │  ├─ asyncio.gather → _execute_one
   │  │  ├─ 已激活 → LocalTool.handler → loan_calculator.py · calculate_loan
   │  │  └─ 已发现 → McpClient.call → transport.exchange
   │  └─ 按调用顺序生成 ToolMessage(tool_call_id=原调用 ID)
   └─ _after_tools → reflect / ask / exhausted
```

第一次模型返回的参数可能只有 `{"name":"loan-calculator"}`。此时没有本金、利率和年限，也没有执行贷款函数的请求。因此 `ordinary` 列表为空。激活后模型读取完整步骤和参数结构，下一次才能根据问题提取所需字段，或者向用户追问。若同一轮明确给出激活和计算两条指令，Python 会先激活，再执行本轮普通调用，最后按原始 ID 顺序交回。

每次新提问使用独立的 `ToolSession`。复用的是模型连接、MCP 客户端和工具目录缓存。上轮激活过的技能不会泄露给其他问题。

## 3. 如何新增 Skill

1. 在 [python/skills](../python/skills) 添加 UTF-8 Markdown。参照 `meeting-summary.md` 的文件头，填写唯一的 `name`、简短 `description` 和 `tools: []`，正文写操作步骤。重启客户端，检查技能是否出现在 `session.catalog`。
2. 只涉及文本整理、表达格式时，到这里就能使用。需要确定性计算时，参照 [loan_calculator.py](../python/desktop_agent/tools/loan_calculator.py) 编写参数模型与函数。在 [skill_catalog.py](../python/desktop_agent/tools/skill_catalog.py) 的 `REGISTRY` 显式注册，再把名字写入 Markdown 的 `tools`。
3. 为激活、缺参、计算结果、重复激活和独立会话增加测试。安装版从 `resources/skills` 加载打包的 Markdown，`SKILLS_DIR` 可指定独立的受信任目录。文件加载失败或函数名错误时，步骤面板会提示跳过该技能。

旧自定义配置引用的 `calculate-loan-payment` 仍可使用。默认工具名为 `loan-calculator`，Python 模块名用下划线以遵循导入语法。知识库上传的 Markdown 只作为资料检索，不会注册为技能。
