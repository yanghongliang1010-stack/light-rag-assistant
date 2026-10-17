import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';
import { appState, openStudioSection, pageTitle, refreshLoginState, setSignedIn, setSignedOut, syncViewFromHash } from '../src/state/app.js';
import { CHAT_WORKSPACE_KEY, CHAT_OWNER_KEY } from '../src/state/session.js';
const storage = () => { const data = new Map(); return { getItem: k => data.get(k) ?? null, setItem: (k,v) => data.set(k,String(v)), removeItem: k => data.delete(k) }; };
beforeEach(() => {
  globalThis.localStorage = storage(); globalThis.sessionStorage = storage();
  globalThis.window = Object.assign(new EventTarget(), { location: { hash: '#question' } });
  globalThis.document = { cookie: '' };
  setSignedOut(); appState.view = 'question'; appState.studioSection = 'agents';
});
test('workflows, runs and release routes survive reload and browser history', () => {
  for (const section of ['workflows', 'runs', 'releases', 'eval']) {
    openStudioSection(section); assert.equal(window.location.hash, `#studio/${section}`);
    appState.view = 'question'; appState.studioSection = 'agents';
    syncViewFromHash(); assert.equal(appState.view, 'studio'); assert.equal(appState.studioSection, section);
  }
  window.location.hash = '#studio/workflows'; syncViewFromHash(); assert.equal(pageTitle.value, '工作流');
  window.location.hash = '#catalog'; syncViewFromHash(); assert.equal(appState.view, 'catalog');
  window.location.hash = '#studio'; syncViewFromHash(); assert.equal(appState.studioSection, 'agents');
});
test('temporary auth-service failures offer recovery without deleting saved conversations', async () => {
  localStorage.setItem(CHAT_WORKSPACE_KEY, 'public-synthetic-saved-conversation');
  globalThis.fetch = async () => new Response('{"detail":"服务繁忙"}', { status: 503 });
  await refreshLoginState(); assert.match(appState.authError, /服务繁忙/);
  assert.equal(localStorage.getItem(CHAT_WORKSPACE_KEY), 'public-synthetic-saved-conversation');
  globalThis.fetch = async () => new Response('{"user_id":"public-owner"}');
  await refreshLoginState(); assert.equal(appState.signedInUserId, 'public-owner'); assert.equal(appState.authError, '');
});
test('a different verified account cannot inherit the previous account conversations', () => {
  setSignedIn('owner-a'); localStorage.setItem(CHAT_WORKSPACE_KEY, 'owner-a-fixture');
  setSignedIn('owner-a'); assert.equal(localStorage.getItem(CHAT_WORKSPACE_KEY), 'owner-a-fixture');
  setSignedIn('owner-b'); assert.equal(localStorage.getItem(CHAT_WORKSPACE_KEY), null); assert.equal(localStorage.getItem(CHAT_OWNER_KEY), 'owner-b');
});
test('an old login-state check cannot undo a new login', async () => {
  let finish;
  globalThis.fetch = () => new Promise(resolve => { finish = resolve; });
  const previous = refreshLoginState();
  setSignedIn('fresh-public-owner');
  finish(new Response('{"detail":"expired"}', { status: 401 }));
  await previous; assert.equal(appState.signedInUserId, 'fresh-public-owner');
});

test('a malformed auth response cannot announce a successful login', async () => {
  globalThis.fetch = async () => new Response('{}');
  await refreshLoginState();
  assert.equal(appState.signedInUserId, null);
  assert.match(appState.authError, /格式异常/);
  assert.equal(appState.authLoading, false);
});

test('ordinary direct admin hash redirects both visible page and address, administrator can open it', () => {
  setSignedIn('public-user', {role:'user'}); window.location.hash = '#accounts'; syncViewFromHash();
  assert.equal(appState.view, 'overview'); assert.equal(window.location.hash, '#overview');
  setSignedIn('public-admin', {role:'admin'}); window.location.hash = '#accounts'; syncViewFromHash();
  assert.equal(appState.view, 'accounts'); assert.equal(window.location.hash, '#accounts');
});
