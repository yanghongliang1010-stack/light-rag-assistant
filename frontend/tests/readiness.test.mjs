import assert from 'node:assert/strict';
import { test } from 'node:test';
import { api, request } from '../src/api/client.js';
import { readinessSummary } from '../src/state/readiness.js';

const body = { status: 'not_ready', environment: 'pilot', profile: 'pilot_operations', components: [
  { name: 'database', state: 'READY', required: true, reason: '数据库正常' },
  { name: 'worker', state: 'UNAVAILABLE', required: true, reason: '心跳超时' },
] };

test('health 503 remains a readable dependency report while business 503 stays a failure', async () => {
  globalThis.fetch = async () => Response.json(body, { status: 503 });
  assert.deepEqual(await api.readiness(), body);
  await assert.rejects(request('/api/v1/products'), { status: 503 });
});

test('proxy and malformed health errors cannot pretend to be readiness', async () => {
  for (const value of [{ detail: '服务不可用' }, { status: 'not_ready', components: [] }]) {
    globalThis.fetch = async () => Response.json(value, { status: 503 });
    await assert.rejects(api.readiness(), { status: 503 });
  }
});

test('task summary explains the failed required dependency instead of the first healthy one', () => {
  assert.equal(readinessSummary(body), '导入 Worker：心跳超时');
});
