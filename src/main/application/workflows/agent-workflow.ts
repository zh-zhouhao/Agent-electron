import type {
  McpClientLike,
  MiniToolResult,
  MiniTool
} from '../../infrastructure/mcp/protocol/types'
import { SKILLS, buildSkillCatalog, getSkill } from '../../infrastructure/skills/skill-catalog'
import { knowledgeStore } from '../../infrastructure/rag/knowledge-store'
import type { ChatHistoryItem } from '../../../shared/types'
import type {
  OpenAICompletion,
  OpenAIMessage,
  OpenAITool,
  OpenAIToolCall
} from '../../infrastructure/model/openai-types'
import { callDeepSeekWithRetry } from '../../infrastructure/model/openai-compatible-client'
import {
  AgentError,
  withRetry,
  withTimeout,
  MAX_ROUNDS,
  MEMORY_RECALL_LIMIT,
  TOOL_TIMEOUT_MS,
  TOOL_MAX_RETRIES,
  REFLECTION_ENABLED
} from '../agent/agent-runtime'

// Skill 激活工具先公开技能名，命中后再加载该技能的完整说明和专属工具。
const ACTIVATE_SKILL_TOOL: OpenAITool = {
  type: 'function',
  function: {
    name: 'activate-skill',
    description: '当用户请求匹配某个专业技能（skill）时，激活该技能以获取详细执行步骤和专属工具。',
    parameters: {
      type: 'object',
      properties: {
        name: {
          type: 'string',
          description: '要激活的技能名',
          enum: SKILLS.map((s) => s.name)
        }
      },
      required: ['name']
    }
  }
}

export interface AgentResult {
  reply: string
  /** 中间过程日志：让 UI 能看到 agent 调用了哪些工具、结果如何 */
  steps: string[]
  /** 性能指标：用于量化「有反思 vs 无反思」的成本收益 */
  metrics: AgentMetrics
}

/**
 * 一次 runAgent 会话的性能指标。
 * 核心用途：对比 REFLECTION_ENABLED=true/false 跑同一个问题，
 * 看反思机制「省下的成本（少轮数/少重复/少 token）是否覆盖多花的成本（reflect 调用）」。
 */
export interface AgentMetrics {
  rounds: number // 实际跑了几轮
  toolCalls: number // 工具调用总次数
  duplicateToolCalls: number // 重复调用同一工具的次数（冗余度）
  reflectionCalls: number // 反思 LLM 调用次数（反思机制的额外成本）
  estimatedPromptChars: number // 累计输入 prompt 字符数（token 的粗略近似）
  finishedEarly: boolean // 是否通过反思提前收尾
}

/** 单次请求的状态，工具、消息和本轮学到的事实会在多轮之间累积。 */
interface AgentRunState {
  userMessage: string
  baseSystemPrompt: string
  messages: OpenAIMessage[]
  modelTools: OpenAITool[]
  skillTools: Map<string, MiniTool>
  learnings: string[]
  steps: string[]
  metrics: AgentMetrics
  toolCallCounts: Map<string, number>
}

interface ToolRequest {
  call: OpenAIToolCall
  args: Record<string, unknown>
}

/**
 * 执行一次用户提问，返回最终文字、可展示的步骤和运行指标。
 *
 * @param client MCP 客户端，提供工具发现和调用。
 * @param userMessage 本轮用户问题。
 * @param onToken 将模型生成的文字分片推送到界面。
 * @param history 本次提问之前的会话历史。
 * @param signal 用户停止生成时传入的取消信号。
 */
