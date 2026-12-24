import { AppRouteRecordRaw } from '@/utils/router'

/**
 * 固定路由配置（公开页面，以及 requiresAppLogin 标识的个人页面）
 *
 * 属性说明：
 * isHideTab: true 表示不在标签页中显示
 *
 * 注意事项：
 * 1、path、name 不要和动态路由冲突，否则会导致路由冲突无法访问
 * 2、requiresAppLogin 页面仍验证当前系统登录，其余页面按公开路由处理
 */
export const staticRoutes: AppRouteRecordRaw[] = [
  {
    path: '/account',
    name: 'PersonalAccountLayout',
    redirect: '/account/profile',
    component: () => import('@views/index/index.vue'),
    meta: { title: '个人中心', requiresAppLogin: true },
    children: [
      {
        path: '/account/profile',
        name: 'PersonalProfile',
        component: () => import('@views/system/user-center/index.vue'),
        meta: { title: '个人中心', requiresAppLogin: true }
      }
    ]
  },
  {
    path: '/auth/login',
    name: 'Login',
    component: () => import('@views/auth/login/index.vue'),
    meta: { title: 'menus.login.title', isHideTab: true }
  },
  {
    path: '/403',
    name: 'Exception403',
    component: () => import('@views/exception/403/index.vue'),
    meta: { title: '403', isHideTab: true }
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'Exception404',
    component: () => import('@views/exception/404/index.vue'),
    meta: { title: '404', isHideTab: true }
  },
  {
    path: '/500',
    name: 'Exception500',
    component: () => import('@views/exception/500/index.vue'),
    meta: { title: '500', isHideTab: true }
  }
]
