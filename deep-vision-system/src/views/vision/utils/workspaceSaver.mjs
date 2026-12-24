/**
 * 工作区串行保存：自动保存等待编辑停顿；手动保存和离页 flush 则等待所有新修改落盘。
 * 自动请求在途时发生的新编辑重新等待防抖时间，避免响应后立即循环上传整个草稿。
 */
export function createWorkspaceSaver({ read, save, onState, delay = 2000 }) {
  let revision = 0
  let version = 0
  let committed = 0
  let timer
  let running
  let disposed = false
  const dirty = () => version !== committed
  const cancelTimer = () => {
    clearTimeout(timer)
    timer = undefined
  }
  const schedule = () => {
    cancelTimer()
    if (!disposed) timer = setTimeout(() => void run(false), delay)
  }
  const run = async (drain) => {
    cancelTimer()
    if (disposed) return false
    if (running) {
      const result = await running
      return drain && result && dirty() ? run(true) : result
    }
    if (!dirty()) return true
    running = Promise.resolve().then(async () => {
      do {
        const savingVersion = version
        onState({ status: 'saving' })
        try {
          const result = await save(read(), revision)
          revision = result.revision
          committed = savingVersion
          if (!disposed) onState({ status: dirty() ? 'pending' : 'saved', result })
        } catch (error) {
          if (!disposed) onState({ status: 'error', error })
          return false
        }
      } while (drain && !disposed && dirty())
      return !disposed
    })
    let succeeded = false
    try {
      succeeded = await running
      return succeeded
    } finally {
      running = undefined
      if (succeeded && !drain && dirty() && !disposed) schedule()
    }
  }
  return {
    dirty,
    flush: () => run(true),
    markDirty() {
      if (disposed) return
      version += 1
      onState({ status: 'pending' })
      schedule()
    },
    reset(nextRevision) {
      cancelTimer()
      revision = nextRevision
      version = committed = 0
    },
    dispose() {
      disposed = true
      cancelTimer()
    }
  }
}