export async function runAgent(
  client: McpClientLike,
  userMessage: string,
  onToken?: (delta: string) => void,
  history: ChatHistoryItem[] = [],
  signal?: AbortSignal
): Promise<AgentResult> {
  // 1. 准备工具清单、历史消息和长期记忆，初始化本次请求状态。
  const state = await prepareAgentRun(client, userMessage, history)

  for (let round = 0; round < MAX_ROUNDS; round++) {
    // 2. 请求模型。模型直接回答时，本次工作流结束。
    const completion = await requestModelTurn(state, onToken, signal)
    if (completion.toolCalls.length === 0) {
      console.log('[Agent] agent 循环结束，最终答复 =', completion.content ?? '(空回复)')
      return finishAgentRun(state, completion.content ?? '（空回复）')
    }

    // 3. 执行模型请求的工具，把结果按调用 ID 追加到对话。
    const toolResults = await executeToolCalls(client, state, completion, signal)

    // 4. 只有执行了普通工具才评估工具结果。仅激活 Skill 时直接进入下一轮，
    //    让模型先收到技能说明和新增工具，再决定调用工具还是向用户补问。
    const hasOrdinaryToolCalls = completion.toolCalls.some(
      (call) => call.function.name !== ACTIVATE_SKILL_TOOL.function.name
    )
    if (!REFLECTION_ENABLED || !hasOrdinaryToolCalls) continue
    const shouldContinue = await reflectOnToolResults(
      state,
      completion.toolCalls,
      toolResults,
      signal
    )
    if (shouldContinue) continue

    // 5. 事实已经足够，调用模型生成最终答复。
    state.steps.push('✅ 信息已足够，基于已学知识生成最终答复')
    state.metrics.finishedEarly = true
    const reply = await writeFinalAnswer(
      userMessage,
      state.learnings,
      onToken,
      signal,
      state.metrics
    )
    return finishAgentRun(state, reply)
  }

  // 6. 达到轮数上限时，用提示结束当前请求。
  return finishAgentRun(state, `（已达最大 ${MAX_ROUNDS} 轮工具调用上限，请尝试更明确的问题）`)
}

/** 步骤 1。构建模型首轮需要的上下文和可用工具。 */
async function prepareAgentRun(
  client: McpClientLike,
  userMessage: string,
  history: ChatHistoryItem[]
): Promise<AgentRunState> {
  console.log('[Agent] runAgent 开始，用户消息 =', userMessage, '历史条数 =', history.length)

  // 1. 查询 MCP 工具目录，把工具定义转换成模型所需的格式。
  const { tools } = await client.listTools()
  const toolNames = tools.map((tool) => tool.name).join('、')
  console.log('[Agent] 从 MCP 拉取到基础工具:', toolNames)
  const modelTools: OpenAITool[] = tools.map((tool) => ({
    type: 'function',
    function: {
      name: tool.name,
      description: tool.description,
      parameters: tool.inputSchema
    }
  }))
  modelTools.push(ACTIVATE_SKILL_TOOL)

  // 2. 将技能目录和相关长期记忆写入系统提示。
  const recalled = knowledgeStore.search(userMessage, MEMORY_RECALL_LIMIT)
  const baseSystemPrompt =
    '你是一个运行在桌面客户端里的助手。当需要获取实时信息或计算时，优先调用提供的工具。\n\n' +
    '你有以下专业技能（skill），当用户请求匹配某个技能时，先调用 activate-skill 激活它：\n' +
    buildSkillCatalog() +
    (recalled.length
      ? '\n\n你之前学习过以下相关知识（长期记忆，可参考但需以工具最新结果为准）：\n' +
        recalled.map((learning) => `- ${learning}`).join('\n')
      : '')

  // 3. 按系统提示、历史消息、当前问题的顺序组装上下文，并初始化工作流状态。
  return {
    userMessage,
    baseSystemPrompt,
    messages: [
      { role: 'system', content: baseSystemPrompt },
      ...history,
      { role: 'user', content: userMessage }
    ],
    modelTools,
    skillTools: new Map(),
    learnings: [],
    steps: [`发现 ${tools.length} 个基础工具：${toolNames}`],
    metrics: {
      rounds: 0,
      toolCalls: 0,
      duplicateToolCalls: 0,
      reflectionCalls: 0,
      estimatedPromptChars: 0,
      finishedEarly: false
    },
    toolCallCounts: new Map()
  }
}

