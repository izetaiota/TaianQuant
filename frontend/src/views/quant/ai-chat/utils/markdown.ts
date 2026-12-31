/**
 * 简易安全的 Markdown → HTML 渲染器（先做 HTML 转义，防止 DOM XSS）。
 */
export function escapeHtml(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function applyInline(t: string): string {
  return escapeHtml(t)
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.*?)\*/g, '<em>$1</em>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
}

export function renderMd(text: string): string {
  const lines = text.split('\n')
  const out: string[] = []
  let inList = false
  let tableRows: string[] = []

  const flushTable = () => {
    if (!tableRows.length) return
    const valid = tableRows.filter((r) => !/^\|[-:\s|]+\|$/.test(r.trim()))
    if (valid.length) {
      const parse = (row: string) =>
        row
          .split('|')
          .slice(1, -1)
          .map((c) => c.trim())
      const [hdr, ...body] = valid
      out.push(
        `<table><thead><tr>${parse(hdr)
          .map((c) => `<th>${applyInline(c)}</th>`)
          .join('')}</tr></thead><tbody>`
      )
      body.forEach((r) =>
        out.push(`<tr>${parse(r).map((c) => `<td>${applyInline(c)}</td>`).join('')}</tr>`)
      )
      out.push('</tbody></table>')
    }
    tableRows = []
  }

  for (const raw of lines) {
    const line = raw
    if (line.startsWith('|')) {
      if (inList) {
        out.push('</ul>')
        inList = false
      }
      tableRows.push(line)
      continue
    }
    if (tableRows.length) flushTable()
    if (/^#{1,3} /.test(line)) {
      if (inList) {
        out.push('</ul>')
        inList = false
      }
      const lvl = line.match(/^(#+)/)![1].length
      const tag = lvl === 1 ? 'h2' : lvl === 2 ? 'h3' : 'h4'
      out.push(`<${tag}>${applyInline(line.replace(/^#+\s/, ''))}</${tag}>`)
    } else if (/^[-*] /.test(line)) {
      if (!inList) {
        out.push('<ul>')
        inList = true
      }
      out.push(`<li>${applyInline(line.slice(2))}</li>`)
    } else if (/^\d+\. /.test(line)) {
      if (!inList) {
        out.push('<ul>')
        inList = true
      }
      out.push(`<li>${applyInline(line.replace(/^\d+\.\s/, ''))}</li>`)
    } else {
      if (inList) {
        out.push('</ul>')
        inList = false
      }
      out.push(line.trim() ? `<p>${applyInline(line)}</p>` : '<br>')
    }
  }
  if (tableRows.length) flushTable()
  if (inList) out.push('</ul>')
  return out.join('')
}
