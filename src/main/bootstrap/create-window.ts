import { BrowserWindow, shell } from 'electron'
import { join } from 'path'
import { electronApp, is } from '@electron-toolkit/utils'
import icon from '../../../resources/icon.png?asset'

/**
 * 创建主窗口并加载渲染层。
 *
 * 1. 使用 preload 建立受控的 contextBridge 边界，关闭 Node 直接注入页面。
 * 2. 拦截页面新窗口请求并交给系统浏览器处理。
 * 3. 开发环境加载 Vite HMR 地址，生产环境加载打包后的 HTML。
 */
export function createMainWindow(): BrowserWindow {
  const window = new BrowserWindow({
    width: 900,
    height: 670,
    show: false,
    autoHideMenuBar: true,
    ...(process.platform === 'linux' ? { icon } : {}),
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      sandbox: false,
      contextIsolation: true,
      nodeIntegration: false
    }
  })

  window.on('ready-to-show', () => window.show())
  window.webContents.setWindowOpenHandler((details) => {
    shell.openExternal(details.url)
    return { action: 'deny' }
  })

  if (is.dev && process.env['ELECTRON_RENDERER_URL']) {
    window.loadURL(process.env['ELECTRON_RENDERER_URL'])
  } else {
    window.loadFile(join(__dirname, '../renderer/index.html'))
  }

  electronApp.setAppUserModelId('com.electron.app')
  return window
}
