/** 同合同 HTTP 适配器。真实接口出错时直接抛出，不回退本机演示。 */
import { request } from "../../api/client.js";
export function createApiCreativeService({ transport = request } = {}) {
  const base = "/api/v1/creative";
  const send = (path, body, method = "POST") =>
    transport(base + path, { method, body });
  return {
    source: "api",
    dispose() {},
    mediaURL: (a) => a.preview_url || "",
    snapshot: () => transport(base + "/workspace"),
    capabilities: () => transport(base + "/capabilities"),
    importReports: (payload) => send("/ads/reports", payload),
    syncReports: () => send("/ads/sync", {}),
    definitionVersions: (kind, id) =>
      transport(
        `${base}/definitions/${encodeURIComponent(kind)}/${encodeURIComponent(id)}/versions`,
      ),
    uploadAssets: (files, fields) => {
      const form = new FormData();
      for (const file of files) form.append("files", file);
      for (const [key, value] of Object.entries(fields))
        form.append(key, value);
      return send("/assets", form);
    },
    updateAsset: (id, input) =>
      send(`/assets/${encodeURIComponent(id)}`, input, "PATCH"),
    deleteAsset: (id) =>
      send(`/assets/${encodeURIComponent(id)}`, undefined, "DELETE"),
    archiveAsset: (id, archived = true) =>
      send(`/assets/${encodeURIComponent(id)}/archive`, { archived }),
    addCategory: (name) => send("/asset-categories", { name }),
    removeCategory: (name) =>
      send(
        `/asset-categories/${encodeURIComponent(name)}`,
        undefined,
        "DELETE",
      ),
    searchExternal: (query) =>
      transport(
        base + "/assets/search/external?" + new URLSearchParams({ query }),
      ),
    importExternal: (asset) =>
      send("/assets/external", { external_id: asset.external_id }),
    saveTemplate: (input, options) =>
      send("/prompt-templates", { input, options }),
    archiveTemplate: (id, archived = true) =>
      send(`/prompt-templates/${encodeURIComponent(id)}/archive`, { archived }),
    saveWorkflow: (input, options) =>
      send("/workflow-definitions", { input, options }),
    deleteWorkflow: (id) => send(`/workflow-definitions/${encodeURIComponent(id)}`, undefined, "DELETE"),
    archiveWorkflow: (id) =>
      send(`/workflow-definitions/${encodeURIComponent(id)}/archive`, {
        archived: true,
      }),
    startRun: (workflow_id, input) =>
      send("/workflow-runs", { workflow_id, input }),
    listRuns: () => transport(base + "/workflow-runs"),
    approveRun: (id) =>
      send(`/workflow-runs/${encodeURIComponent(id)}/approve`, {}),
    cancelRun: (id) =>
      send(`/workflow-runs/${encodeURIComponent(id)}/cancel`, {}),
    getAds: (options) =>
      transport(base + "/ads?" + new URLSearchParams(options || {})),
    previewProposal: (campaign_id, budget) =>
      send("/ads/proposals", { campaign_id, budget }),
    confirmProposal: (id) =>
      send(`/ads/proposals/${encodeURIComponent(id)}/confirm`, {}),
  };
}
