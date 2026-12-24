import { computed } from 'vue'
import { useUserStore } from '@/store/modules/user'

export const visionPermissionLabels = {
  VisionRead: '查看视觉数据',
  VisionAnnotate: '上传数据集与标注',
  VisionTrain: '提交与停止训练',
  VisionInfer: '图片、视频与实时推理',
  VisionExport: '导出模型',
  VisionReview: '审核样本与生成数据集',
  VisionPublish: '发布与分配工位模型',
  VisionAdmin: '视觉管理员'
} as const

export type VisionPermission = keyof typeof visionPermissionLabels
const permissions = Object.keys(visionPermissionLabels) as VisionPermission[]

export function visionPermissions(user: { permissionKeys?: string[]; roles?: string[] }) {
  const keys = user.permissionKeys || []
  if (keys.includes('*') || keys.includes('VisionAdmin') || user.roles?.includes('R_SUPER')) {
    return new Set(permissions)
  }
  const granted = new Set(permissions.filter((permission) => keys.includes(permission)))
  if (granted.size) granted.add('VisionRead')
  return granted
}

export function useVisionPermissions() {
  const user = useUserStore()
  const granted = computed(() => visionPermissions(user.info))
  return (permission: VisionPermission) => computed(() => granted.value.has(permission))
}
