import { app, BrowserWindow } from 'electron'
import { electronApp, optimizer } from '@electron-toolkit/utils'
import { createMainWindow } from './bootstrap/create-window'
import { createServices } from './bootstrap/create-services'
import { registerIpcHandlers } from './interfaces/ipc/register-ipc-handlers'

/** Electron 主进程入口。应用只初始化一次，窗口可以反复关闭和重建。 */
app.whenReady().then(() => {
  // 1. 设置与 electron-builder.yml 一致的 Windows 应用标识，为新窗口配置开发快捷键。
  electronApp.setAppUserModelId('com.electron.app')
  app.on('browser-window-created', (_, window) => optimizer.watchWindowShortcuts(window))

  // 2. 组装应用服务，先注册 IPC 再加载页面，确保页面启动时就能请求会话列表。
  const services = createServices(app.getPath('userData'))
  registerIpcHandlers(services)
  // 退出时关闭 Python 输入管道，通知它取消未完成的工作并回收 C++ 子进程。
  app.once('will-quit', () => services.close())

  // 3. macOS 点击 Dock 图标时可重建窗口，继续使用同一套服务与 IPC 处理器。
  createMainWindow()
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createMainWindow()
  })
})

// 4. Windows 和 Linux 关闭最后一个窗口时退出，macOS 等待用户显式退出。
app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})
