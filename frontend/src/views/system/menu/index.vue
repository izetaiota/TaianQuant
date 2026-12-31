<!-- 菜单管理页面 -->
<template>
  <div class="menu-page art-full-height">
    <!-- 搜索栏 -->
    <ArtSearchBar
      v-model="formFilters"
      :items="formItems"
      :showExpand="false"
      @reset="handleReset"
      @search="handleSearch"
    />

    <ElCard class="art-table-card">
      <!-- 表格头部 -->
      <ArtTableHeader
        :showZebra="false"
        :loading="loading"
        v-model:columns="columnChecks"
        @refresh="handleRefresh"
      >
        <template #left>
          <ElButton v-auth="'add'" @click="handleAddMenu" v-ripple> 添加菜单 </ElButton>
          <ElButton @click="toggleExpand" v-ripple>
            {{ isExpanded ? '收起' : '展开' }}
          </ElButton>
          <ElButton plain @click="handleResetDefaultMenus" v-ripple> 恢复默认路由 </ElButton>
        </template>
      </ArtTableHeader>

      <ArtTable
        ref="tableRef"
        rowKey="path"
        :loading="loading"
        :columns="columns"
        :data="filteredTableData"
        :stripe="false"
        :tree-props="{ children: 'children', hasChildren: 'hasChildren' }"
        :default-expand-all="false"
      />

      <!-- 菜单弹窗 -->
      <MenuDialog
        v-model:visible="dialogVisible"
        :type="dialogType"
        :editData="editData"
        :lockType="lockMenuType"
        @submit="handleSubmit"
      />
    </ElCard>
  </div>
</template>

