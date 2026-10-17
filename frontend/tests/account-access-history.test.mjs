import assert from 'node:assert/strict';
import { test } from 'node:test';
import { navigationForRole, canAccessView } from '../src/state/account-access.js';
import { createAccountHistorySync, discardAccountHistorySync } from '../src/state/account-history-sync.js';
import { validateAccountRegistration } from '../src/state/auth-validation.js';

test('ordinary user navigation excludes administrative routes and direct shortcuts', () => {
  const groups = [{ label: '功能', items: [{ view: 'question' }, { view: 'accounts' }, { view: 'import' }, { view: 'creative' }] }];
  assert.deepEqual(navigationForRole(groups, 'user')[0].items.map(i => i.view), ['question', 'import', 'creative']);
  assert.equal(canAccessView('studio', 'user'), false); assert.equal(canAccessView('accounts', 'admin'), true);
});
test('password-only registration still requires matching password and explicit agreement', () => {
  const fields = { loginName: 'synthetic.user', password: 'Synthetic-Only-2026!', passwordConfirmation: 'Synthetic-Only-2026!', termsAccepted: true };
  assert.deepEqual(validateAccountRegistration(fields), {});
  assert.ok(validateAccountRegistration({ ...fields, passwordConfirmation: 'different' }).passwordConfirmation);
  assert.ok(validateAccountRegistration({ ...fields, termsAccepted: false }).termsAccepted);
});
test('personal history serializes saves with the returned database revision', async () => {
  const calls = []; let finish;
  const api = { personalHistory: async () => ({ workspace: null, revision: 3 }), savePersonalHistory: p => {
    calls.push(p); return calls.length === 1 ? new Promise(resolve => { finish = () => resolve({ revision: 4 }); }) : Promise.resolve({ revision: 5 });
  } };
  const sync = createAccountHistorySync({ api, owns: () => true, onError: assert.fail });
  await sync.load(); sync.save({ text: 'first' }); const flush = sync.flush();
  sync.save({ text: 'last' }); finish(); await flush;
  assert.deepEqual(calls.map(p => [p.workspace.text, p.revision]), [['first', 3], ['last', 4]]);
  await sync.dispose(); discardAccountHistorySync();
});
test('a changed account cannot send a queued previous-owner snapshot', async () => {
  let owns = true, writes = 0;
  const sync = createAccountHistorySync({ api: { personalHistory: async () => ({ workspace: null, revision: 0 }), savePersonalHistory: async () => { writes++; } }, owns: () => owns, onError: assert.fail });
  await sync.load(); sync.save({ text: 'private previous owner' }); owns = false; await sync.flush();
  assert.equal(writes, 0); await sync.dispose(); discardAccountHistorySync();
});
test('a history write failure preserves its revision and snapshot for explicit retry', async () => {
  let failures = 0, calls = 0;
  const sync = createAccountHistorySync({ api: { personalHistory: async () => ({ workspace: null, revision: 2 }), savePersonalHistory: async p => {
    calls++; assert.equal(p.revision, 2); if (calls === 1) throw new Error('offline'); return { revision: 3 };
  } }, owns: () => true, onError: () => { failures++; } });
  await sync.load(); sync.save({ text: 'retry safely' }); await assert.rejects(sync.flush(), /offline/);
  await assert.rejects(sync.flush(), /offline/); await sync.retry(); assert.equal(failures, 1); assert.equal(calls, 2);
  await sync.dispose(); discardAccountHistorySync();
});
