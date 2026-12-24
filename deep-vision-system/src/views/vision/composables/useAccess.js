import { useVisionPermissions } from '@/api/vision-permissions'

export function useAccess() {
  const hasPermission = useVisionPermissions()
  return {
    canEdit: hasPermission('VisionAnnotate'),
    canTrain: hasPermission('VisionTrain'),
    canInfer: hasPermission('VisionInfer'),
    canExport: hasPermission('VisionExport'),
    canReview: hasPermission('VisionReview'),
    canPublish: hasPermission('VisionPublish'),
    isAdmin: hasPermission('VisionAdmin')
  }
}
