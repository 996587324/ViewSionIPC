import test from 'node:test'
import assert from 'node:assert/strict'
import { parseUploadAddress } from '../src/views/vision/utils/uploadAddress.js'

test('telemetry URL replaces old port and populates all marks', () => {
  const cfg = { port: 8080, tls: false }
  Object.assign(
    cfg,
    parseUploadAddress(
      'https://iot.example.com/transport/v2/geek/TZXTJC/WGJY_TZ1/telemetry',
      'http'
    )
  )
  assert.deepEqual(cfg, {
    host: 'iot.example.com',
    port: null,
    tls: true,
    tenantMark: 'geek',
    modelMark: 'TZXTJC',
    deviceMark: 'WGJY_TZ1'
  })
  assert.deepEqual(parseUploadAddress(cfg.host, 'http'), { host: cfg.host })
})

test('supports custom ports and MQTT', () => {
  assert.deepEqual(parseUploadAddress('http://192.168.1.1:8080/', 'http'), {
    host: '192.168.1.1',
    port: 8080,
    tls: false
  })
  assert.deepEqual(parseUploadAddress('mqtts://broker.local', 'mqtt'), {
    host: 'broker.local',
    port: null,
    tls: true
  })
})

test('rejects incompatible URLs without silently dropping path or credentials', () => {
  for (const input of [
    'https://user@host',
    'https://host/wrong',
    'host:65536',
    'mqtt://host',
    'host?key=value'
  ])
    assert.throws(() => parseUploadAddress(input, 'http'))
})
