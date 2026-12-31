<template>
  <ElDialog
    v-model="visible"
    :title="`权限配置 — ${props.roleData?.roleName ?? ''}`"
    width="480px"
    align-center
    class="el-dialog-border"
    @close="handleClose"
  >
    <div v-loading="loading" style="min-height: 120px">
      <ElEmpty v-if="!loading && allPermissions.length === 0" description="暂无权限数据" />
      <ElCheckboxGroup v-else v-model="selectedCodes" style="display: flex; flex-wrap: wrap; gap: 12px 24px; padding: 8px 0">
        <ElCheckbox
          v-for="perm in allPermissions"
          :key="perm.code"
          :value="perm.code"
          :label="perm.name"
          border
        />
      </ElCheckboxGroup>
    </div>
    <template #footer>
      <ElButton @click="toggleSelectAll">{{ isSelectAll ? '取消全选' : '全部选择' }}</ElButton>
      <ElButton @click="handleClose">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="savePermission">保存</ElButton>
    </template>
  </ElDialog>
</template>

<script setup lang="ts">
  import { fetchGetRolePermissions, fetchSaveRolePermissions } from '@/api/system-manage'

  type RoleListItem = Api.SystemManage.RoleListItem

  interface Props {
    modelValue: boolean
    roleData?: RoleListItem
  }

  interface Emits {
    (e: 'update:modelValue', value: boolean): void
    (e: 'success'): void
  }

  const props = withDefaults(defineProps<Props>(), {
    modelValue: false,
    roleData: undefined
  })

  const emit = defineEmits<Emits>()

  const allPermissions = ref<{ id: number; code: string; name: string; type: string }[]>([])
  const selectedCodes = ref<string[]>([])
  const loading = ref(false)
  const saving = ref(false)
  const isSelectAll = ref(false)

  const visible = computed({
    get: () => props.modelValue,
    set: (value) => emit('update:modelValue', value)
  })

  watch(
    () => props.modelValue,
    async (newVal) => {
      if (newVal && props.roleData?.roleId) {
        loading.value = true
        try {
          const res = (await fetchGetRolePermissions(props.roleData.roleId)) as any
          allPermissions.value = res.allPermissions ?? []
          selectedCodes.value = res.assignedCodes ?? []
          isSelectAll.value = selectedCodes.value.length === allPermissions.value.length && allPermissions.value.length > 0
        } catch {
          allPermissions.value = []
          selectedCodes.value = []
        } finally {
          loading.value = false
        }
      }
    }
  )

  const handleClose = () => {
    visible.value = false
    selectedCodes.value = []
    isSelectAll.value = false
  }

  const toggleSelectAll = () => {
    if (isSelectAll.value) {
      selectedCodes.value = []
      isSelectAll.value = false
    } else {
      selectedCodes.value = allPermissions.value.map((p) => p.code)
      isSelectAll.value = true
    }
  }

  const savePermission = async () => {
    if (!props.roleData?.roleId) return
    saving.value = true
    try {
      await fetchSaveRolePermissions({ roleId: props.roleData.roleId, permCodes: selectedCodes.value })
      ElMessage.success('权限保存成功')
      emit('success')
      handleClose()
    } catch (e: any) {
      ElMessage.error(e?.message || '保存失败')
    } finally {
      saving.value = false
    }
  }
</script>
