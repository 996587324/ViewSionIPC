<template>
  <div class="model-hub-container">
    <h1>模型中心 (Model Hub)</h1>
    <p>管理、上传和监控您的目标检测模型。</p>

    <div class="actions-bar">
      <div class="actions-left">
        <button @click="toggleSelectionMode" class="btn-outline" v-if="isAdmin && hasSelectableModels">
          <i :class="selectionMode ? 'fas fa-times' : 'fas fa-check-square'"></i>
          {{ selectionMode ? '取消选择' : '批量管理' }}
        </button>
        <button 
          @click="selectAll" 
          class="btn-outline" 
          v-if="selectionMode"
        >
          <i class="fas fa-check-double"></i> 全选
        </button>
        <button 
          @click="confirmBatchDelete" 
          class="btn-danger" 
          v-if="selectionMode && selectedModels.size > 0"
        >
          <i class="fas fa-trash-alt"></i> 删除选中 ({{ selectedModels.size }})
        </button>
        <button 
          @click="confirmClearTrainedModels" 
          class="btn-danger-outline"
          v-if="isAdmin && trainedModelsCount > 0 && !selectionMode"
        >
          <i class="fas fa-broom"></i> 清除训练模型 ({{ trainedModelsCount }})
        </button>
      </div>
      <button v-if="isAdmin" @click="showUploadModal = true" class="upload-btn">
        <i class="fas fa-upload"></i> 上传模型
      </button>
    </div>

    <div v-if="loading" class="loading-spinner">
      <i class="fas fa-spinner fa-spin"></i> 正在加载模型...
    </div>

    <div v-if="!loading && models.length === 0" class="empty-state">
      <i class="fas fa-box-open"></i>
      <p>模型仓库为空</p>
      <span>点击“上传模型”来添加您的第一个模型。</span>
    </div>

    <div v-if="!loading && models.length > 0" class="models-grid">
      <div v-for="model in models" :key="model.id" class="model-card" 
           :class="{ 
             'protected-model': isProtectedModel(model),
             'selectable': selectionMode && !isProtectedModel(model),
             'selected': selectedModels.has(model.name)
           }"
           @click="handleCardClick(model)">
        <!-- 选择框 -->
        <div v-if="selectionMode && !isProtectedModel(model)" class="selection-checkbox">
          <input 
            type="checkbox" 
            :checked="selectedModels.has(model.name)"
            @click.stop="toggleSelection(model)"
          >
        </div>
        <div class="card-header">
          <div class="model-header-info">
            <span class="model-type-badge" :class="model.type">{{ getModelTypeName(model.type) }}</span>
            <span v-if="isProtectedModel(model)" class="protected-badge">
              <i class="fas fa-shield-alt"></i> 受保护
            </span>
            <span v-if="model.is_latest" class="latest-badge">
              <i class="fas fa-star"></i> 最新
            </span>
          </div>
          <h3 class="model-name">{{ model.display_name || model.name }}</h3>
          <p v-if="model.dataset" class="model-dataset">
            <i class="fas fa-database"></i> {{ model.dataset }}{{ model.epochs }}
          </p>
        </div>
        <div class="card-body">
          <p class="model-version" v-if="model.type === 'pretrained'">预训练基础模型</p>
          <p class="model-version" v-else>训练时间: {{ formatDate(model.modified_time) }}</p>
          
          <div class="model-details">
            <span><i class="fas fa-file-archive"></i> {{ formatBytes(model.size) }}</span>
            <span v-if="model.weight_type">
              <i class="fas fa-weight"></i> {{ model.weight_type }}
            </span>
          </div>
        </div>
        <div class="card-footer" v-if="!selectionMode">
          <a :href="`/api/download/model/${model.name}`" class="action-btn download" download>
            <i class="fas fa-download"></i> 下载
          </a>
          <button v-if="canSubmit" class="action-btn" @click.stop="openExport(model)">导出</button>
          <button v-if="isAdmin"
            @click="confirmDelete(model)" 
            class="action-btn delete"
            :disabled="isProtectedModel(model)"
            :title="isProtectedModel(model) ? '基础模型受保护，不允许删除' : '删除模型'"
          >
            <i class="fas fa-trash"></i> 删除
          </button>
        </div>
      </div>
    </div>

    <el-dialog v-model="exportOpen" title="导出模型" width="min(520px, 95vw)">
      <p>{{ exportSource?.display_name || exportSource?.name }}</p>
      <el-select v-model="exportFormat" :disabled="exporting">
        <el-option label="TorchScript" value="torchscript" />
        <el-option label="ONNX" value="onnx" />
        <el-option label="CoreML（需要服务器支持）" value="coreml" />
        <el-option label="TFLite（需要服务器支持）" value="tflite" />
      </el-select>
      <p v-if="exportTaskId">任务：{{ exportTaskId }}</p>
      <p v-if="exportStatus">{{ exportStatus }}</p>
      <a v-if="exportResult" :href="exportResult.download_url" download>下载导出模型</a>
      <template #footer><el-button type="primary" :loading="exporting" @click="runExport">开始导出</el-button></template>
    </el-dialog>

    <!-- Upload Modal -->
    <div v-if="showUploadModal" class="modal-overlay" @click.self="closeUploadModal">
      <div class="modal-content">
        <h2>上传模型</h2>
        <p class="upload-hint">上传您训练好的YOLO模型文件（.pt格式）</p>
        <form @submit.prevent="handleUpload">
          <div class="form-group">
            <label for="modelFile">选择模型文件 (.pt) *</label>
            <input 
              type="file" 
              id="modelFile" 
              @change="onFileChange" 
              accept=".pt" 
              required
            >
            <small class="file-hint">仅支持PyTorch模型文件（.pt格式），将保持原始文件名</small>
          </div>
          <div v-if="uploadForm.file" class="file-info">
            <i class="fas fa-file-archive"></i>
            <span>{{ uploadForm.file.name }}</span>
            <small>({{ formatBytes(uploadForm.file.size) }})</small>
          </div>
          <div v-if="uploading" class="upload-progress">
            <i class="fas fa-spinner fa-spin"></i> 正在上传...
          </div>
          <div class="modal-actions">
            <button type="button" @click="closeUploadModal" class="btn-secondary">取消</button>
            <button type="submit" class="btn-primary" :disabled="uploading || !uploadForm.file">
              {{ uploading ? '上传中...' : '确认上传' }}
            </button>
          </div>
        </form>
      </div>
    </div>
  </div>
