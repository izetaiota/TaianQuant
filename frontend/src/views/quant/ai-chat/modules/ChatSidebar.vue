<script setup lang="ts">
import { Icon } from '@iconify/vue'

export interface ChatSessionBrief {
  id: number
  title: string
  updatedAt: number
}

export interface HistoryGroup {
  label: string
  items: ChatSessionBrief[]
}

defineProps<{
  open: boolean
  historyGroups: HistoryGroup[]
  activeHistoryId: number | null
  activeModelLabel?: string
  modelConfigured?: boolean
}>()

const emit = defineEmits<{
  (e: 'new-chat'): void
  (e: 'select-history', id: number): void
  (e: 'delete-history', id: number): void
  (e: 'toggle-sidebar'): void
  (e: 'open-custom-model'): void
}>()
</script>

<template>
  <aside class="chat-sidebar" :class="{ closed: !open }">
    <div class="sb-header">
      <button class="new-chat-btn" @click="emit('new-chat')">
        <Icon icon="ri:add-line" />
        <span>新对话</span>
      </button>
      <button class="sb-fold-btn" title="收起侧栏" @click="emit('toggle-sidebar')">
        <Icon icon="ri:sidebar-fold-line" />
      </button>
    </div>

    <div class="sb-history">
      <div v-if="!historyGroups.length" class="sb-empty">
        <Icon icon="ri:chat-history-line" class="sb-empty-icon" />
        <div class="sb-empty-title">暂无历史会话</div>
        <div class="sb-empty-desc">提问后将自动保存对话记录</div>
      </div>
      <template v-for="group in historyGroups" :key="group.label">
        <div class="sb-group-label">{{ group.label }}</div>
        <div
          v-for="item in group.items"
          :key="item.id"
          class="sb-conv-item"
          :class="{ active: activeHistoryId === item.id }"
          @click="emit('select-history', item.id)"
        >
          <Icon icon="ri:chat-3-line" class="sb-conv-icon" />
          <span class="sb-conv-title">{{ item.title }}</span>
          <button
            class="sb-conv-del"
            title="删除会话"
            @click.stop="emit('delete-history', item.id)"
          >
            <Icon icon="ri:delete-bin-6-line" />
          </button>
        </div>
      </template>
    </div>

    <div class="sb-footer">
      <button class="sb-model-btn" @click="emit('open-custom-model')">
        <span class="sb-model-left">
          <span class="sb-dot" :class="{ ok: modelConfigured }" />
          <span class="sb-model-name">{{ activeModelLabel || '模型管理' }}</span>
        </span>
        <Icon icon="ri:equalizer-line" class="sb-model-gear" />
      </button>
    </div>
  </aside>
</template>

<style lang="scss" scoped>
.chat-sidebar {
  width: 224px;
  min-width: 224px;
  display: flex;
  flex-direction: column;
  background: #f9fafb;
  border-right: 1px solid #eef0f3;
  transition: width 0.22s ease, min-width 0.22s ease, opacity 0.18s;
  overflow: hidden;

  &.closed {
    width: 0;
    min-width: 0;
    opacity: 0;
    pointer-events: none;
  }
}

.sb-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 14px 12px 10px;
  flex-shrink: 0;
}

.new-chat-btn {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 12px;
  border-radius: 10px;
  border: 1px solid #e5e7eb;
  background: #fff;
  cursor: pointer;
  font-size: 13px;
  font-weight: 500;
  color: #111827;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
  transition: all 0.16s;

  &:hover {
    background: #f8fafc;
    border-color: #cbd5e1;
  }
  svg { font-size: 16px; }
}

.sb-fold-btn {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  border: 1px solid transparent;
  background: transparent;
  color: #64748b;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  font-size: 16px;
  flex-shrink: 0;
  transition: all 0.15s;

  &:hover {
    background: #eef2f7;
    color: #0f172a;
  }
}

.sb-history {
  flex: 1;
  overflow-y: auto;
  padding: 4px 10px 16px;

  &::-webkit-scrollbar { width: 4px; }
  &::-webkit-scrollbar-thumb { border-radius: 2px; background: #e2e8f0; }
}

.sb-empty {
  margin-top: 32px;
  padding: 20px 12px;
  border-radius: 12px;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 4px;
  color: #9ca3af;
}

.sb-empty-icon {
  font-size: 20px;
  color: #cbd5e1;
  margin-bottom: 4px;
}

.sb-empty-title {
  font-size: 12.5px;
  font-weight: 500;
  color: #6b7280;
}

.sb-empty-desc {
  font-size: 11px;
  color: #9ca3af;
}

.sb-group-label {
  padding: 12px 8px 5px;
  font-size: 11px;
  font-weight: 600;
  color: #9ca3af;
  letter-spacing: 0.3px;
}

.sb-conv-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 9px;
  cursor: pointer;
  transition: background 0.14s;
  color: #374151;
  font-size: 12.5px;

  &:hover {
    background: #f1f5f9;
    .sb-conv-del { opacity: 1; }
  }
  &.active {
    background: #e5edff;
    color: #1d4ed8;
    font-weight: 500;
  }
}

.sb-conv-icon {
  font-size: 14px;
  flex-shrink: 0;
  opacity: 0.55;
}

.sb-conv-title {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sb-conv-del {
  border: none;
  background: transparent;
  padding: 2px;
  color: #94a3b8;
  cursor: pointer;
  opacity: 0;
  display: inline-flex;
  font-size: 13px;
  transition: opacity 0.14s, color 0.14s;

  &:hover { color: #ef4444; }
}

.sb-footer {
  padding: 10px 12px 12px;
  border-top: 1px solid #eef0f3;
  flex-shrink: 0;
}

.sb-model-btn {
  width: 100%;
  height: 34px;
  padding: 0 10px;
  border-radius: 9px;
  border: 1px solid transparent;
  background: transparent;
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: #4b5563;
  cursor: pointer;
  transition: all 0.15s;

  &:hover {
    background: #fff;
    border-color: #e5e7eb;
    color: #111827;
  }
}

.sb-model-left {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
}

.sb-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #f59e0b;
  flex-shrink: 0;

  &.ok { background: #22c55e; }
}

.sb-model-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 500;
}

.sb-model-gear {
  font-size: 14px;
  color: #94a3b8;
  flex-shrink: 0;
}
</style>
