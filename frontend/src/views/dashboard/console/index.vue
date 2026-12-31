<!-- 工作台页面：内嵌市场驾驶舱（保留左侧菜单与顶栏） -->
<template>
  <div class="console-page">
    <Cockpit embedded />
  </div>
</template>

<script setup lang="ts">
  import Cockpit from '../cockpit/index.vue'
  defineOptions({ name: 'Console' })
</script>

<style lang="scss" scoped>
  .console-page {
    display: flex;
    flex-direction: column;
  }
</style>
