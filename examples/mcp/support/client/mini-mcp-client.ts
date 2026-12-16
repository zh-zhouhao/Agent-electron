import type {
  JsonRpcRequest,
  JsonRpcResponse,
  McpClientLike,
  MiniToolList,
  MiniToolResult,
  MiniTransport,
  ToolCallParams
} from '../protocol/types'

/** 将工具发现和调用编码为 JSON-RPC，通过注入的传输实现与一个服务端交换消息。 */
export class MiniMcpClient implements McpClientLike {
  /** JSON-RPC 请求 id 自增：跨进程时靠它把「响应」和「请求」对上号 */
  private nextId = 0
  /** 工具清单缓存：首次拉取后复用，避免每轮对话都跨进程/网络重拉 */
  private toolsCache: MiniToolList | null = null

  constructor(private transport: MiniTransport) {}

  /** 返回工具定义。首次向服务端查询，之后复用客户端缓存。 */
  async listTools(): Promise<MiniToolList> {
    // 1. 优先复用已发现的工具列表。
    if (this.toolsCache) {
      console.log('[MiniMCP] listTools 命中缓存，跳过网络/进程请求')
      return this.toolsCache
    }
    // 2. 获取服务端的工具定义并缓存，供后续调用复用。
    this.toolsCache = (await this.request('tools/list')) as MiniToolList
    return this.toolsCache
  }

  /** 清除当前客户端的工具缓存，并向服务端重新查询。 */
  async refreshTools(): Promise<MiniToolList> {
    this.toolsCache = null
    return this.listTools()
  }

  /** 向服务端发出工具名和参数，返回工具的执行结果。 */
  async callTool(params: ToolCallParams): Promise<MiniToolResult> {
    return (await this.request('tools/call', params)) as MiniToolResult
  }

  /** 负责两种方法共用的请求编号、编解码和协议错误处理。 */
  private async request(
    method: 'tools/list' | 'tools/call',
    params?: ToolCallParams
  ): Promise<unknown> {
    // 1. 分配请求 ID，并将 JSON-RPC 请求交给当前传输实现。
    const req: JsonRpcRequest = {
      jsonrpc: '2.0',
      id: ++this.nextId,
      method,
      params
    }
    const respStr = await this.transport.send(JSON.stringify(req))

    // 2. 解码响应，协议错误抛给调用方，成功时取出 result。
    const resp = JSON.parse(respStr) as JsonRpcResponse
    if (resp.error) throw new Error(resp.error.message)
    return resp.result
  }
}
