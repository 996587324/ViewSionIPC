/** 板型编号相同但装配版本或工序不同，也必须分别选择。 */
export const emptyBoard = () => ({ code: '', revision: '', operation: '' })
export const boardKey = (board) =>
  board?.code ? JSON.stringify([board.code, board.revision, board.operation]) : ''
export const boardLabel = (board) =>
  board?.code
    ? `${board.code} · 装配 ${board.revision} · ${board.operation}`
    : '未关联板型（旧配方）'
export const boardMatches = (expected, actual) =>
  !boardKey(expected) || boardKey(expected) === boardKey(actual)
export function boardOptions(recipes) {
  return [
    ...new Map(
      recipes.filter((r) => r.board?.code).map((r) => [boardKey(r.board), r.board])
    ).values()
  ]
}
