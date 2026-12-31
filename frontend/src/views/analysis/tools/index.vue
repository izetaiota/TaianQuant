<template>
  <div class="px-4 py-4 max-w-[1320px] mx-auto space-y-4">
    <div class="art-card-sm !px-5 !py-3.5 flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2 class="text-[15px] font-semibold text-g-900">A 股投研工具台</h2>
        <p class="text-[12px] text-g-400 mt-0.5">
          基于本地行情、估值与合并财务快照：公司一页纸诊断 · 多股票横向对比 · 标准化晨会纪要
        </p>
      </div>
      <el-radio-group v-model="activeTab">
        <el-radio-button value="tear-sheet">公司一页纸与健康诊断</el-radio-button>
        <el-radio-button value="comparison">多股横向对比</el-radio-button>
        <el-radio-button value="morning-note">A 股晨会纪要</el-radio-button>
      </el-radio-group>
    </div>

    <TearSheetPanel
      v-show="activeTab === 'tear-sheet'"
      :initial-code="seedCode"
      @compare-with-peers="jumpToComparison"
    />
    <ComparisonPanel
      v-show="activeTab === 'comparison'"
      ref="compRef"
    />
    <MorningNotePanel
      v-show="activeTab === 'morning-note'"
      :active="activeTab === 'morning-note'"
    />
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import TearSheetPanel from './TearSheetPanel.vue'
import ComparisonPanel from './ComparisonPanel.vue'
import MorningNotePanel from './MorningNotePanel.vue'

defineOptions({ name: 'ResearchTools' })

const route = useRoute()
const activeTab = ref<'tear-sheet' | 'comparison' | 'morning-note'>('tear-sheet')
const seedCode = ref<string>('600519.SH')
const compRef = ref<InstanceType<typeof ComparisonPanel> | null>(null)

function jumpToComparison(tsCode: string) {
  activeTab.value = 'comparison'
  compRef.value?.loadWithPeers(tsCode)
}

onMounted(() => {
  const t = route.query.tab as string | undefined
  if (t === 'tear-sheet' || t === 'comparison' || t === 'morning-note') {
    activeTab.value = t
  }
  if (route.query.ts_code) {
    seedCode.value = String(route.query.ts_code)
  }
})
</script>
