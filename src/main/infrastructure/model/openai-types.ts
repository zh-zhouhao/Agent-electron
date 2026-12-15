/**
 * OpenAI 兼容协议的最小类型集合。
 * DeepSeek、OpenAI 以及多数兼容服务都可以通过这组消息和工具结构接入。
 */
export interface OpenAIMessage {
  role: 'system' | 'user' | 'assistant' | 'tool'
  content: string | null
  tool_call_id?: string
  tool_calls?: OpenAIToolCall[]
}

export interface OpenAIToolCall {
  id: string
  type: 'function'
  function: { name: string; arguments: string }
}

export interface OpenAITool {
  type: 'function'
  function: {
    name: string
    description?: string
    parameters?: unknown
  }
}

export interface OpenAICompletion {
  content: string | null
  toolCalls: OpenAIToolCall[]
}

export interface StreamToolCall {
  index?: number
  id?: string
  function?: { name?: string; arguments?: string }
}

export interface StreamDelta {
  error?: { message?: string; type?: string; code?: string }
  choices?: Array<{
    delta?: {
      content?: string | null
      tool_calls?: StreamToolCall[]
    }
  }>
}
