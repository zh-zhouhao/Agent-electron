import type {
  JsonRpcRequest,
  MiniTool,
  MiniToolList,
  MiniToolResult,
  ToolCallParams
} from '../protocol/types'

/** TypeScript 服务端。维护工具注册表，按 JSON-RPC 方法处理请求。 */
export class MiniMcpServer {
  private tools = new Map<string, MiniTool>()

  /** 按名称注册工具，同名注册会替换现有定义。 */
  registerTool(tool: MiniTool): void {
    this.tools.set(tool.name, tool)
    console.error('[MiniMCP] Server 注册工具:', tool.name)
  }

  /** 运行时移除工具，返回该工具是否存在并被移除。 */
  unregisterTool(name: string): boolean {
    const removed = this.tools.delete(name)
    if (removed) console.error('[MiniMCP] Server 注销工具:', name)
    return removed
  }

  /** 查询某工具是否已注册 */
  hasTool(name: string): boolean {
    return this.tools.has(name)
  }

  /** 解析一条请求，按方法分发并返回带原请求 ID 的响应。 */
  handle(jsonStr: string): string {
    // 1. 解码请求，取得方法和用于匹配响应的 ID。
    const req = JSON.parse(jsonStr) as JsonRpcRequest
    console.error('[MiniMCP] Server 收到请求 method =', req.method)

    try {
      let result: unknown

      // 2. tools/list 返回工具说明，tools/call 执行指定工具。
      if (req.method === 'tools/list') {
        result = this.describeTools()
      } else if (req.method === 'tools/call') {
        const { name, arguments: args } = req.params as ToolCallParams
        result = this.executeTool(name, args)
      } else {
        throw new Error(`未知方法: ${req.method}`)
      }

      // 3. 成功时返回 result，分发或执行抛出的异常编入 error。
      return JSON.stringify({ jsonrpc: '2.0', id: req.id, result })
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e)
      return JSON.stringify({ jsonrpc: '2.0', id: req.id, error: { code: -32603, message } })
    }
  }

  /** 生成可以发给客户端和模型的工具清单，字段只包含工具描述。 */
  private describeTools(): MiniToolList {
    return {
      tools: [...this.tools.values()].map(({ name, description, inputSchema }) => ({
        name,
        description,
        inputSchema
      }))
    }
  }

  /** 根据工具名查找并执行本地处理函数，将返回值转换成 MCP 文本结果。 */
  private executeTool(name: string, args: Record<string, unknown>): MiniToolResult {
    // 1. 找到工具实现，未知工具由 handle() 转为 JSON-RPC 错误。
    const tool = this.tools.get(name)
    if (!tool) throw new Error(`未知工具: ${name}`)

    // 2. 使用客户端提供的参数执行工具。
    console.error('[MiniMCP] Server 执行工具:', name, '参数 =', args)
    const out = tool.handler(args ?? {})

    // 3. 统一封装文本和工具自己的错误标记。
    const isStr = typeof out === 'string'
    const text = isStr ? out : out.text
    const isError = isStr ? false : out.isError === true
    return { content: [{ type: 'text', text }], isError }
  }
}