/** 步骤 2。更新本轮上下文，发出模型请求并接收文本或工具指令。 */
async function requestModelTurn(
  state: AgentRunState,
  onToken?: (delta: string) => void,
  signal?: AbortSignal
): Promise<OpenAICompletion> {
  // 1. 检查用户是否已请求停止。
  if (signal?.aborted) throw new AgentError('请求已取消', false)

  // 2. 以原始系统提示为基础，补入本次请求已经提炼的事实。
  if (state.learnings.length > 0) {
    state.messages[0].content =
      state.baseSystemPrompt +
      '\n\n你目前已掌握的事实（本次研究已学，避免重复调查）：\n' +
      state.learnings.map((learning) => `- ${learning}`).join('\n')
  }

  // 3. 更新指标，再把消息、工具清单和流式回调交给模型适配器。
  state.metrics.rounds += 1
  state.metrics.estimatedPromptChars += estimateChars(state.messages)
  return await callDeepSeekWithRetry(state.messages, state.modelTools, onToken, signal)
}

/** 步骤 3。执行本轮工具调用，返回以调用 ID 为键的结果。 */
async function executeToolCalls(
  client: McpClientLike,
  state: AgentRunState,
  { content, toolCalls }: OpenAICompletion,
  signal?: AbortSignal
): Promise<Map<string, string>> {
  // 1. 记录模型的原始调用消息，解析工具参数并统计调用次数。
  state.messages.push({ role: 'assistant', content, tool_calls: toolCalls })
  const requests: ToolRequest[] = toolCalls.map((call) => ({
    call,
    args: safeParseArgs(call.function.arguments)
  }))

  state.metrics.toolCalls += toolCalls.length
  for (const call of toolCalls) {
    const { name } = call.function
    const previousCount = state.toolCallCounts.get(name) ?? 0
    if (previousCount > 0) state.metrics.duplicateToolCalls += 1
    state.toolCallCounts.set(name, previousCount + 1)
  }

  // 2. 先串行激活 Skill，让同一轮的普通工具可以使用刚注册的专属工具。
  const results = new Map<string, string>()
  const activationName = ACTIVATE_SKILL_TOOL.function.name
  for (const { call, args } of requests) {
    if (call.function.name !== activationName) continue
    const text = activateSkill(args, state.skillTools, state.modelTools, state.steps)
    results.set(call.id, text)
  }

  // 3. 并行执行普通工具。每个结果都通过调用 ID 对应原始请求。
  const ordinaryRequests = requests.filter(({ call }) => call.function.name !== activationName)
  if (ordinaryRequests.length > 1) {
    console.log(`[Agent] 并行执行 ${ordinaryRequests.length} 个工具调用`)
  }
  await Promise.all(
    ordinaryRequests.map(async (request) => {
      const text = await executeToolWithLog(client, state, request, signal)
      results.set(request.call.id, text)
    })
  )

  // 4. 按模型给出的顺序追加 tool 消息，保留 tool_call_id 的配对关系。
  for (const call of toolCalls) {
    state.messages.push({
      role: 'tool',
      tool_call_id: call.id,
      content: results.get(call.id) ?? '（无结果）'
    })
  }
  return results
}

