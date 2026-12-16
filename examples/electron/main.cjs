/* eslint-disable @typescript-eslint/no-require-imports, @typescript-eslint/explicit-function-return-type */
const { app, BrowserWindow } = require('electron')
const { join } = require('node:path')
const { registerDesktopHandlers, startPushLoop } = require('./desktop-handlers.cjs')

const smoke = process.argv.includes('--smoke')
// 1. 示例使用独立的 Chromium 数据目录，运行时无需读取聊天客户端的配置。
app.setPath('userData', join(app.getPath('appData'), 'Electron IPC Example'))

async function start() {
  // 2. 先注册主进程通道，再加载页面。页面仅通过自己的 Preload 调用指定方法。
  registerDesktopHandlers()
  const window = new BrowserWindow({
    width: 760,
    height: 570,
    minWidth: 520,
    minHeight: 470,
    autoHideMenuBar: true,
    backgroundColor: '#121821',
    show: false,
    webPreferences: {
      preload: join(__dirname, 'preload.cjs'),
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
      backgroundThrottling: !smoke
    }
  })
  window.webContents.on('will-navigate', (event) => event.preventDefault())
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  await window.loadFile(join(__dirname, 'index.html'))

  // 3. 监听器就绪后才开始推送，关闭窗口时清理。自动验证不显示窗口。
  const stopPush = startPushLoop(window)
  window.once('closed', stopPush)
  if (!smoke) return window.show()
  await require('./smoke.cjs').verify(window)
  window.close()
}

app
  .whenReady()
  .then(start)
  .catch((error) => {
    console.error('[electron-example]', error)
    app.exit(1)
  })
app.on('window-all-closed', () => app.quit())
