/* eslint-disable @typescript-eslint/no-require-imports, @typescript-eslint/explicit-function-return-type */
const { contextBridge, ipcRenderer } = require('electron')

// 1. 仅提供示例所需的三个请求和一个订阅，页面不能任意指定 IPC 通道。
contextBridge.exposeInMainWorld('api', {
  getSystemInfo: () => ipcRenderer.invoke('get-system-info'),
  runHeavyOnMain: () => ipcRenderer.invoke('run-heavy-main'),
  runHeavyOnWorker: () => ipcRenderer.invoke('run-heavy-worker'),
  onPushMessage: (callback) => {
    // 2. 只把数据转交给页面，返回清理当前订阅的函数。
    const listener = (_event, data) => callback(data)
    ipcRenderer.on('push-message', listener)
    return () => ipcRenderer.removeListener('push-message', listener)
  }
})
