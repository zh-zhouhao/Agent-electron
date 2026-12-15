import { appConfig } from '../config/app-config'
import { MODEL_BASE_URL, MODEL_NAME } from './model-config'
import type { OpenAICompletion, OpenAIMessage, OpenAITool } from './openai-types'
import { readOpenAIStream } from './openai-stream'
import {
  AgentError,
  isRetryable,
  sleep,
  LLM_MAX_RETRIES,
  RETRY_BASE_DELAY_MS
} from '../../application/agent/agent-runtime'

/** 完成一次 DeepSeek 模型调用，返回文本和工具调用。 */
export async function callDeepSeek(
  messages: OpenAIMessage[],
  tools: OpenAITool[],
  onToken?: (delta: string) => void,
  signal?: AbortSignal
): Promise<OpenAICompletion> {
  // 1. 检查 API Key 并发送请求。fetch 返回 HTTP 响应后，流式正文仍需继续读取。
  const apiKey = appConfig.deepseekApiKey.trim()
  if (!apiKey) {
    throw new AgentError(
      '缺少配置 deepseekApiKey。请在 config/app.config.local.json 中填写 DeepSeek API Key。',
      false
    )
  }
  const response = await requestDeepSeekStream(apiKey, messages, tools, signal)

  // 2. 根据 HTTP 状态判断能否读取 SSE。失败时提取错误详情和重试标记。
  if (!response.ok) throw await parseDeepSeekHttpError(response)

  // 3. 读取 SSE，边接收边推送文本，并拼接本轮工具调用。
  const result = await readOpenAIStream(response, onToken, signal)
  console.log(
    '[Agent] DeepSeek 返回:',
    result.toolCalls.length > 0
      ? `要求调用 ${result.toolCalls.length} 个工具`
      : `文字答复 = ${result.content || '(空)'}`
  )
  return result
}

/** 发送 OpenAI 兼容的 HTTP 请求，返回可继续读取的响应。 */
async function requestDeepSeekStream(
  apiKey: string,
  messages: OpenAIMessage[],
  tools: OpenAITool[],
  signal?: AbortSignal
): Promise<Response> {
  // 1. 记录模型名和请求摘要，供排查请求上下文。
  console.log('[Agent] 请求 DeepSeek（流式），model =', MODEL_NAME)
  console.log('[Agent] 请求上下文：messages 条数 =', messages.length)
  console.log('[Agent] 请求上下文：messages 角色序列 =', messages.map((m) => m.role).join(' → '))
  console.log(
    '[Agent] 请求上下文：tools 名称 =',
    tools.map((t) => t.function.name).join('、') || '(无)'
  )
  console.log('[Agent] 请求上下文：temperature = 0.2，stream = true')

  // 2. 发送模型、历史消息和工具定义，开启 SSE 并传入取消信号。
  try {
    return await fetch(`${MODEL_BASE_URL}/chat/completions`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${apiKey}`
      },
      signal,
      body: JSON.stringify({
        model: MODEL_NAME,
        messages,
        tools,
        temperature: 0.2,
        stream: true
      })
    })
  } catch (error) {
    // 3. 区分用户取消和网络故障，网络故障可以由上层重试。
    if (signal?.aborted) throw new AgentError('请求已取消', false)
    const message = error instanceof Error ? error.message : String(error)
    throw new AgentError(`网络错误：${message}`, true)
  }
}

/** 从失败的 HTTP 响应生成可供调用方判断的错误。 */
async function parseDeepSeekHttpError(response: Response): Promise<AgentError> {
  // 1. 优先采用 API 返回的错误详情。无法解析时，使用 HTTP 状态码。
  const { status } = response
  let detail = `HTTP ${status}`
  try {
    const body = JSON.parse(await response.text()) as { error?: { message?: string } }
    if (body.error?.message) detail = body.error.message
  } catch {
    // 错误体可能是网关返回的普通文本，保留状态码用于定位。
  }

  // 2. 鉴权失败直接提示检查 API Key。
  if (status === 401) {
    return new AgentError(
      `API key 无效或已过期（401）。请检查 DeepSeek API key 是否正确：${detail}`,
      false,
      status
    )
  }

  // 3. 限流和服务端错误标记为可重试，其余状态直接返回错误。
  if (status === 429) {
    return new AgentError(`请求过于频繁或账户余额不足（429）：${detail}`, true, status)
  }
  if (status >= 500) {
    return new AgentError(`DeepSeek 服务端错误（${status}）：${detail}`, true, status)
  }
  return new AgentError(`DeepSeek API 错误（${status}）：${detail}`, false, status)
}

/** Agent 使用的模型调用入口，负责按退避策略重试可恢复错误。 */
export async function callDeepSeekWithRetry(
  messages: OpenAIMessage[],
  tools: OpenAITool[],
  onToken?: (delta: string) => void,
  signal?: AbortSignal
): Promise<OpenAICompletion> {
  let lastError: unknown
  for (let attempt = 0; attempt <= LLM_MAX_RETRIES; attempt++) {
    // 1. 每次请求前检查取消，然后执行一次完整的模型调用。
    if (signal?.aborted) throw new AgentError('请求已取消', false)
    try {
      return await callDeepSeek(messages, tools, onToken, signal)
    } catch (error) {
      // 2. 根据取消状态、错误分类和剩余次数判断是否继续。
      lastError = error
      if (signal?.aborted) throw new AgentError('请求已取消', false)
      if (!isRetryable(error) || attempt >= LLM_MAX_RETRIES) throw error

      // 3. 按指数退避等待下一次请求。等待期间仍可取消。
      const delay = RETRY_BASE_DELAY_MS * 2 ** attempt
      console.warn(
        `[Agent] LLM 调用失败（可重试），${delay}ms 后进行第 ${attempt + 1}/${LLM_MAX_RETRIES} 次重试：`,
        error instanceof Error ? error.message : error
      )
      await sleep(delay, signal)
    }
  }
  throw lastError
}
