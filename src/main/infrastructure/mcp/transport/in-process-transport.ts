import type { MiniTransport } from '../protocol/types'
import type { MiniMcpServer } from '../server/mini-mcp-server'

/** 同一进程内的传输实现，通过 server.handle() 交换请求和响应。 */
export class InProcTransport implements MiniTransport {
  constructor(private server: MiniMcpServer) {}
  send(jsonStr: string): Promise<string> {
    return Promise.resolve(this.server.handle(jsonStr))
  }
}