/** 步骤 4。提炼本轮结果并更新上下文，返回是否需要继续研究。 */
async function reflectOnToolResults(
  state: AgentRunState,
  toolCalls: OpenAIToolCall[],
  results: ReadonlyMap<string, string>,
  signal?: AbortSignal
): Promise<boolean> {
  // 1. 用工具名标记每条结果，交给模型反思。模型调用失败时按继续处理。
  const roundResults = toolCalls
    .map((call) => `[${call.function.name}] ${results.get(call.id) ?? ''}`)
    .join('\n')

  let reflection: Reflection
  try {
    reflection = await reflect(
      state.userMessage,
      state.learnings,
      roundResults,
      signal,
      state.metrics
    )
  } catch (error) {
    console.warn('[Agent] 反思失败，退化为普通循环继续:', error)
    reflection = { learnings: [], followUpQuestions: [], shouldContinue: true }
  }

  // 2. 去重并累积本轮事实，将反思发现写入长期知识库。
  for (const learning of reflection.learnings) {
    if (!state.learnings.includes(learning)) state.learnings.push(learning)
  }
  knowledgeStore.addLearnings(reflection.learnings)
  state.steps.push(
    `🧠 反思：新增 ${reflection.learnings.length} 条知识，继续 = ${reflection.shouldContinue}`
  )

  // 3. 需要继续且有追问时，把方向追加到对话，供下一轮模型使用。
  if (reflection.shouldContinue && reflection.followUpQuestions.length) {
    const guide =
      '继续研究以下方向：\n' +
      reflection.followUpQuestions.map((question) => `- ${question}`).join('\n')
    state.messages.push({ role: 'user', content: guide })
    state.steps.push(`🔎 下一步方向：${reflection.followUpQuestions.join('；')}`)
  }
  return reflection.shouldContinue
}

/** 汇总直接回答、反思后回答和达到轮数上限三条结束路径。 */
function finishAgentRun(state: AgentRunState, reply: string): AgentResult {
  logMetrics(state.metrics)
  return { reply, steps: state.steps, metrics: state.metrics }
}

/** 记录单个工具的调用及结果，执行异常以文字反馈给模型。 */
async function executeToolWithLog(
  client: McpClientLike,
  state: AgentRunState,
  { call, args }: ToolRequest,
  signal?: AbortSignal
): Promise<string> {
  // 1. 记录工具和参数，供界面显示与终端调试。
  const { name } = call.function
  state.steps.push(`→ 调用工具 ${name}(${JSON.stringify(args)})`)
  console.log('[Agent] 执行工具', name, '参数 =', args)

  // 2. 执行工具，成功时返回文本，异常时把错误写成该工具的结果。
  try {
    const text = await executeTool(name, args, client, state.skillTools, signal)
    state.steps.push(`  结果：${text}`)
    console.log('[Agent] 工具', name, '返回 =', text)
    return text
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error)
    state.steps.push(`  ✗ 失败：${message}`)
    return `工具执行出错：${message}`
  }
}

/** 累加消息正文的字符数，用作上下文大小的粗略指标。 */
function estimateChars(messages: OpenAIMessage[]): number {
  return messages.reduce((sum, m) => sum + (m.content?.length ?? 0), 0)
}

/** 在请求结束时打印本次运行的轮数、工具调用量和上下文大小。 */
function logMetrics(metrics: AgentMetrics): void {
  console.log('[指标] ══════════ 本次会话指标 ══════════')
  console.log('[指标] 轮数 =', metrics.rounds)
  console.log('[指标] 工具调用总次数 =', metrics.toolCalls)
  console.log('[指标] 重复工具调用 =', metrics.duplicateToolCalls)
  console.log('[指标] 反思调用次数 =', metrics.reflectionCalls)
  console.log('[指标] 累计输入字符数 ≈', metrics.estimatedPromptChars)
  console.log('[指标] 是否提前收尾 =', metrics.finishedEarly)
  console.log('[指标] ══════════ 指标结束 ══════════')
}

/** 合并 MCP 返回的文本块，并用统一前缀标记工具报告的错误。 */
function toolResultToText(result: MiniToolResult): string {
  const body = result.content.map((c) => c.text).join('\n')
  return result.isError === true ? `工具执行出错：${body}` : body
}

