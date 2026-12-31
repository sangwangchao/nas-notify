import assert from 'node:assert/strict'
import { createHmac } from 'node:crypto'
import http from 'node:http'
import { createRequire } from 'node:module'
import { after, before, describe, it } from 'node:test'

import { NasNotifyClient, NasNotifyError } from '../dist/nas-notify-sdk.mjs'

const require = createRequire(import.meta.url)

describe('nas-notify-sdk (ESM & CJS)', () => {
  let server
  let baseUrl
  const requests = []
  const responses = []

  before(async () => {
    server = http.createServer((req, res) => {
      let body = ''
      req.on('data', (chunk) => {
        body += chunk
      })
      req.on('end', () => {
        requests.push({
          path: req.url,
          headers: req.headers,
          rawBody: body,
          json: body ? JSON.parse(body) : {},
        })
        const next = responses.shift() ?? [202, { message_id: 1, status: 'accepted', matched_targets: 1 }]
        res.writeHead(next[0], { 'Content-Type': 'application/json' })
        res.end(JSON.stringify(next[1]))
      })
    })
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
    const addr = server.address()
    baseUrl = `http://127.0.0.1:${addr.port}`
  })

  after(async () => {
    await new Promise((resolve) => server.close(resolve))
  })

  it('supports retry on 5xx, no retry on 4xx, and failSilently', async () => {
    requests.length = 0
    responses.push([500, { detail: 'temp' }], [200, { message_id: 99, status: 'success', matched_targets: 1 }])

    const client = new NasNotifyClient({
      baseUrl,
      token: 'nn_js_token',
      maxRetries: 2,
      retryBackoffMs: 0,
      defaultTags: ['node-app'],
    })

    const res = await client.warning('内存使用率高', { title: '容器告警', tags: ['mem'], sync: true })
    assert.equal(res.ok, true)
    assert.equal(res.messageId, 99)
    assert.equal(requests.length, 2)
    assert.equal(requests[1].path, '/api/v1/push?sync=true')
    assert.equal(requests[1].headers.authorization, 'Bearer nn_js_token')
    assert.deepEqual(requests[1].json.tags, ['node-app', 'mem'])

    // 401 should fail immediately without retrying
    requests.length = 0
    responses.push([401, { detail: 'invalid' }])
    await assert.rejects(() => client.info('bad'), (err) => err instanceof NasNotifyError && err.statusCode === 401)
    assert.equal(requests.length, 1)

    // failSilently returns ok: false when all retry attempts return 503
    responses.push([503, { detail: 'down' }], [503, { detail: 'down' }], [503, { detail: 'down' }])
    const silentRes = await client.info('silent', { failSilently: true })
    assert.equal(silentRes.ok, false)
    assert.equal(silentRes.statusCode, 503)
  })

  it('supports fromEnv, HMAC-SHA256 webhook, watchTask, and CJS require', async () => {
    requests.length = 0
    process.env.NAS_NOTIFY_URL = baseUrl
    process.env.NAS_NOTIFY_ENDPOINT_KEY = 'ep_js_key'
    process.env.NAS_NOTIFY_ENDPOINT_SECRET = 'js_hmac_secret'
    delete process.env.NAS_NOTIFY_TOKEN

    const client = NasNotifyClient.fromEnv({ retryBackoffMs: 0 })
    const res = await client.send('备份完成', { title: 'JS 备份' })
    assert.equal(res.ok, true)
    assert.equal(requests[0].path, '/hook/ep_js_key')

    const expectedSig = 'sha256=' + createHmac('sha256', 'js_hmac_secret').update(requests[0].rawBody, 'utf8').digest('hex')
    assert.equal(requests[0].headers['x-signature-256'], expectedSig)

    // watchTask alerts on error
    await assert.rejects(
      () =>
        client.watchTask('同步脚本', async () => {
          throw new Error('sync failed')
        }),
      /sync failed/
    )
    assert.equal(requests.length, 2)
    assert.match(requests[1].json.content, /sync failed/)

    // Verify CJS bundle works
    const cjs = require('../dist/nas-notify-sdk.cjs')
    assert.equal(typeof cjs.NasNotifyClient, 'function')
  })
})
