<template>
  <div class="dataset-page">
    <div class="page-header">
      <h1>数据集管理</h1>
      <p>管理和组织您的训练数据集</p>
    </div>

    <div class="page-content">
      <!-- 数据集上传 -->
      <el-card v-if="canEdit" class="section-card">
        <template #header>
          <div class="card-header">
            <span>上传数据集</span>
          </div>
        </template>

        <el-upload
          class="upload-demo"
          drag
          :before-upload="handleUpload"
          :show-file-list="false"
          accept=".zip"
        >
          <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
          <div class="el-upload__text"> 将ZIP文件拖到此处，或<em>点击上传</em> </div>
          <template #tip>
            <div class="el-upload__tip"
              >标注页导出的 YOLO ZIP 可直接上传，单个文件上限{{
                uploadLimit ? formatFileSize(uploadLimit) : '以服务器配置为准'
              }}。</div
            >
          </template>
        </el-upload>

        <el-progress
          v-if="uploadProgress > 0"
          :percentage="uploadProgress"
          :status="uploadStatus"
          class="upload-progress"
        />
        <el-alert
          v-if="uploadError"
          :title="uploadError"
          type="error"
          :closable="false"
          show-icon
        />
      </el-card>

      <!-- 数据集列表 -->
      <el-card class="section-card">
        <template #header>
          <div class="card-header">
            <span>数据集列表</span>
            <div class="header-actions">
              <el-button
                v-if="isAdmin && selectedDatasets.length > 0"
                type="danger"
                @click="batchDeleteDatasets"
                :loading="batchDeleting"
              >
                <el-icon><Delete /></el-icon>
                批量删除 ({{ selectedDatasets.length }})
              </el-button>
              <el-button @click="loadDatasets" :loading="loading">
                <el-icon><Refresh /></el-icon>
                刷新
              </el-button>
            </div>
          </div>
        </template>

        <el-table :data="datasetList" v-loading="loading" @selection-change="handleSelectionChange">
          <el-table-column type="selection" width="55" />
          <el-table-column prop="id" label="ID" width="200" />
          <el-table-column prop="name" label="名称" min-width="200" />
          <el-table-column prop="image_count" label="图片数" width="80" align="center">
            <template #default="{ row }">
              <el-tag
                :type="(row.image_count || row.imageCount || 0) > 0 ? 'success' : 'info'"
                size="small"
                effect="dark"
                style="min-width: 40px; text-align: center"
              >
                {{ row.image_count || row.imageCount || 0 }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="label_count" label="标签文件数" width="100" align="center">
            <template #default="{ row }">
              <el-tag
                :type="(row.label_count || row.labelCount || 0) > 0 ? 'warning' : 'info'"
                size="small"
                effect="dark"
                style="min-width: 40px; text-align: center"
              >
                {{ row.label_count || row.labelCount || 0 }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="annotation_count" label="标注目标数" width="100" align="center">
            <template #default="{ row }">{{ row.annotation_count ?? '—' }}</template>
          </el-table-column>
          <el-table-column prop="size" label="大小" width="100">
            <template #default="{ row }">
              {{ formatFileSize(row.size) }}
            </template>
          </el-table-column>
          <el-table-column prop="created_at" label="创建时间" width="180">
            <template #default="{ row }">
              {{ formatDate(row.created_at || row.createdAt) }}
            </template>
          </el-table-column>
          <el-table-column label="操作" width="200">
            <template #default="{ row }">
              <el-button size="small" @click="viewDataset(row)">
                <el-icon><View /></el-icon>
                查看
              </el-button>
              <el-button size="small" type="danger" v-if="isAdmin" @click="deleteDataset(row)">
                <el-icon><Delete /></el-icon>
                删除
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-card>

      <!-- 数据集统计 -->
      <el-row :gutter="20">
        <el-col :xs="24" :sm="12" :md="8">
          <el-card class="stat-card">
            <div class="stat-content">
              <div class="stat-icon">
                <el-icon color="#409eff"><Files /></el-icon>
              </div>
              <div class="stat-info">
                <div class="stat-number">{{ totalDatasets }}</div>
                <div class="stat-label">总数据集</div>
              </div>
            </div>
          </el-card>
        </el-col>

        <el-col :xs="24" :sm="12" :md="8">
          <el-card class="stat-card">
            <div class="stat-content">
              <div class="stat-icon">
                <el-icon color="#67c23a"><PictureRounded /></el-icon>
              </div>
              <div class="stat-info">
                <div class="stat-number">{{ totalImages }}</div>
                <div class="stat-label">总图片数</div>
              </div>
            </div>
          </el-card>
        </el-col>

        <el-col :xs="24" :sm="12" :md="8">
          <el-card class="stat-card">
            <div class="stat-content">
              <div class="stat-icon">
                <el-icon color="#e6a23c"><DataBoard /></el-icon>
              </div>
              <div class="stat-info">
                <div class="stat-number">{{ formatFileSize(totalSize) }}</div>
                <div class="stat-label">总大小</div>
              </div>
            </div>
          </el-card>
        </el-col>
      </el-row>
    </div>

    <!-- 数据集详情对话框 -->
    <el-dialog
      v-model="showDetailDialog"
      :title="`数据集详情 - ${selectedDataset?.name}`"
      width="800px"
    >
      <div v-if="selectedDataset" class="dataset-detail">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="ID">{{ selectedDataset.id }}</el-descriptions-item>
          <el-descriptions-item label="名称">{{ selectedDataset.name }}</el-descriptions-item>
          <el-descriptions-item label="大小">{{
            formatFileSize(selectedDataset.size)
          }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{
            formatDate(selectedDataset.createdAt)
          }}</el-descriptions-item>
          <el-descriptions-item label="图片数量">{{
            selectedDataset.image_count || selectedDataset.imageCount || 0
          }}</el-descriptions-item>
          <el-descriptions-item label="标签文件数">{{
            selectedDataset.label_count || selectedDataset.labelCount || 0
          }}</el-descriptions-item>
        </el-descriptions>

        <div class="dataset-actions" style="margin-top: 20px">
          <el-button
            v-if="canEdit"
            type="primary"
            @click="
              router.push({ path: '/vision/annotation', query: { dataset: selectedDataset.id } })
            "
            >导入到标注</el-button
          >
          <el-button type="primary" v-if="canTrain" @click="useForTraining(selectedDataset)">
            <el-icon><Setting /></el-icon>
            用于训练
          </el-button>
          <el-button
            tag="a"
            :href="
              resourceUrl(`/download/dataset/${encodeURIComponent(selectedDataset?.id || '')}`)
            "
            download
          >
            <el-icon><Download /></el-icon>
            下载
          </el-button>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
  import { UploadFilled } from '@element-plus/icons-vue'
  import {
    DataBoard,
    Delete,
    Download,
    Files,
    PictureRounded,
    Refresh,
    Setting,
    View
  } from '@element-plus/icons-vue'
  import { ref, reactive, computed, onMounted } from 'vue'
  import { ElMessage, ElMessageBox } from 'element-plus'
  import { useRouter } from 'vue-router'
  import { useAccess } from '../composables/useAccess'
  import {
    uploadDataset,
    getDatasetLimits,
    getDatasets,
    deleteDataset as apiDeleteDataset,
    batchDeleteDatasets as apiBatchDeleteDatasets,
    resourceUrl
  } from '../utils/api'

  const router = useRouter()
  const { canEdit, canTrain, isAdmin } = useAccess()

  // 响应式数据
  const loading = ref(false)
  const uploadProgress = ref(0)
  const uploadStatus = ref('')
  const showDetailDialog = ref(false)
  const selectedDataset = ref(null)
  const selectedDatasets = ref([])
  const batchDeleting = ref(false)

  // 数据集列表
  const datasetList = ref([])

  // 计算属性
  const totalDatasets = computed(() => datasetList.value.length)
  const totalImages = computed(() =>
    datasetList.value.reduce(
      (sum, dataset) => sum + (dataset.image_count || dataset.imageCount || 0),
      0
    )
  )
  const totalSize = computed(() =>
    datasetList.value.reduce((sum, dataset) => sum + dataset.size, 0)
  )

  // 方法
  const uploadError = ref('')
  const uploadLimit = ref(null)
  const handleUpload = async (file) => {
    if (uploadLimit.value && file.size > uploadLimit.value) {
      uploadError.value = `ZIP 超过当前上传上限 ${formatFileSize(uploadLimit.value)}。`
      ElMessage.error(uploadError.value)
      return false
    }
    uploadProgress.value = 0
    uploadStatus.value = ''
    uploadError.value = ''

    try {
      const result = await uploadDataset(file, (progress) => {
        uploadProgress.value = progress
      })

      uploadStatus.value = 'success'
      ElMessage.success('数据集上传成功')

      // 添加到列表
      datasetList.value.unshift(result.dataset_info)

      setTimeout(() => {
        uploadProgress.value = 0
      }, 2000)
    } catch (error) {
      uploadStatus.value = 'exception'
      const detail = error.response?.data?.detail
      if (typeof detail === 'string') {
        uploadError.value = detail
      } else if (error.response?.status === 413) {
        uploadError.value = 'ZIP 超过服务器上传大小限制。'
      } else {
        uploadError.value = '数据集上传失败，请检查网络后重试。'
      }
    }

    return false // 阻止默认上传
  }

  const loadDatasets = async () => {
    loading.value = true
    try {
      const response = await getDatasets()
      datasetList.value = response.datasets || []
    } catch (error) {
      console.error('加载数据集列表失败:', error)
      ElMessage.error('加载数据集列表失败')
    } finally {
      loading.value = false
    }
  }

  const viewDataset = (dataset) => {
    selectedDataset.value = dataset
    showDetailDialog.value = true
  }

  const deleteDataset = async (dataset) => {
    try {
      await ElMessageBox.confirm(
        `确定要删除数据集 "${dataset.name}" 吗？此操作不可恢复。`,
        '删除确认',
        {
          confirmButtonText: '删除',
          cancelButtonText: '取消',
          type: 'warning'
        }
      )

      // 调用删除API
      const response = await apiDeleteDataset(dataset.id)
      console.log('单个删除API响应:', response)

      // 从列表中移除
      const index = datasetList.value.findIndex((d) => d.id === dataset.id)
      if (index > -1) {
        datasetList.value.splice(index, 1)
      }
    } catch (error) {
      if (error !== 'cancel') {
        console.error('删除数据集失败:', error)
        ElMessage.error('删除数据集失败')
      }
    }
  }

  const useForTraining = (dataset) => {
    // 跳转到训练页面并传递数据集信息
    router.push({
      path: '/vision/training',
      query: { datasetId: dataset.id }
    })
  }

  // 处理表格选择变化
  const handleSelectionChange = (selection) => {
    selectedDatasets.value = selection
  }

  // 批量删除数据集
  const batchDeleteDatasets = async () => {
    if (selectedDatasets.value.length === 0) {
      ElMessage.warning('请选择要删除的数据集')
      return
    }

    try {
      await ElMessageBox.confirm(
        `确定要删除选中的 ${selectedDatasets.value.length} 个数据集吗？此操作不可恢复。`,
        '批量删除确认',
        {
          confirmButtonText: '删除',
          cancelButtonText: '取消',
          type: 'warning'
        }
      )

      batchDeleting.value = true

      // 调用批量删除API
      const selectedIds = selectedDatasets.value.map((ds) => ds.id)
      const response = await apiBatchDeleteDatasets(selectedIds)

      console.log('批量删除API响应:', response)

      const result = response.data || response
      const failures = result.failed_deletions || []
      const failedIds = new Set(failures.map(({ id }) => id))
      const deletedIds = new Set(selectedIds.filter((id) => !failedIds.has(id)))
      datasetList.value = datasetList.value.filter((ds) => !deletedIds.has(ds.id))
      selectedDatasets.value = selectedDatasets.value.filter((ds) => failedIds.has(ds.id))
      if (failures.length > 0) {
        ElMessage.warning(
          `成功删除 ${result.deleted_count} 个数据集，${failures.length} 个删除失败`
        )
      } else {
        ElMessage.success(`成功删除 ${result.deleted_count} 个数据集`)
      }
    } catch (error) {
      if (error !== 'cancel') {
        console.error('批量删除失败:', error)
        ElMessage.error('批量删除失败')
      }
    } finally {
      batchDeleting.value = false
    }
  }

  const formatFileSize = (bytes) => {
    if (bytes === 0) return '0 B'

    const k = 1024
    const sizes = ['B', 'KiB', 'MiB', 'GiB', 'TiB']
    const i = Math.floor(Math.log(bytes) / Math.log(k))

    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i]
  }

  const formatDate = (date) => {
    return new Date(date).toLocaleString('zh-CN')
  }

  // 生命周期
  onMounted(() => {
    void getDatasetLimits()
      .then((limits) => {
        uploadLimit.value = limits.max_upload_bytes
      })
      .catch(() => {})
    loadDatasets()
  })
</script>

<style scoped>
  .dataset-page {
    padding: 20px;
    min-height: 100vh;
    background: #f5f7fa;
  }

  .page-header {
    text-align: center;
    margin-bottom: 30px;
  }

  .page-header h1 {
    color: #303133;
    margin-bottom: 10px;
  }

  .page-header p {
    color: #606266;
    font-size: 16px;
  }

  .page-content {
    max-width: 1200px;
    margin: 0 auto;
  }

  .section-card {
    margin-bottom: 20px;
  }

  .card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }

  .header-actions {
    display: flex;
    gap: 12px;
    align-items: center;
  }

  .upload-demo {
    text-align: center;
  }

  .upload-progress {
    margin-top: 20px;
  }

  .stat-card {
    margin-bottom: 20px;
    height: 120px;
  }

  .stat-content {
    display: flex;
    align-items: center;
    height: 100%;
  }

  .stat-icon {
    font-size: 40px;
    margin-right: 20px;
  }

  .stat-info {
    flex: 1;
  }

  .stat-number {
    font-size: 28px;
    font-weight: bold;
    color: #303133;
    margin-bottom: 5px;
  }

  .stat-label {
    color: #606266;
    font-size: 14px;
  }

  .dataset-detail {
    padding: 10px 0;
  }

  .dataset-actions {
    text-align: center;
  }

  /* 数量显示样式 - 已简化，只保留标签 */

  @media (max-width: 768px) {
    .dataset-page {
      padding: 10px;
    }

    .page-content {
      padding: 0;
    }

    .stat-card {
      height: auto;
    }

    .stat-content {
      padding: 20px 0;
    }
  }
</style>
