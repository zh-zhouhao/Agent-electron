function escapeHtml(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function renderInline(s: string): string {
  const esc = escapeHtml(s)
  return esc
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>')
}

function renderBlock(text: string): string {
  const lines = text.split('\n')
  let html = ''
  let listOpen = false
  for (const line of lines) {
    const heading = line.match(/^(#{1,4})\s+(.*)$/)
    if (heading) {
      if (listOpen) {
        html += '</ul>'
        listOpen = false
      }
      const level = heading[1].length
      html += `<h${level}>${renderInline(heading[2])}</h${level}>`
      continue
    }
    const listItem = line.match(/^\s*[-*]\s+(.*)$/)
    if (listItem) {
      if (!listOpen) {
        html += '<ul>'
        listOpen = true
      }
      html += `<li>${renderInline(listItem[1])}</li>`
      continue
    }
    const quote = line.match(/^\s*>\s?(.*)$/)
    if (quote) {
      if (listOpen) {
        html += '</ul>'
        listOpen = false
      }
      html += `<blockquote>${renderInline(quote[1])}</blockquote>`
      continue
    }
    if (listOpen) {
      html += '</ul>'
      listOpen = false
    }
    if (line.trim() === '') continue
    html += `<p>${renderInline(line)}</p>`
  }
  if (listOpen) html += '</ul>'
  return html
}

export function renderMarkdown(text: string): string {
  // 先按代码块（```）切分，代码块内不做 markdown 解析
  const parts = text.split(/```/g)
  let html = ''
  for (let i = 0; i < parts.length; i++) {
    if (i % 2 === 1) {
      // 代码块：丢弃首行语言标签，其余转义输出
      const nl = parts[i].indexOf('\n')
      const code = nl >= 0 ? parts[i].slice(nl + 1) : parts[i]
      html += `<pre><code>${escapeHtml(code.replace(/\n$/, ''))}</code></pre>`
    } else {
      html += renderBlock(parts[i])
    }
  }
  return html
}
