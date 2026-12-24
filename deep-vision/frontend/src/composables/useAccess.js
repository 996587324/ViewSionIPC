import { inject, computed, ref } from 'vue'

export function useAccess() {
  const user = inject('currentUser', ref(null))
  return {
    canSubmit: computed(() => ['operator', 'admin'].includes(user.value?.role)),
    isAdmin: computed(() => user.value?.role === 'admin'),
  }
}
