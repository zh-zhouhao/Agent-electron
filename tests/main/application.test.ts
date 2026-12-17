import assert from 'node:assert/strict'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test, type TestContext } from 'node:test'
import { ChatService, type ChatStream } from '../../src/main/application/chat/chat-service'
import { KnowledgeService } from '../../src/main/application/knowledge/knowledge-service'
import { SessionService } from '../../src/main/application/sessions/session-service'
import { TaskManager } from '../../src/main/application/tasks/task-manager'
import {
  readKnowledgeFile,
  readMarkdown
} from '../../src/main/infrastructure/filesystem/markdown-reader'
import { SessionStore } from '../../src/main/infrastructure/persistence/session-store'
import type { KnowledgeSnapshot } from '../../src/shared/types/knowledge'

/** 使用真实的磁盘适配器，每个测试有独立的临时目录，无需启动 Electron 或模型。 */
function createDirectory(t: TestContext): string {
  const path = mkdtempSync(join(tmpdir(), 'electron-learning-main-'))
  t.after(() => rmSync(path, { recursive: true, force: true }))
  return path
}

test('读取旧会话，追加问答后保留最近 20 条消息，重启后恢复排序与摘要', (t) => {
  const file = join(createDirectory(t), 'chat-sessions.json')
  writeFileSync(
    file,
    JSON.stringify({
      sessions: {
        old: [
          { role: 'user', content: '原有问题' },
          { role: 'assistant', content: '原有答案' }
        ]
      },
      order: ['old']
    })
  )
  const sessions = new SessionService(new SessionStore(file))
  assert.deepEqual(sessions.list(), [{ id: 'old', title: '原有问题', messageCount: 2 }])
  const other = sessions.create()
  for (let round = 1; round <= 11; round++) {
    sessions.recordTurn('old', `问题${round}`, `回答${round}`)
  }

  const restored = new SessionService(new SessionStore(file))
  assert.deepEqual(restored.list(), [{ id: 'old', title: '问题2', messageCount: 20 }, other])
  assert.deepEqual(restored.history('old').slice(-2), [
    { role: 'user', content: '问题11' },
    { role: 'assistant', content: '回答11' }
  ])
})

test('同一会话互斥，停止后忽略迟到的分片和最终回复', async (t) => {
  const sessions = new SessionService(new SessionStore(join(createDirectory(t), 'sessions.json')))
  const { id } = sessions.create()
  const output: string[] = []
  const stream: ChatStream = {
    token: (text) => output.push(text),
    step: (text) => output.push(text)
  }
  // 1. 用可控的 Promise 模拟 Agent 延迟返回，避免依赖定时器和机器速度。
  const gate = Promise.withResolvers<void>()
  let agentSawAbort = false
  const chat = new ChatService(
    {
      async chat(_message, _history, events, signal) {
        events.step('已检索')
        events.token('首段')
        await gate.promise
        agentSawAbort = signal.aborted
        events.token('迟到的文字')
        events.step('迟到的事件')
        return { reply: '迟到的完整答复', steps: [] }
      }
    },
    sessions,
    new TaskManager()
  )

  // 2. 重复提交不能覆盖原任务的取消句柄。
  const first = chat.send('第一轮', id, stream)
  const duplicate = await chat.send('重复发送', id, stream)
  assert.match(duplicate.reply, /正在生成回复/)
  assert.equal(chat.status(id)?.status, 'running')
  assert.equal(chat.cancel(id), true)
  gate.resolve()

  // 3. 即使 Agent 正常返回，已停止的问答也不能写入历史。
  assert.equal((await first).cancelled, true)
  assert.ok(agentSawAbort)
  assert.deepEqual(output, ['已检索', '首段'])
  assert.equal(chat.status(id)?.status, 'cancelled')
  assert.deepEqual(sessions.history(id), [])
})

test('Agent 报错不写入历史，下一轮能继续使用原会话上下文', async (t) => {
  const sessions = new SessionService(new SessionStore(join(createDirectory(t), 'sessions.json')))
  const { id } = sessions.create()
  sessions.recordTurn(id, '上次提问', '上次回复')
  const stream: ChatStream = { token: () => {}, step: () => {} }
  const chat = new ChatService(
    {
      async chat(message, history) {
        if (message === '失败') throw new Error('模拟连接中断')
        assert.deepEqual(
          history.map((item) => item.content),
          ['上次提问', '上次回复']
        )
        return { reply: '已恢复', steps: [] }
      }
    },
    sessions,
    new TaskManager()
  )

  assert.match((await chat.send('失败', id, stream)).reply, /模拟连接中断/)
  assert.equal(chat.status(id)?.status, 'failed')
  assert.equal(sessions.history(id).length, 2)
  assert.equal((await chat.send('重试', id, stream)).reply, '已恢复')
  assert.equal(chat.status(id)?.status, 'succeeded')
  assert.equal(sessions.history(id).length, 4)
})

test('导入前拒绝错误格式、超限和无效编码，合法 Markdown 仅发送文件名与正文', async (t) => {
  const dir = createDirectory(t)
  const path = join(dir, '手册.md')
  const snapshot: KnowledgeSnapshot = { mode: 'local', documents: [] }
  const sent: unknown[] = []
  const knowledge = new KnowledgeService(
    {
      listKnowledge: async () => snapshot,
      deleteKnowledge: async () => snapshot,
      importKnowledge: async (document) => {
        sent.push(document)
        return snapshot
      }
    },
    readMarkdown
  )

  await assert.rejects(knowledge.importFile(join(dir, '禁止.txt')), /Markdown/)
  writeFileSync(path, Buffer.alloc(2 * 1024 * 1024 + 1))
  await assert.rejects(knowledge.importFile(path), /2 MiB/)
  writeFileSync(path, Buffer.from([0xff]))
  await assert.rejects(knowledge.importFile(path), /UTF-8/)
  assert.deepEqual(sent, [])

  writeFileSync(path, '\uFEFF# 办公手册')
  assert.equal(await knowledge.importFile(path), snapshot)
  assert.deepEqual(sent, [{ name: '手册.md', text: '# 办公手册' }])
})

test('读取 PDF 时校验文件头并通过 base64 发送，其他扩展名在上传前拒绝', async (t) => {
  const dir = createDirectory(t)
  const path = join(dir, 'manual.pdf')
  const bytes = Buffer.from('%PDF-1.4\n1 0 obj\n<<>>\nendobj\n')
  writeFileSync(path, bytes)

  const document = await readKnowledgeFile(path)
  assert.equal(document.name, 'manual.pdf')
  assert.equal(document.contentType, 'application/pdf')
  assert.deepEqual(Buffer.from(document.contentBase64!, 'base64'), bytes)

  const sent: unknown[] = []
  const snapshot: KnowledgeSnapshot = { mode: 'remote', documents: [] }
  const knowledge = new KnowledgeService(
    {
      listKnowledge: async () => snapshot,
      deleteKnowledge: async () => snapshot,
      importKnowledge: async (payload) => {
        sent.push(payload)
        return snapshot
      }
    },
    readKnowledgeFile
  )
  assert.equal(await knowledge.importFile(path), snapshot)
  assert.equal((sent[0] as { contentType: string }).contentType, 'application/pdf')

  const invalid = join(dir, 'broken.pdf')
  writeFileSync(invalid, 'not a pdf')
  await assert.rejects(readKnowledgeFile(invalid), /PDF/)
  writeFileSync(join(dir, 'manual.txt'), 'plain text')
  await assert.rejects(readKnowledgeFile(join(dir, 'manual.txt')), /Markdown 或 PDF/)
})
