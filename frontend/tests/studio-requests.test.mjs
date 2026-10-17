import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createInteractionGuard, createRequestRevision, createResourceLoader, prepareDraft, sameDraft } from '../src/state/studio-requests.js';

const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
};

test('refreshing one Studio section does not fetch unrelated panels and deduplicates simultaneous reads', async () => {
  const first = deferred();
  const calls = [];
  const values = [];
  const loader = createResourceLoader({
    runs() { calls.push('runs'); return first.promise; },
    releases() { calls.push('releases'); return []; },
  }, { result: (name, value) => values.push([name, value]) });
  const left = loader.load('runs');
  const right = loader.load('runs');
  assert.equal(left, right);
  await Promise.resolve();
  assert.deepEqual(calls, ['runs']);
  first.resolve(['current-run']);
  assert.equal(await left, true);
  assert.deepEqual(values, [['runs', ['current-run']]]);
});

test('a mutation discards the previous snapshot and queues exactly one fresh version-lock read', async () => {
  const reads = [deferred(), deferred()];
  let count = 0;
  const values = [];
  const loader = createResourceLoader({ releases: () => reads[count++].promise }, { result: (_, value) => values.push(value) });
  const original = loader.load('releases');
  const refresh = loader.load('releases', { afterPending: true });
  const duplicate = loader.load('releases', { afterPending: true });
  assert.equal(refresh, duplicate);
  reads[0].resolve({ row_version: 1 });
  assert.equal(await original, false);
  await Promise.resolve();
  assert.equal(count, 2);
  assert.deepEqual(values, []);
  reads[1].resolve({ row_version: 2 });
  assert.equal(await refresh, true);
  assert.deepEqual(values, [{ row_version: 2 }]);
});

test('failed refresh preserves the last successful panel and releases the pending request for retry', async () => {
  let fail = false;
  const state = { value: null, error: '', pending: false };
  const loader = createResourceLoader({ agents: () => fail ? Promise.reject(new Error('offline')) : ['registered'] }, {
    result(_, value) { state.value = value; state.error = ''; },
    error(_, error) { state.error = error.message; },
    pending(_, pending) { state.pending = pending; },
  });
  assert.equal(await loader.load('agents'), true);
  fail = true;
  assert.equal(await loader.load('agents'), false);
  assert.deepEqual(state.value, ['registered']);
  assert.equal(state.error, 'offline');
  assert.equal(state.pending, false);
  fail = false;
  assert.equal(await loader.load('agents'), true);
  assert.equal(state.error, '');
});

test('logout disposal prevents both old responses and queued refreshes from updating a new workspace', async () => {
  const read = deferred();
  let calls = 0;
  const writes = [];
  const loader = createResourceLoader({ agents: () => { calls += 1; return read.promise; } }, {
    result: (...args) => writes.push(args), error: (...args) => writes.push(args),
  });
  const pending = loader.load('agents');
  const queued = loader.load('agents', { afterPending: true });
  await Promise.resolve();
  loader.dispose();
  read.resolve(['previous-owner']);
  assert.equal(await pending, false);
  assert.equal(await queued, false);
  assert.equal(calls, 1);
  assert.deepEqual(writes, []);
});

test('A → B → A navigation rejects the first A detail even though the selected id matches again', () => {
  const revisions = createRequestRevision();
  const oldA = revisions.next();
  revisions.next();
  const latestA = revisions.next();
  assert.equal(revisions.current(oldA), false);
  assert.equal(revisions.current(latestA), true);
  revisions.invalidate();
  assert.equal(revisions.current(latestA), false);
});

test('same-account reauthentication prevents mutation notifications from the previous session', () => {
  let authEpoch = 1;
  const scope = createInteractionGuard(() => authEpoch);
  const original = scope.capture();
  assert.equal(original(), true);
  authEpoch += 2; // logout and login as the same owner
  assert.equal(original(), false);
  const fresh = scope.capture();
  assert.equal(fresh(), true);
  scope.dispose();
  assert.equal(fresh(), false);
});

test('draft preparation sends a detached immutable snapshot and edited fields invalidate old validation results', () => {
  const form = { source_version: 'v1', version: ' v2 ', display_name: '  Agent ', description: '  Read only ' };
  const original = { ...form };
  const { body } = prepareDraft(form);
  assert.deepEqual(body, { source_version: 'v1', version: 'v2', display_name: 'Agent', description: 'Read only' });
  form.display_name = 'New edited name';
  assert.equal(body.display_name, 'Agent');
  assert.equal(sameDraft(original, form), false);
  assert.match(prepareDraft({ ...form, version: 'v1' }).error, /来源版本/);
  assert.match(prepareDraft({ ...form, version: 'v0' }).error, /版本格式/);
});
