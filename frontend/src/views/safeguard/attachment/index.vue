<template>
  <div class="attachment-page flex gap-4 h-full min-h-0">

    <!-- ── 左侧分类 ───────────────────────────────────── -->
    <div class="w-55 shrink-0 flex flex-col art-card !p-0 overflow-hidden">
      <div class="flex items-center justify-between px-4 py-3 border-b border-g-200 shrink-0">
        <span class="text-sm font-semibold text-g-600 tracking-wide">附件分类</span>
        <ElTooltip content="新建分类" placement="top">
          <span
            class="size-6 flex items-center justify-center rounded cursor-pointer text-g-400 hover:text-g-700 hover:bg-g-100 transition-colors"
            @click="showCatDialog = true"
          >
            <ArtSvgIcon icon="ri:add-line" class="text-base" />
          </span>
        </ElTooltip>
      </div>

      <div class="flex-1 overflow-y-auto p-2 space-y-0.5">
        <div
          class="flex items-center gap-2.5 px-3 py-2.5 rounded-lg cursor-pointer text-sm transition-colors select-none"
          :class="selectedCatId === null
            ? 'bg-g-100 text-g-900 font-medium'
            : 'text-g-600 hover:bg-g-100 hover:text-g-800'"
          @click="selectedCatId = null"
        >
          <ArtSvgIcon icon="ri:folder-open-line" class="text-base shrink-0" />
          <span>全部附件</span>
        </div>

        <div
          v-for="cat in categories"
          :key="cat.id"
          class="flex items-center justify-between px-3 py-2.5 rounded-lg cursor-pointer text-sm transition-colors select-none group"
          :class="selectedCatId === cat.id
            ? 'bg-g-100 text-g-900 font-medium'
            : 'text-g-600 hover:bg-g-100 hover:text-g-800'"
          @click="selectedCatId = cat.id"
        >
          <div class="flex items-center gap-2.5 min-w-0">
            <ArtSvgIcon icon="ri:folder-line" class="text-base shrink-0" />
            <span class="truncate">{{ cat.name }}</span>
          </div>
          <ElTooltip content="删除分类" placement="top">
            <span
              class="text-g-400 hover:text-danger opacity-0 group-hover:opacity-100 transition-opacity cursor-pointer shrink-0 leading-none"
              @click.stop="deleteCategory(cat.id)"
            >
              <ArtSvgIcon icon="ri:delete-bin-line" class="text-base" />
            </span>
          </ElTooltip>
        </div>
      </div>
    </div>

    <!-- ── 右侧主区域 ──────────────────────────────────── -->
    <ElCard class="flex-1 art-table-card !mt-0 min-w-0">
      <div class="flex flex-col h-full">

        <!-- 工具栏 -->
        <ArtTableHeader layout="" :loading="loading" @refresh="loadList">
          <template #left>
            <ElSpace wrap :size="8">
              <ElUpload
                :action="`/api/attachment/upload${selectedCatId ? '?category_id=' + selectedCatId : ''}`"
                :headers="uploadHeaders"
                :show-file-list="false"
                :on-success="onUploadSuccess"
                :on-error="onUploadError"
                multiple
              >
                <ElButton type="primary" v-ripple>
                  <ArtSvgIcon icon="ri:upload-cloud-line" class="mr-1.5" />上传附件
                </ElButton>
              </ElUpload>
              <ElButton
                type="danger" plain
                :disabled="!selectedIds.length"
                @click="handleBatchDelete"
                v-ripple
              >
                <ArtSvgIcon icon="ri:delete-bin-line" class="mr-1.5" />批量删除
              </ElButton>
              <ElSelect v-model="filterMime" placeholder="文件格式" clearable style="width: 130px">
                <ElOption label="全部格式" value="" />
                <ElOption label="图片" value="image/" />
                <ElOption label="视频" value="video/" />
                <ElOption label="音频" value="audio/" />
                <ElOption label="文档" value="application/" />
                <ElOption label="文本" value="text/" />
              </ElSelect>
              <ElInput
                v-model="keyword"
                placeholder="搜索文件名"
                clearable
                style="width: 220px"
                @change="loadList"
              >
                <template #prefix>
                  <ArtSvgIcon icon="ri:search-line" class="text-g-400" />
                </template>
              </ElInput>
            </ElSpace>
          </template>
        </ArtTableHeader>

        <!-- 表格 -->
        <div class="flex-1 overflow-auto">
          <ElTable
            v-loading="loading"
            :data="tableData"
            style="width: 100%"
            @selection-change="onSelectionChange"
          >
            <ElTableColumn type="selection" width="50" />
            <ElTableColumn label="缩略图" width="90">
              <template #default="{ row }">
                <div class="size-12 rounded-lg overflow-hidden bg-g-100 flex items-center justify-center">
                  <ElImage
                    v-if="row.is_image"
                    :src="row.file_path"
                    class="w-full h-full"
                    fit="cover"
                  >
                    <template #error>
                      <ArtSvgIcon :icon="mimeIcon(row.mime_type)" class="text-2xl text-g-400" />
                    </template>
                  </ElImage>
                  <ArtSvgIcon v-else :icon="mimeIcon(row.mime_type)" class="text-2xl text-g-400" />
                </div>
              </template>
            </ElTableColumn>
            <ElTableColumn prop="original_name" label="文件名称" min-width="200" show-overflow-tooltip />
            <ElTableColumn prop="storage_type" label="存储路径" width="110" />
            <ElTableColumn prop="mime_type" label="文件类型" width="160" show-overflow-tooltip />
            <ElTableColumn prop="file_size" label="文件大小" width="110" />
            <ElTableColumn prop="created_at" label="上传时间" width="180" sortable />
            <ElTableColumn label="操作" width="90" fixed="right">
              <template #default="{ row }">
                <ElTooltip content="编辑备注" placement="top">
                  <ElButton type="primary" link @click="openEdit(row)">
                    <ArtSvgIcon icon="ri:edit-line" class="text-base" />
                  </ElButton>
                </ElTooltip>
                <ElTooltip content="删除" placement="top">
                  <ElButton type="danger" link @click="handleDelete([row.id])">
                    <ArtSvgIcon icon="ri:delete-bin-line" class="text-base" />
                  </ElButton>
                </ElTooltip>
              </template>
            </ElTableColumn>
          </ElTable>
        </div>

        <!-- 分页 -->
        <div class="flex justify-end pt-4 pb-1 shrink-0">
          <ElPagination
            v-model:current-page="page"
            v-model:page-size="pageSize"
            :total="total"
            :page-sizes="[20, 50, 100]"
            layout="total, sizes, prev, pager, next"
            background
            @change="loadList"
          />
        </div>

      </div>
    </ElCard>

    <!-- ── 新建分类弹窗 ────────────────────────────────── -->
    <ElDialog v-model="showCatDialog" title="新建分类" width="400px" :close-on-click-modal="false">
      <ElForm :model="catForm" label-width="80px">
        <ElFormItem label="分类名称">
          <ElInput v-model="catForm.name" placeholder="请输入分类名称" />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="showCatDialog = false">取消</ElButton>
        <ElButton type="primary" :loading="catSaving" @click="saveCategory" v-ripple>确定</ElButton>
      </template>
    </ElDialog>

    <!-- ── 编辑备注弹窗 ────────────────────────────────── -->
    <ElDialog v-model="showEditDialog" title="编辑附件" width="440px" :close-on-click-modal="false">
      <ElForm :model="editForm" label-width="80px">
        <ElFormItem label="文件名">
          <ElInput :value="editForm.original_name" disabled />
        </ElFormItem>
        <ElFormItem label="备注">
          <ElInput v-model="editForm.remark" type="textarea" :rows="4" />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="showEditDialog = false">取消</ElButton>
        <ElButton type="primary" :loading="editSaving" @click="saveEdit" v-ripple>保存</ElButton>
      </template>
    </ElDialog>

  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, watch, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import request from '@/utils/http'
