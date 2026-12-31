<!-- 用户管理页面 -->
<!-- art-full-height 自动计算出页面剩余高度 -->
<!-- art-table-card 一个符合系统样式的 class，同时自动撑满剩余高度 -->
<!-- 更多 useTable 使用示例请移步至 功能示例 下面的高级表格示例或者查看官方文档 -->
<!-- useTable 文档：https://www.artd.pro/docs/zh/guide/hooks/use-table.html -->
<template>
  <div class="user-page art-full-height">
    <!-- 搜索栏 -->
    <UserSearch v-model="searchForm" @search="handleSearch" @reset="resetSearchParams"></UserSearch>

    <ElCard class="art-table-card">
      <!-- 表格头部 -->
      <ArtTableHeader v-model:columns="columnChecks" :loading="loading" @refresh="refreshData">
        <template #left>
          <ElSpace wrap>
            <ElButton @click="showDialog('add')" v-ripple>新增用户</ElButton>
            <ElButton
              v-if="selectedRows.length > 0"
              type="danger"
              plain
              @click="batchDeleteUsers"
              v-ripple
            >
              批量删除 ({{ selectedRows.length }})
            </ElButton>
          </ElSpace>
        </template>
      </ArtTableHeader>

      <!-- 表格 -->
      <ArtTable
        :loading="loading"
        :data="data"
        :columns="columns"
        :pagination="pagination"
        @selection-change="handleSelectionChange"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      >
      </ArtTable>

      <!-- 用户弹窗 -->
      <UserDialog
        v-model:visible="dialogVisible"
        :type="dialogType"
        :user-data="currentUserData"
        @submit="handleDialogSubmit"
      />
    </ElCard>
  </div>
</template>

