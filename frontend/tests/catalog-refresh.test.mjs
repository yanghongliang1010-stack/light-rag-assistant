import assert from 'node:assert/strict';
import fs from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';
import { computed, ref } from 'vue';
import { compileScript, parse } from '@vue/compiler-sfc';

// Execute the shipped component setup with an isolated API; the browser tests cover its render.
function catalogFixture(products) {
  const filename = new URL('../src/views/CatalogView.vue', import.meta.url);
  const { descriptor } = parse(fs.readFileSync(filename, 'utf8'));
  const script = compileScript(descriptor, { id: 'catalog-refresh-test' }).content;
  const context = vm.createContext({
    computed, ref, nextTick: callback => Promise.resolve().then(callback), ProductDossier: {}, getCreativeService: async () => ({snapshot: async () => ({assets: []}),mediaURL: asset => asset.preview_url || ''}), watch: () => {}, onMounted: () => {}, onBeforeUnmount: () => {},
    api: { products }, appState: { authEpoch: 1 }, isSignedIn: ref(true), openLogin: () => {},
    AppButton: {}, AppCard: {}, AppEmpty: {}, AppIcon: {}, AppTag: {},
    AppDialog: {}, ProductEditor: {}, ProductImportPanel: {},
    ManualBusinessUpload:{},
    catalogWorkspace: {batchId:'',revision:0}, openCatalogBatch:()=>{}, notify:()=>{},
  });
  const component = vm.runInContext(`${script.replace(/^import .*;$/gm, '').replace('export default', 'const component =')}\ncomponent;`, context);
  let exposed;
  const state = component.setup({}, { expose: value => { exposed = value; } });
  return { state, exposed };
}

test('catalog command refresh preserves the typed draft and repeats the submitted query', async () => {
  const queries = [];
  const { state, exposed } = catalogFixture(async query => { queries.push(query); return [{ product_id: query }]; });
  state.keyword.value = '  P1001  ';
  await exposed.search();
  state.keyword.value = 'P1002';
  await exposed.refresh();
  assert.deepEqual(queries, ['P1001', 'P1001']);
  assert.equal(state.keyword.value, 'P1002');
  assert.equal(state.products.value[0].product_id, 'P1001');
});

test('catalog refresh retries the failed submitted query instead of a new draft', async () => {
  const queries = [];
  let fail = true;
  const { state, exposed } = catalogFixture(async query => {
    queries.push(query);
    if (fail) throw new Error('公开合成查询故障');
    return [{ product_id: query }];
  });
  state.keyword.value = 'P1002';
  await exposed.search();
  assert.equal(state.error.value, '公开合成查询故障');
  state.keyword.value = 'P1003';
  fail = false;
  await exposed.refresh();
  assert.deepEqual(queries, ['P1002', 'P1002']);
  assert.equal(state.products.value[0].product_id, 'P1002');
  assert.equal(state.keyword.value, 'P1003');
  assert.equal(state.error.value, '');
});
