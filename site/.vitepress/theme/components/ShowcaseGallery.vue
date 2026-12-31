<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { withBase } from 'vitepress'

export interface ShowcaseItem {
  title: string
  tag: string
  desc: string
  src: string
}

const props = withDefaults(
  defineProps<{
    heading: string
    subtitle: string
    items: ShowcaseItem[]
  }>(),
  {}
)

const active = ref<ShowcaseItem | null>(null)

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') active.value = null
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onUnmounted(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <section class="tq-showcase-wrap">
    <div class="tq-showcase-head">
      <h2>{{ heading }}</h2>
      <p>{{ subtitle }}</p>
    </div>

    <div class="tq-showcase-grid">
      <article
        v-for="item in items"
        :key="item.src"
        class="tq-shot-card"
        role="button"
        tabindex="0"
        @click="active = item"
        @keydown.enter="active = item"
      >
        <div class="tq-shot-media">
          <img :src="withBase(item.src)" :alt="item.title" loading="lazy" />
        </div>
        <div class="tq-shot-meta">
          <div class="tq-shot-title-row">
            <h3>{{ item.title }}</h3>
            <span class="tq-shot-tag">{{ item.tag }}</span>
          </div>
          <p>{{ item.desc }}</p>
        </div>
      </article>
    </div>

    <Teleport to="body">
      <div v-if="active" class="tq-lightbox" @click="active = null">
        <div class="tq-lightbox-inner" @click.stop>
          <button type="button" class="tq-lightbox-close" aria-label="Close" @click="active = null">×</button>
          <img :src="withBase(active.src)" :alt="active.title" />
          <div class="tq-lightbox-caption">
            <strong>{{ active.title }}</strong>
            <span>{{ active.desc }}</span>
          </div>
        </div>
      </div>
    </Teleport>
  </section>
</template>
