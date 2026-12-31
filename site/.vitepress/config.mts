import { defineConfig } from 'vitepress'

export default defineConfig({
  title: 'TaianQuant',
  description:
    'Local-first China A-share quantitative research, QFQ backtesting, multi-agent AI analysis & post-market review platform.',
  base: process.env.VITEPRESS_BASE || '/TaianQuant/',
  cleanUrls: true,
  lastUpdated: true,
  head: [['link', { rel: 'icon', href: '/TaianQuant/favicon.png' }]],

  themeConfig: {
    logo: '/logo.png',
    search: {
      provider: 'local',
    },
    socialLinks: [{ icon: 'github', link: 'https://github.com/izetaiota/TaianQuant' }],
  },

  locales: {
    root: {
      label: 'English',
      lang: 'en-US',
      themeConfig: {
        nav: [
          { text: 'Home', link: '/' },
          { text: 'Quick Start', link: '/guide/getting-started' },
          { text: 'Features', link: '/guide/features' },
          { text: 'API & Config', link: '/reference/api-and-env' },
        ],
        sidebar: [
          {
            text: 'Guide',
            items: [
              { text: 'Quick Start', link: '/guide/getting-started' },
              { text: 'Data Sync & Schedule', link: '/guide/data-sync' },
              { text: 'Core Features', link: '/guide/features' },
            ],
          },
          {
            text: 'Reference',
            items: [{ text: 'API & Environment Variables', link: '/reference/api-and-env' }],
          },
        ],
        footer: {
          message: 'Released under the MIT License. Strictly for research and personal journaling.',
          copyright: 'Copyright © 2026 TaianQuant Contributors',
        },
      },
    },
    zh: {
      label: '简体中文',
      lang: 'zh-CN',
      title: 'TaianQuant · 泰安量化',
      description: '聚焦沪深北 A 股的纯本地量化投研、前复权回测、多智能体分析与盘后复盘平台。',
      themeConfig: {
        nav: [
          { text: '首页', link: '/zh/' },
          { text: '快速开始', link: '/zh/guide/getting-started' },
          { text: '核心功能', link: '/zh/guide/features' },
          { text: '接口与配置', link: '/zh/reference/api-and-env' },
        ],
        sidebar: [
          {
            text: '使用指南',
            items: [
              { text: '快速开始', link: '/zh/guide/getting-started' },
              { text: '数据同步与定时任务', link: '/zh/guide/data-sync' },
              { text: '核心功能模块', link: '/zh/guide/features' },
            ],
          },
          {
            text: '参考手册',
            items: [{ text: 'API 路由与环境变量', link: '/zh/reference/api-and-env' }],
          },
        ],
        outlineTitle: '本页目录',
        docFooter: { prev: '上一篇', next: '下一篇' },
        lastUpdatedText: '最后更新于',
        footer: {
          message: '基于 MIT 协议开源 · 仅供量化工程研究与个人复盘使用，不构成任何投资建议。',
          copyright: 'Copyright © 2026 TaianQuant Contributors',
        },
      },
    },
  },
})
