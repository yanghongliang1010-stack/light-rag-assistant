import assert from "node:assert/strict";
import fs from "node:fs";
import { test } from "node:test";
import vm from "node:vm";
import { computed, ref } from "vue";
import { compileScript, compileTemplate, parse } from "@vue/compiler-sfc";
import * as catalogTasks from "../src/state/catalog-tasks.js";
import { isReadinessReport, readinessSummary } from "../src/state/readiness.js";

const readyReport = {
  status: "ready", environment: "public-test", profile: "public",
  components: [{ name: "worker", state: "READY", required: true, reason: "公开合成服务已就绪" }],
};
function deferred() {
  let resolve, reject;
  const promise = new Promise((done, fail) => { resolve = done; reject = fail; });
  return { promise, resolve, reject };
}
function task(task_id, state, additions = {}) {
  return {
    task_id, batch_id: "public-batch", state, state_label: { pending: "等待处理", completed: "已完成", failed: "处理失败" }[state] || state,
    attempt_no: 1, completed_step_count: state === "completed" ? 5 : 0, total_step_count: 5,
    state_changed_at: "2026-10-05T00:00:00Z", can_retry: state === "failed", can_cancel: state === "pending",
    ...additions,
  };
}
function fixture(view, overrides = {}) {
  const filename = new URL("../src/views/" + view + "View.vue", import.meta.url);
  const { descriptor, errors } = parse(fs.readFileSync(filename, "utf8"));
  assert.deepEqual(errors, []);
  const template = compileTemplate({ source: descriptor.template.content, filename: filename.pathname, id: view + "-test" });
  assert.deepEqual(template.errors, []);
  const script = compileScript(descriptor, { id: view + "-test" }).content;
  const mounted = [], unmounted = [], watchers = [], notifications = [], logins = [], timers = new Map(), listeners = new Map();
  let nextTimer = 0;
  const appState = { authEpoch: 1, view: view.toLowerCase() };
  const isSignedIn = ref(true);
  const document = {
    hidden: false, addEventListener: (name, handler) => listeners.set(name, handler),
    removeEventListener: name => listeners.delete(name),
  };
  const api = {
    products: async () => [],
    readiness: async () => readyReport,
    importTasks: async () => [],
    importTaskAction: async () => ({}),
    catalogConfig: async () => ({default_source_system:'manual_retail_csv',sources:['manual_retail_csv']}),
    catalogImports: async () => [],
    ...overrides,
  };
  const context = vm.createContext({
    computed, ref, nextTick: callback => Promise.resolve().then(callback), catalogTasks, api, appState, isSignedIn, document, isReadinessReport, readinessSummary,
    ProductDossier: {}, getCreativeService: overrides.getCreativeService || (async () => ({snapshot: async () => ({assets: []}),mediaURL: asset => asset.preview_url || ''})),
    onMounted: handler => mounted.push(handler), onBeforeUnmount: handler => unmounted.push(handler),
    watch: (getter, handler) => { const value=getter();watchers.push({ getter, handler, kind: value===appState.authEpoch ? 'auth' : value===appState.view ? 'view' : 'other' }); },
    setTimeout: (handler, delay) => { const id = ++nextTimer; timers.set(id, { handler, delay }); return id; },
    clearTimeout: id => timers.delete(id),
    notify: (...args) => notifications.push(args), openLogin: message => logins.push(message), formatTime: value => String(value),
    AppButton: {}, AppCard: {}, AppEmpty: {}, AppIcon: {}, AppTag: {}, AppFacts: {},
    // 新增创作任务子组件由实际浏览器另验；此 VM 继续隔离导入状态逻辑。
    RunPanel: {},
    AppDialog:{},ProductEditor:{},ProductImportPanel:{},ManualBusinessUpload:{},catalogWorkspace:{batchId:'',revision:0},openCatalogBatch:()=>{},
  });
  const component = vm.runInContext(script.replace(/^import .*;$/gm, "").replace("export default", "const component =") + "\ncomponent;", context);
  let exposed;
  const state = component.setup({}, { expose: value => { exposed = value; } });
  return {
    state, exposed, api, appState, isSignedIn, document, notifications, logins, timers, listeners,
    mount: () => mounted.forEach(handler => handler()),
    unmount: () => unmounted.forEach(handler => handler()),
    changeView(view) { appState.view = view; watchers.filter(item => item.kind === "view").forEach(item => item.handler(view)); },
    changeAuth(signedIn = true) { ++appState.authEpoch; isSignedIn.value = signedIn; watchers.filter(item => item.kind === "auth").forEach(item => item.handler(appState.authEpoch)); },
  };
}

