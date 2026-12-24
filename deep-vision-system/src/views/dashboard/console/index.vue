<template>
  <div class="workbench">
    <template v-if="mobileMode && canInfer">
      <QuickPhotoInspection
        :key="mobileAccountKey"
        :account-key="mobileAccountKey"
        @more="showMobileFunctions = true"
      />
      <ElDrawer v-model="showMobileFunctions" direction="btt" title="更多功能" size="78%">
        <p class="mobile-account">当前账号：{{ userStore.info.userName || '已登录用户' }}</p>
        <div class="mobile-function-list"
          ><RouterLink
            v-for="item in shortcuts"
            :key="item.path"
            :to="item.path"
            class="shortcut"
            @click="showMobileFunctions = false"
            ><span>{{ formatMenuTitle(item.meta.title) }}</span
            ><span class="shortcut-arrow">›</span></RouterLink
          ></div
        >
        <template #footer><ElButton @click="userStore.logOut()">退出登录</ElButton></template>
      </ElDrawer>
    </template>
    <template v-else>
      <section class="art-card p-5 mb-5 workbench-welcome">
        <h2 class="text-2xl font-medium">工作台</h2>
        <p class="mt-2 text-g-600">
          {{ userStore.info.userName ? `欢迎回来，${userStore.info.userName}` : '欢迎回来' }}
        </p>
      </section>

      <PhotoInspection v-if="canInfer" :key="mobileAccountKey" :account-key="mobileAccountKey" />

      <section class="art-card p-5 workbench-shortcuts">
        <div class="art-card-header">
          <div class="title">
            <h4>常用功能</h4>
            <p>根据当前账号的权限显示</p>
          </div>
        </div>

        <ElRow v-if="shortcuts.length" :gutter="20">
          <ElCol v-for="item in shortcuts" :key="item.path" :xs="24" :sm="12" :lg="8">
            <RouterLink :to="item.path" class="shortcut">
              <ArtSvgIcon :icon="item.meta.icon || 'ri:apps-line'" class="text-xl text-theme" />
              <span>{{ formatMenuTitle(item.meta.title) }}</span>
              <ArtSvgIcon icon="ri:arrow-right-s-line" class="shortcut-arrow" />
            </RouterLink>
          </ElCol>
        </ElRow>
        <ElEmpty v-else description="当前账号暂无可用的管理功能" :image-size="72" />
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
  import { computed, ref } from 'vue'
  import { useMediaQuery } from '@vueuse/core'
  import { useMenuStore } from '@/store/modules/menu'
  import { useUserStore } from '@/store/modules/user'
  import type { AppRouteRecord } from '@/types/router'
  import { formatMenuTitle } from '@/utils/router'
  import { RoutesAlias } from '@/router/routesAlias'
  import PhotoInspection from '@/views/vision/components/mobile/PhotoInspection.vue'
  import QuickPhotoInspection from '@/views/vision/components/mobile/QuickPhotoInspection.vue'
  import { QUICK_INSPECTION_MEDIA } from '@/utils/quick-inspection-layout'
  import { useVisionPermissions } from '@/api/vision-permissions'

  defineOptions({ name: 'Console' })

  const userStore = useUserStore()
  const menuStore = useMenuStore()
  const canInfer = useVisionPermissions()('VisionInfer')
  const mobileMode = useMediaQuery(QUICK_INSPECTION_MEDIA)
  const showMobileFunctions = ref(false)
  const mobileAccountKey = computed(() =>
    String(userStore.info.userId || userStore.info.userName || 'current')
  )

  function collectShortcuts(routes: AppRouteRecord[]): AppRouteRecord[] {
    return routes.flatMap((route) => {
      if (route.meta.isHide) return []
      if (route.children?.length) return collectShortcuts(route.children)
      return route.path && route.path !== RoutesAlias.Home ? [route] : []
    })
  }

  const shortcuts = computed(() => collectShortcuts(menuStore.menuList))
</script>

<style scoped>
  .mobile-account {
    font-size: 13px;
    color: var(--el-text-color-secondary);
    margin-bottom: 16px;
  }
  .mobile-function-list {
    display: grid;
    gap: 8px;
  }
  .shortcut {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 16px;
    margin-bottom: 12px;
    color: var(--el-text-color-primary);
    border: 1px solid var(--el-border-color-light);
    border-radius: 8px;
  }

  .shortcut:hover,
  .shortcut:focus-visible {
    color: var(--el-color-primary);
    border-color: var(--el-color-primary);
  }

  .shortcut-arrow {
    margin-left: auto;
  }
  @media (width <= 640px) {
    .workbench-welcome {
      padding: 16px;
      margin-bottom: 14px;
    }
    .workbench-welcome h2 {
      font-size: 20px;
    }
    .workbench-shortcuts {
      padding: 16px;
    }
    .shortcut {
      min-height: 52px;
      padding: 12px;
      gap: 10px;
      margin-bottom: 10px;
    }
  }
</style>
