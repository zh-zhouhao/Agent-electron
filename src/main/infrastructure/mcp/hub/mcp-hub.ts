import type { McpClientLike, MiniToolList, MiniToolResult, ToolCallParams } from '../protocol/types'
import { ToolLimiter } from './tool-limiter'

/** 汇总多个客户端的工具清单并缓存，以工具名路由调用，同时统一限流。 */
export class McpHub implements McpClientLike {
  /** server 名 → client */
  private servers = new Map<string, McpClientLike>()
  /** 工具名 → 所属 server 名（callTool 路由表） */
  private toolOwner = new Map<string, string>()
  /** 工具清单缓存（跨轮复用，避免每轮都跨进程/网络拉取） */
  private toolsCache: MiniToolList | null = null
  private limiter = new ToolLimiter()

  /** 保存客户端并触发异步刷新，同名注册会替换现有客户端。 */
  registerServer(name: string, client: McpClientLike): void {
    this.servers.set(name, client)
    console.log(`[McpHub] 注册 MCP server「${name}」`)
    void this.refreshTools()
  }

  /** 移除客户端的路由来源，确实移除时再触发清单刷新。 */
  unregisterServer(name: string): void {
    if (this.servers.delete(name)) {
      console.log(`[McpHub] 注销 MCP server「${name}」`)
      void this.refreshTools()
    }
  }

  /** 给某工具设置 QPS 上限 */
  limitTool(name: string, qps: number): void {
    this.limiter.limitTool(name, qps)
  }

  /** 清空 Hub 的聚合缓存，再读取各客户端的工具清单。客户端可复用自身缓存。 */
  async refreshTools(): Promise<MiniToolList> {
    this.toolsCache = null
    return this.listTools()
  }

  /** 返回可用工具的聚合清单，并同步建立调用所需的路由表。 */
  async listTools(): Promise<MiniToolList> {
    // 1. 优先返回聚合缓存，减少重复的工具发现请求。
    if (this.toolsCache) {
      console.log('[McpHub] listTools 命中缓存，工具数 =', this.toolsCache.tools.length)
      return this.toolsCache
    }

    // 2. 逐个收集工具定义和所属服务。遇到同名工具时，后遍历的服务覆盖路由。
    const allTools: MiniToolList['tools'] = []
    this.toolOwner.clear()

    for (const [name, client] of this.servers) {
      try {
        const { tools } = await client.listTools()
        for (const t of tools) {
          allTools.push(t)
          this.toolOwner.set(t.name, name)
        }
        console.log(`[McpHub] server「${name}」贡献 ${tools.length} 个工具`)
      } catch (err) {
        // 记录该服务的发现失败，继续收集其余服务的工具。
        console.warn(
          `[McpHub] 拉取 server「${name}」工具失败:`,
          err instanceof Error ? err.message : err
        )
      }
    }

    // 3. 保存本次聚合结果，供后续 Agent 请求复用。
    this.toolsCache = { tools: allTools }
    console.log(`[McpHub] 工具清单已聚合并缓存：${allTools.map((t) => t.name).join('、')}`)
    return this.toolsCache
  }

  /** 按工具名找到所属客户端，转发参数并返回工具结果。 */
  async callTool(params: ToolCallParams): Promise<MiniToolResult> {
    // 1. 使用 listTools() 建立的路由表查找客户端。
    const owner = this.toolOwner.get(params.name)
    if (!owner) throw new Error(`未知工具：${params.name}`)

    const client = this.servers.get(owner)
    if (!client) throw new Error(`工具 ${params.name} 所属 server「${owner}」不存在`)

    // 2. 取得并发槽，已配置限速的工具还需要等待令牌。
    const release = await this.limiter.acquire(params.name)
    // 3. 调用实际客户端，成功或失败都归还并发槽。
    try {
      return await client.callTool(params)
    } finally {
      release()
    }
  }
}
