import type { DesktopApi } from '../shared/ipc/desktop-api'

/** 为渲染进程声明由 contextBridge 注入的对象。 */
declare global {
  interface Window {
    api: DesktopApi
  }
}
