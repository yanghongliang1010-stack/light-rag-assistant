import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';
import { advanceAuthenticationRevision, onAuthenticationRequired, request, streamChat, readChatEventStream } from '../src/api/client.js';
beforeEach(() => { globalThis.document = { cookie: 'qa_core_csrf=fixture-token' }; onAuthenticationRequired(() => {}); });
test('a stalled body times out so a form can recover', async () => {
  globalThis.fetch = async () => ({ ok: true, status: 200, json: () => new Promise(() => {}) });
  await assert.rejects(request('/api/v1/fixture', { timeoutMs: 25 }), /请求超时/);
});
test('HTML returned as success cannot pretend to be a usable API response', async () => {
  globalThis.fetch = async () => new Response('<html>offline proxy</html>', { status: 200 });
  await assert.rejects(request('/api/v1/fixture'), /格式异常/);
});
test('a caller cancellation stays distinct from a network failure', async () => {
  globalThis.fetch = (_, { signal }) => new Promise((_, reject) => signal.addEventListener('abort', () => reject(new DOMException('Cancelled', 'AbortError'))));
  const controller = new AbortController();
  const result = request('/api/v1/fixture', { signal: controller.signal });
  controller.abort();
  await assert.rejects(result, { name: 'AbortError' });
});
test('stale unauthorized requests cannot sign out a freshly authenticated account', async () => {
  let finish, expired = 0;
  onAuthenticationRequired(() => expired++);
  globalThis.fetch = () => new Promise(resolve => { finish = resolve; });
  const stale = request('/api/v1/fixture');
  advanceAuthenticationRevision();
  finish(new Response('{"detail":"expired"}', { status: 401 }));
  await assert.rejects(stale, { status: 401 });
  assert.equal(expired, 0);
  globalThis.fetch = async () => new Response('{"detail":"expired"}', { status: 401 });
  await assert.rejects(request('/api/v1/fixture'), { status: 401 });
  assert.equal(expired, 1);
});
test('wrong login credentials do not trigger an unrelated expired-session modal', async () => {
  const { api } = await import('../src/api/client.js');
  let expired = 0;
  onAuthenticationRequired(() => expired++);
  globalThis.fetch = async () => new Response('{"detail":"用户名或密码错误"}', { status: 401 });
  await assert.rejects(api.login('public-test', 'invalid'), { status: 401 });
  assert.equal(expired, 0);
});
test('JSON writes preserve the CSRF contract without changing the payload', async () => {
  globalThis.fetch = async (_, init) => {
    assert.equal(init.headers['X-CSRF-Token'], 'fixture-token');
    assert.equal(init.body, '{"version":"v2"}');
    return new Response('{"saved":true}', { status: 201 });
  };
  assert.deepEqual(await request('/api/v1/fixture', { method: 'POST', body: { version: 'v2' } }), { saved: true });
});
test('streaming chat sends the current CSRF token after login or token rotation', async () => {
  for (const token of ['fixture-token', 'rotated-token']) {
    globalThis.document.cookie = `qa_core_csrf=${token}`;
    globalThis.fetch = async (path, init) => {
      assert.equal(path, '/api/v1/chat/stream');
      assert.equal(init.method, 'POST');
      assert.equal(init.headers['X-CSRF-Token'], token);
      assert.deepEqual(JSON.parse(init.body), { question: '公开测试', session_id: 'fixture-session', client_turn_id: 'fixture-turn' });
      return new Response('event: complete\ndata: {"answer":"public synthetic"}\n\n');
    };
    const result = await streamChat({ question: '公开测试', sessionId: 'fixture-session', clientTurnId: 'fixture-turn', onEvent: () => {} });
    assert.equal(result.completed.answer, 'public synthetic');
  }
});
test('a complete SSE frame closes the reader even if the server keeps the connection open', async () => {
  let cancelled = false;
  const response = new Response(new ReadableStream({
    start(controller) { controller.enqueue(new TextEncoder().encode('event: complete\ndata: {"answer":"public synthetic"}\n\n')); },
    cancel() { cancelled = true; },
  }));
  const result = await readChatEventStream(response, () => {});
  assert.equal(result.completed.answer, 'public synthetic');
  assert.equal(cancelled, true);
});
test('terminal SSE frames survive a missing final blank line and fragmented CRLF', async () => {
  const events = [];
  const response = new Response(new ReadableStream({ start(controller) {
    for (const text of ['event: accepted\r', '\ndata: {}\r\n\r', '\nevent: complete\r\ndata: {\n', 'data: "answer": "synthetic"}\r\n']) controller.enqueue(new TextEncoder().encode(text));
    controller.close();
  } }));
  const result = await readChatEventStream(response, event => events.push(event));
  assert.deepEqual(events, ['accepted', 'complete']);
  assert.equal(result.completed.answer, 'synthetic');
});
test('a stalled SSE result times out with a recoverable error', async () => {
  globalThis.fetch = async (_, { signal }) => new Response(new ReadableStream({ start(controller) { signal.addEventListener('abort', () => controller.error(new DOMException('Cancelled', 'AbortError'))); } }));
  await assert.rejects(streamChat({ question: 'public fixture', onEvent: () => {}, timeoutMs: 25 }), /请求超时/);
});
test('a generic service failure preserves the request id without inventing a configuration cause', async () => {
  globalThis.fetch = async () => new Response('{}', { status: 503, headers: { 'X-Request-ID': 'synthetic-failure' } });
  await assert.rejects(request('/api/v1/releases', { fallback: '发布记录读取失败。' }), error => {
    assert.equal(error.status, 503);
    assert.equal(error.requestId, 'synthetic-failure');
    assert.equal(error.message, '发布记录读取失败。（请求编号：synthetic-failure）');
    return true;
  });
});
test('mutation timeouts explain the unconfirmed result and never suggest an automatic resubmission', async () => {
  let calls = 0;
  globalThis.fetch = () => { calls++; return new Promise(() => {}); };
  await assert.rejects(request('/api/v1/fixture', { method: 'POST', timeoutMs: 25 }), /提交结果未确认/);
  assert.equal(calls, 1);
});
