/** 本机演示服务：Dexie 事务保存素材/模板/图/任务；不会调用模型或广告账户。 */
import Dexie from "dexie";
import {
  CAMPAIGNS,
  DEMO_PRODUCTS,
  MODEL_OPTIONS,
  SEED_ASSETS,
  SEED_CATEGORIES,
  SEED_TEMPLATES,
  SEED_WORKFLOWS,
  seedReports,
  PLUGIN_CANDIDATES,
} from "./data.js";
import {
  copy,
  identifier,
  requireText,
  compilePrompt,
  validateWorkflow,
  validateRunInput,
  diagnoseAds,
  ACTIVE_RUN_STATES,
  cents,
  CONTRACT_VERSION,
} from "./contract.js";
const now = () => new Date().toISOString();
const esc = (text) =>
  String(text).replace(
    /[&<>"']/g,
    (ch) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&apos;",
      })[ch],
  );
function imageBlob(input) {
  return new Blob(
    [
      `<svg xmlns="http://www.w3.org/2000/svg" width="960" height="960" viewBox="0 0 960 960"><rect width="960" height="960" fill="#ece8e1"/><ellipse cx="480" cy="716" rx="205" ry="26" fill="#d1cbc1"/><rect x="330" y="250" width="300" height="440" rx="24" fill="#647f89"/><rect x="355" y="222" width="250" height="50" rx="12" fill="#354c54"/><rect x="366" y="374" width="228" height="156" rx="3" fill="#f7f3eb"/><text x="480" y="435" text-anchor="middle" font-family="sans-serif" font-size="22" fill="#293c43">${esc(input.product_name.slice(0, 16))}</text><text x="480" y="480" text-anchor="middle" font-family="sans-serif" font-size="15" fill="#52636a">商品概念示意</text><text x="480" y="842" text-anchor="middle" font-family="sans-serif" font-size="24" fill="#4c5454">${esc(input.style || "简约商品展示")}</text></svg>`,
    ],
    { type: "image/svg+xml" },
  );
}
export function createMockCreativeService({
  owner,
  assertActive = () => {},
  dbName,
  showcase = false,
} = {}) {
  if (!owner) throw new Error("请先登录。");
  const db = new Dexie(dbName);
  db.version(1).stores({
    assets: "id,category,type,product_id",
    templates: "id,mode",
    workflows: "id,domain",
    runs: "id,state,created_at",
    categories: "name",
    campaigns: "id",
    reports: "id,date,campaign_id",
    settings: "key",
    proposals: "id,state",
  });
  db.version(2)
    .stores({ definitions: "id,kind,reference,version" })
    .upgrade(async (tx) => {
      for (const [kind, table] of [
        ["template", "templates"],
        ["workflow", "workflows"],
      ])
        for (const row of await tx.table(table).toArray())
          await tx.table("definitions").put({
            id: `${kind}:${row.id}:${row.version}`,
            kind,
            reference: row.id,
            version: row.version,
            snapshot: row,
          });
    });
  let closed = false;
  const urls = new Map();
  const check = () => {
    if (closed) throw new Error("当前工作区已关闭，请重新进入。");
    assertActive();
  };
  const tables = () => [
    db.assets,
    db.templates,
    db.workflows,
    db.runs,
    db.categories,
    db.campaigns,
    db.reports,
    db.settings,
    db.proposals,
    db.definitions,
  ];
  const ready = (async () => {
    await db.open();
    await db.transaction("rw", tables(), async () => {
      if (!(await db.settings.get("seeded"))) {
        const timestamp = now();
        await db.assets.bulkAdd(
          SEED_ASSETS.map((a) => ({
            ...copy(a),
            created_at: timestamp,
            version: 1,
          })),
        );
        await db.templates.bulkAdd(copy(SEED_TEMPLATES));
        await db.workflows.bulkAdd(copy(SEED_WORKFLOWS));
        await db.categories.bulkAdd(SEED_CATEGORIES.map((name) => ({ name })));
        await db.campaigns.bulkAdd(copy(CAMPAIGNS));
        await db.reports.bulkAdd(seedReports());
        await db.settings.put({ key: "seeded", value: CONTRACT_VERSION });
      }
      if(showcase && !(await db.settings.get('showcase-seeded-v1'))) {
        const timestamp=now();
        for(const [index,product] of DEMO_PRODUCTS.entries()) {
          const workflow=copy(SEED_WORKFLOWS[0]);
          const asset=SEED_ASSETS.find(a=>a.product_id===product.id)||SEED_ASSETS[index%SEED_ASSETS.length];
          await db.runs.put({id:'showcase-creative-'+index,client_request_id:'showcase-request-'+index,name:product.name+'营销图',domain:'creative',workflow,templates:copy(SEED_TEMPLATES),input:{product_id:product.id,product_name:product.name,facts:product.facts,mode:'image',provider:'demo',template_id:SEED_TEMPLATES[0].id,style:'简约商品展示',ratio:'1:1',asset_ids:[],confirmed_facts:true,budget:10},state:'completed',created_at:timestamp,completed_at:timestamp,result_asset_ids:asset?[asset.id]:[],review_confirmed:true,steps:workflow.nodes.map(n=>({id:n.id,kind:n.data.kind,label:n.data.label,state:'completed',finish_at:Date.now()})),actual_cost_cents:0,estimated_cost_cents:0});
        }
        await db.settings.put({key:'showcase-seeded-v1',value:true});
      }
      if(showcase && !(await db.settings.get('showcase-gallery-v1'))) {
        for(const [index,product] of DEMO_PRODUCTS.entries()) {
          const base=SEED_ASSETS[index];
          for(const [variant,category] of [['主图','生成图片'],['场景','宣传成品'],['细节','商品原图']]) {
            await db.assets.put({...copy(base),id:'showcase-asset-'+index+'-'+variant,name:product.name+' · '+variant+'示例',category,tags:['演示数据',variant],created_at:now(),version:1});
          }
          const clip=['product-motion.webm','bag-motion.webm','candle-motion.webm'][index];
          await db.assets.put({...copy(base),id:'showcase-video-'+index,name:product.name+' · 动态视频示例',type:'video',category:'生成视频',url:`${import.meta.env.BASE_URL}creative-demo/${clip}`,thumbnail_url:product.image,tags:['演示数据','视频'],created_at:now(),version:1});
        }
        await db.settings.put({key:'showcase-gallery-v1',value:true});
      }
    });
  })();
  ready.catch(() => {});
  async function read(operation) {
    check();
    await ready;
    check();
    const result = await operation();
    check();
    return result;
  }
  async function mutate(operation) {
    return read(() =>
      db.transaction("rw", tables(), async () => {
        check();
        const result = await operation();
        check();
        return result;
      }),
    );
  }
  function mediaURL(asset) {
    check();
    if (asset.blob) {
      if (!urls.has(asset.id))
        urls.set(asset.id, URL.createObjectURL(asset.blob));
      return urls.get(asset.id);
    }
    return asset.url || "";
  }
  async function runArtifact(run, node) {
    const kind = node.data.kind;
    if (kind === "input") return { product_name: run.input.product_name };
    if (kind === "prompt") {
      const t = run.templates.find(
        (t) =>
          t.id === (node.data.config?.template_id || run.input.template_id),
      );
      if (!t) throw new Error("提示词模板不存在，请重新选择。");
      return {
        prompt: compilePrompt(t, run.input),
        template_id: t.id,
        template_version: t.version,
      };
    }
    if (kind === "condition")
      return {
        branch:
          run.input.mode === (node.data.config?.equals || "video")
            ? "yes"
            : "no",
      };
    if (kind === "analyze") {
      const diagnosis = diagnoseAds(run.ad_rows);
      const role = node.data.config?.role;
      return {
        ...diagnosis,
        agents: Number.isInteger(role)
          ? role === 4
            ? diagnosis.agents.slice(4)
            : [diagnosis.agents[role]]
          : diagnosis.agents,
      };
    }
    if (["image", "video", "compose"].includes(kind)) {
      if (run.input.simulate_failure)
        throw new Error("演示模型返回失败。可取消故障选项后新建任务。");
      const video = kind !== "image";
      const templateRefs = [],
        seen = new Set(),
        ancestors = [node.id];
      while (ancestors.length) {
        const id = ancestors.shift();
        if (seen.has(id)) continue;
        seen.add(id);
        for (const edge of run.workflow.edges.filter((e) => e.target === id)) {
          const step = run.steps.find((s) => s.id === edge.source);
          if (
            step?.artifact?.template_id &&
            !templateRefs.some((t) => t.id === step.artifact.template_id)
          )
            templateRefs.push({
              id: step.artifact.template_id,
              version: step.artifact.template_version,
            });
          ancestors.push(edge.source);
        }
      }
      const asset = {
        id: identifier("asset"),
        name: `${run.input.product_name} · ${video ? "视频" : "图片"}候选`,
        type: video ? "video" : "image",
        category: video ? "生成视频" : "生成图片",
        tags: ["演示生成"],
        product_id: run.input.product_id || "",
        product_name: run.input.product_name,
        source: "generated_demo",
        source_label: "本机示例生成，未调用模型",
        rights: "本项目自制公开示例；不是商品实拍",
        status: "pending_review",
        favorite: false,
        archived: false,
        version: 1,
        created_at: now(),
        run_id: run.id,
        workflow_id: run.workflow.id,
        workflow_version: run.workflow.version,
        template_id: templateRefs[0]?.id || null,
        template_version: templateRefs[0]?.version || null,
        template_refs: templateRefs,
        input_asset_ids: run.input.asset_ids || [],
        model: "本机示例生成器",
        duration: video ? 8 : null,
        actual_cost_cents: 0,
      };
      if (video) {
        const clip =
          run.input.product_id === "demo-bag"
            ? "bag-motion.webm"
            : run.input.product_id === "demo-candle"
              ? "candle-motion.webm"
              : "product-motion.webm";
        asset.url = `${import.meta.env.BASE_URL}creative-demo/${clip}`;
        asset.poster =
          DEMO_PRODUCTS.find((p) => p.id === run.input.product_id)?.image ||
          DEMO_PRODUCTS[0].image;
        asset.name += " · 示例8秒";
      } else {
        const product = DEMO_PRODUCTS.find(
          (p) => p.id === run.input.product_id,
        );
        if (product) asset.url = product.image;
        else asset.blob = imageBlob(run.input);
      }
      await db.assets.add(asset);
      run.result_asset_ids.push(asset.id);
      return { asset_id: asset.id, demonstration: true };
    }
    if (kind === "save") {
      if (!run.review_confirmed) throw new Error("结果尚未确认，不能保存。");
      if (run.domain === "creative" && !run.result_asset_ids.length)
        throw new Error("此分支没有生成成品，请检查连接和条件后重试。");
      for (const id of run.result_asset_ids)
        await db.assets.update(id, { status: "ready" });
      return { saved_asset_ids: run.result_asset_ids };
    }
    return { confirmed: run.review_confirmed };
  }
  const isEnabled = (edge, steps) => {
    const step = steps.find((s) => s.id === edge.source);
    return (
      step.state !== "skipped" &&
      (!step.artifact?.branch ||
        step.artifact.branch === (edge.sourceHandle || "yes"))
    );
  };
  async function advance(run) {
    if (!ACTIVE_RUN_STATES.includes(run.state)) return run;
    const time = Date.now();
    let rounds = 0;
    while (rounds++ < 64) {
      let changed = false;
      for (const step of run.steps.filter(
        (s) => s.state === "running" && s.finish_at <= time,
      )) {
        try {
          const node = run.workflow.nodes.find((n) => n.id === step.id);
          step.artifact = await runArtifact(run, node);
          step.state = "completed";
          step.completed_at = now();
        } catch (error) {
          step.state = "failed";
          step.error = error.message;
          run.state = "failed";
          run.error = error.message;
          run.steps
            .filter((s) => ["pending", "running"].includes(s.state))
            .forEach((s) => {
              s.state = "cancelled";
            });
        }
        changed = true;
      }
      if (run.state === "failed") break;
      for (const step of run.steps.filter((s) => s.state === "pending")) {
        const incoming = run.workflow.edges.filter((e) => e.target === step.id);
        if (
          !incoming.every((e) =>
            ["completed", "skipped"].includes(
              run.steps.find((s) => s.id === e.source)?.state,
            ),
          )
        )
          continue;
        if (incoming.length && !incoming.some((e) => isEnabled(e, run.steps))) {
          step.state = "skipped";
          changed = true;
          continue;
        }
        if (step.kind === "review" && !step.confirmed) {
          step.state = "waiting_confirmation";
          run.state = "waiting_confirmation";
          changed = true;
          continue;
        }
        const readyAt = Math.max(
          new Date(run.created_at).getTime(),
          ...incoming.map(
            (e) => run.steps.find((s) => s.id === e.source)?.finish_at || 0,
          ),
        );
        step.state = "running";
        step.finish_at =
          Math.max(readyAt, run.resumed_at || 0) +
          (["image", "video", "compose", "analyze"].includes(step.kind)
            ? 1400
            : 450);
        run.state = "running";
        changed = true;
      }
      if (run.steps.every((s) => ["completed", "skipped"].includes(s.state))) {
        run.state = "completed";
        run.completed_at = now();
        break;
      }
      if (!changed || run.state === "waiting_confirmation") break;
    }
    await db.runs.put(run);
    return run;
  }
  const service = {
    source: "mock",
    capabilities:async()=>({source:'demo',ads_connection:{name:'演示广告报表接口',configured:true},models:copy(MODEL_OPTIONS)}),
    syncReports:async()=>({source:'demo',campaigns:CAMPAIGNS.length,rows:seedReports().length}),
    dispose() {
      closed = true;
      urls.forEach((url) => URL.revokeObjectURL(url));
      urls.clear();
      db.close();
    },
    mediaURL,
    snapshot: () =>
      read(async () => ({
        source: "demo", storage: "browser",
        assets: await db.assets.toArray(),
        categories: (await db.categories.toArray()).map((c) => c.name),
        templates: await db.templates.toArray(),
        workflows: (await db.workflows.toArray()).sort((a, b) => {
          const rank = (id) => {
            const i = SEED_WORKFLOWS.findIndex((w) => w.id === id);
            return i < 0 ? 100 : i;
          };
          return rank(a.id) - rank(b.id);
        }),
        products: copy(DEMO_PRODUCTS),
        plugins: copy(PLUGIN_CANDIDATES),
        models: copy(MODEL_OPTIONS),
      })),
    definitionVersions: (kind, reference) =>
      read(async () => {
        const current =
          await db[kind === "template" ? "templates" : "workflows"].get(
            reference,
          );
        const list = await db.definitions
          .where("reference")
          .equals(reference)
          .toArray();
        if (current && !list.some((v) => v.version === current.version))
          list.push({
            kind,
            reference,
            version: current.version,
            snapshot: current,
          });
        return list.sort((a, b) => b.version - a.version);
      }),
    async uploadAssets(files, fields) {
      const list = [...files];
      if (!list.length || list.length > 12)
        throw new Error("每次上传 1–12 个文件。");
      const name = requireText(fields.category, "素材分类", 40);
      const accepted = {
        "image/png": "image",
        "image/jpeg": "image",
        "image/webp": "image",
        "image/gif": "image",
        "video/mp4": "video",
        "video/webm": "video",
        "audio/mpeg": "audio",
        "audio/wav": "audio",
        "audio/ogg": "audio",
      };
      const assets = [];
      for (const file of list) {
        if (!accepted[file.type] || !file.size || file.size > 25 * 1024 * 1024)
          throw new Error(
            `${file.name}格式不支持或超过 25 MB。支持 PNG/JPG/WebP/GIF/MP4/WebM/MP3/WAV/OGG。`,
          );
        if (accepted[file.type] === "image") {
          try {
            const bitmap = await createImageBitmap(file);
            bitmap.close();
          } catch {
            throw new Error(`${file.name}无法解码为有效图片，请检查文件。`);
          }
        }
        const data = await file.arrayBuffer();
        const hash = [
          ...new Uint8Array(await crypto.subtle.digest("SHA-256", data)),
        ]
          .map((x) => x.toString(16).padStart(2, "0"))
          .join("");
        assets.push({
          id: identifier("asset"),
          name: file.name.slice(0, 120),
          type: accepted[file.type],
          category: name,
          tags: [],
          product_id: fields.product_id || "",
          product_name: fields.product_name || "",
          source: "upload",
          source_label: "个人上传 · 仅保存在本机浏览器",
          rights: requireText(fields.rights, "使用权限说明", 500),
          status: "ready",
          archived: false,
          favorite: false,
          size: file.size,
          hash,
          blob: new Blob([data], { type: file.type }),
          version: 1,
          created_at: now(),
        });
      }
      return mutate(async () => {
        const existing = await db.assets.toArray();
        const total =
          existing.reduce((n, a) => n + (a.size || 0), 0) +
          assets.reduce((n, a) => n + a.size, 0);
        if (total > 200 * 1024 * 1024)
          throw new Error("本机素材容量上限为 200 MB，请清理后重试。");
        if (
          assets.some(
            (a, i) =>
              existing.some((x) => x.hash === a.hash && !x.archived) ||
              assets.slice(0, i).some((x) => x.hash === a.hash),
          )
        )
          throw new Error("存在相同内容的素材，请去掉重复文件后上传。");
        await db.categories.put({ name });
        await db.assets.bulkAdd(assets);
        return assets;
      });
    },
    updateAsset: (id, input) =>
      mutate(async () => {
        const old = await db.assets.get(id);
        if (!old) throw new Error("素材不存在。");
        const name = requireText(input.name ?? old.name, "素材名称");
        const category = requireText(
          input.category ?? old.category,
          "分类",
          40,
        );
        await db.categories.put({ name: category });
        await db.assets.put({
          ...old,
          name,
          category,
          tags: Array.isArray(input.tags)
            ? input.tags.slice(0, 12).map((x) => requireText(x, "标签", 30))
            : old.tags,
          rights: input.rights ?? old.rights,
          product_id: input.product_id ?? old.product_id,
          product_name: input.product_name ?? old.product_name,
          favorite: input.favorite ?? old.favorite,
          version: old.version + 1,
        });
      }),
    archiveAsset: (id, archived = true) =>
      mutate(async () => {
        const asset = await db.assets.get(id);
        if (!asset) throw new Error("素材不存在。");
        const referenced = (await db.runs.toArray()).some(
          (r) =>
            ["queued", "running", "waiting_confirmation"].includes(r.state) &&
            (r.input.asset_ids || []).includes(id),
        );
        if (archived && referenced)
          throw new Error("此素材被进行中的任务引用，完成或取消任务后再归档。");
        await db.assets.update(id, { archived });
      }),
    addCategory: (name) =>
      mutate(async () => {
        name = requireText(name, "分类名称", 40);
        if (await db.categories.get(name)) throw new Error("此分类已经存在。");
        await db.categories.add({ name });
      }),
    deleteAsset: (id) =>
      mutate(async () => {
        const asset = await db.assets.get(id);
        if (!asset?.archived) throw new Error("请先归档素材，再确认彻底删除。");
        if (asset.product_id)
          throw new Error("素材仍关联商品，请先取消商品关联。");
        const history = await db.runs.toArray(),
          campaigns = await db.campaigns.toArray();
        if (
          history.some(
            (r) =>
              (r.result_asset_ids || []).includes(id) ||
              (r.input.asset_ids || []).includes(id),
          ) ||
          campaigns.some((c) => c.asset_id === id)
        )
          throw new Error(
            "素材被任务或演示计划引用，保留归档以保证历史可追溯。",
          );
        await db.assets.delete(id);
        if (urls.has(id)) {
          URL.revokeObjectURL(urls.get(id));
          urls.delete(id);
        }
        return true;
      }),
    removeCategory: (name) =>
      mutate(async () => {
        if ((await db.assets.where("category").equals(name).count()) > 0)
          throw new Error("分类内还有素材，请先移动素材。");
        await db.categories.delete(name);
      }),
    searchExternal: (query) =>
      read(async () => ({
        source: "demo",
        items: SEED_ASSETS.filter(
          (a) => !query || `${a.name} 商品 背景`.includes(query),
        ).map((a) => ({ ...copy(a), external_id: a.id })),
        notice: "当前仅搜索本项目公开示例；网络素材服务尚未配置。",
      })),
    importExternal: (asset) =>
      mutate(async () => {
        const seed = SEED_ASSETS.find((a) => a.id === asset.external_id);
        if (!seed) throw new Error("外部候选不存在。");
        const result = {
          ...copy(seed),
          id: identifier("asset"),
          name: seed.name + " · 收藏副本",
          category: "背景与声音",
          product_id: "",
          product_name: "",
          created_at: now(),
          version: 1,
        };
        await db.assets.add(result);
        return result;
      }),
    saveTemplate: (input, { duplicate = false } = {}) =>
      mutate(async () => {
        const name = requireText(input.name, "模板名称", 80),
          body = requireText(input.body, "提示词", 5000);
        const unsupported = [...body.matchAll(/\{\{\s*([^}]+)\s*\}\}/g)]
          .map((x) => x[1])
          .filter(
            (x) =>
              ![
                "product",
                "facts",
                "style",
                "background",
                "motion",
                "duration",
                "ratio",
              ].includes(x),
          );
        if (!["image", "video", "promo", "slideshow"].includes(input.mode))
          throw new Error("模板适用功能无效。");
        if (unsupported.length)
          throw new Error(`不支持的变量：${unsupported.join("、")}。`);
        const old =
          !duplicate && input.id ? await db.templates.get(input.id) : null;
        if (old && input.version !== old.version)
          throw new Error("模板已被其他页面修改，请刷新后重试。");
        const row = {
          ...input,
          id: old?.id || identifier("template"),
          name,
          body,
          version: (old?.version || 0) + 1,
          archived: false,
          updated_at: now(),
        };
        if (old)
          await db.definitions.put({
            id: `template:${old.id}:${old.version}`,
            kind: "template",
            reference: old.id,
            version: old.version,
            snapshot: old,
          });
        await db.definitions.put({
          id: `template:${row.id}:${row.version}`,
          kind: "template",
          reference: row.id,
          version: row.version,
          snapshot: row,
        });
        await db.templates.put(row);
        return row;
      }),
    archiveTemplate: (id, archived = true) =>
      mutate(() => db.templates.update(id, { archived })),
    saveWorkflow: (input, { duplicate = false, publish = false } = {}) =>
      mutate(async () => {
        const old =
          !duplicate && input.id ? await db.workflows.get(input.id) : null;
        if (old && input.version !== old.version)
          throw new Error("工作流已变化，请刷新后重试。");
        if (old?.builtin) throw new Error("请复制内置工作流后修改。");
        const issues = validateWorkflow(input);
        if (publish && issues.length) throw new Error(issues.join(" "));
        const row = {
          ...copy(input),
          id: old?.id || identifier("flow"),
          name: requireText(input.name, "工作流名称", 80),
          builtin: false,
          version: (old?.version || 0) + 1,
          status: publish ? "published" : "draft",
          archived: false,
          updated_at: now(),
          schema_version: CONTRACT_VERSION,
        };
        if (old)
          await db.definitions.put({
            id: `workflow:${old.id}:${old.version}`,
            kind: "workflow",
            reference: old.id,
            version: old.version,
            snapshot: old,
          });
        await db.definitions.put({
          id: `workflow:${row.id}:${row.version}`,
          kind: "workflow",
          reference: row.id,
          version: row.version,
          snapshot: row,
        });
        await db.workflows.put(row);
        return row;
      }),
    deleteWorkflow: (id) => mutate(async () => {
      const row=await db.workflows.get(id);
      if(!row)throw new Error("工作流不存在。");
      if(row.builtin)throw new Error("系统默认流程不能删除，请创建自己的副本。");
      await db.workflows.delete(id);
      return {id,deleted:true};
    }),
    archiveWorkflow: (id) =>
      mutate(async () => {
        const old = await db.workflows.get(id);
        // 原逻辑引用了不存在的 input，导致归档必然抛错：
        // if (old && input.version !== old.version) throw new Error("工作流已变化，请刷新后重试。");
        if (!old) throw new Error("工作流不存在。");
        if (old?.builtin) throw new Error("内置流程保留，请归档自己的流程。");
        await db.workflows.update(id, { archived: true });
      }),
    startRun: (workflowId, input) =>
      mutate(async () => {
        const workflow = await db.workflows.get(workflowId);
        if (
          input.expected_workflow_version &&
          workflow?.version !== input.expected_workflow_version
        )
          throw new Error("工作流版本已变化，请刷新后重新确认。");
        if (input.provider && input.provider !== "demo")
          throw new Error(
            "此模型尚未配置。请使用本机示例生成器，或在后端接通模型后再提交。",
          );
        if (!workflow || workflow.archived || workflow.status !== "published")
          throw new Error("请选择已发布工作流。");
        const issues = validateWorkflow(workflow);
        if (issues.length) throw new Error(issues.join(" "));
        validateRunInput(input, workflow);
        const assets = await db.assets.toArray();
        for (const id of input.asset_ids || []) {
          const a = assets.find((a) => a.id === id);
          if (!a || a.archived || a.status !== "ready" || a.type !== "image")
            throw new Error("参考素材不可用，请重新选择图片。");
        }
        const templates = await db.templates.toArray();
        for (const [id, version] of Object.entries(
          input.expected_template_versions || {},
        )) {
          if (templates.find((t) => t.id === id)?.version !== version)
            throw new Error("提示词模板版本已变化，请刷新后重新确认。");
        }
        if (workflow.nodes.some((n) => n.data.kind === "prompt")) {
          const chosen = templates.find(
            (t) => t.id === input.template_id && !t.archived,
          );
          if (!chosen) throw new Error("模板不可用。");
          compilePrompt(chosen, input);
          for (const n of workflow.nodes.filter(
            (n) => n.data.kind === "prompt" && n.data.config?.template_id,
          )) {
            const t = templates.find(
              (t) => t.id === n.data.config.template_id && !t.archived,
            );
            if (!t) throw new Error("节点引用的模板已归档或不存在。");
            compilePrompt(t, input);
          }
        }
        const inputKey = input.client_request_id;
        if (inputKey) {
          const existing = (await db.runs.toArray()).find(
            (r) => r.client_request_id === inputKey,
          );
          if (existing) return existing;
        }
        if (
          (await db.runs.toArray()).filter((r) =>
            ACTIVE_RUN_STATES.includes(r.state),
          ).length >= 4
        )
          throw new Error("最多同时处理 4 个演示任务，请稍后提交。");
        const run = {
          id: identifier("run"),
          client_request_id: inputKey || identifier("request"),
          name: workflow.name,
          domain: workflow.domain,
          workflow: copy(workflow),
          templates: copy(templates),
          input: copy(input),
          ad_rows:
            workflow.domain === "ads"
              ? (await db.reports.toArray()).filter(
                  (r) =>
                    (!input.campaign_id ||
                      r.campaign_id === input.campaign_id) &&
                    (!input.campaign_ids?.length ||
                      input.campaign_ids.includes(r.campaign_id)) &&
                    (!input.start || r.date >= input.start) &&
                    (!input.end || r.date <= input.end),
                )
              : [],
          state: "queued",
          created_at: now(),
          result_asset_ids: [],
          review_confirmed: false,
          steps: workflow.nodes.map((n) => ({
            id: n.id,
            kind: n.data.kind,
            label: n.data.label,
            state: "pending",
          })),
          actual_cost_cents: 0,
          estimated_cost_cents: 0,
        };
        await db.runs.add(run);
        return run;
      }),
    listRuns: () =>
      mutate(async () => {
        const list = await db.runs.toArray();
        for (const r of list) await advance(r);
        return list.sort((a, b) => b.created_at.localeCompare(a.created_at));
      }),
    approveRun: (id) =>
      mutate(async () => {
        const run = await db.runs.get(id);
        if (run?.state !== "waiting_confirmation")
          throw new Error("任务当前不等待确认。");
        run.review_confirmed = true;
        run.resumed_at = Date.now();
        run.steps
          .filter((s) => s.state === "waiting_confirmation")
          .forEach((s) => {
            s.state = "completed";
            s.confirmed = true;
            s.finish_at = Date.now();
          });
        run.state = "running";
        await db.runs.put(run);
        return run;
      }),
    cancelRun: (id) =>
      mutate(async () => {
        const run = await db.runs.get(id);
        if (!run || ["completed", "failed", "cancelled"].includes(run.state))
          throw new Error("此任务不能取消。");
        run.state = "cancelled";
        run.steps
          .filter((s) => !["completed", "skipped"].includes(s.state))
          .forEach((s) => {
            s.state = "cancelled";
          });
        await db.runs.put(run);
      }),
    getAds: (options) =>
      read(async () => {
        const reports = await db.reports.toArray();
        const rows = reports.filter(
          (r) =>
            (!options?.start || r.date >= options.start) &&
            (!options?.end || r.date <= options.end),
        );
        return {
          source: "demo",
          campaigns: await db.campaigns.toArray(),
          rows,
          dates: [...new Set(reports.map((r) => r.date))].sort(),
          proposals: (await db.proposals.toArray()).sort((a, b) =>
            b.created_at.localeCompare(a.created_at),
          ),
          ...diagnoseAds(rows),
        };
      }),
    previewProposal: (id, budget) =>
      mutate(async () => {
        const campaign = await db.campaigns.get(id);
        if (!campaign) throw new Error("计划不存在。");
        const amount = cents(budget);
        if (amount < 10000 || amount > 1000000)
          throw new Error("演示预算需要在 100–10,000 元之间。");
        if (
          Math.abs(amount - campaign.budget_cents) / campaign.budget_cents >
          0.3
        )
          throw new Error("演示规则限制单次预算变化不超过 30%。");
        const row = {
          id: identifier("proposal"),
          campaign_id: id,
          campaign_name: campaign.name,
          old_budget_cents: campaign.budget_cents,
          new_budget_cents: amount,
          expected_version: campaign.version,
          state: "pending",
          created_at: now(),
          expires_at: Date.now() + 10 * 60 * 1000,
        };
        await db.proposals.add(row);
        return row;
      }),
    confirmProposal: (id) =>
      mutate(async () => {
        const proposal = await db.proposals.get(id);
        if (proposal?.state !== "pending" || proposal.expires_at < Date.now())
          throw new Error("方案已处理或过期，请重新预演。");
        const campaign = await db.campaigns.get(proposal.campaign_id);
        if (campaign.version !== proposal.expected_version)
          throw new Error("计划已变化，请重新预演。");
        await db.campaigns.update(campaign.id, {
          budget_cents: proposal.new_budget_cents,
          version: campaign.version + 1,
        });
        await db.proposals.update(id, {
          state: "simulated",
          confirmed_at: now(),
        });
        return { source: "mock", executed_on_platform: false };
      }),
  };
  return service;
}