</template>

<script setup>
import { apiFetch as fetch, exportModel } from '../utils/api'
import { useAccess } from '../composables/useAccess'
import { onUnmounted } from 'vue'
import { ElMessage } from 'element-plus'
const { canSubmit, isAdmin } = useAccess()
import { ref, onMounted, computed } from 'vue';

const models = ref([]);
const exportOpen = ref(false)
const exportSource = ref(null)
const exportFormat = ref('onnx')
const exporting = ref(false)
const exportTaskId = ref('')
const exportResult = ref(null)
const exportStatus = ref('')
let exportController
const openExport = (model) => {
  if (exporting.value) { exportOpen.value = true; return }
  exportSource.value = model; exportResult.value = null; exportTaskId.value = ''; exportStatus.value = ''; exportOpen.value = true
}
const runExport = async () => {
  if (!exportSource.value || exporting.value) return
  exporting.value = true; exportResult.value = null
  exportStatus.value = '正在检查计算进程…'
  exportController = new AbortController()
  try {
    exportResult.value = await exportModel(exportSource.value.path || exportSource.value.name,
      { format: exportFormat.value, optimize: false, half_precision: false },
      {
        signal: exportController.signal,
        onSubmitted: task => { exportTaskId.value = task.task_id; exportStatus.value = '已提交，等待计算进程领取…' },
        onProgress: task => {
          const states = { pending: '排队中', running: '正在导出', completed: '导出完成', failed: '导出失败', cancelled: '已取消', cancelling: '正在取消' }
          exportStatus.value = `${states[task.status] || task.status}${task.message ? `：${task.message}` : ''}`
        }
      })
    ElMessage.success('模型导出完成')
  } catch (error) {
    if (!exportController.signal.aborted) {
      exportStatus.value = error.response?.status === 503
        ? '计算进程尚未启动。请启动后端 API 和 compute worker 后重试。'
        : error.response?.data?.detail || error.message || '导出失败'
      ElMessage.error(exportStatus.value)
    }
  } finally { exporting.value = false }
}
onUnmounted(() => exportController?.abort())

