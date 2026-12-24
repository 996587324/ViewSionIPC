import { ref, computed } from 'vue'
import { ElMessage } from 'element-plus'

export function useAnnotationHistory(currentImage, drawCanvas) {
  // 撤销/重做历史记录
  const history = ref([])
  const historyIndex = ref(-1)
  const maxHistorySize = 50

  // 保存当前状态到历史记录
  const saveHistory = () => {
    if (!currentImage.value) return

    // 移除当前索引之后的所有历史记录
    if (historyIndex.value < history.value.length - 1) {
      history.value = history.value.slice(0, historyIndex.value + 1)
    }

    // 深拷贝当前标注状态
    const state = JSON.parse(JSON.stringify(currentImage.value.annotations))
    history.value.push(state)

    // 限制历史记录大小
    if (history.value.length > maxHistorySize) {
      history.value.shift()
    } else {
      historyIndex.value++
    }
  }

  // 撤销
  const undo = () => {
    if (!canUndo.value) return

    historyIndex.value--
    currentImage.value.annotations = JSON.parse(JSON.stringify(history.value[historyIndex.value]))
    drawCanvas()
    ElMessage.success('已撤销')
  }

  // 重做
  const redo = () => {
    if (!canRedo.value) return

    historyIndex.value++
    currentImage.value.annotations = JSON.parse(JSON.stringify(history.value[historyIndex.value]))
    drawCanvas()
    ElMessage.success('已重做')
  }

  // 判断是否可以撤销/重做
  const canUndo = computed(() => historyIndex.value > 0)
  const canRedo = computed(() => historyIndex.value < history.value.length - 1)

  return { history, historyIndex, saveHistory, undo, redo, canUndo, canRedo }
}
