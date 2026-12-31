import DefaultTheme from 'vitepress/theme'
import type { Theme } from 'vitepress'
import ShowcaseGallery from './components/ShowcaseGallery.vue'
import './custom.css'

export default {
  extends: DefaultTheme,
  enhanceApp({ app }) {
    app.component('ShowcaseGallery', ShowcaseGallery)
  },
} satisfies Theme