test("stock categories are disjoint at every integer inventory boundary", () => {
  const values = [-5, -1, 0, 1, 9, 10, 28, 100];
  const expected = ["out", "out", "out", "low", "low", "available", "available", "available"];
  values.forEach((value, index) => assert.equal(catalogTasks.stockGroup(value), expected[index]));
  const products = Array.from({ length: 121 }, (_, index) => ({ product_id: "P" + index, stock: index - 20 }));
  const counts = catalogTasks.stockCounts(products);
  assert.deepEqual(counts, { all: 121, available: 91, low: 9, out: 21, unknown: 0 });
  for (const product of products) {
    const matches = ["available", "low", "out"].filter(group => catalogTasks.selectProducts([product], group).length);
    assert.equal(matches.length, 1);
  }
});

test("missing and nonnumeric stock never becomes zero inventory", () => {
  for (const value of [undefined, null, "", " ", true, false, {}, [], Infinity, -Infinity, NaN, "not-a-number"]) {
    assert.equal(catalogTasks.numericValue(value), null);
    assert.equal(catalogTasks.stockGroup(value), "unknown");
    assert.equal(catalogTasks.stockTone(value), "neutral");
    assert.equal(catalogTasks.stockLabel(value), "未提供库存");
  }
  assert.equal(catalogTasks.stockGroup(" 10 "), "available");
  assert.equal(catalogTasks.stockGroup("0"), "out");
  assert.equal(catalogTasks.priceLabel(undefined), "未提供");
  assert.equal(catalogTasks.priceLabel(0), "0.00");
  assert.equal(catalogTasks.priceLabel("399"), "399.00");
});

test("sorting compares numeric values, keeps missing data last, resolves ties and preserves source order", () => {
  const products = [
    { product_id: "P10", stock: 10, price: "89" },
    { product_id: "P2", stock: 0, price: 89 },
    { product_id: "P3", stock: 9, price: 529 },
    { product_id: "P4", stock: null, price: undefined },
  ];
  const ids = rows => rows.map(row => row.product_id);
  assert.deepEqual(ids(catalogTasks.selectProducts(products, "all", "source")), ["P10", "P2", "P3", "P4"]);
  assert.deepEqual(ids(catalogTasks.selectProducts(products, "all", "price-asc")), ["P2", "P10", "P3", "P4"]);
  assert.deepEqual(ids(catalogTasks.selectProducts(products, "all", "price-desc")), ["P3", "P2", "P10", "P4"]);
  assert.deepEqual(ids(catalogTasks.selectProducts(products, "all", "stock-asc")), ["P2", "P3", "P10", "P4"]);
  assert.deepEqual(ids(catalogTasks.selectProducts(products, "all", "stock-desc")), ["P10", "P3", "P2", "P4"]);
  assert.deepEqual(ids(catalogTasks.selectProducts(products, "low", "price-desc")), ["P3"]);
  assert.deepEqual(ids(catalogTasks.selectProducts(products, "invalid", "invalid")), ["P10", "P2", "P3", "P4"]);
  assert.deepEqual(ids(products), ["P10", "P2", "P3", "P4"]);
  assert.notEqual(catalogTasks.selectProducts(products), products);
  assert.equal(catalogTasks.selectProducts(products)[0], products[0]);
});

test("inventory counts include unknown data only in the all-products group", () => {
  const products = [{ stock: 12 }, { stock: 9 }, { stock: 0 }, { stock: null }];
  const counts = catalogTasks.stockCounts(products);
  assert.deepEqual(counts, { all: 4, available: 1, low: 1, out: 1, unknown: 1 });
  assert.equal(Object.values(counts).slice(1).reduce((a, b) => a + b), counts.all);
  assert.deepEqual(catalogTasks.stockCounts([]), { all: 0, available: 0, low: 0, out: 0, unknown: 0 });
});

