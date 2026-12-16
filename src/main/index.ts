// 1. 从 Electron 主模块导入应用生命周期对象和窗口类型。
// 2. app 负责监听应用启动、激活和退出事件。
// 3. BrowserWindow 既用于类型声明，也用于检查当前窗口数量。
import { app, BrowserWindow } from 'electron'

// 1. 导入 Electron Toolkit 提供的应用标识和快捷键优化工具。
// 2. electronApp.setAppUserModelId 用于设置操作系统识别应用的 ID。
// 3. optimizer.watchWindowShortcuts 负责开发环境下的窗口快捷键行为。
import { electronApp, optimizer } from '@electron-toolkit/utils'

// 1. 引入窗口创建函数。
// 2. 窗口配置和页面加载逻辑集中在 bootstrap 层。
// 3. 主入口只负责调用，不直接堆积窗口细节。
import { createMainWindow } from './bootstrap/create-window'

// 1. 引入 IPC 注册函数。
// 2. IPC 处理器负责连接渲染进程请求和应用层用例。
// 3. 将通信适配代码从 Electron 生命周期入口中分离出去。
import { registerIpcHandlers } from './interfaces/ipc/register-ipc-handlers'
import { agentProcess } from './infrastructure/agent/agent-process'

/**
 * Electron 主进程启动入口。
 *
 * 1. 等待 Electron 完成初始化，再创建窗口和注册 IPC 用例。
 * 2. 把窗口生命周期交给 bootstrap，把业务请求交给 interfaces/ipc。
 * 3. 只在 macOS 保留应用进程，其他平台关闭最后一个窗口时退出。
 */
// 1. 声明主窗口引用，窗口创建前没有可用窗口，所以初始值为 null。
// 2. BrowserWindow | null 是 TypeScript 联合类型，表示窗口对象或空值。
// 3. 变量使用 let，因为 macOS 重新激活应用时可能重新赋值。
let mainWindow: BrowserWindow | null = null

// 1. whenReady 返回一个 Promise，表示 Electron 已完成初始化。
// 2. then 接收箭头函数，在初始化完成后执行主进程装配。
// 3. 窗口和 IPC 都必须在 Electron 准备完成后注册。
app.whenReady().then(() => {
  // 1. 设置当前应用的系统身份标识。
  // 2. 该标识用于 Windows 通知、任务栏和快捷方式等系统功能。
  // 3. 它需要和 electron-builder.yml 中的 appId 保持一致。
  electronApp.setAppUserModelId('com.electron.app')

  // 1. 监听每次创建 BrowserWindow 的事件。
  // 2. 下划线表示第一个事件参数不会被使用。
  // 3. 将新窗口交给 Toolkit 处理开发环境快捷键。
  app.on('browser-window-created', (_, window) => optimizer.watchWindowShortcuts(window))

  // 1. 创建主窗口并保存引用。
  // 2. 后续 IPC 推送和生命周期逻辑通过该引用访问窗口。
  // 3. 具体窗口配置由 createMainWindow 负责。
  mainWindow = createMainWindow()

  // 1. 注册渲染进程能够调用的 IPC 用例。
  // 2. 传入函数而不是直接传入窗口对象，形成闭包。
  // 3. IPC 执行时可以读取最新的 mainWindow，支持窗口重新创建。
  registerIpcHandlers(() => mainWindow)

  // 1. 监听 macOS 的 activate 事件。
  // 2. 用户点击 Dock 图标时，如果没有窗口就重新创建。
  // 3. 已存在窗口时不重复创建，避免产生多余窗口。
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) mainWindow = createMainWindow()
  })
})

// 1. 监听所有窗口关闭事件。
// 2. Windows 和 Linux 关闭最后一个窗口时退出进程。
// 3. macOS 保留应用进程，符合 macOS 常见应用生命周期。
app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})

// 关闭输入管道，Python 收到 EOF 后取消未完成的工作并回收 C++ 子进程。
app.on('will-quit', () => agentProcess.close())
