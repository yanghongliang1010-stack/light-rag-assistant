/** 显式数据源选择；登录代次变化关闭连接并释放媒体 URL。 */
import {presentationState} from "../../state/presentation-mode.js";
import { appState } from "../../state/app.js";
// 原静态导入会让未使用创作功能的页面也加载 Dexie。
// import {createMockCreativeService} from './mock-service.js';
import { createApiCreativeService } from "./api-service.js";
// 原默认浏览器模拟服务：export const CREATIVE_SOURCE = import.meta.env.VITE_CREATIVE_SOURCE || "mock";
export const CREATIVE_SOURCE = import.meta.env.VITE_CREATIVE_SOURCE || "api";
let service, epoch, pending;
export async function getCreativeService() {
  if (!appState.signedInUserId) throw new Error("请登录后使用创作工作台。");
  if (epoch === appState.authEpoch && service) return service;
  if (epoch === appState.authEpoch && pending) return pending;
  service?.dispose();
  service = null;
  epoch = appState.authEpoch;
  const owner = appState.signedInUserId,
    ownedEpoch = epoch;
  const check = () => {
    if (appState.authEpoch !== ownedEpoch || appState.signedInUserId !== owner)
      throw new Error("登录状态已变化，请重新进入。");
  };
  pending = (async () => {
    // 显式“公开演示体验”继续使用原本的本机服务；不是 HTTP 报错回退。
    if (CREATIVE_SOURCE === "api" && owner !== "mock-local-experience" && !presentationState.enabled) {
      check();
      return (service = createApiCreativeService());
    }
    if (CREATIVE_SOURCE !== "mock" && owner !== "mock-local-experience" && !presentationState.enabled) throw new Error("创作数据源配置无效。");
    const digest = await crypto.subtle.digest(
      "SHA-256",
      new TextEncoder().encode(owner),
    );
    const key = [...new Uint8Array(digest)]
      .slice(0, 12)
      .map((v) => v.toString(16).padStart(2, "0"))
      .join("");
    const { createMockCreativeService } = await import("./mock-service.js");
    check();
    return (service = createMockCreativeService({
      owner,
      assertActive: check,
      dbName: presentationState.enabled ? `qa-core-showcase-creative-v1-${key}` : `qa-core-creative-v1-${key}`,
      showcase:presentationState.enabled,
    }));
  })();
  try {
    return await pending;
  } finally {
    if (epoch === ownedEpoch) pending = null;
  }
}
export function disposeCreativeService() {
  service?.dispose();
  service = null;
  pending = null;
  epoch = undefined;
}