test("task categories follow API cancellation labels before the failed state", () => {
  const rows = [
    ...["pending", "validating", "processing", "indexing"].map((state, index) => task("active-" + index, state)),
    task("complete", "completed"),
    task("failed", "failed", { can_retry: false }),
    task("cancelled", "failed", { state_label: "已取消", can_retry: false }),
    task("new-state", "unrecognized"),
  ];
  assert.deepEqual(catalogTasks.taskCounts(rows), { all: 8, active: 4, completed: 1, failed: 1, cancelled: 1, unknown: 1 });
  assert.deepEqual(catalogTasks.selectTasks(rows, "failed").map(row => row.task_id), ["failed"]);
  assert.deepEqual(catalogTasks.selectTasks(rows, "cancelled").map(row => row.task_id), ["cancelled"]);
  assert.equal(catalogTasks.taskGroup(task("no-retry", "failed", { can_retry: false })), "failed");
  assert.equal(catalogTasks.selectTasks(rows, "all").length, 8);
});

test("short task identifiers expand to distinguish colliding real IDs", () => {
  const rows = ["abcdefgh1111rest", "abcdefgh2222rest", "different-identifier", "short", "abcdefgh1111rest"].map(id => ({ task_id: id }));
  assert.equal(catalogTasks.taskIdentifier(rows[0], rows), "abcdefgh1111…");
  assert.equal(catalogTasks.taskIdentifier(rows[1], rows), "abcdefgh2222…");
  assert.equal(catalogTasks.taskIdentifier(rows[2], rows), "differen…");
  assert.equal(catalogTasks.taskIdentifier(rows[3], rows), "short");
  assert.equal(catalogTasks.taskIdentifier({ task_id: "" }, rows), "编号未提供");
  const nested = [{ task_id: "same1234" }, { task_id: "same1234more" }];
  assert.equal(catalogTasks.taskIdentifier(nested[0], nested), "same1234");
  assert.equal(catalogTasks.taskIdentifier(nested[1], nested), "same1234more");
});

test("catalog filters and sort apply to the current query without network calls", async () => {
  let calls = 0;
  const products = [{ product_id: "P1", price: 399, stock: 28 }, { product_id: "P2", price: 89, stock: 0 }, { product_id: "P3", price: 529, stock: 12 }];
  const f = fixture("Catalog", { products: async () => { ++calls; return products; } });
  await f.exposed.search();
  f.state.sortOrder.value = "price-desc";
  assert.equal(f.state.visibleProducts.value[0].product_id, "P3");
  f.state.stockFilter.value = "out";
  assert.equal(f.state.visibleProducts.value.length, 1);
  assert.equal(f.state.visibleProducts.value[0].product_id, "P2");
  assert.equal(f.state.counts.value.all, 3);
  assert.match(f.state.summary.value, /显示 1\/3/);
  assert.equal(calls, 1);
  assert.equal(f.state.products.value[0].product_id, "P1");
});

test("clearing a query restores full inventory and clears a stale stock filter", async () => {
  const queries = [];
  const f = fixture("Catalog", { products: async query => { queries.push(query); return query ? [{ product_id: "P1", stock: 28 }] : [{ product_id: "P1", stock: 28 }, { product_id: "P2", stock: 0 }]; } });
  f.state.keyword.value = " P1 ";
  await f.exposed.search();
  f.state.stockFilter.value = "out";
  assert.equal(f.state.visibleProducts.value.length, 0);
  await f.state.clearSearch();
  assert.deepEqual(queries, ["P1", ""]);
  assert.equal(f.state.keyword.value, "");
  assert.equal(f.state.stockFilter.value, "all");
  assert.equal(f.state.visibleProducts.value.length, 2);
});

test("a failed catalog refresh preserves successful rows, their query, and the input draft", async () => {
  let fail = false;
  const f = fixture("Catalog", { products: async query => {
    if (fail) throw new Error("公开合成断线");
    return [{ product_id: query, stock: 12 }];
  } });
  f.state.keyword.value = "P1";
  await f.exposed.search();
  f.state.keyword.value = "未提交";
  fail = true;
  await f.exposed.refresh();
  assert.equal(f.state.products.value[0].product_id, "P1");
  assert.equal(f.state.keyword.value, "未提交");
  assert.equal(f.state.error.value, "公开合成断线");
  assert.match(f.state.summary.value, /上次结果/);
  assert.equal(f.state.loading.value, false);
});

