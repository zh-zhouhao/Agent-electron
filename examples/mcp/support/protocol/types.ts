/** 本工程使用的简化 MCP 协议，支持 JSON-RPC 2.0 的工具发现和工具调用。 */
export interface JsonRpcRequest {
  jsonrpc: '2.0'
  id: number
  method: string
  params?: unknown
}

export interface JsonRpcResponse {
  jsonrpc: '2.0'
  id: number
  result?: unknown
  error?: { code: number; message: string }
}

export interface ToolCallParams {
  name: string
  arguments: Record<string, unknown>
}

/**
 * 工具定义包含可公开的名称、描述、参数结构，以及在本地注册的执行函数。
 */
export interface MiniTool {
  name: string
  description: string
  /** JSON Schema，供调用方构造参数。 */
  inputSchema: Record<string, unknown>
  /** 执行工具，返回文本，或通过 isError 标记业务失败。 */
  handler: (args: Record<string, unknown>) => string | { text: string; isError?: boolean }
}

/** 工具响应的文本内容。isError 表示工具自身报告的失败。 */
export interface MiniToolResult {
  content: Array<{ type: 'text'; text: string }>
  isError?: boolean
}

export interface MiniToolList {
  tools: Array<{ name: string; description: string; inputSchema: Record<string, unknown> }>
}

/** 传输接口。将一条 JSON-RPC 请求送达服务端并返回响应正文。 */
export interface MiniTransport {
  send(jsonStr: string): Promise<string>
}

/** Agent 使用的工具接口，由单个客户端或聚合多个客户端的 McpHub 实现。 */
export interface McpClientLike {
  listTools(): Promise<MiniToolList>
  callTool(params: ToolCallParams): Promise<MiniToolResult>
}
