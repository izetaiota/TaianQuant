// 股票代码前缀归一

/** 6 位纯数字 → 带市场前缀（腾讯口径 sh/sz/bj） */
export function toMarketCode(raw: string): string {
  const code = raw.trim().toLowerCase()
  if (/^(sh|sz|bj)\d{6}$/.test(code)) return code
  const m = code.match(/\d{6}/)
  if (!m) return code
  const c = m[0]
  if (c[0] === '6' || c[0] === '9') return `sh${c}`
  if (c[0] === '8' || c[0] === '4') return `bj${c}`
  return `sz${c}`
}

/** 任意输入 → 6 位纯数字（去前缀/去后缀 .SH/.SZ） */
export function normalizeStockCode(raw: string): string {
  const m = String(raw).match(/\d{6}/)
  return m ? m[0] : String(raw).trim()
}
