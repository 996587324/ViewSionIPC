
<template>
  <div class="dataset-manager-container">
    <el-card>
      <template #header>
        <div class="card-header">
          <span>数据集管理</span>
          <el-button type="primary" :icon="Upload" @click="handleUpload">上传数据集</el-button>
        </div>
      </template>

      <el-table :data="datasets" v-loading="loading" style="width: 100%">
        <template #empty>
          <div class="empty-state">
            <img :src="logoUrl" alt="Logo" class="empty-logo"/>
            <p>还没有数据集，快上传一个吧！</p>
          </div>
        </template>
        <el-table-column prop="id" label="ID" width="80"></el-table-column>
        <el-table-column prop="name" label="数据集名称"></el-table-column>
        <el-table-column prop="image_count" label="图片数" width="100"></el-table-column>
        <el-table-column prop="label_count" label="标签数" width="100"></el-table-column>
        <el-table-column label="创建时间" width="200">
          <template #default="{ row }">
            {{ new Date(row.created_at).toLocaleString() }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="250">
          <template #default="{ row }">
            <el-button size="small" type="primary" @click="openClassManager(row)">管理类别</el-button>
            <el-button size="small" type="danger" @click="handleDeleteDataset(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 类别管理对话框 -->
    <el-dialog v-model="classDialogVisible" :title="`管理类别 - ${currentDataset?.name}`" width="500px">
      <div class="class-manager">
        <el-input
          v-model="newClassName"
          placeholder="输入新类别名称"
          @keyup.enter="handleAddNewClass"
        >
          <template #append>
            <el-button @click="handleAddNewClass">添加</el-button>
          </template>
        </el-input>

        <el-table :data="currentClasses" height="250" style="margin-top: 20px;">
          <el-table-column prop="id" label="ID" width="80"></el-table-column>
          <el-table-column prop="name" label="类别名称"></el-table-column>
          <el-table-column label="操作" width="100">
            <template #default="{ row }">
              <el-button size="small" type="danger" :icon="Delete" circle @click="handleDeleteClass(row)"></el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </el-dialog>

    <!-- 上传文件对话框 -->
    <el-dialog v-model="uploadDialogVisible" title="上传数据集 (ZIP)" width="400px">
        <el-upload
            drag
            action="/api/upload/dataset"
            :on-success="handleUploadSuccess"
            :on-error="handleUploadError"
            :before-upload="beforeUpload"
            :show-file-list="false"
        >
            <el-icon class="el-icon--upload"><upload-filled /></el-icon>
            <div class="el-upload__text">
                将ZIP文件拖到此处, 或 <em>点击上传</em>
            </div>
        </el-upload>
    </el-dialog>

  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Upload, Delete, UploadFilled } from '@element-plus/icons-vue';
import api from '../utils/api';
import logoUrl from '../assets/logo.svg';

const datasets = ref([]);
const loading = ref(true);

const classDialogVisible = ref(false);
const currentDataset = ref(null);
const currentClasses = ref([]);
const newClassName = ref('');

const uploadDialogVisible = ref(false);

const fetchDatasets = async () => {
  loading.value = true;
  try {
    const response = await api.getDatasets();
    datasets.value = response.datasets;
  } catch (error) {
    ElMessage.error('获取数据集列表失败');
  } finally {
    loading.value = false;
  }
};

onMounted(() => {
  fetchDatasets();
});

const handleUpload = () => {
    uploadDialogVisible.value = true;
};

const beforeUpload = (file) => {
    const isZIP = file.type === 'application/zip' || file.name.endsWith('.zip');
    if (!isZIP) {
        ElMessage.error('只能上传 ZIP 格式的文件!');
    }
    return isZIP;
};

const handleUploadSuccess = (response, file) => {
    ElMessage.success('数据集上传成功!');
    uploadDialogVisible.value = false;
    fetchDatasets(); // 重新加载列表
};

const handleUploadError = (error) => {
    ElMessage.error('数据集上传失败，请检查后端服务');
};

const openClassManager = async (dataset) => {
  currentDataset.value = dataset;
  classDialogVisible.value = true;
  newClassName.value = '';
  try {
    currentClasses.value = await api.getClasses(dataset.id);
  } catch (error) {
    ElMessage.error('获取类别列表失败');
  }
};

const handleAddNewClass = async () => {
  if (!newClassName.value.trim()) {
    ElMessage.warning('类别名称不能为空');
    return;
  }
  try {
    const newClass = await api.addClass(currentDataset.value.id, newClassName.value);
    currentClasses.value.push(newClass);
    newClassName.value = '';
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || '添加类别失败');
  }
};

const handleDeleteClass = async (classToDelete) => {
  try {
    await ElMessageBox.confirm(`确定要删除类别 "${classToDelete.name}" 吗?`, '确认删除', {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'warning',
    });
    await api.deleteClass(currentDataset.value.id, classToDelete.id);
          currentClasses.value = currentClasses.value.filter(c => c.id !== classToDelete.id);  } catch (error) {
    if (error !== 'cancel') {
      ElMessage.error('删除类别失败');
    }
  }
};

const handleDeleteDataset = async (dataset) => {
    try {
        await ElMessageBox.confirm(`确定要删除数据集 "${dataset.name}" 吗? 这将删除所有相关文件。`, '确认删除', {
            confirmButtonText: '确定',
            cancelButtonText: '取消',
            type: 'warning',
        });
        await api.deleteDataset(dataset.id);
        fetchDatasets(); // 重新加载列表
    } catch (error) {
        if (error !== 'cancel') {
            ElMessage.error('删除数据集失败');
        }
    }
};

</script>

<style scoped>
.dataset-manager-container {
  padding: 20px;
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.class-manager .el-input {
  margin-bottom: 15px;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 0;
  color: #909399;
}

.empty-logo {
  width: 100px;
  height: auto;
  margin-bottom: 20px;
}
</style>
