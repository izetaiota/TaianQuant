<template>
  <Teleport to="body">
    <div v-if="store.drawerOpen" class="wd-backdrop" @click="store.drawerOpen = false">
      <aside class="wd-drawer" @click.stop>
        <header class="wd-head">
          <div>
            <h3 class="wd-title">管理「{{ store.currentTabPreset.label }}」板块</h3>
            <p class="wd-sub">勾选即可添加或取消板块，修改后自动保存到你的账户</p>
          </div>
          <button type="button" class="wd-close" title="关闭" @click="store.drawerOpen = false">×</button>
        </header>

        <div class="wd-filters">
          <input
            v-model.trim="keyword"
            type="text"
            placeholder="搜索板块名称或功能说明..."
            class="wd-search"
          />
          <div class="wd-cats">
            <button
              type="button"
              class="wd-cat"
              :class="{ on: activeCat === 'ALL' }"
              @click="activeCat = 'ALL'"
            >
              全部 ({{ WIDGET_LIST.length }})
            </button>
            <button
              v-for="cat in WIDGET_CATEGORIES"
              :key="cat"
              type="button"
              class="wd-cat"
              :class="{ on: activeCat === cat }"
              @click="activeCat = cat"
            >
              {{ cat }}
            </button>
          </div>
        </div>

        <div class="wd-body">
          <div
            v-for="w in filteredWidgets"
            :key="w.id"
            class="wd-item"
            :class="{ active: isAdded(w.id) }"
          >
            <div class="wd-item-main" @click="store.toggleWidget(w.id)">
              <span class="wd-check" :class="{ checked: isAdded(w.id) }">
                {{ isAdded(w.id) ? '✓' : '' }}
              </span>
              <div class="wd-info">
                <div class="wd-name-row">
                  <span class="wd-name">{{ w.title }}</span>
                  <span class="wd-badge">{{ w.category }}</span>
                </div>
                <p class="wd-desc">{{ w.description }}</p>
              </div>
            </div>

            <div v-if="isAdded(w.id)" class="wd-item-extra">
              <span class="wd-span-label">宽度</span>
              <div class="wd-span-group">
                <button
                  v-for="opt in SPAN_OPTIONS"
                  :key="opt.value"
                  type="button"
                  class="wd-span-btn"
                  :class="{ on: getSpan(w.id) === opt.value }"
                  @click="store.setWidgetSpan(w.id, opt.value)"
                >
                  {{ opt.label }}
                </button>
              </div>
            </div>
          </div>

          <div v-if="!filteredWidgets.length" class="wd-empty">未找到匹配的板块</div>
        </div>

        <footer class="wd-foot">
          <button type="button" class="wd-btn-ghost" @click="store.resetActiveTab()">
            恢复当前版面默认
          </button>
          <span class="wd-count">已启用 {{ store.activeWidgets.length }} 个板块</span>
          <button type="button" class="wd-btn-primary" @click="store.drawerOpen = false">
            完成
          </button>
        </footer>
      </aside>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  SPAN_OPTIONS,
  WIDGET_CATEGORIES,
  WIDGET_LIST,
  type WidgetCategory,
} from '../config/widgets'
import { useCockpitLayoutStore } from '../store/layoutStore'

const store = useCockpitLayoutStore()
const keyword = ref('')
const activeCat = ref<'ALL' | WidgetCategory>('ALL')

const filteredWidgets = computed(() => {
  const q = keyword.value.toLowerCase()
  return WIDGET_LIST.filter((w) => {
    if (activeCat.value !== 'ALL' && w.category !== activeCat.value) return false
    if (!q) return true
    return (
      w.title.toLowerCase().includes(q) ||
      w.description.toLowerCase().includes(q) ||
      w.category.toLowerCase().includes(q)
    )
  })
})

function isAdded(id: string): boolean {
  return store.activeWidgetIds.has(id)
}

function getSpan(id: string) {
  return store.activeWidgets.find((w) => w.id === id)?.span ?? 4
}
</script>

<style scoped>
.wd-backdrop {
  position: fixed;
  inset: 0;
  z-index: 2200;
  background: rgba(2, 12, 24, 0.68);
  backdrop-filter: blur(2px);
  display: flex;
  justify-content: flex-end;
}

.wd-drawer {
  width: min(460px, 94vw);
  height: 100%;
  background: #031528;
  border-left: 1px solid rgba(56, 189, 248, 0.25);
  box-shadow: -12px 0 36px rgba(0, 0, 0, 0.55);
  display: flex;
  flex-direction: column;
  color: #e2e8f0;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}

.wd-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px;
  border-bottom: 1px solid rgba(51, 65, 85, 0.5);
}

.wd-title {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
  color: #f1f5f9;
}

.wd-sub {
  margin: 4px 0 0;
  font-size: 11px;
  color: #64748b;
}

