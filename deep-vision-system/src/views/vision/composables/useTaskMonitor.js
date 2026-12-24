import { onUnmounted } from 'vue'
import { getTaskStatus } from '../utils/api'

/** Poll serially, never overlap requests, and stop all subscriptions on unmount. */
export function useTaskMonitor() {
  const subscriptions = new Map()
  let disposed = false
  const stop = (id) => {
    clearTimeout(subscriptions.get(id))
    subscriptions.delete(id)
  }
  const watchTask = (id, update) => {
    if (disposed || subscriptions.has(id)) return
    subscriptions.set(id, null)
    const poll = async () => {
      try {
        const task = await getTaskStatus(id)
        if (disposed || !subscriptions.has(id)) return
        update(task)
        if (['completed', 'failed', 'cancelled', 'paused'].includes(task.status)) {
          stop(id)
          return
        }
      } catch (error) {
        if ([401, 403, 404].includes(error.response?.status)) {
          stop(id)
          return
        }
      }
      if (!disposed && subscriptions.has(id)) subscriptions.set(id, setTimeout(poll, 2000))
    }
    poll()
  }
  onUnmounted(() => {
    disposed = true
    for (const id of subscriptions.keys()) stop(id)
  })
  return { watchTask, stop }
}