<script setup lang="ts">
  import { formatMenuTitle } from '@/utils/router'
  import ArtButtonTable from '@/components/core/forms/art-button-table/index.vue'
  import { useTableColumns } from '@/hooks/core/useTableColumns'
  import type { AppRouteRecord } from '@/types/router'
  import MenuDialog from './modules/menu-dialog.vue'
  import { asyncRoutes } from '@/router/routes/asyncRoutes'
  import { fetchGetMenuList, fetchResetMenuList, fetchSaveMenuList } from '@/api/system-manage'
  import { ElTag, ElMessage, ElMessageBox } from 'element-plus'

  defineOptions({ name: 'Menus' })

  // 状态管理
  const loading = ref(false)
  const isExpanded = ref(false)
  const tableRef = ref()

  // 弹窗相关
  const dialogVisible = ref(false)
  const dialogType = ref<'menu' | 'button'>('menu')
  const editData = ref<AppRouteRecord | any>(null)
  const lockMenuType = ref(false)

  // 搜索相关
  const initialSearchState = {
    name: '',
    route: ''
  }

  const formFilters = reactive({ ...initialSearchState })
  const appliedFilters = reactive({ ...initialSearchState })

  const formItems = computed(() => [
    {
      label: '菜单名称',
      key: 'name',
      type: 'input',
      props: { clearable: true }
    },
    {
      label: '路由地址',
      key: 'route',
      type: 'input',
      props: { clearable: true }
    }
  ])

  onMounted(() => {
    getMenuList()
  })

  /**
   * 获取菜单列表数据（优先加载后端持久化 SYS_MENUS，未自定义时展示系统内置 asyncRoutes）
   */
  const getMenuList = async (): Promise<void> => {
    loading.value = true

    try {
      const list = await fetchGetMenuList()
      if (Array.isArray(list) && list.length > 0) {
        tableData.value = list
      } else {
        tableData.value = deepClone(asyncRoutes)
      }
    } catch {
      tableData.value = deepClone(asyncRoutes)
    } finally {
      loading.value = false
    }
  }

  /**
   * 获取菜单类型标签颜色
   * @param row 菜单行数据
   * @returns 标签颜色类型
   */
  const getMenuTypeTag = (
    row: AppRouteRecord
  ): 'primary' | 'success' | 'warning' | 'info' | 'danger' => {
    if (row.meta?.isAuthButton) return 'danger'
    if (row.children?.length) return 'info'
    if (row.meta?.link && row.meta?.isIframe) return 'success'
    if (row.path) return 'primary'
    if (row.meta?.link) return 'warning'
    return 'info'
  }

  /**
   * 获取菜单类型文本
   * @param row 菜单行数据
   * @returns 菜单类型文本
   */
  const getMenuTypeText = (row: AppRouteRecord): string => {
    if (row.meta?.isAuthButton) return '按钮'
    if (row.children?.length) return '目录'
    if (row.meta?.link && row.meta?.isIframe) return '内嵌'
    if (row.path) return '菜单'
    if (row.meta?.link) return '外链'
    return '未知'
  }

  // 表格列配置
  const { columnChecks, columns } = useTableColumns(() => [
    {
      prop: 'meta.title',
      label: '菜单名称',
      minWidth: 120,
      formatter: (row: AppRouteRecord) => formatMenuTitle(row.meta?.title)
    },
    {
      prop: 'type',
      label: '菜单类型',
      formatter: (row: AppRouteRecord) => {
        return h(ElTag, { type: getMenuTypeTag(row) }, () => getMenuTypeText(row))
      }
    },
    {
      prop: 'path',
      label: '路由',
      formatter: (row: AppRouteRecord) => {
        if (row.meta?.isAuthButton) return ''
        return row.meta?.link || row.path || ''
      }
    },
    {
      prop: 'meta.roles',
      label: '允许角色',
      minWidth: 160,
      formatter: (row: AppRouteRecord) => {
        if (row.meta?.isAuthButton) return ''
        const roles = row.meta?.roles
        if (!roles?.length) return h(ElTag, { size: 'small', type: 'info' }, () => '全员可见')
        return h(
          'div',
          { style: 'display:flex;flex-wrap:wrap;gap:4px;' },
          roles.map((r) => h(ElTag, { size: 'small', effect: 'plain' }, () => r))
        )
      }
    },
    {
      prop: 'meta.authList',
      label: '权限标识',
      formatter: (row: AppRouteRecord) => {
        if (row.meta?.isAuthButton) {
          return row.meta?.authMark || ''
        }
        if (!row.meta?.authList?.length) return ''
        return `${row.meta.authList.length} 个权限标识`
      }
    },
    {
      prop: 'status',
      label: '状态',
      width: 90,
      formatter: (row: AppRouteRecord) =>
        row.meta?.isHide
          ? h(ElTag, { type: 'info', size: 'small' }, () => '隐藏')
          : h(ElTag, { type: 'success', size: 'small' }, () => '启用')
    },
    {
      prop: 'operation',
      label: '操作',
      width: 180,
      align: 'right',
      formatter: (row: AppRouteRecord) => {
        const buttonStyle = { style: 'text-align: right' }

        if (row.meta?.isAuthButton) {
          return h('div', buttonStyle, [
            h(ArtButtonTable, {
              type: 'edit',
              onClick: () => handleEditAuth(row)
            }),
            h(ArtButtonTable, {
              type: 'delete',
              onClick: () => handleDeleteAuth(row)
            })
          ])
        }

        return h('div', buttonStyle, [
          h(ArtButtonTable, {
            type: 'add',
            onClick: () => handleAddAuth(row),
            title: '新增权限'
          }),
          h(ArtButtonTable, {
            type: 'edit',
            onClick: () => handleEditMenu(row)
          }),
          h(ArtButtonTable, {
            type: 'delete',
            onClick: () => handleDeleteMenu(row)
          })
        ])
      }
    }
  ])

  // 数据相关
  const tableData = ref<AppRouteRecord[]>([])

  /**
   * 重置搜索条件
   */
  const handleReset = (): void => {
    Object.assign(formFilters, { ...initialSearchState })
    Object.assign(appliedFilters, { ...initialSearchState })
    getMenuList()
  }

  /**
   * 执行搜索
   */
  const handleSearch = (): void => {
    Object.assign(appliedFilters, { ...formFilters })
    getMenuList()
  }

  /**
   * 刷新菜单列表
   */
  const handleRefresh = (): void => {
    getMenuList()
  }

  /**
   * 深度克隆对象
   * @param obj 要克隆的对象
   * @returns 克隆后的对象
   */
  const deepClone = <T,>(obj: T): T => {
    if (obj === null || typeof obj !== 'object') return obj
    if (obj instanceof Date) return new Date(obj) as T
    if (Array.isArray(obj)) return obj.map((item) => deepClone(item)) as T

    const cloned = {} as T
    for (const key in obj) {
      if (Object.prototype.hasOwnProperty.call(obj, key)) {
        cloned[key] = deepClone(obj[key])
      }
    }
    return cloned
  }

  /**
   * 将权限列表转换为子节点
   * @param items 菜单项数组
   * @returns 转换后的菜单项数组
   */
  const convertAuthListToChildren = (items: AppRouteRecord[]): AppRouteRecord[] => {
    return items.map((item) => {
      const clonedItem = deepClone(item)

      if (clonedItem.children?.length) {
        clonedItem.children = convertAuthListToChildren(clonedItem.children)
      }

      if (item.meta?.authList?.length) {
        const authChildren: AppRouteRecord[] = item.meta.authList.map(
          (auth: { title: string; authMark: string }) => ({
            path: `${item.path}_auth_${auth.authMark}`,
            name: `${String(item.name)}_auth_${auth.authMark}`,
            meta: {
              title: auth.title,
              authMark: auth.authMark,
              isAuthButton: true,
              parentPath: item.path
            }
          })
        )

        clonedItem.children = clonedItem.children?.length
          ? [...clonedItem.children, ...authChildren]
          : authChildren
      }

      return clonedItem
    })
  }

  /**
   * 搜索菜单
   * @param items 菜单项数组
   * @returns 搜索结果数组
   */
  const searchMenu = (items: AppRouteRecord[]): AppRouteRecord[] => {
    const results: AppRouteRecord[] = []

    for (const item of items) {
      const searchName = appliedFilters.name?.toLowerCase().trim() || ''
      const searchRoute = appliedFilters.route?.toLowerCase().trim() || ''
      const menuTitle = formatMenuTitle(item.meta?.title || '').toLowerCase()
      const menuPath = (item.path || '').toLowerCase()
      const nameMatch = !searchName || menuTitle.includes(searchName)
      const routeMatch = !searchRoute || menuPath.includes(searchRoute)

      if (item.children?.length) {
        const matchedChildren = searchMenu(item.children)
        if (matchedChildren.length > 0) {
          const clonedItem = deepClone(item)
          clonedItem.children = matchedChildren
          results.push(clonedItem)
          continue
        }
      }

      if (nameMatch && routeMatch) {
        results.push(deepClone(item))
      }
    }

    return results
  }

  // 过滤后的表格数据
  const filteredTableData = computed(() => {
    const searchedData = searchMenu(tableData.value)
    return convertAuthListToChildren(searchedData)
  })

  const activeParentRow = ref<AppRouteRecord | null>(null)
  const editingMenuRow = ref<AppRouteRecord | null>(null)

  const findMenuByPath = (items: AppRouteRecord[], path: string): AppRouteRecord | null => {
    for (const item of items) {
      if (item.path === path) return item
      if (item.children?.length) {
        const hit = findMenuByPath(item.children, path)
        if (hit) return hit
      }
    }
    return null
  }

  const removeMenuByPath = (items: AppRouteRecord[], path: string): AppRouteRecord[] => {
    return items
      .filter((item) => item.path !== path)
      .map((item) =>
        item.children?.length ? { ...item, children: removeMenuByPath(item.children, path) } : item
      )
  }

  /**
   * 添加菜单
   */
  const handleAddMenu = (): void => {
    dialogType.value = 'menu'
    editData.value = null
    activeParentRow.value = null
    editingMenuRow.value = null
    lockMenuType.value = true
    dialogVisible.value = true
  }

  /**
   * 添加权限按钮 / 子菜单
   */
  const handleAddAuth = (row: AppRouteRecord): void => {
    dialogType.value = 'button'
    editData.value = null
    activeParentRow.value = row
    editingMenuRow.value = null
    lockMenuType.value = false
    dialogVisible.value = true
  }

  /**
   * 编辑菜单
   * @param row 菜单行数据
   */
  const handleEditMenu = (row: AppRouteRecord): void => {
    dialogType.value = 'menu'
    editData.value = row
    activeParentRow.value = null
    editingMenuRow.value = row
    lockMenuType.value = true
    dialogVisible.value = true
  }

  /**
   * 编辑权限按钮
   * @param row 权限行数据
   */
  const handleEditAuth = (row: AppRouteRecord): void => {
    dialogType.value = 'button'
    editData.value = {
      title: row.meta?.title,
      authMark: row.meta?.authMark,
      parentPath: row.meta?.parentPath
    }
    activeParentRow.value = row.meta?.parentPath ? findMenuByPath(tableData.value, String(row.meta.parentPath)) : null
    editingMenuRow.value = row
    lockMenuType.value = false
    dialogVisible.value = true
  }

  /**
   * 提交表单数据并持久化至后端 SYS_MENUS
   */
  const handleSubmit = async (formData: Record<string, any>): Promise<void> => {
    const next = deepClone(tableData.value)
    if (formData.menuType === 'button') {
      const parentPath = String(activeParentRow.value?.path || editData.value?.parentPath || '')
      const parent = parentPath ? findMenuByPath(next, parentPath) : null
      if (!parent) {
        ElMessage.error('未找到所属菜单节点')
        return
      }
      const nextAuthList = [...(parent.meta?.authList || [])]
      const newAuth = { title: String(formData.authName || ''), authMark: String(formData.authLabel || '') }
      if (editingMenuRow.value && editingMenuRow.value.meta?.isAuthButton) {
        const idx = nextAuthList.findIndex((a) => a.authMark === editingMenuRow.value?.meta?.authMark)
        if (idx >= 0) nextAuthList[idx] = newAuth
        else nextAuthList.push(newAuth)
      } else {
        nextAuthList.push(newAuth)
      }
      parent.meta = { ...parent.meta, authList: nextAuthList }
    } else {
      const menuObj: AppRouteRecord = {
        path: String(formData.path || ''),
        name: String(formData.label || formData.name || ''),
        component: String(formData.component || '/index/index'),
        meta: {
          title: String(formData.name || ''),
          icon: String(formData.icon || 'ri:menu-line'),
          keepAlive: Boolean(formData.keepAlive),
          isHide: Boolean(formData.isHide),
          isHideTab: Boolean(formData.isHideTab),
          link: formData.link || undefined,
          isIframe: Boolean(formData.isIframe),
          roles: Array.isArray(formData.roles) && formData.roles.length > 0 ? formData.roles : undefined,
        },
      }
      if (editingMenuRow.value) {
        const target = findMenuByPath(next, String(editingMenuRow.value.path))
        if (target) {
          target.path = menuObj.path
          target.name = menuObj.name
          target.component = menuObj.component
          target.meta = { ...target.meta, ...menuObj.meta }
        }
      } else if (activeParentRow.value) {
        const parent = findMenuByPath(next, String(activeParentRow.value.path))
        if (parent) {
          parent.children = [...(parent.children || []), menuObj]
        } else {
          next.push(menuObj)
        }
      } else {
        next.push(menuObj)
      }
    }
    await fetchSaveMenuList(next)
    tableData.value = next
    ElMessage.success('菜单配置已保存到后端')
  }

  /**
   * 删除菜单
   */
  const handleDeleteMenu = async (row: AppRouteRecord): Promise<void> => {
    try {
      await ElMessageBox.confirm(`确定要删除菜单「${formatMenuTitle(row.meta?.title)}」吗？`, '提示', {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        type: 'warning'
      })
      const next = removeMenuByPath(deepClone(tableData.value), String(row.path))
      await fetchSaveMenuList(next)
      tableData.value = next
      ElMessage.success('删除成功')
    } catch (error) {
      if (error !== 'cancel') {
        ElMessage.error('删除失败')
      }
    }
  }

  /**
   * 删除权限按钮
   */
  const handleDeleteAuth = async (row: AppRouteRecord): Promise<void> => {
    try {
      await ElMessageBox.confirm(`确定要删除权限标识「${row.meta?.authMark}」吗？`, '提示', {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        type: 'warning'
      })
      const next = deepClone(tableData.value)
      const parentPath = String(row.meta?.parentPath || '')
      const parent = parentPath ? findMenuByPath(next, parentPath) : null
      if (parent?.meta?.authList) {
        parent.meta.authList = parent.meta.authList.filter((a) => a.authMark !== row.meta?.authMark)
        await fetchSaveMenuList(next)
        tableData.value = next
      }
      ElMessage.success('删除成功')
    } catch (error) {
      if (error !== 'cancel') {
        ElMessage.error('删除失败')
      }
    }
  }

  const handleResetDefaultMenus = async (): Promise<void> => {
    try {
      await ElMessageBox.confirm('将清空自定义菜单配置并恢复为系统内置路由树，是否继续？', '恢复默认菜单', {
        confirmButtonText: '恢复默认',
        cancelButtonText: '取消',
        type: 'warning'
      })
      await fetchResetMenuList()
      tableData.value = deepClone(asyncRoutes)
      ElMessage.success('已恢复系统默认菜单')
    } catch (error) {
      if (error !== 'cancel') {
        ElMessage.error('重置失败')
      }
    }
  }

  /**
   * 切换展开/收起所有菜单
   */
  const toggleExpand = (): void => {
    isExpanded.value = !isExpanded.value
    nextTick(() => {
      if (tableRef.value?.elTableRef && filteredTableData.value) {
        const processRows = (rows: AppRouteRecord[]) => {
          rows.forEach((row) => {
            if (row.children?.length) {
              tableRef.value.elTableRef.toggleRowExpansion(row, isExpanded.value)
              processRows(row.children)
            }
          })
        }
        processRows(filteredTableData.value)
      }
    })
  }
</script>