import { useUserStore } from '@/store/modules/user'

defineOptions({ name: 'SafeguardAttachment' })

const userStore = useUserStore()
const token = computed(() => userStore.accessToken)
const uploadHeaders = computed(() => ({ Authorization: token.value }))

// ── 分类 ──────────────────────────────────────────────
interface Category { id: number; name: string; parent_id: number | null; sort: number }
const categories = ref<Category[]>([])
const selectedCatId = ref<number | null>(null)
const showCatDialog = ref(false)
const catSaving = ref(false)
const catForm = reactive({ name: '' })

async function loadCategories() {
  const res = await request.get<Category[]>({ url: '/api/attachment/categories', showErrorMessage: false })
  categories.value = res ?? []
}

async function saveCategory() {
  const trimmed = catForm.name.trim()
  if (!trimmed) { ElMessage.warning('请输入分类名称'); return }
  if (categories.value.some(c => c.name === trimmed)) {
    ElMessage.warning(`分类「${trimmed}」已存在`); return
  }
  catSaving.value = true
  try {
    await request.post({ url: '/api/attachment/categories', data: { name: trimmed } })
    ElMessage.success('创建成功')
    catForm.name = ''
    showCatDialog.value = false
    await loadCategories()
  } finally { catSaving.value = false }
}