test("catalog late queries cannot overwrite the newest query or its loading state", async () => {
  const first = deferred(), second = deferred();
  const f = fixture("Catalog", { products: query => query === "first" ? first.promise : second.promise });
  f.state.keyword.value = "first";
  const a = f.exposed.search();
  f.state.keyword.value = "second";
  const b = f.exposed.search();
  first.resolve([{ product_id: "first" }]);
  await a;
  assert.equal(f.state.loading.value, true);
  assert.equal(f.state.products.value.length, 0);
  second.resolve([{ product_id: "second" }]);
  await b;
  assert.equal(f.state.products.value[0].product_id, "second");
  assert.equal(f.state.loading.value, false);
});

test("catalog responses from a previous authentication or unmounted view are discarded", async () => {
  for (const boundary of ["auth", "unmount"]) {
    const response = deferred();
    const f = fixture("Catalog", { products: () => response.promise });
    const request = f.exposed.search();
    if (boundary === "auth") ++f.appState.authEpoch;
    else f.unmount();
    response.resolve([{ product_id: "stale" }]);
    await request;
    assert.equal(f.state.products.value.length, 0);
    assert.equal(f.state.loaded.value, false);
  }
});

test("catalog malformed responses give a recoverable error without replacing valid rows", async () => {
  for (const invalid of [null, {}, [null], [17], [{ name: "missing id" }]]) {
    const f = fixture("Catalog", { products: async () => [{ product_id: "P1" }] });
    await f.exposed.search();
    f.api.products = async () => invalid;
    await f.exposed.refresh();
    assert.match(f.state.error.value, /格式错误/);
    assert.equal(f.state.products.value[0].product_id, "P1");
    assert.equal(f.state.loading.value, false);
  }
});

test("tasks load and classify only the latest twenty records", async () => {
  const limits = [];
  const rows = [task("waiting", "pending"), task("complete", "completed"), task("failed", "failed"), task("cancelled", "failed", { state_label: "已取消" })];
  const f = fixture("Tasks", { importTasks: async limit => { limits.push(limit); return rows; } });
  await f.exposed.refresh();
  assert.deepEqual(limits, [21]); // One extra record determines whether another page exists.
  assert.match(f.state.summary.value, /第 1 页 · 4 条任务（每页最多 20 条）/);
  assert.equal(f.state.counts.value.failed, 1);
  assert.equal(f.state.counts.value.cancelled, 1);
  f.state.taskFilter.value = "cancelled";
  assert.equal(f.state.visibleTasks.value[0].task_id, "cancelled");
  assert.equal(f.state.stateTone(rows[3]), "neutral");
  assert.equal(limits.length, 1);
});

test("simultaneous task refreshes share one request; afterPending fetches after it", async () => {
  const response = deferred();
  let calls = 0;
  const f = fixture("Tasks", { importTasks: () => { ++calls; return calls === 1 ? response.promise : Promise.resolve([]); } });
  const first = f.exposed.refresh();
  assert.equal(f.exposed.refresh(), first);
  const after = f.exposed.refresh({ afterPending: true });
  assert.equal(calls, 1);
  response.resolve([task("first", "completed")]);
  await Promise.all([first, after]);
  assert.equal(calls, 2);
  assert.equal(f.state.tasks.value.length, 0);
  assert.equal(f.state.loading.value, false);
});

test("polling uses unfiltered active tasks, pauses on hidden/leave/unmount, resumes on entry", async () => {
  const f = fixture("Tasks", { importTasks: async () => [task("active", "pending"), task("done", "completed")] });
  f.mount();
  await f.exposed.refresh();
  assert.equal(f.timers.size, 1);
  assert.equal([...f.timers.values()][0].delay, 3000);
  f.state.taskFilter.value = "completed";
  await f.exposed.refresh();
  assert.equal(f.state.visibleTasks.value.length, 1);
  assert.equal(f.timers.size, 1);
  f.document.hidden = true;
  f.listeners.get("visibilitychange")();
  assert.equal(f.timers.size, 0);
  f.document.hidden = false;
  f.listeners.get("visibilitychange")();
  await f.exposed.refresh();
  assert.equal(f.timers.size, 1);
  f.changeView("catalog");
  assert.equal(f.timers.size, 0);
  f.changeView("tasks");
  await f.exposed.refresh();
  assert.equal(f.timers.size, 1);
  f.unmount();
  assert.equal(f.timers.size, 0);
  assert.equal(f.listeners.size, 0);
  await f.exposed.refresh();
  assert.equal(f.timers.size, 0);
});

