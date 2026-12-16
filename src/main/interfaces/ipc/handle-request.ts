import { ipcMain, type IpcMainInvokeEvent } from 'electron'
import { IPC } from '../../../shared/ipc/channels'
import type { DesktopRequests } from '../../../shared/ipc/desktop-api'

/** Electron 允许处理器同步返回或返回 Promise，两种方式都要符合窗口 API 的约定。 */
type RequestHandler<K extends keyof DesktopRequests> = (
  event: IpcMainInvokeEvent,
  ...args: Parameters<DesktopRequests[K]>
) => Awaited<ReturnType<DesktopRequests[K]>> | ReturnType<DesktopRequests[K]>

/** 通过方法名定位真实通道。这里只注册回调，等页面 invoke 时才执行业务。 */
export function handleRequest<K extends keyof DesktopRequests>(
  method: K,
  handler: RequestHandler<K>
): void {
  ipcMain.handle(IPC[method], handler)
}

/** TypeScript 类型在运行时会被擦除，主进程收到会话 ID 后还需检查实际值。 */
export function requireSessionId(id: unknown): string {
  if (typeof id !== 'string' || !id.trim() || id === '__proto__') {
    throw new Error('无效的会话编号')
  }
  return id
}
