const DATABASE = 'vision-photo-inspection'
const LATEST = 'latest'
const LOG = 'log'
const ACCOUNT_LOG = 'account-log'
const PAGE_SIZE = 20
let database

function openDatabase() {
  if (!database) {
    database = new Promise((resolve, reject) => {
      const request = indexedDB.open(DATABASE, 1)
      request.onupgradeneeded = () => {
        const db = request.result
        db.createObjectStore(LATEST)
        db.createObjectStore(LOG, { keyPath: 'id', autoIncrement: true }).createIndex(ACCOUNT_LOG, [
          'account',
          'id'
        ])
      }
      request.onsuccess = () => {
        const db = request.result
        db.onversionchange = () => {
          db.close()
          database = undefined
        }
        resolve(db)
      }
      request.onerror = () => reject(request.error)
    }).catch((error) => {
      database = undefined
      throw error
    })
  }
  return database
}

async function useStore(name, mode, operation, readResult = (request) => request.result) {
  const db = await openDatabase()
  const transaction = db.transaction(name, mode)
  return new Promise((resolve, reject) => {
    transaction.onabort = () => reject(transaction.error)
    try {
      const request = operation(transaction.objectStore(name))
      transaction.oncomplete = () => resolve(readResult(request))
    } catch (error) {
      transaction.abort()
      reject(error)
    }
  })
}

export function photoInspectionStorage(account) {
  return {
    loadLatest: () => useStore(LATEST, 'readonly', (store) => store.get(account)),
    saveLatest: (snapshot) =>
      useStore(LATEST, 'readwrite', (store) => store.put(snapshot, account)),
    clearLatest: () => useStore(LATEST, 'readwrite', (store) => store.delete(account)),
    addLog: (record) => useStore(LOG, 'readwrite', (store) => store.add({ ...record, account })),
    async listLogs(before) {
      const range = IDBKeyRange.bound(
        [account, 0],
        [account, before ?? Number.MAX_SAFE_INTEGER],
        false,
        before != null
      )
      const page = []
      await useStore(
        LOG,
        'readonly',
        (store) => {
          const request = store.index(ACCOUNT_LOG).openCursor(range, 'prev')
          request.onsuccess = () => {
            const cursor = request.result
            if (!cursor) return
            page.push(cursor.value)
            if (page.length <= PAGE_SIZE) cursor.continue()
          }
          return request
        },
        () => page
      )
      const entries = page.slice(0, PAGE_SIZE)
      return { entries, next: page.length > PAGE_SIZE ? entries.at(-1).id : null }
    }
  }
}