<script setup lang="ts">
  import ArtButtonMore, { ButtonMoreItem } from '@/components/core/forms/art-button-more/index.vue'
  import defaultAvatar from '@imgs/user/avatar.webp'
  import { useTable } from '@/hooks/core/useTable'
  import { fetchChangePassword, fetchDeleteUser, fetchGetUserList } from '@/api/system-manage'
  import UserSearch from './modules/user-search.vue'
  import UserDialog from './modules/user-dialog.vue'
  import { ElTag, ElMessage, ElMessageBox, ElImage } from 'element-plus'
  import { DialogType } from '@/types'

  defineOptions({ name: 'User' })

  type UserListItem = Api.SystemManage.UserListItem

  // 弹窗相关
  const dialogType = ref<DialogType>('add')
  const dialogVisible = ref(false)
  const currentUserData = ref<Partial<UserListItem>>({})

  // 选中行
  const selectedRows = ref<UserListItem[]>([])

  // 搜索表单
  const searchForm = ref({
    userName: undefined,
    userGender: undefined,
    userPhone: undefined,
    userEmail: undefined,
    status: undefined as string | undefined
  })

  // 用户状态配置（与后端 is_active 对齐）
  const USER_STATUS_CONFIG = {
    '1': { type: 'success' as const, text: '启用' },
    '4': { type: 'danger' as const, text: '禁用' }
  } as const

  /**
   * 获取用户状态配置
   */
  const getUserStatusConfig = (status: string) => {
    return (
      USER_STATUS_CONFIG[status as keyof typeof USER_STATUS_CONFIG] || {
        type: 'info' as const,
        text: '未知'
      }
    )
  }

  const {
    columns,
    columnChecks,
    data,
    loading,
    pagination,
    getData,
    replaceSearchParams,
    resetSearchParams,
    handleSizeChange,
    handleCurrentChange,
    refreshData
  } = useTable({
    // 核心配置
    core: {
      apiFn: fetchGetUserList,
      apiParams: {
        current: 1,
        size: 20,
        ...searchForm.value
      },
      // 自定义分页字段映射，未设置时将使用全局配置 tableConfig.ts 中的 paginationKey
      // paginationKey: {
      //   current: 'pageNum',
      //   size: 'pageSize'
      // },
      columnsFactory: () => [
        { type: 'selection' }, // 勾选列
        { type: 'index', width: 60, label: '序号' }, // 序号
        {
          prop: 'userInfo',
          label: '用户名',
          width: 280,
          // visible: false, // 默认是否显示列
          formatter: (row) => {
            return h('div', { class: 'user flex-c' }, [
              h(ElImage, {
                class: 'size-9.5 rounded-md',
                src: row.avatar,
                previewSrcList: [row.avatar],
                // 图片预览是否插入至 body 元素上，用于解决表格内部图片预览样式异常
                previewTeleported: true
              }),
              h('div', { class: 'ml-2' }, [
                h('p', { class: 'user-name' }, row.nickName ? `${row.userName} (${row.nickName})` : row.userName),
                h('p', { class: 'email' }, row.userEmail || '-')
              ])
            ])
          }
        },
        {
          prop: 'userRoles',
          label: '所属角色',
          minWidth: 150,
          formatter: (row) => {
            const labels = row.roleNames?.length ? row.roleNames : row.userRoles
            if (!labels?.length) return '-'
            return h(
              'div',
              { style: 'display:flex;flex-wrap:wrap;gap:4px;' },
              labels.map((name, idx) =>
                h(
                  ElTag,
                  {
                    size: 'small',
                    type: row.userRoles?.[idx] === 'R_SUPER' ? 'warning' : 'primary',
                    effect: 'plain',
                  },
                  () => name
                )
              )
            )
          }
        },
        {
          prop: 'userGender',
          label: '性别',
          width: 75,
          formatter: (row) => row.userGender || '-'
        },
        {
          prop: 'userPhone',
          label: '手机号',
          width: 125,
          formatter: (row) => row.userPhone || '-'
        },
        {
          prop: 'status',
          label: '状态',
          width: 85,
          formatter: (row) => {
            const statusConfig = getUserStatusConfig(row.status)
            return h(ElTag, { type: statusConfig.type, size: 'small' }, () => statusConfig.text)
          }
        },
        {
          prop: 'createTime',
          label: '创建日期',
          width: 170,
          sortable: true
        },
        {
          prop: 'operation',
          label: '操作',
          width: 80,
          fixed: 'right', // 固定列
          formatter: (row) =>
            h('div', [
              h(ArtButtonMore, {
                list: [
                  { key: 'edit', label: '编辑用户', icon: 'ri:edit-2-line' },
                  { key: 'resetPwd', label: '重置密码', icon: 'ri:lock-password-line' },
                  { key: 'delete', label: '删除用户', icon: 'ri:delete-bin-4-line', color: '#f56c6c' }
                ],
                onClick: (item: ButtonMoreItem) => onRowAction(item, row)
              })
            ])
        }
      ]
    },
    // 数据处理
    transform: {
      // 数据转换器 - 替换头像
      dataTransformer: (records) => {
        // 类型守卫检查
        if (!Array.isArray(records)) {
          console.warn('数据转换器: 期望数组类型，实际收到:', typeof records)
          return []
        }

        // 优先使用接口返回的真实头像，缺失时回退默认头像
        return records.map((item) => {
          return {
            ...item,
            avatar: item.avatar || defaultAvatar
          }
        })
      }
    }
  })

  /**
   * 搜索处理
   * @param params 参数
   */
  const handleSearch = (params: Api.SystemManage.UserSearchParams) => {
    replaceSearchParams(params)
    getData()
  }

  /**
   * 显示用户弹窗
   */
  const showDialog = (type: DialogType, row?: UserListItem): void => {
    console.log('打开弹窗:', { type, row })
    dialogType.value = type
    currentUserData.value = row || {}
    nextTick(() => {
      dialogVisible.value = true
    })
  }

  const onRowAction = (item: ButtonMoreItem, row: UserListItem) => {
    if (item.key === 'edit') showDialog('edit', row)
    else if (item.key === 'resetPwd') resetPassword(row)
    else if (item.key === 'delete') deleteUser(row)
  }

  const resetPassword = (row: UserListItem): void => {
    ElMessageBox.prompt(`为用户「${row.userName}」设置新密码（至少 6 位）`, '重置密码', {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      inputType: 'password',
      inputValidator: (val) => (val && val.length >= 6 ? true : '新密码长度不能少于 6 位'),
    })
      .then(async ({ value }) => {
        try {
          await fetchChangePassword({ id: row.id, newPassword: value })
          ElMessage.success(`已重置「${row.userName}」的登录密码`)
        } catch (e: any) {
          ElMessage.error(e?.message || '重置失败')
        }
      })
      .catch(() => {})
  }

  const batchDeleteUsers = (): void => {
    const ids = selectedRows.value.map((r) => r.id)
    if (!ids.length) return
    ElMessageBox.confirm(`确定要删除选中的 ${ids.length} 位用户吗？此操作不可恢复！`, '批量删除', {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'error'
    })
      .then(async () => {
        try {
          await fetchDeleteUser(ids)
          ElMessage.success('批量删除成功')
          selectedRows.value = []
          refreshData()
        } catch (e: any) {
          ElMessage.error(e?.message || '操作失败')
        }
      })
      .catch(() => {})
  }

  /**
   * 删除用户
   */
  const deleteUser = (row: UserListItem): void => {
    ElMessageBox.confirm(`确定要删除用户「${row.userName}」吗？`, '删除用户', {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'error'
    })
      .then(async () => {
        try {
          await fetchDeleteUser([row.id as number])
          ElMessage.success('删除成功')
          refreshData()
        } catch (e: any) {
          ElMessage.error(e?.message || '操作失败')
        }
      })
      .catch(() => {})
  }

  /**
   * 处理弹窗提交事件
   */
  const handleDialogSubmit = async () => {
    dialogVisible.value = false
    currentUserData.value = {}
    refreshData()
  }

  /**
   * 处理表格行选择变化
   */
  const handleSelectionChange = (selection: UserListItem[]): void => {
    selectedRows.value = selection
    console.log('选中行数据:', selectedRows.value)
  }
</script>