const loading = ref(true);
const showUploadModal = ref(false);
const uploading = ref(false);
const selectionMode = ref(false);
const selectedModels = ref(new Set());

const uploadForm = ref({
  file: null,
});

// 受保护的基础模型列表
const protectedModels = [
  'yolo11n.pt', 'yolo11s.pt', 'yolo11m.pt', 'yolo11l.pt', 'yolo11x.pt',
  'yolov8n.pt', 'yolov8s.pt', 'yolov8m.pt', 'yolov8l.pt', 'yolov8x.pt'
];

// 计算属性
const trainedModelsCount = computed(() => {
  return models.value.filter(m => m.type === 'trained' || m.type === 'uploaded').length;
});

const hasSelectableModels = computed(() => {
  return models.value.some(m => !isProtectedModel(m));
});

const fetchModels = async () => {
  try {
    loading.value = true;
    const response = await fetch('/api/models');
    if (!response.ok) throw new Error('无法获取模型列表');
    const data = await response.json();
    models.value = data.models || [];
    console.log('加载模型列表:', models.value);
  } catch (error) {
    console.error('获取模型失败:', error);
    alert('获取模型列表失败！');
  } finally {
    loading.value = false;
  }
};

const isProtectedModel = (model) => {
  // 检查是否是受保护的基础模型
  if (model.type === 'pretrained') {
    const filename = model.name.split('/').pop();
    return protectedModels.includes(filename);
  }
  return false;
};

const getModelTypeName = (type) => {
  const typeMap = {
    'pretrained': '预训练',
    'trained': '训练模型',
    'uploaded': '自定义'
  };
  return typeMap[type] || type;
};

const formatDate = (timestamp) => {
  if (!timestamp) return 'N/A';
  return new Date(timestamp * 1000).toLocaleString('zh-CN');
};

const onFileChange = (e) => {
  uploadForm.value.file = e.target.files[0];
};

const closeUploadModal = () => {
  showUploadModal.value = false;
  uploadForm.value = { file: null };
};

const handleUpload = async () => {
  if (!uploadForm.value.file) {
    alert('请选择一个模型文件。');
    return;
  }

  const formData = new FormData();
  formData.append('file', uploadForm.value.file);
  formData.append('name', uploadForm.value.file.name); // 只用于后端日志

  try {
    uploading.value = true;
    const response = await fetch('/api/models/upload', {
      method: 'POST',
      body: formData,
    });

    if (!response.ok) {
      const errorData = await response.json();
      throw new Error(errorData.detail || '上传失败');
    }

    const result = await response.json();
    const message = result.overwritten 
      ? `模型文件已更新！\n文件名：${result.filename}\n（已覆盖同名文件）`
      : `模型上传成功！\n文件名：${result.filename}`;
    alert(message);
    closeUploadModal();
    fetchModels(); // 重新加载列表
  } catch (error) {
    console.error('上传模型失败:', error);
    alert(`上传失败: ${error.message}`);
  } finally {
    uploading.value = false;
  }
};

const confirmDelete = async (model) => {
  // 检查是否是受保护的模型
  if (isProtectedModel(model)) {
    alert('基础预训练模型受保护，不允许删除！');
    return;
  }

  const modelName = model.display_name || model.name;
  if (!confirm(`确定要删除模型 "${modelName}" 吗？\n\n此操作不可逆，模型文件将被永久删除。`)) {
    return;
  }

  try {
    const response = await fetch(`/api/models/${encodeURIComponent(model.name)}`, {
      method: 'DELETE',
    });

    if (!response.ok) {
      const errorData = await response.json();
      throw new Error(errorData.detail || '删除失败');
    }
    
    alert('模型删除成功！');
    fetchModels(); // 重新加载列表

  } catch (error) {
    console.error('删除模型失败:', error);
    alert(`删除失败: ${error.message}`);
  }
};

