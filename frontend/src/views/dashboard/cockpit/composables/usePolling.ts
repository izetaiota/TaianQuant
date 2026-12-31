// 单组件轮询
// tab 隐藏时暂停，防止 in-flight 重叠；返回 { data, loading, error, refresh }
import { ref, shallowRef, onMounted, onBeforeUnmount, watch, type Ref } from 'vue'

export interface PollingState<T> {
  data: Ref<T | null>
  loading: Ref<boolean>
  error: Ref<string | null>
  refresh: () => Promise<void>
}

export function usePolling<T>(fn: () => Promise<T>, interval: number, enabled: Ref<boolean> | boolean = true): PollingState<T> {
  const data = shallowRef<T | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)
  let timer: number | undefined
  let inFlight = false
  let disposed = false

  const isEnabled = () => (typeof enabled === 'boolean' ? enabled : enabled.value)

  async function run() {
    if (inFlight || disposed || document.hidden || !isEnabled()) return
    inFlight = true
    loading.value = true
    try {
      const r = await fn()
      if (!disposed) {
        data.value = r
        error.value = null
      }
    } catch (e) {
      if (!disposed) error.value = e instanceof Error ? e.message : String(e)
    } finally {
      inFlight = false
      loading.value = false
    }
  }

  function start() {
    stop()
    if (!isEnabled()) return
    run()
    timer = window.setInterval(run, interval)
  }
  function stop() {
    if (timer) {
      window.clearInterval(timer)
      timer = undefined
    }
  }
  function onVis() {
    if (!document.hidden) run()
  }

  onMounted(() => {
    start()
    document.addEventListener('visibilitychange', onVis)
  })
  onBeforeUnmount(() => {
    disposed = true
    stop()
    document.removeEventListener('visibilitychange', onVis)
  })

  if (typeof enabled !== 'boolean') {
    watch(enabled, (v) => (v ? start() : stop()))
  }

  return { data, loading, error, refresh: run }
}
