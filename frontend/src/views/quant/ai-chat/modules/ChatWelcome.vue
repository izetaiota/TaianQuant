<script setup lang="ts">
import { computed, ref } from 'vue'
import { Icon } from '@iconify/vue'

type DomainKey = 'research' | 'quant' | 'data'

interface DomainConfig {
  key: DomainKey
  label: string
  icon: string
  chips: { label: string; prompt: string }[]
  suggestions: string[]
}

const emit = defineEmits<{
  (e: 'select-prompt', prompt: string): void
}>()

const activeDomain = ref<DomainKey>('research')

const domains: DomainConfig[] = [
  {
    key: 'research',
    label: '投研',
    icon: 'ri:cup-line',
    chips: [
      { label: '财务健康诊断', prompt: '请从盈利能力、现金流含金量与资产负债结构三个维度诊断这只股票的财务健康度：' },
      { label: '公司一页纸', prompt: '请帮我梳理公司核心看点、历史估值分位与主要风险线索：' },
      { label: '多股横向对比', prompt: '对比几只同行业龙头的 ROE、毛利率、估值和近期动量应该重点看哪些口径？' },
      { label: '晨会纪要', prompt: '请帮我总结一份 A 股盘前晨会观察框架（指数情绪、热点题材、资金风向）。' },
      { label: '估值分位', prompt: 'PE(TTM)、PB 历史分位与股息率在周期股与消费股里分别该怎么看？' },
      { label: '情绪周期', prompt: '当前市场情绪分与涨停连板梯队在判断短线主升/退潮阶段时有什么信号意义？' },
    ],
    suggestions: [
      'A 股财务健康诊断中，「净利润含金量」和「资产负债率」应该结合哪些科目交叉验证？',
      '如何用 3 年期 PE(TTM) / PB 历史分位识别业绩拐点与估值陷阱？',
      '盘前晨会纪要里，沪深港通资金与宽基 ETF 净申赎分别代表什么资金信号？',
      '对比白酒与新能源行业龙头时，哪些财务指标最容易出现口径不可比？',
    ],
  },
  {
    key: 'quant',
    label: '量化',
    icon: 'ri:code-s-slash-line',
    chips: [
      { label: '策略构思', prompt: '帮我设计一个低回撤的 A 股趋势跟踪策略思路，包含入场、止损与仓位约束。' },
      { label: '技术指标解读', prompt: 'MACD 底背离配合 RSI 超卖与布林带收口时，如何避免震荡市反复打脸？' },
      { label: '回测防过拟合', prompt: '为什么回测还要看 Newey-West t 值、Deflated Sharpe 和 2x 成本压测？' },
      { label: '未来函数核查', prompt: '什么是回测中的「截断重算核查」？哪些常见写法会不小心引入未来函数？' },
      { label: '自定义信号', prompt: '如何用均线、成交量与动量指标组合一条可执行的多条件选股与回测信号？' },
      { label: '组合敞口风控', prompt: '多标的组合回测设置最大持仓 10 只与总敞口上限 95% 对夏普和回撤有什么影响？' },
    ],
    suggestions: [
      '帮我构思一个兼顾胜率与赔率的「放量突破 MA20 + 回撤控制」量化策略规则',
      '解释一下 Deflated Sharpe Ratio（DSR）是如何惩罚多次试错调参的',
      'A 股回测中「次日开盘撮合 + 涨跌停与停牌拒单」会带来哪些收益差异？',
      '多标的组合回测里 Benjamini-Hochberg (FDR) 校正有什么实际意义？',
    ],
  },
  {
    key: 'data',
    label: '数据',
    icon: 'ri:database-2-line',
    chips: [
      { label: '数据质量自检', prompt: '分析一只 A 股前，主板、科创板/创业板和 ST 股的数据异常检验规则有哪些区别？' },
      { label: '同步顺序', prompt: '基础信息、日线行情、每日指标、技术指标与情绪快照的标准同步顺序是什么？' },
      { label: '财报披露期', prompt: '为什么系统按一季报 4/30、半年报 8/31、三季报 10/31 截止日判断最新完整报告期？' },
      { label: '数据源容灾', prompt: '实时行情的腾讯主源 + 新浪兜底 + curl TLS 回退机制是如何协作防限流的？' },
      { label: '国家队与ETF', prompt: '每日宽基 ETF 净申赎估算与巨潮定期报告前十大持有人快照的区别是什么？' },
    ],
    suggestions: [
      '数据同步排查：当「情绪快照」提示缺少涨跌停池数据时，应当按什么顺序补齐？',
      '为什么 A 股北向每日持股明细停披后，要改看沪深港通资金流向与十大成交股？',
      '数据源管理里的 TTL 缓存与 in-flight 合并是如何防止突发并发打爆上游接口的？',
    ],
  },
]

