// SVG 自适应尺寸
// 使用 watch(boxRef) 兼容 AsyncContent 等条件渲染：元素延迟挂载后也能自动绑定 ResizeObserver
import { ref, reactive, watch, onBeforeUnmount } from 'vue'

export function useElementSize(threshold = 0) {
  const boxRef = ref<HTMLElement | null>(null)
  const size = reactive({ w: 0, h: 0 })
  let ro: ResizeObserver | undefined

  function update(w: number, h: number) {
    const rw = Math.round(w)
    const rh = Math.round(h)
    if (Math.abs(rw - size.w) > threshold || Math.abs(rh - size.h) > threshold) {
      size.w = rw
      size.h = rh
    }
  }

  watch(
    boxRef,
    (el, _prev, onCleanup) => {
      if (!el) return
      const observer = new ResizeObserver((entries) => {
        const r = entries[0]?.contentRect
        if (r) update(r.width, r.height)
      })
      observer.observe(el)
      ro = observer

      const rect = el.getBoundingClientRect()
      update(rect.width, rect.height)

      onCleanup(() => {
        observer.disconnect()
        if (ro === observer) ro = undefined
      })
    },
    { immediate: true, flush: 'post' }
  )

  onBeforeUnmount(() => ro?.disconnect())

  return { boxRef, size }
}
