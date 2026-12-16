/* eslint-disable @typescript-eslint/no-require-imports, @typescript-eslint/explicit-function-return-type */
// 测试打包前的真实桌面链路。只替换文件选择器和模型服务，不替换 IPC、Agent 或向量库。
const assert = require('node:assert/strict')
const { spawnSync } = require('node:child_process')
const { once } = require('node:events')
const fs = require('node:fs')
const http = require('node:http')
const { tmpdir } = require('node:os')
const { join, resolve } = require('node:path')
const electron = require('electron')

const root = resolve(__dirname, '..')
const profile = process.env.DESKTOP_TEST_PROFILE
const filename = '访客手册.md'
const fact = '青松馆访客必须提前 17 天预约'

// 1. 从 Node 启动隐藏的 Electron。等待进程退出后再回收 Chromium 持有的文件。
function launch() {
  const directory = fs.mkdtempSync(join(tmpdir(), 'electron-agent-test-'))
  const env = { ...process.env, DESKTOP_TEST_PROFILE: directory }
  for (const name of Object.keys(env)) {
    if (/^(ELECTRON_|MCP_|SKILLS_DIR|KNOWLEDGE_|DEEPSEEK_|.*_PROXY$)/i.test(name)) delete env[name]
  }
  try {
    const binary = typeof electron === 'string' ? electron : process.execPath
    const result = spawnSync(binary, [__filename, '--desktop-test-child'], {
      cwd: root,
      env,
      windowsHide: true,
      stdio: 'inherit',
      timeout: 110_000
    })
    if (result.error) throw result.error
    return result.status ?? 1
  } finally {
    fs.rmSync(directory, { recursive: true, force: true, maxRetries: 8, retryDelay: 100 })
  }
}

// 2. 仅监听回环地址。回答取决于真实模型请求中是否有文档原文和来源。
function mockModel() {
  let cancelled = false
  const hits = []
  const server = http.createServer(async (req, res) => {
    if (req.url !== '/chat/completions' || req.headers.authorization !== 'Bearer test-only') {
      res.writeHead(400).end()
      return
    }
    let body = ''
    req.setEncoding('utf8')
    for await (const chunk of req) body += chunk
    const question = JSON.parse(body).messages.at(-1).content
    const hit = question.includes(fact) && question.includes(filename)
    hits.push(hit)
    res.writeHead(200, { 'Content-Type': 'text/event-stream' })
    const emit = (content, finish = null) => {
      const delta = { role: 'assistant', content }
      const choices = [{ index: 0, delta, finish_reason: finish }]
      res.write(
        `data: ${JSON.stringify({ id: 'mock', object: 'chat.completion.chunk', choices })}\n\n`
      )
    }
    if (question.includes('取消测试')) {
      // 故意不结束 SSE，只有取消传播到 Python HTTP 客户端才能关闭连接。
      res.on('close', () => {
        cancelled = true
      })
      emit('已收到首段')
      return
    }
    emit(hit ? '**17 天**' : '没有找到资料')
    emit('', 'stop')
    res.end('data: [DONE]\n\n')
  })
  return { server, hits, cancelled: () => cancelled }
}

