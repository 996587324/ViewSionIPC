/** 当前用户与界面偏好；登录凭据只由 Python 的 HttpOnly Cookie 保存。 */
import { defineStore } from 'pinia'
import { ref, computed, watch } from 'vue'
import { endVisionSession } from '@/api/vision-session'
import { requestAvatarMetadata, type AvatarMetadata } from '@/api/user-profile'
import { clearAvatar, loadAvatar } from '@/utils/user-avatar/resource'
import { applicationStorageKey, cancelApplicationRequests } from '@/utils/vision-platform'
import { LanguageEnum } from '@/enums/appEnum'
import { router } from '@/router'
import { useSettingStore } from './setting'
import { useWorktabStore } from './worktab'
import type { AppRouteRecord } from '@/types/router'
import { setPageTitle } from '@/utils/router'
import { resetRouterState } from '@/router/guards/beforeEach'
import { StorageConfig } from '@/utils/storage/storage-config'

export const useUserStore = defineStore(
  'userStore',
  () => {
    const language = ref(LanguageEnum.ZH)
    const isLogin = ref(false)
    const isLock = ref(false)
    const lockPassword = ref('')
    const info = ref<Partial<Api.Auth.UserInfo>>({})
    const searchHistory = ref<AppRouteRecord[]>([])
    // 兼容框架已有字段；此值是本地请求标记，不是访问令牌。
    const accessToken = ref('')
    const refreshToken = ref('')
    const getUserInfo = computed(() => info.value)
    const getSettingState = computed(() => useSettingStore().$state)
    const getWorktabState = computed(() => useWorktabStore().$state)
    const setUserInfo = (value: Api.Auth.UserInfo) => {
      info.value = value
    }
    const setAvatar = (value: AvatarMetadata) => {
      info.value = { ...info.value, ...value }
    }
    const setLoginStatus = (value: boolean) => {
      isLogin.value = value
    }
    const setToken = (value: string, refresh = '') => {
      accessToken.value = value
      refreshToken.value = refresh
    }
    const setLanguage = (value: LanguageEnum) => {
      language.value = value
      setPageTitle(router.currentRoute.value)
    }
    const setSearchHistory = (value: AppRouteRecord[]) => {
      searchHistory.value = value
    }
    const setLockStatus = (value: boolean) => {
      isLock.value = value
    }
    const setLockPassword = (value: string) => {
      lockPassword.value = value
    }

    async function refreshAvatar() {
      if (!isLogin.value) return
      const marker = accessToken.value
      try {
        const metadata = await requestAvatarMetadata(marker, 'info')
        if (isLogin.value && marker === accessToken.value) setAvatar(metadata)
      } catch {
        /* 头像失败不阻塞视觉业务。 */
      }
    }
    watch(
      [isLogin, accessToken, () => info.value.userId, () => info.value.avatarVersion],
      ([loggedIn, marker, id, version]) => {
        if (loggedIn) void loadAvatar(String(id || ''), marker, version)
        else clearAvatar()
      },
      { immediate: true }
    )
    window.addEventListener('focus', () => void refreshAvatar())

    function logOut(options: { sso?: boolean; redirect?: boolean; remote?: boolean } = {}) {
      if (isLogin.value && !options.remote) {
        void endVisionSession()
        localStorage.setItem(applicationStorageKey('logout'), String(Date.now()))
      }
      cancelApplicationRequests()
      clearAvatar()
      if (info.value.userId)
        localStorage.setItem(StorageConfig.LAST_USER_ID_KEY, String(info.value.userId))
      info.value = {}
      isLogin.value = false
      isLock.value = false
      lockPassword.value = ''
      accessToken.value = ''
      refreshToken.value = ''
      sessionStorage.removeItem(applicationStorageKey('iframe-routes'))
      resetRouterState(0)
      if (options.redirect === false) return
      const current = router.currentRoute.value
      void router.replace({
        name: 'Login',
        query: current.name === 'Login' ? undefined : { redirect: current.fullPath }
      })
    }
    window.addEventListener('storage', (event) => {
      if (event.key === applicationStorageKey('logout') && isLogin.value) logOut({ remote: true })
    })

    function checkAndClearWorktabs() {
      const previous = localStorage.getItem(StorageConfig.LAST_USER_ID_KEY)
      if (previous && info.value.userId && previous !== String(info.value.userId)) {
        const tabs = useWorktabStore()
        tabs.opened = []
        tabs.keepAliveExclude = []
      }
      localStorage.removeItem(StorageConfig.LAST_USER_ID_KEY)
    }
    return {
      language,
      isLogin,
      isLock,
      lockPassword,
      info,
      searchHistory,
      accessToken,
      refreshToken,
      getUserInfo,
      getSettingState,
      getWorktabState,
      setUserInfo,
      setAvatar,
      refreshAvatar,
      setLoginStatus,
      setLanguage,
      setSearchHistory,
      setLockStatus,
      setLockPassword,
      setToken,
      logOut,
      checkAndClearWorktabs
    }
  },
  { persist: { key: applicationStorageKey('user'), storage: localStorage } }
)
