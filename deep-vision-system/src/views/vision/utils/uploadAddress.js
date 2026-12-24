// Return only fields explicitly supplied by the address. A complete URL
// without a port also clears any custom port from a previous server.
export function parseUploadAddress(value, protocol) {
  const input = value.trim()
  if (!input) return { host: '' }
  const match = /^(?:([a-z]+):\/\/)?([a-z0-9._-]+)(?::(\d+))?(\/[^?#]*)?$/i.exec(input)
  if (!match) throw new Error('请填写域名、IPv4 或上传地址，请勿包含账号、查询参数或空格')
  const [, prefix, host, port, path] = match
  const scheme = prefix?.toLowerCase()
  if (scheme && scheme !== protocol && scheme !== protocol + 's')
    throw new Error('地址与所选传输协议不一致，请检查 HTTP 或 MQTT 选项')
  if (port && (Number(port) < 1 || Number(port) > 65535))
    throw new Error('地址中的端口必须在 1–65535 之间')
  const result = { host }
  if (scheme) result.tls = scheme.endsWith('s')
  if (scheme || port || (path && path !== '/')) result.port = port ? Number(port) : null
  if (path && path !== '/') {
    if (protocol !== 'http') throw new Error('MQTT 服务器地址中请勿包含主题路径')
    const marks = /^\/transport\/v2\/([\w.-]+)\/([\w.-]+)\/([\w.-]+)\/telemetry\/?$/.exec(path)
    if (!marks)
      throw new Error(
        '请只填域名，或粘贴以 /transport/v2/租户/物模型/设备/telemetry 结尾的完整地址'
      )
    const [, tenantMark, modelMark, deviceMark] = marks
    Object.assign(result, { tenantMark, modelMark, deviceMark })
  }
  return result
}