// 批量管理功能
const toggleSelectionMode = () => {
  selectionMode.value = !selectionMode.value;
  if (!selectionMode.value) {
    selectedModels.value.clear();
  }
};

const selectAll = () => {
  selectedModels.value.clear();
  models.value.forEach(model => {
    if (!isProtectedModel(model)) {
      selectedModels.value.add(model.name);
    }
  });
};

const toggleSelection = (model) => {
  if (isProtectedModel(model)) return;
  
  const modelName = model.name;
  if (selectedModels.value.has(modelName)) {
    selectedModels.value.delete(modelName);
  } else {
    selectedModels.value.add(modelName);
  }
};

const handleCardClick = (model) => {
  if (selectionMode.value && !isProtectedModel(model)) {
    toggleSelection(model);
  }
};

const confirmBatchDelete = async () => {
  const count = selectedModels.value.size;
  if (count === 0) {
    alert('请至少选择一个模型！');
    return;
  }

  if (!confirm(`确定要删除选中的 ${count} 个模型吗？\n\n此操作不可逆，模型文件将被永久删除。`)) {
    return;
  }

  try {
    const deletePromises = Array.from(selectedModels.value).map(modelName =>
      fetch(`/api/models/${encodeURIComponent(modelName)}`, { method: 'DELETE' })
    );

    const results = await Promise.allSettled(deletePromises);
    
    const successCount = results.filter(r => r.status === 'fulfilled' && r.value.ok).length;
    const failCount = count - successCount;

    if (failCount > 0) {
      alert(`批量删除完成！\n成功: ${successCount} 个\n失败: ${failCount} 个`);
    } else {
      alert(`批量删除成功！已删除 ${successCount} 个模型。`);
    }

    selectedModels.value.clear();
    selectionMode.value = false;
    fetchModels();

  } catch (error) {
    console.error('批量删除失败:', error);
    alert(`批量删除失败: ${error.message}`);
  }
};

const confirmClearTrainedModels = async () => {
  const trainedModels = models.value.filter(m => m.type === 'trained' || m.type === 'uploaded');
  const count = trainedModels.length;

  if (count === 0) {
    alert('没有可清除的训练模型！');
    return;
  }

  if (!confirm(`确定要清除所有训练模型吗？\n\n共 ${count} 个模型将被删除，此操作不可逆！`)) {
    return;
  }

  try {
    const deletePromises = trainedModels.map(model =>
      fetch(`/api/models/${encodeURIComponent(model.name)}`, { method: 'DELETE' })
    );

    const results = await Promise.allSettled(deletePromises);
    
    const successCount = results.filter(r => r.status === 'fulfilled' && r.value.ok).length;
    const failCount = count - successCount;

    if (failCount > 0) {
      alert(`清除完成！\n成功: ${successCount} 个\n失败: ${failCount} 个`);
    } else {
      alert(`清除成功！已删除 ${successCount} 个训练模型。`);
    }

    fetchModels();

  } catch (error) {
    console.error('清除训练模型失败:', error);
    alert(`清除失败: ${error.message}`);
  }
};

const formatBytes = (bytes, decimals = 2) => {
  if (bytes === 0) return '0 Bytes';
  const k = 1024;
  const dm = decimals < 0 ? 0 : decimals;
  const sizes = ['Bytes', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(dm)) + ' ' + sizes[i];
};

onMounted(() => {
  fetchModels();
});
</script>

<style scoped>
@import url('https://cdnjs.cloudflare.com/ajax/libs/font-awesome/5.15.4/css/all.min.css');

.model-hub-container {
  padding: 2rem;
  font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
  background-color: #f0f2f5;
  min-height: 100vh;
}

h1 {
  color: #333;
  font-weight: 600;
}

p {
  color: #666;
  margin-bottom: 1.5rem;
}

.actions-bar {
  margin-bottom: 2rem;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 1rem;
}