/** 根据工具来源调用本地 Skill 或 MCP，并返回可写入对话的文本。 */
async function executeTool(
  name: string,
  args: Record<string, unknown>,
  client: McpClientLike,
  skillTools: Map<string, MiniTool>,
  signal?: AbortSignal
): Promise<string> {
  // 1. 已激活的 Skill 工具由当前进程执行。用 Promise 接入统一的等待和取消处理。
  const local = skillTools.get(name)
  if (local) {
    console.log('[Agent] 执行 Skill 本地工具', name, '参数 =', args)
    const out = await withTimeout(
      Promise.resolve().then(() => local.handler(args)),
      TOOL_TIMEOUT_MS,
      `工具 ${name}`,
      signal
    )
    if (typeof out === 'string') return out
    return out.isError === true ? `工具执行出错：${out.text}` : out.text
  }
  // 2. 其余工具交给 MCP 客户端，每次尝试带超时，失败时按退避策略重试。
  const result = await withRetry(
    () =>
      withTimeout(
        client.callTool({ name, arguments: args }),
        TOOL_TIMEOUT_MS,
        `工具 ${name}`,
        signal
      ),
    TOOL_MAX_RETRIES,
    `工具 ${name}`,
    signal
  )
  // 3. 将 MCP 的结果结构转为下一轮模型可读的文本。
  return toolResultToText(result)
}

/** 将模型给出的参数字符串解析为工具入参，空字符串或无效 JSON 回退为空对象。 */
function safeParseArgs(raw: string): Record<string, unknown> {
  try {
    return raw ? (JSON.parse(raw) as Record<string, unknown>) : {}
  } catch {
    return {}
  }
}

/** 激活 Skill，公开专属工具并将操作说明作为本次调用结果。 */
function activateSkill(
  args: Record<string, unknown>,
  skillTools: Map<string, MiniTool>,
  openaiTools: OpenAITool[],
  steps: string[]
): string {
  // 1. 按模型提供的名称查找 Skill，找不到时返回可供模型纠正的错误。
  const skill = getSkill(args.name as string)
  steps.push(`→ 激活技能 ${args.name}`)
  console.log('[Agent] 激活技能:', args.name)

  if (!skill) {
    return `错误：未知技能 ${args.name}`
  }

  // 2. 在本地注册工具实现，同时把工具定义加入后续模型请求。
  for (const t of skill.tools) {
    skillTools.set(t.name, t)
    openaiTools.push({
      type: 'function',
      function: { name: t.name, description: t.description, parameters: t.inputSchema }
    })
  }
  // 3. 将完整操作说明作为这次工具调用的结果交回模型。
  steps.push(`  已加载技能「${skill.name}」的 ${skill.tools.length} 个工具`)
  return `技能「${skill.name}」已激活，按以下步骤执行：\n${skill.instructions}`
}

/** 模型提炼出的事实、下一步调查方向和继续条件。 */
interface Reflection {
  learnings: string[]
  followUpQuestions: string[]
  shouldContinue: boolean
}

/** 提取模型回复中被代码围栏或其他文字包裹的 JSON。 */
function extractJson(text: string): unknown {
  // 1. 优先解析代码围栏里的内容。
  const fence = text.match(/```(?:json)?\s*([\s\S]*?)```/)
  if (fence) {
    try {
      return JSON.parse(fence[1])
    } catch {
      // 代码块里解析失败则继续走下面的整体匹配
    }
  }
  // 2. 用首尾花括号截取候选对象，解析失败时交给调用方兜底。
  const first = text.indexOf('{')
  const last = text.lastIndexOf('}')
  if (first >= 0 && last > first) {
    try {
      return JSON.parse(text.slice(first, last + 1))
    } catch {
      // 解析失败，返回 null 由调用方兜底
    }
  }
  return null
}