test("completed and cancelled tasks do not start polling", async () => {
  const f = fixture("Tasks", { importTasks: async () => [task("done", "completed"), task("cancel", "failed", { state_label: "已取消" })] });
  await f.exposed.refresh();
  assert.equal(f.timers.size, 0);
});

test("task refresh failure retains earlier records and retries successfully", async () => {
  let fail = false;
  const f = fixture("Tasks", { importTasks: async () => {
    if (fail) throw new Error("公开合成任务断线");
    return [task("retained", "completed")];
  } });
  await f.exposed.refresh();
  fail = true;
  await f.exposed.refresh();
  assert.equal(f.state.tasks.value[0].task_id, "retained");
  assert.equal(f.state.error.value, "公开合成任务断线");
  assert.match(f.state.summary.value, /上次结果/);
  assert.equal(f.state.loading.value, false);
  fail = false;
  await f.exposed.refresh();
  assert.equal(f.state.error.value, "");
});

test("initial task failure remains distinct from a successful empty list", async () => {
  const f = fixture("Tasks", { importTasks: async () => { throw new Error("公开合成失败"); } });
  await f.exposed.refresh();
  assert.equal(f.state.loaded.value, false);
  assert.equal(f.state.loading.value, false);
  assert.equal(f.state.error.value, "公开合成失败");
  f.api.importTasks = async () => [];
  await f.exposed.refresh();
  assert.equal(f.state.loaded.value, true);
  assert.equal(f.state.tasks.value.length, 0);
  assert.equal(f.state.error.value, "");
});

test("malformed task records are rejected while readiness failures cannot hide valid tasks", async () => {
  const f = fixture("Tasks", { importTasks: async () => [task("valid", "completed")], readiness: async () => null });
  await f.exposed.refresh();
  assert.equal(f.state.tasks.value[0].task_id, "valid");
  assert.equal(f.state.readiness.value.state, "error");
  assert.match(f.state.readiness.value.detail, /格式错误/);
  for (const invalid of [null, {}, [null], [{ task_id: "missing-state" }]]) {
    f.api.importTasks = async () => invalid;
    await f.exposed.refresh();
    assert.match(f.state.error.value, /格式错误/);
    assert.equal(f.state.tasks.value[0].task_id, "valid");
  }
  f.api.importTasks = async () => [task("new", "completed")];
  f.api.readiness = async () => { throw new Error("公开合成服务故障"); };
  await f.exposed.refresh();
  assert.equal(f.state.tasks.value[0].task_id, "new");
  assert.equal(f.state.error.value, "");
  assert.equal(f.state.readiness.value.detail, "公开合成服务故障");
});

test("task action guard respects API capabilities and blocks repeat submissions", async () => {
  const response = deferred();
  const calls = [];
  const f = fixture("Tasks", { importTaskAction: (id, action) => { calls.push([id, action]); return response.promise; } });
  await f.state.runAction(task("no-cancel", "completed"), "cancel");
  await f.state.runAction(task("unknown", "pending"), "delete");
  assert.equal(calls.length, 0);
  const pending = task("pending", "pending");
  const first = f.state.runAction(pending, "cancel");
  await f.state.runAction(pending, "cancel");
  await f.state.runAction(task("failed", "failed"), "retry");
  assert.deepEqual(calls, [["pending", "cancel"]]);
  response.resolve({});
  await first;
  assert.equal(f.state.busyTask.value, "");
  assert.deepEqual(f.notifications, [["已请求取消任务。", "success"]]);
});

test("successful task action waits for the old refresh then fetches current state", async () => {
  const oldRead = deferred();
  let reads = 0;
  const f = fixture("Tasks", { importTasks: () => {
    ++reads;
    return reads === 1 ? oldRead.promise : Promise.resolve([task("cancelled", "failed", { state_label: "已取消" })]);
  } });
  const refresh = f.exposed.refresh();
  const action = f.state.runAction(task("cancelled", "pending"), "cancel");
  await Promise.resolve();
  assert.equal(reads, 1);
  oldRead.resolve([task("cancelled", "pending")]);
  await Promise.all([refresh, action]);
  assert.equal(reads, 2);
  assert.equal(f.state.counts.value.cancelled, 1);
  assert.equal(f.state.busyTask.value, "");
});