const currentDomain = computed(
  () => domains.find((d) => d.key === activeDomain.value) ?? domains[0]
)
</script>

<template>
  <div class="wb-welcome">
    <div class="wb-hero">
      <h1 class="wb-title">泰安 AI，你的投研搭档</h1>

      <!-- 模式切换胶囊（仿 WorkBuddy 顶部分段胶囊） -->
      <div class="domain-tabs">
        <button
          v-for="d in domains"
          :key="d.key"
          class="domain-tab"
          :class="{ active: activeDomain === d.key }"
          @click="activeDomain = d.key"
        >
          <Icon :icon="d.icon" />
          <span>{{ d.label }}</span>
        </button>
      </div>

      <!-- 能力快捷标签行 -->
      <div class="cap-chips">
        <button
          v-for="c in currentDomain.chips"
          :key="c.label"
          class="cap-chip"
          @click="emit('select-prompt', c.prompt)"
        >
          {{ c.label }}
        </button>
      </div>

      <!-- 核心大输入卡片插槽 -->
      <div class="hero-composer-slot">
        <slot name="composer" />
      </div>

      <!-- 推荐提问列表（带 ↗ 箭头） -->
      <div class="suggest-list">
        <button
          v-for="q in currentDomain.suggestions"
          :key="q"
          class="suggest-pill"
          @click="emit('select-prompt', q)"
        >
          <span>{{ q }}</span>
          <Icon icon="ri:arrow-right-up-line" class="suggest-arrow" />
        </button>
      </div>
    </div>
  </div>
</template>

<style lang="scss" scoped>
.wb-welcome {
  flex: 1;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 24px 24px 7vh;
}

.wb-hero {
  width: 100%;
  max-width: 680px;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.wb-title {
  margin: 0 0 14px;
  font-size: 30px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: #111827;
  text-align: center;
}

.domain-tabs {
  display: inline-flex;
  align-items: center;
  padding: 4px;
  border-radius: 999px;
  background: #f3f4f6;
  margin-bottom: 22px;
  gap: 2px;
}

.domain-tab {
  border: none;
  background: transparent;
  padding: 6px 14px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 500;
  color: #4b5563;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  cursor: pointer;
  transition: all 0.16s;

  &:hover { color: #111827; }
  &.active {
    background: #fff;
    color: #111827;
    box-shadow: 0 1px 4px rgba(15, 23, 42, 0.08);
  }
}

.cap-chips {
  width: 100%;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 7px;
  margin-bottom: 12px;
}

.cap-chip {
  height: 29px;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid #e5e7eb;
  background: #fff;
  color: #374151;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s;

  &:hover {
    border-color: #cbd5e1;
    background: #f8fafc;
    color: #111827;
  }
}

.hero-composer-slot {
  width: 100%;
}

.suggest-list {
  width: 100%;
  margin-top: 16px;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
}

.suggest-pill {
  width: 100%;
  border: 1px solid #eceef2;
  background: #fff;
  padding: 9px 14px;
  border-radius: 12px;
  font-size: 13px;
  color: #374151;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  text-align: left;
  cursor: pointer;
  transition: all 0.15s;

  &:hover {
    border-color: #cbd5e1;
    background: #f8fafc;
    color: #111827;
    transform: translateY(-1px);
  }
}

.suggest-arrow {
  font-size: 14px;
  color: #9ca3af;
  flex-shrink: 0;
}

@media (max-width: 768px) {
  .wb-title { font-size: 24px; }
  .cap-chips { justify-content: center; }
}
</style>
