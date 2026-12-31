// 同 key 共享轮询
// 同一 key 的多个组件共享一个定时器 + 数据快照；最后一个订阅者卸载时停止循环
import { shallowRef, onMounted, onBeforeUnmount, type Ref } from 'vue'

interface Channel<T> {
  data: T | null
  error: string | null
  timer: number | null
  refs: number
  inFlight: boolean
  fn: () => Promise<unknown>
  interval: number
  listeners: Set<(d: T | null, e: string | null) => void>
}

const channels = new Map<string, Channel<unknown>>()

function getChannel<T>(key: string, fn: () => Promise<T>, interval: number): Channel<T> {
  let ch = channels.get(key) as Channel<T> | undefined
  if (!ch) {
    ch = { data: null, error: null, timer: null, refs: 0, inFlight: false, fn, interval, listeners: new Set() }
    channels.set(key, ch as Channel<unknown>)
  }
  return ch
}

async function tick<T>(key: string) {
  const ch = channels.get(key) as Channel<T> | undefined
  if (!ch || ch.inFlight || document.hidden) return
  ch.inFlight = true
  try {
    ch.data = (await ch.fn()) as T
    ch.error = null
  } catch (e) {
    ch.error = e instanceof Error ? e.message : String(e)
  } finally {
    ch.inFlight = false
    ch.listeners.forEach((l) => l(ch.data, ch.error))
  }
}

export function useSharedPolling<T>(key: string, fn: () => Promise<T>, interval: number) {
  const data = shallowRef<T | null>(null)
  const error = shallowRef<string | null>(null)
  const ch = getChannel(key, fn, interval)

  const listener = (d: T | null, e: string | null) => {
    data.value = d
    error.value = e
  }

  onMounted(() => {
    ch.listeners.add(listener as (d: unknown, e: string | null) => void)
    ch.refs++
    // 已有数据先给快照
    if (ch.data != null) listener(ch.data, ch.error)
    if (ch.timer == null) {
      tick<T>(key)
      ch.timer = window.setInterval(() => tick<T>(key), interval)
    }
  })

  onBeforeUnmount(() => {
    ch.listeners.delete(listener as (d: unknown, e: string | null) => void)
    ch.refs--
    if (ch.refs <= 0 && ch.timer != null) {
      window.clearInterval(ch.timer)
      ch.timer = null
      ch.refs = 0
    }
  })

  return { data, error }
}
