<template>
  <el-dialog
    :model-value="modelValue"
    title="编辑类别"
    width="500px"
    :close-on-click-modal="!saving"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <el-form label-width="80px" :disabled="saving">
      <el-form-item label="类别列表">
        <div class="classes">
          <div v-for="(name, index) in classes" :key="index" class="class-row">
            <el-input
              :model-value="name"
              placeholder="类别名称"
              maxlength="100"
              @update:model-value="update(index, $event)"
            />
            <el-button
              type="danger"
              text
              :disabled="classes.length <= 1"
              @click="emit('remove', index)"
              >删除</el-button
            >
          </div>
          <el-button type="primary" text @click="emit('add')">添加类别</el-button>
        </div>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="saving" @click="emit('save')">保存</el-button>
    </template>
  </el-dialog>
</template>
<script setup>
  const props = defineProps({
    modelValue: Boolean,
    saving: Boolean,
    classes: { type: Array, required: true }
  })
  const emit = defineEmits(['update:modelValue', 'update:classes', 'add', 'remove', 'save'])
  const update = (index, name) =>
    emit(
      'update:classes',
      props.classes.map((value, i) => (i === index ? name : value))
    )
</script>
<style scoped>
  .classes {
    width: 100%;
  }
  .class-row {
    display: flex;
    gap: 8px;
    margin-bottom: 8px;
  }
</style>