// 3. 在渲染进程内操作真实页面，等待可观察的状态变化，不依赖模型或磁盘耗时。
async function testPage() {
  const find = (selector) => document.querySelector(selector)
  const click = (selector) => find(selector).click()
  const wait = async (description, predicate) => {
    const deadline = Date.now() + 30_000
    while (!predicate()) {
      const failure = find('#knowledgeDialog[open] .knowledge-error')
      if (failure) throw new Error(`${description}失败。 ${failure.textContent}`)
      if (Date.now() > deadline)
        throw new Error(`${description}超时。页面显示 ${document.body.innerText}`)
      await new Promise((resolve) => setTimeout(resolve, 50))
    }
  }
  const send = (text) => {
    find('#chatInput').value = text
    click('#chatSend')
  }
  const ready = () => !find('#chatInput').disabled && find('.session-chip-active')
  const question = '青松馆访客必须提前几天预约？'

  // 3.1 第一次取消，之后重复导入同一份中文文件，列表中应恰好只有一份。
  await wait('初始化会话', ready)
  click('#knowledgeOpen')
  const loaded = () => !find('#knowledgeImport').disabled
  await wait('加载本机文档', () => loaded() && find('#knowledgeMode').textContent === '本机存储')
  click('#knowledgeImport')
  await wait('取消文件选择', () => loaded() && !find('#knowledgeEmpty').hidden)
  for (let i = 0; i < 2; i++) {
    click('#knowledgeImport')
    await wait(
      '导入文档',
      () =>
        loaded() &&
        find('#knowledgeList').children.length === 1 &&
        find('#knowledgeStatus').textContent.includes('导入完成')
    )
  }
  click('#knowledgeClose')
  send(question)
  await wait(
    '检索问答',
    () => ready() && find('.chat-msg-assistant strong')?.textContent === '17 天'
  )
  const steps = document.querySelectorAll('.chat-msg-log-group .chat-msg-log')
  if ([...steps].filter((step) => step.textContent.includes('访客手册.md')).length !== 1) {
    throw new Error('检索来源缺失或实时步骤与最终结果重复')
  }

  // 3.2 删除后新建会话，避免历史答复干扰对索引删除的验证。
  click('#knowledgeOpen')
  await wait('读取文档列表', () => loaded() && find('.knowledge-delete'))
  click('.knowledge-delete')
  click('#knowledgeConfirmDelete')
  await wait('删除文档', () => loaded() && !find('#knowledgeEmpty').hidden)
  click('#knowledgeClose')
  click('#chatNew')
  await wait('新建会话', () => ready() && !find('#chatMessages').children.length)
  send(question)
  await wait(
    '验证删除',
    () => ready() && find('#chatMessages').textContent.includes('没有找到资料')
  )

  // 3.3 收到真实分片后停止，保留已收到的文本，校验任务终态和聊天记录。
  send('取消测试')
  await wait('接收分片', () => find('#chatMessages').textContent.includes('已收到首段'))
  if (!find('#chatNew').disabled || !find('.session-chip-active').disabled) {
    throw new Error('生成期间应暂时禁用会话操作')
  }
  click('#chatSend')
  await wait('停止生成', () => ready() && find('#chatMessages').textContent.includes('已停止'))
  const [session] = await window.api.listSessions()
  const task = await window.api.getTaskStatus(session.id)
  if (task.status !== 'cancelled' || session.messageCount !== 2)
    throw new Error('取消任务错误地写入历史')
}

// 4. 隔离 userData、配置和文档后，在真实应用启动前注入测试地址。
async function run() {
  assert.ok(process.argv.includes('--desktop-test-child'), '请通过脚本启动隔离的测试环境')
  const { app, dialog } = electron
  app.disableHardwareAcceleration()
  app.setPath('userData', profile)
  app.setAppPath(root)
  const documentPath = join(profile, filename)
  fs.writeFileSync(documentPath, `\uFEFF# 访客预约\r\n\r\n${fact}。\r\n`)
  fs.mkdirSync(join(profile, 'config'))
  for (const suffix of ['default', 'local']) {
    fs.writeFileSync(join(profile, 'config', `app.config.${suffix}.json`), '{}')
  }
  let first = true
  dialog.showOpenDialog = async () => {
    const canceled = first
    first = false
    return { canceled, filePaths: canceled ? [] : [documentPath] }
  }
  const model = mockModel()
  model.server.listen(0, '127.0.0.1')
  await once(model.server, 'listening')
  process.env.DEEPSEEK_API_KEY = 'test-only'
  process.env.DEEPSEEK_BASE_URL = `http://127.0.0.1:${model.server.address().port}`
  process.env.NO_PROXY = '127.0.0.1,localhost'

  const created = once(app, 'browser-window-created')
  require('../out/main/index.js')
  const [, window] = await created
  window.show = () => {}
  window.webContents.setBackgroundThrottling(false)
  await once(window.webContents, 'did-finish-load')
  await window.webContents.executeJavaScript(`(${testPage.toString()})()`)
  assert.deepEqual(model.hits, [true, false, false])
  assert.ok(fs.existsSync(documentPath), '知识库删除不应移除原始文件')
  for (let i = 0; !model.cancelled() && i < 100; i++) {
    await new Promise((resolve) => setTimeout(resolve, 50))
  }
  assert.ok(model.cancelled(), '模型连接仍在运行')
  model.server.close()
  console.log('[desktop] 上传、检索、删除、流式回复、停止和会话隔离验证通过')
  app.quit()
}

if (!profile || typeof electron === 'string') {
  process.exit(launch())
} else {
  run().catch((error) => {
    console.error(error)
    electron.app.exit(1)
  })
}
