<template>
  <!-- loading skeleton -->
  <div v-if="loading" class="ac-skeleton">
    <div
      v-for="i in skeletonRows"
      :key="i"
      class="ac-bar"
      :style="{ width: `${88 - ((i - 1) % 3) * 12}%` }"
    />
    <div class="ac-tip">数据加载中…</div>
  </div>

  <!-- error -->
  <div v-else-if="error" class="ac-center">
    <button class="ac-retry" @click="$emit('retry')">
      数据获取失败，点击重试{{ error ? `(${error})` : '' }}
    </button>
  </div>

  <!-- empty -->
  <div v-else-if="empty" class="ac-center ac-empty">
    {{ emptyMessage || '暂无数据' }}
  </div>

  <!-- content -->
  <slot v-else />
</template>

<script setup lang="ts">
// 异步内容四态包装
withDefaults(
  defineProps<{
    loading: boolean
    error: string | null
    empty: boolean
    emptyMessage?: string
    skeletonRows?: number
  }>(),
  { skeletonRows: 6 },
)

defineEmits<{ retry: [] }>()
</script>

<style scoped>
.ac-skeleton {
  display: flex;
  height: 100%;
  flex-direction: column;
  gap: 6px;
  padding: 8px;
}
.ac-bar {
  height: 12px;
  flex-shrink: 0;
  border-radius: 4px;
  background: rgba(30, 41, 59, 0.4);
}
.ac-tip {
  margin-top: auto;
  padding-top: 4px;
  text-align: center;
  font-size: 11px;
  color: #475569;
}
.ac-center {
  display: flex;
  height: 100%;
  align-items: center;
  justify-content: center;
  font-size: 11px;
}
.ac-empty {
  color: #475569;
}
.ac-retry {
  height: 100%;
  width: 100%;
  border: none;
  background: transparent;
  color: #64748b;
  cursor: pointer;
  transition: color 0.15s;
}
.ac-retry:hover {
  color: #cbd5e1;
}
</style>
