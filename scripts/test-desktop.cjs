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
  const calculators = []
  const server = http.createServer(async (req, res) => {
    if (req.url !== '/chat/completions' || req.headers.authorization !== 'Bearer test-only') {
      res.writeHead(400).end()
      return
    }
    let body = ''
    req.setEncoding('utf8')
    for await (const chunk of req) body += chunk
    const request = JSON.parse(body)
    const question = request.messages.at(-1).content
    calculators.push(request.tools?.some((tool) => tool.function.name === 'calculator') ?? false)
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
  return { server, hits, calculators, cancelled: () => cancelled }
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
  const expectEmptySession = async (id) => {
    const session = (await window.api.listSessions()).find((item) => item.id === id)
    if (session?.messageCount !== 0 || (await window.api.getSessionMessages(id)).length !== 0) {
      throw new Error('清空后应保留原会话 ID，并同时清除摘要计数和消息历史')
    }
  }

  // 3.1 从真实页面检查 Preload 的公开范围，教学功能不应出现在生产窗口。
  for (const name of ['getSystemInfo', 'runHeavyOnMain', 'runHeavyOnWorker', 'onPushMessage']) {
    if (name in window.api) throw new Error(`生产窗口仍暴露教学接口 window.api.${name}`)
  }
  await wait('初始化会话', ready)
  const [firstSession] = await window.api.listSessions()

  // 3.2 第一次取消，之后重复导入同一份中文文件，列表中应恰好只有一份。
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

  // 无效编号应由主进程直接拒绝，不能误删已导入的文档。
  let rejected = false
  try {
    await window.api.deleteKnowledge('../invalid')
  } catch (error) {
    if (!String(error).includes('无效的文档编号')) throw error
    rejected = true
  }
  if (!rejected || (await window.api.listKnowledge()).documents.length !== 1) {
    throw new Error('无效文档编号未被拒绝，或文档列表被修改')
  }

  send(question)
  await wait(
    '检索问答',
    () => ready() && find('.chat-msg-assistant strong')?.textContent === '17 天'
  )
  const steps = document.querySelectorAll('.chat-msg-log-group .chat-msg-log')
  if ([...steps].filter((step) => step.textContent.includes('访客手册.md')).length !== 1) {
    throw new Error('检索来源缺失或实时步骤与最终结果重复')
  }

  const firstHistory = await window.api.getSessionMessages(firstSession.id)
  if (firstHistory.length !== 2 || firstHistory[1].content !== '**17 天**') {
    throw new Error('首个会话没有保存完整的 Markdown 回复')
  }

  // 3.3 删除后新建会话，避免历史答复干扰对索引删除的验证。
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

  // 3.4 收到真实分片后停止，保留已收到的文本，校验任务终态和聊天记录。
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
  if (await window.api.cancelChat(session.id)) throw new Error('已停止的任务不应再次接受取消')

  // 3.5 /clear 是本地命令。当前会话清空，首个会话仍应能恢复原始历史。
  send('/clear')
  await wait('执行 /clear', () => ready() && find('#chatMessages').textContent.includes('已清空'))
  await expectEmptySession(session.id)
  const preserved = await window.api.getSessionMessages(firstSession.id)
  if (JSON.stringify(preserved) !== JSON.stringify(firstHistory)) {
    throw new Error('/clear 影响了其他会话的历史')
  }

  // 3.6 切回首个会话，删除刚清空的会话。点击清空后页面应只剩一个空会话。
  click('.session-chip:not(.session-chip-active)')
  await wait(
    '恢复历史回复',
    () => ready() && find('.chat-msg-assistant strong')?.textContent === '17 天'
  )
  await window.api.deleteSession(session.id)
  const remaining = await window.api.listSessions()
  if (
    remaining.length !== 1 ||
    remaining[0].id !== firstSession.id ||
    remaining[0].messageCount !== 2
  ) {
    throw new Error('删除会话后列表异常，或影响了保留会话的消息')
  }
  click('#chatClear')
  await wait('清空会话', () => ready() && !find('#chatMessages').children.length)
  await expectEmptySession(firstSession.id)
  if (find('#chatSessions').children.length !== 1) throw new Error('页面仍显示已删除的会话')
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
  // 仅两轮检索问答和一次取消测试会访问模型。/clear 与会话管理都应在本地完成。
  assert.deepEqual(model.hits, [true, false, false], '模型调用次数或文档召回结果不符')
  // 5. 测试场景未设置任何 MCP 覆盖项，默认构建产物应由 Python 从项目根目录找到。
  const native = process.platform === 'win32' ? 'mcp-server.exe' : 'mcp-server'
  const hasNative = [
    join(root, 'native', 'mcp-server', 'build', 'exe', 'mcp-server', native),
    join(root, '.packaging', 'native', native)
  ].some((path) => fs.statSync(path, { throwIfNoEntry: false })?.isFile())
  assert.deepEqual(
    model.calculators,
    [hasNative, hasNative, hasNative],
    'Python 发现的本地工具应与开发目录中的构建产物一致'
  )
  assert.ok(fs.existsSync(documentPath), '知识库删除不应移除原始文件')
  for (let i = 0; !model.cancelled() && i < 100; i++) {
    await new Promise((resolve) => setTimeout(resolve, 50))
  }
  assert.ok(model.cancelled(), '模型连接仍在运行')
  model.server.close()
  console.log('[desktop] 窗口接口、上传、检索、删除、流式回复、停止、清空和会话隔离验证通过')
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