.actions-left {
  display: flex;
  gap: 0.5rem;
  flex-wrap: wrap;
}

.btn-outline {
  background-color: white;
  color: #007bff;
  border: 2px solid #007bff;
  padding: 10px 20px;
  border-radius: 5px;
  cursor: pointer;
  font-size: 1rem;
  font-weight: 500;
  transition: all 0.3s ease;
}

.btn-outline:hover {
  background-color: #007bff;
  color: white;
}

.btn-danger {
  background-color: #dc3545;
  color: white;
  border: none;
  padding: 10px 20px;
  border-radius: 5px;
  cursor: pointer;
  font-size: 1rem;
  font-weight: 500;
  transition: all 0.3s ease;
}

.btn-danger:hover {
  background-color: #c82333;
}

.btn-danger-outline {
  background-color: white;
  color: #dc3545;
  border: 2px solid #dc3545;
  padding: 10px 20px;
  border-radius: 5px;
  cursor: pointer;
  font-size: 1rem;
  font-weight: 500;
  transition: all 0.3s ease;
}

.btn-danger-outline:hover {
  background-color: #dc3545;
  color: white;
}

.upload-btn {
  background-color: #007bff;
  color: white;
  border: none;
  padding: 10px 20px;
  border-radius: 5px;
  cursor: pointer;
  font-size: 1rem;
  transition: background-color 0.3s;
}

.upload-btn:hover {
  background-color: #0056b3;
}

.loading-spinner, .empty-state {
  text-align: center;
  padding: 4rem;
  color: #777;
}

.loading-spinner .fa-spinner {
  font-size: 3rem;
}

.empty-state .fa-box-open {
  font-size: 4rem;
  margin-bottom: 1rem;
}

.models-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 1.5rem;
}

.model-card {
  background: white;
  border-radius: 8px;
  box-shadow: 0 2px 8px rgba(0,0,0,0.08);
  display: flex;
  flex-direction: column;
  transition: transform 0.2s, box-shadow 0.2s, border 0.2s;
  position: relative;
}

.model-card:hover {
    transform: translateY(-5px);
    box-shadow: 0 6px 16px rgba(0,0,0,0.12);
}

.model-card.selectable {
  cursor: pointer;
}

.model-card.selectable:hover {
  border: 2px solid #007bff;
}

.model-card.selected {
  border: 2px solid #007bff;
  background-color: #f0f8ff;
}

.selection-checkbox {
  position: absolute;
  top: 1rem;
  right: 1rem;
  z-index: 10;
}

.selection-checkbox input[type="checkbox"] {
  width: 20px;
  height: 20px;
  cursor: pointer;
}

.card-header {
  padding: 1rem 1.5rem;
  border-bottom: 1px solid #eee;
}

.model-header-info {
  display: flex;
  gap: 8px;
  margin-bottom: 8px;
  flex-wrap: wrap;
}

.model-type-badge {
  background-color: #e7f3ff;
  color: #007bff;
  padding: 3px 8px;
  border-radius: 12px;
  font-size: 0.8rem;
  font-weight: 500;
}

.model-type-badge.pretrained {
  background-color: #e7f3ff;
  color: #007bff;
}

.model-type-badge.trained {
  background-color: #e8f5e9;
  color: #4caf50;
}

.model-type-badge.uploaded {
  background-color: #f3e5f5;
  color: #9c27b0;
}

