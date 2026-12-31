import test from 'node:test'
import assert from 'node:assert/strict'
import { escapeHtml, renderMd } from './markdown'

test('escapeHtml escapes dangerous HTML characters', () => {
  assert.equal(
    escapeHtml(`<script>alert("x"&'y')</script>`),
    '&lt;script&gt;alert(&quot;x&quot;&amp;&#39;y&#39;)&lt;/script&gt;'
  )
})

test('renderMd neutralizes XSS payloads in prose and tables', () => {
  const html = renderMd('Hello <img src=x onerror=alert(1)> **bold**\n| A |\n| --- |\n| <script>evil()</script> |')
  assert.ok(!html.includes('<img'))
  assert.ok(!html.includes('<script>'))
  assert.ok(html.includes('&lt;img'))
  assert.ok(html.includes('&lt;script&gt;'))
  assert.ok(html.includes('<strong>bold</strong>'))
})

test('renderMd renders headings, lists, inline code, and tables', () => {
  const md = [
    '# 标题一',
    '## 标题二',
    '- 条目 A `code`',
    '- 条目 B *斜体*',
    '| 指标 | 数值 |',
    '| --- | --- |',
    '| PE | 12.5 |',
  ].join('\n')
  const html = renderMd(md)
  assert.ok(html.includes('<h2>标题一</h2>'))
  assert.ok(html.includes('<h3>标题二</h3>'))
  assert.ok(html.includes('<ul><li>条目 A <code>code</code></li><li>条目 B <em>斜体</em></li></ul>'))
  assert.ok(html.includes('<table><thead><tr><th>指标</th><th>数值</th></tr></thead><tbody><tr><td>PE</td><td>12.5</td></tr></tbody></table>'))
})