async function deleteCategory(id: number) {
  await ElMessageBox.confirm('确认删除该分类？', '提示', { type: 'warning' })
  await request.del({ url: `/api/attachment/categories/${id}` })
  ElMessage.success('删除成功')
  if (selectedCatId.value === id) selectedCatId.value = null
  await loadCategories()
}

// ── 附件列表 ──────────────────────────────────────────
interface AttachmentItem {
  id: number
  original_name: string
  file_path: string
  file_size: string
  mime_type: string
  storage_type: string
  is_image: boolean
  created_at: string
  remark: string
}

const tableData = ref<AttachmentItem[]>([])
const loading = ref(false)
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const keyword = ref('')
const filterMime = ref('')
const selectedIds = ref<number[]>([])

async function loadList() {
  loading.value = true
  try {
    const params: Record<string, any> = { page: page.value, page_size: pageSize.value }
    if (selectedCatId.value !== null) params.category_id = selectedCatId.value
    if (keyword.value) params.keyword = keyword.value
    if (filterMime.value) params.mime_prefix = filterMime.value
    const res = await request.get<{ total: number; items: AttachmentItem[] }>({
      url: '/api/attachment/list',
      params,
      showErrorMessage: false,
    })
    tableData.value = res?.items ?? []
    total.value = res?.total ?? 0
  } finally { loading.value = false }
}

function onSelectionChange(rows: AttachmentItem[]) {
  selectedIds.value = rows.map(r => r.id)
}

function mimeIcon(mime: string): string {
  if (!mime) return 'ri:file-line'
  if (mime.startsWith('video/')) return 'ri:video-line'
  if (mime.startsWith('audio/')) return 'ri:music-line'
  if (mime.startsWith('text/')) return 'ri:file-text-line'
  if (mime.includes('pdf')) return 'ri:file-pdf-line'
  if (mime.includes('word') || mime.includes('document')) return 'ri:file-word-line'
  if (mime.includes('excel') || mime.includes('sheet')) return 'ri:file-excel-line'
  if (mime.includes('zip') || mime.includes('rar') || mime.includes('compressed')) return 'ri:file-zip-line'
  return 'ri:file-line'
}

// ── 删除 ──────────────────────────────────────────────
async function handleDelete(ids: number[]) {
  await ElMessageBox.confirm(`确认删除 ${ids.length} 个附件？`, '提示', { type: 'warning' })
  await request.del({ url: '/api/attachment/delete', data: { ids } })
  ElMessage.success('删除成功')
  selectedIds.value = []
  await loadList()
}

async function handleBatchDelete() {
  await handleDelete(selectedIds.value)
}

// ── 上传 ──────────────────────────────────────────────
function onUploadSuccess() {
  ElMessage.success('上传成功')
  loadList()
}

function onUploadError() {
  ElMessage.error('上传失败，请重试')
}

// ── 编辑备注 ──────────────────────────────────────────
const showEditDialog = ref(false)
const editSaving = ref(false)
const editForm = reactive({ id: 0, original_name: '', remark: '' })

function openEdit(row: AttachmentItem) {
  editForm.id = row.id
  editForm.original_name = row.original_name
  editForm.remark = row.remark
  showEditDialog.value = true
}

async function saveEdit() {
  editSaving.value = true
  try {
    await request.put({ url: `/api/attachment/${editForm.id}/remark`, data: { remark: editForm.remark } })
    ElMessage.success('保存成功')
    showEditDialog.value = false
    await loadList()
  } finally { editSaving.value = false }
}

// ── 监听分类切换 ──────────────────────────────────────
watch(selectedCatId, () => { page.value = 1; loadList() })
watch(filterMime, () => { page.value = 1; loadList() })

onMounted(async () => {
  await Promise.all([loadCategories(), loadList()])
})
</script>
