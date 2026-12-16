# Electron IPC 与 Worker 实验

在项目根目录安装 npm 依赖后运行。示例直接启动单独的 Electron 窗口，无需构建桌面客户端、启动 Agent 或配置模型密钥。

```powershell
npm run example:electron
```

## 观察主进程的事件循环

1. 页面调用 `window.api.getSystemInfo()` 显示当前运行环境，主进程每秒推送一次消息。
2. 点击「主进程计算」。主进程同步计算期间，定时器无法按时执行，页面上的推送计数暂时停住。
3. 点击「Worker 计算」。同一递归算法移到独立线程，主进程可以继续处理定时器和 IPC。两次结果都应为 433494437，耗时和推送条数取决于机器性能。

## 代码阅读顺序

- [main.cjs](main.cjs) 创建独立窗口，注册 IPC 并启动定时推送。
- [renderer.js](renderer.js) 绑定页面按钮，[preload.cjs](preload.cjs) 限定允许的调用和订阅。
- [desktop-handlers.cjs](desktop-handlers.cjs) 同步执行主进程计算，或向 [cpu-worker.cjs](cpu-worker.cjs) 发消息并等待结果。两者使用 [fibonacci.cjs](fibonacci.cjs) 中相同的输入与算法。

运行 `npm run test:example:electron` 会在隐藏窗口中验证三个请求、两种计算结果以及推送事件，完成后自动退出。