.protected-badge {
  background-color: #fff3e0;
  color: #ff9800;
  padding: 3px 8px;
  border-radius: 12px;
  font-size: 0.8rem;
  font-weight: 500;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.latest-badge {
  background-color: #fce4ec;
  color: #e91e63;
  padding: 3px 8px;
  border-radius: 12px;
  font-size: 0.8rem;
  font-weight: 500;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.protected-model {
  border: 2px solid #ff9800;
  background: linear-gradient(to bottom, #fffbf5, white);
}

.model-name {
  margin: 0;
  font-size: 1.1rem;
  color: #333;
}

.model-dataset {
  margin: 4px 0 0 0;
  font-size: 0.85rem;
  color: #666;
  display: flex;
  align-items: center;
  gap: 5px;
}

.card-body {
  padding: 1.5rem;
  flex-grow: 1;
}

.model-version {
  font-size: 0.9rem;
  color: #888;
  margin-top: 0;
}

.model-description {
  font-size: 0.95rem;
  color: #555;
  min-height: 40px;
}

.metrics-preview {
  margin-top: 1rem;
  background-color: #f9f9f9;
  padding: 1rem;
  border-radius: 5px;
}

.metrics-preview h4 {
  margin: 0 0 0.5rem 0;
  font-size: 1rem;
  color: #444;
}

.metrics-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.5rem;
  font-size: 0.9rem;
}

.metrics-grid span {
  color: #666;
}
.metrics-grid strong {
  color: #333;
  font-weight: 600;
}

.model-details {
  margin-top: 1rem;
  display: flex;
  justify-content: space-between;
  font-size: 0.85rem;
  color: #888;
}

.model-details span {
  display: flex;
  align-items: center;
  gap: 5px;
}

.card-footer {
  padding: 1rem 1.5rem;
  border-top: 1px solid #eee;
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

.action-btn {
  background: none;
  border: 1px solid #ccc;
  padding: 8px 15px;
  border-radius: 5px;
  cursor: pointer;
  transition: all 0.3s;
  font-size: 0.9rem;
  text-decoration: none;
  color: #333;
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.action-btn.download:hover {
  background-color: #e7f3ff;
  border-color: #007bff;
  color: #007bff;
}

.action-btn.delete:hover {
  background-color: #ffebee;
  border-color: #f44336;
  color: #f44336;
}

.action-btn:disabled {
  background-color: #f5f5f5;
  border-color: #e0e0e0;
  color: #9e9e9e;
  cursor: not-allowed;
  opacity: 0.6;
}

.action-btn:disabled:hover {
  background-color: #f5f5f5;
  border-color: #e0e0e0;
  color: #9e9e9e;
}

/* Modal Styles */
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  background-color: rgba(0, 0, 0, 0.5);
  display: flex;
  justify-content: center;
  align-items: center;
  z-index: 1000;
}

.modal-content {
  background: white;
  padding: 2rem;
  border-radius: 8px;
  width: 90%;
  max-width: 500px;
  box-shadow: 0 5px 15px rgba(0,0,0,0.3);
}

.modal-content h2 {
  margin: 0 0 0.5rem 0;
  color: #333;
}

.upload-hint {
  margin: 0 0 1.5rem 0;
  color: #666;
  font-size: 0.9rem;
}

.form-group {
  margin-bottom: 1rem;
}

.form-group label {
  display: block;
  margin-bottom: 0.5rem;
  font-weight: 500;
  color: #333;
}

.form-group input,
.form-group textarea,
.form-group select {
  width: 100%;
  padding: 10px;
  border: 1px solid #ccc;
  border-radius: 4px;
  box-sizing: border-box;
  font-family: inherit;
}

.form-group textarea {
  resize: vertical;
  min-height: 60px;
}

.file-hint {
  display: block;
  margin-top: 5px;
  color: #888;
  font-size: 0.85rem;
}

.file-info {
  padding: 12px;
  background-color: #f8f9fa;
  border-radius: 5px;
  margin-bottom: 1rem;
  display: flex;
  align-items: center;
  gap: 8px;
}

.file-info i {
  color: #007bff;
  font-size: 1.2rem;
}

.file-info span {
  font-weight: 500;
  color: #333;
  flex: 1;
}

.file-info small {
  color: #666;
}

.upload-progress {
  text-align: center;
  margin: 1rem 0;
  color: #007bff;
}

.modal-actions {
  margin-top: 1.5rem;
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

.btn-primary, .btn-secondary {
  padding: 10px 20px;
  border-radius: 5px;
  border: none;
  cursor: pointer;
}

.btn-primary {
  background-color: #007bff;
  color: white;
}
.btn-primary:disabled {
  background-color: #a0cfff;
  cursor: not-allowed;
}

.btn-secondary {
  background-color: #f0f0f0;
  color: #333;
}
</style>
