import { AgentError } from '../../application/agent/agent-runtime'
import type { OpenAICompletion, OpenAIToolCall, StreamDelta, StreamToolCall } from './openai-types'

/** 将一行 SSE 数据解析成模型响应分片，流内错误交给调用方处理。 */
function parseStreamLine(line: string): StreamDelta | undefined {
  // 1. 选取 data 行。空行、其他 SSE 字段和 [DONE] 标记无需解析。
  if (!line.startsWith('data:')) return
  const payload = line.slice(5).trim()
  if (payload === '[DONE]') return

  // 2. 解析 JSON。单行格式错误时记录原因并继续读取。
  let chunk: StreamDelta
  try {
    chunk = JSON.parse(payload) as StreamDelta
  } catch (error) {
    console.warn('[SSE] JSON.parse 失败，跳过该行，原因 =', String(error))
    return
  }

  // 3. 流内也可能返回错误。限流类错误交给外层重试策略处理。
  if (chunk.error) {
    const message = chunk.error.message ?? JSON.stringify(chunk.error)
    const retryable = /rate|429|quota|limit/i.test(message)
    throw new AgentError(`DeepSeek 流式错误：${message}`, retryable)
  }
  return chunk
}

/** 按工具索引归并跨多个分片到达的工具 ID、名称和参数。 */
function mergeToolCalls(calls: Map<number, OpenAIToolCall>, fragments: StreamToolCall[]): void {
  console.log(`[SSE] 工具调用分片：本包含 ${fragments.length} 个片段`)
  for (const fragment of fragments) {
    // 1. 按 index 找到同一个工具调用的累积记录，首次出现时初始化。
    const index = fragment.index ?? 0
    const call = calls.get(index) ?? {
      id: '',
      type: 'function',
      function: { name: '', arguments: '' }
    }

    // 2. 保存已收到的 ID，按到达顺序拼接工具名和 JSON 参数字符串。
    if (fragment.id) call.id = fragment.id
    if (fragment.function?.name) call.function.name += fragment.function.name
    if (fragment.function?.arguments) call.function.arguments += fragment.function.arguments

    // 3. 保留合并结果，供下一个分片继续拼接。
    calls.set(index, call)
    console.log(
      `[SSE] 工具片段累积后（index=${index}） =`,
      JSON.stringify({
        id: call.id,
        name: call.function.name,
        arguments: call.function.arguments
      })
    )
  }
}

/** 读取成功响应中的 SSE 数据，汇总本轮文本和工具调用。 */
export async function readOpenAIStream(
  response: Response,
  onToken?: (delta: string) => void,
  signal?: AbortSignal
): Promise<OpenAICompletion> {
  // 1. 打开响应流，并准备解码器、行缓冲区及结果容器。
  const reader = response.body?.getReader()
  if (!reader) throw new Error('DeepSeek 响应无 body')
  const decoder = new TextDecoder()
  const toolCalls = new Map<number, OpenAIToolCall>()
  let buffer = ''
  let content = ''

  try {
    for (;;) {
      // 2. 每次读取前检查取消。网络块可能在一行或一个 UTF-8 字符中间断开。
      if (signal?.aborted) throw new AgentError('请求已取消', false)
      const { done, value } = await reader.read()
      if (done) {
        console.log('[SSE] reader.read() 返回 done=true，网络流结束')
        break
      }
      buffer += decoder.decode(value, { stream: true })

      // 3. 逐行解析完整数据，未读完的一行留到下一个网络块。
      let lineEnd: number
      while ((lineEnd = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, lineEnd).trim()
        buffer = buffer.slice(lineEnd + 1)
        const delta = parseStreamLine(line)?.choices?.[0]?.delta
        if (!delta) continue

        // 4. 文本同时用于实时推送和最终回复，工具调用按 index 拼接。
        if (typeof delta.content === 'string' && delta.content) {
          content += delta.content
          onToken?.(delta.content)
        }
        if (Array.isArray(delta.tool_calls)) mergeToolCalls(toolCalls, delta.tool_calls)
      }
    }
  } finally {
    reader.releaseLock()
  }

  // 5. 按工具首次出现的顺序返回结果，交给 Agent 决定是否执行工具。
  return { content: content || null, toolCalls: [...toolCalls.values()] }
}
