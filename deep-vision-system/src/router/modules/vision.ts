import type { AppRouteRecord } from '@/types/router'

export const visionRoutes: AppRouteRecord = {
  path: '/vision',
  name: 'Vision',
  component: '/vision/VisionWorkspace',
  meta: { title: '视觉训练', icon: 'ri:scan-2-line' },
  children: [
    {
      path: 'datasets',
      name: 'VisionDatasets',
      component: '/vision/views/Dataset',
      meta: { title: '数据集管理', icon: 'ri:folder-image-line' }
    },
    {
      path: 'annotation',
      name: 'VisionAnnotation',
      component: '/vision/views/Annotation',
      meta: { title: '数据标注', icon: 'ri:edit-box-line' }
    },
    {
      path: 'training',
      name: 'VisionTraining',
      component: '/vision/views/Training',
      meta: { title: '模型训练', icon: 'ri:cpu-line' }
    },
    {
      path: 'models',
      name: 'VisionModels',
      component: '/vision/views/ModelHub',
      meta: { title: '模型中心', icon: 'ri:box-3-line' }
    },
    {
      path: 'inference',
      name: 'VisionInference',
      component: '/vision/views/VisualDebug',
      meta: { title: '视觉调试', icon: 'ri:focus-3-line' }
    },
    {
      path: 'barcode-trace',
      name: 'VisionBarcodeTrace',
      component: '/vision/views/BarcodeTrace',
      meta: { title: '条码追溯查询', icon: 'ri:barcode-line' }
    },
    {
      path: 'monitor',
      name: 'VisionMonitor',
      component: '/vision/views/Monitor',
      meta: { title: '实时监控', icon: 'ri:vidicon-line' }
    },
    {
      path: 'plans',
      name: 'VisionPlans',
      component: '/vision/views/Plans',
      meta: { title: '视觉方案', icon: 'ri:git-branch-line' }
    },
    {
      path: 'workcells',
      name: 'VisionWorkcells',
      component: '/vision/views/Workcells',
      meta: { title: '工位联动与复核', icon: 'ri:computer-line' }
    }
  ]
}