test("task action failure releases busy state and preserves the server error", async () => {
  const f = fixture("Tasks", { importTaskAction: async () => { throw new Error("公开合成授权拒绝"); } });
  await f.state.runAction(task("retry", "failed"), "retry");
  assert.equal(f.state.busyTask.value, "");
  assert.deepEqual(f.notifications, [["公开合成授权拒绝", "error"]]);
});

test("an authentication change isolates pending task requests and their finalizers", async () => {
  const oldResponse = deferred(), newResponse = deferred();
  let reads = 0;
  const f = fixture("Tasks", { importTasks: () => ++reads === 1 ? oldResponse.promise : newResponse.promise });
  const old = f.exposed.refresh();
  f.changeAuth();
  const current = f.exposed.refresh();
  assert.equal(reads, 2);
  oldResponse.resolve([task("old-owner", "pending")]);
  await old;
  assert.equal(f.state.tasks.value.length, 0);
  assert.equal(f.state.loading.value, true);
  newResponse.resolve([task("current-owner", "completed")]);
  await current;
  assert.equal(f.state.tasks.value[0].task_id, "current-owner");
  assert.equal(f.state.loading.value, false);
  assert.equal(f.timers.size, 0);
});

test("late task actions cannot clear a new action or notify a new authentication", async () => {
  const oldResponse = deferred(), newResponse = deferred();
  const f = fixture("Tasks", { importTaskAction: id => id === "old" ? oldResponse.promise : newResponse.promise });
  const old = f.state.runAction(task("old", "pending"), "cancel");
  f.changeAuth();
  const current = f.state.runAction(task("current", "pending"), "cancel");
  oldResponse.resolve({});
  await old;
  assert.equal(f.state.busyTask.value, "current:cancel");
  assert.equal(f.notifications.length, 0);
  newResponse.resolve({});
  await current;
  assert.equal(f.state.busyTask.value, "");
  assert.deepEqual(f.notifications, [["已请求取消任务。", "success"]]);
});

test("signed-out or unmounted task views cannot submit actions or retain polling", async () => {
  let actions = 0;
  const f = fixture("Tasks", { importTaskAction: async () => { ++actions; return {}; } });
  f.changeAuth(false);
  await f.state.runAction(task("signed-out", "pending"), "cancel");
  assert.equal(actions, 0);
  assert.equal(f.logins.length, 1);
  f.unmount();
  await f.state.runAction(task("unmounted", "pending"), "cancel");
  assert.equal(actions, 0);
  assert.equal(f.timers.size, 0);
});


test("product preview shows only non-archived assets related to the actual product key", async () => {
  const ctx=fixture('Catalog',{getCreativeService: async()=>({snapshot: async()=>({assets:[
    {id:'a',product_id:'key-a',type:'image',preview_url:'/public/a'},
    {id:'b',product_id:'key-b',type:'image',preview_url:'/public/b'},
    {id:'c',product_id:'key-a',archived:true,type:'image',preview_url:'/public/c'},
  ]}),mediaURL: async asset=>asset.preview_url})});
  await ctx.state.loadRelatedAssets({product_key:'key-a',product_id:'display-id'});
  assert.equal(ctx.state.relatedAssets.value.length,1);
  assert.equal(ctx.state.relatedAssets.value[0].media_url,'/public/a');
});

test("pending preview media cannot repopulate state after the account changes", async () => {
  const media=deferred();
  const ctx=fixture('Catalog',{getCreativeService: async()=>({snapshot: async()=>({assets:[{id:'a',product_id:'key-a',type:'image'}]}),mediaURL:()=>media.promise})});
  const pending=ctx.state.loadRelatedAssets({product_key:'key-a'});
  await Promise.resolve();await Promise.resolve();await Promise.resolve();
  ctx.changeAuth(false);media.resolve('/public/a');await pending;
  assert.equal(ctx.state.relatedAssets.value.length,0);
  assert.equal(ctx.state.assetsLoading.value,false);
});


test("asset service errors remain visible without substituting demonstration media", async () => {
  const ctx=fixture('Catalog',{getCreativeService: async()=>({snapshot: async()=>{throw new Error('公开合成素材读取故障');},mediaURL:()=>''})});
  await ctx.state.loadRelatedAssets({product_key:'key-a'});
  assert.equal(ctx.state.assetsError.value,'公开合成素材读取故障');
  assert.equal(ctx.state.relatedAssets.value.length,0);
  assert.equal(ctx.state.assetsLoading.value,false);
});