/** 单独请求模型评估已收集的信息，决定是否还需要调查。 */
async function reflect(
  userQuestion: string,
  learnings: string[],
  toolResults: string,
  signal?: AbortSignal,
  metrics?: AgentMetrics
): Promise<Reflection> {
  // 1. 将原始问题、已有事实和本轮工具结果组成反思请求，要求模型返回 JSON。
  console.log('[反思] ══════════ 反思步骤开始 ══════════')
  console.log('[反思] 用户问题 =', userQuestion)
  console.log('[反思] 已学知识（', learnings.length, '条）=', learnings)
  console.log('[反思] 本轮工具结果 =', toolResults)
  const messages: OpenAIMessage[] = [
    {
      role: 'system',
      content:
        '你是一个研究反思助手。基于已收集的信息，判断是否已足够回答用户问题，' +
        '并提炼关键事实与下一步应追问的方向。只输出一个 JSON 对象，格式：\n' +
        '{"learnings": ["事实1"], "followUpQuestions": ["问题1"], "shouldContinue": true}\n' +
        'shouldContinue 为 false 表示信息已足够，可以结束研究。不要输出 JSON 以外的任何内容。'
    },
    {
      role: 'user',
      content: [
        `用户问题：${userQuestion}`,
        learnings.length
          ? `已学到的知识：\n${learnings.map((l) => `- ${l}`).join('\n')}`
          : '已学到的知识：（暂无）',
        `本轮新收集的信息：\n${toolResults}`
      ].join('\n\n')
    }
  ]

  // 2. 记录反思开销，单独调用模型，工具清单和 UI 流式回调均为空。
  if (metrics) {
    metrics.reflectionCalls += 1
    metrics.estimatedPromptChars += estimateChars(messages)
  }
  const { content } = await callDeepSeekWithRetry(messages, [], undefined, signal)
  // 3. 解析反思结果，并为缺失字段提供默认值。
  return parseReflection(content)
}

/** 将模型文本转为反思结果，解析失败时允许工作流继续。 */
function parseReflection(content: string | null): Reflection {
  // 1. 从原文提取 JSON，尝试读取预期字段。
  console.log('[反思] LLM 返回原文 =', content)
  const parsed = extractJson(content ?? '')
  if (parsed && typeof parsed === 'object') {
    const obj = parsed as Record<string, unknown>
    const result: Reflection = {
      learnings: Array.isArray(obj.learnings) ? obj.learnings.map(String) : [],
      followUpQuestions: Array.isArray(obj.followUpQuestions)
        ? obj.followUpQuestions.map(String)
        : [],
      shouldContinue: obj.shouldContinue !== false // 缺省视为继续
    }
    console.log('[反思] JSON 解析成功 =', JSON.stringify(result))
    console.log('[反思] ══════════ 反思步骤结束 ══════════')
    return result
  }
  // 2. 结果无法解析时，保留已有进度，让主循环继续。
  console.warn('[反思] JSON 解析失败，退化为继续循环，原文 =', content)
  console.log('[反思] ══════════ 反思步骤结束（解析失败，兜底继续）══════════')
  return { learnings: [], followUpQuestions: [], shouldContinue: true }
}

/** 步骤 5。根据用户问题和本次积累的事实生成流式最终答复。 */
async function writeFinalAnswer(
  userQuestion: string,
  learnings: string[],
  onToken?: (delta: string) => void,
  signal?: AbortSignal,
  metrics?: AgentMetrics
): Promise<string> {
  // 1. 用原始问题和累积事实构建收尾请求。
  console.log('[收尾] ══════════ 生成最终答复 ══════════')
  console.log('[收尾] 用户问题 =', userQuestion)
  console.log('[收尾] 已学知识（', learnings.length, '条）=', learnings)
  const messages: OpenAIMessage[] = [
    {
      role: 'system',
      content: '你是一个研究助手。基于以下已收集的知识，用清晰的中文回答用户问题。'
    },
    {
      role: 'user',
      content: [
        `用户问题：${userQuestion}`,
        `已收集的知识：\n${learnings.map((l) => `- ${l}`).join('\n')}`
      ].join('\n\n')
    }
  ]
  // 2. 统计请求大小，并用空工具列表发起调用。
  if (metrics) {
    metrics.estimatedPromptChars += estimateChars(messages)
  }
  const { content } = await callDeepSeekWithRetry(messages, [], onToken, signal)
  // 3. 流式片段已通过 onToken 推送，最终返回完整文本供界面和会话保存。
  return content ?? '（空回复）'
}
