<!-- 系统logo -->
<template>
  <img
    class="tq-logo"
    :src="variant === 'white' ? '/app-logo-white.png' : '/app-logo.png'"
    alt="logo"
    :style="{ width: `${size}px`, height: `${size}px` }"
  />
</template>

<script setup lang="ts">
  defineOptions({ name: 'ArtLogo' })

  interface Props {
    size?: number | string
    variant?: 'red' | 'white'
  }

  const props = withDefaults(defineProps<Props>(), {
    size: 36,
    variant: 'red'
  })

  const { size, variant } = toRefs(props)
</script>

<style scoped>
  .tq-logo {
    display: block;
    flex-shrink: 0;
    object-fit: contain;
    user-select: none;
  }
</style>
