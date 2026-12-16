import type { KnowledgeDocument, KnowledgeSnapshot } from '../../../../shared/types/knowledge'

const updatedTime = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })

const feedback = {
  refresh: { loading: '正在加载文档…', done: '' },
  import: { loading: '正在选择并导入文档…', done: '导入完成。现在可以在聊天中提问。' },
  delete: { loading: '正在删除文档…', done: '文档已从知识库删除。' }
}

/** 文档名来自用户或服务器。只渲染纯文本，避免把文件名当成 HTML 执行。 */
function documentRow(item: KnowledgeDocument, onDelete: () => void): HTMLLIElement {
  const row = document.createElement('li')
  const description = document.createElement('div')
  const name = document.createElement('strong')
  name.textContent = item.name
  const updated = new Date(item.updatedAt)
  const details = document.createElement('p')
  details.textContent = `${item.chunks} 个片段`
  if (!Number.isNaN(updated.getTime())) details.append(` · 更新于 ${updatedTime.format(updated)}`)
  description.append(name, details)

  const remove = document.createElement('button')
  remove.className = 'chat-btn knowledge-delete'
  remove.textContent = '删除'
  remove.setAttribute('aria-label', `删除文档 ${item.name}`)
  remove.addEventListener('click', onDelete)
  row.append(description, remove)
  return row
}

/** 移除 Electron 对 invoke 异常的包装，保留主进程返回的业务提示。 */
function describeError(error: unknown): string {
  const message = error instanceof Error ? error.message : String(error)
  return message.replace(/^Error invoking remote method 'knowledge-[^']+': (Error: )?/, '')
}

/** 管理全局知识库。仅打开面板时加载，不影响聊天页启动。 */
export function initKnowledge(): void {
  const dialog = document.querySelector<HTMLDialogElement>('#knowledgeDialog')!
  const open = document.querySelector<HTMLButtonElement>('#knowledgeOpen')!
  const close = document.querySelector<HTMLButtonElement>('#knowledgeClose')!
  const mode = document.querySelector<HTMLElement>('#knowledgeMode')!
  const upload = document.querySelector<HTMLButtonElement>('#knowledgeImport')!
  const privacy = document.querySelector<HTMLElement>('#knowledgePrivacy')!
  const count = document.querySelector<HTMLElement>('#knowledgeCount')!
  const refresh = document.querySelector<HTMLButtonElement>('#knowledgeRefresh')!
  const status = document.querySelector<HTMLElement>('#knowledgeStatus')!
  const empty = document.querySelector<HTMLElement>('#knowledgeEmpty')!
  const list = document.querySelector<HTMLUListElement>('#knowledgeList')!
  const deleteDialog = document.querySelector<HTMLDialogElement>('#knowledgeDeleteDialog')!
  const description = document.querySelector<HTMLElement>('#deleteDescription')!

  let busy = false
  let destinationKnown = false

  // 1. 刷新失败时不沿用旧的存储位置。确认目标后才允许选择本地文件。
  function render(snapshot?: KnowledgeSnapshot): void {
    destinationKnown = Boolean(snapshot)
    const remote = snapshot?.mode === 'remote'
    mode.textContent = snapshot ? (remote ? '企业服务' : '本机存储') : ''
    privacy.textContent = snapshot
      ? (remote ? '文件和检索问题会发送到企业知识库。' : '文档和索引保存在本机。') +
        '提问时，命中的文档片段会随问题发送给模型。'
      : ''
    count.textContent = snapshot ? `（${snapshot.documents.length}）` : ''
    empty.hidden = snapshot?.documents.length !== 0
    const rows = snapshot?.documents.map((item) =>
      documentRow(item, () => askToDelete(item, remote))
    )
    list.replaceChildren(...(rows ?? []))
  }

  // 2. 串行执行维护操作，以服务返回的快照为准，取消文件选择不影响当前列表。
  async function runAction(
    action: keyof typeof feedback,
    execute: () => Promise<KnowledgeSnapshot | null>
  ): Promise<void> {
    if (busy) return
    busy = true
    if (action === 'refresh') render()
    refresh.disabled = true
    upload.disabled = true
    list.inert = true
    status.classList.remove('knowledge-error')
    status.textContent = feedback[action].loading
    try {
      const snapshot = await execute()
      if (snapshot) render(snapshot)
      status.textContent = snapshot ? feedback[action].done : ''
    } catch (error) {
      status.classList.add('knowledge-error')
      status.textContent = describeError(error)
    } finally {
      busy = false
      refresh.disabled = false
      upload.disabled = !destinationKnown
      list.inert = false
    }
  }

  // 3. 二次确认要删除的文档及范围。Esc 关闭时清空上次选择，防止误删。
  function askToDelete(item: KnowledgeDocument, remote: boolean): void {
    description.textContent =
      `将删除「${item.name}」及其索引。` +
      (remote ? '此操作会影响使用该企业知识库的其他成员。' : '本地原始文件会保留。')
    deleteDialog.returnValue = ''
    deleteDialog.addEventListener(
      'close',
      () => {
        if (deleteDialog.returnValue === 'confirm') {
          void runAction('delete', () => window.api.deleteKnowledge(item.id))
        }
      },
      { once: true }
    )
    deleteDialog.showModal()
  }

  // 4. 每次打开都刷新列表，避免展示其他成员更新前的企业知识库快照。
  open.addEventListener('click', () => {
    dialog.showModal()
    void runAction('refresh', window.api.listKnowledge)
  })
  close.addEventListener('click', () => dialog.close())
  upload.addEventListener('click', () => void runAction('import', window.api.importKnowledge))
  refresh.addEventListener('click', () => void runAction('refresh', window.api.listKnowledge))
}