.wd-close {
  border: 1px solid rgba(51, 65, 85, 0.6);
  background: rgba(30, 41, 59, 0.45);
  color: #94a3b8;
  width: 28px;
  height: 28px;
  border-radius: 6px;
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
}
.wd-close:hover {
  color: #f1f5f9;
  border-color: rgba(56, 189, 248, 0.6);
}

.wd-filters {
  padding: 10px 16px;
  border-bottom: 1px solid rgba(51, 65, 85, 0.4);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.wd-search {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid rgba(51, 65, 85, 0.7);
  background: rgba(5, 27, 50, 0.9);
  color: #e2e8f0;
  border-radius: 6px;
  padding: 7px 10px;
  font-size: 12px;
  outline: none;
}
.wd-search:focus {
  border-color: rgba(34, 211, 238, 0.7);
}
.wd-search::placeholder {
  color: #475569;
}

.wd-cats {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.wd-cat {
  border: 1px solid rgba(51, 65, 85, 0.5);
  background: rgba(5, 27, 50, 0.6);
  color: #94a3b8;
  border-radius: 4px;
  padding: 3px 8px;
  font-size: 11px;
  cursor: pointer;
  transition: all 0.15s;
}
.wd-cat:hover {
  color: #e2e8f0;
}
.wd-cat.on {
  color: #67e8f9;
  border-color: rgba(34, 211, 238, 0.6);
  background: rgba(34, 211, 238, 0.14);
}

.wd-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 10px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.wd-body::-webkit-scrollbar {
  width: 6px;
}
.wd-body::-webkit-scrollbar-thumb {
  background: rgba(51, 65, 85, 0.6);
  border-radius: 3px;
}

.wd-item {
  border: 1px solid rgba(51, 65, 85, 0.55);
  background: rgba(5, 27, 50, 0.75);
  border-radius: 8px;
  padding: 10px 12px;
  transition: all 0.15s;
}
.wd-item.active {
  border-color: rgba(34, 211, 238, 0.55);
  background: rgba(8, 39, 72, 0.85);
}

.wd-item-main {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  cursor: pointer;
}

.wd-check {
  width: 18px;
  height: 18px;
  margin-top: 2px;
  flex-shrink: 0;
  border-radius: 4px;
  border: 1px solid rgba(100, 116, 139, 0.7);
  background: rgba(3, 21, 40, 0.9);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
  color: #031528;
}
.wd-check.checked {
  border-color: #22d3ee;
  background: #22d3ee;
}

.wd-info {
  flex: 1;
  min-width: 0;
}

.wd-name-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.wd-name {
  font-size: 13px;
  font-weight: 600;
  color: #f1f5f9;
}

.wd-badge {
  font-size: 10px;
  color: #7dd3fc;
  background: rgba(56, 189, 248, 0.12);
  border: 1px solid rgba(56, 189, 248, 0.25);
  padding: 1px 6px;
  border-radius: 4px;
  flex-shrink: 0;
}

.wd-desc {
  margin: 4px 0 0;
  font-size: 11px;
  line-height: 1.45;
  color: #94a3b8;
}

.wd-item-extra {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid rgba(51, 65, 85, 0.45);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.wd-span-label {
  font-size: 11px;
  color: #64748b;
}

.wd-span-group {
  display: flex;
  gap: 4px;
}

.wd-span-btn {
  border: 1px solid rgba(51, 65, 85, 0.6);
  background: rgba(3, 21, 40, 0.7);
  color: #94a3b8;
  border-radius: 4px;
  padding: 2px 8px;
  font-size: 11px;
  cursor: pointer;
}
.wd-span-btn.on {
  border-color: #22d3ee;
  background: rgba(34, 211, 238, 0.16);
  color: #67e8f9;
  font-weight: 600;
}

.wd-empty {
  text-align: center;
  padding: 36px 0;
  font-size: 12px;
  color: #64748b;
}

.wd-foot {
  padding: 12px 16px;
  border-top: 1px solid rgba(51, 65, 85, 0.5);
  display: flex;
  align-items: center;
  gap: 10px;
}

.wd-count {
  margin-left: auto;
  font-size: 11px;
  color: #64748b;
}

.wd-btn-ghost {
  border: 1px solid rgba(51, 65, 85, 0.7);
  background: rgba(30, 41, 59, 0.4);
  color: #cbd5e1;
  border-radius: 6px;
  padding: 6px 10px;
  font-size: 12px;
  cursor: pointer;
}
.wd-btn-ghost:hover {
  border-color: rgba(248, 113, 113, 0.55);
  color: #fca5a5;
}

.wd-btn-primary {
  border: none;
  background: linear-gradient(135deg, #22d3ee, #38bdf8);
  color: #031528;
  font-weight: 700;
  border-radius: 6px;
  padding: 6px 16px;
  font-size: 12px;
  cursor: pointer;
}
</style>
