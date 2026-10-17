import {presentationState} from "../../state/presentation-mode.js";
import { appState } from "../../state/app.js";
import { createMockOverviewService } from "./mock-service.js";
import { createApiOverviewService } from "./api-service.js";
// 原默认模拟来源：export const OVERVIEW_SOURCE=import.meta.env?.VITE_OVERVIEW_SOURCE||'mock';
export const OVERVIEW_SOURCE = import.meta.env?.VITE_OVERVIEW_SOURCE || "api";
/** Select once, explicitly. An HTTP rejection is never retried through mock data. */
export function createOverviewService({
  source = OVERVIEW_SOURCE,
  ...options
} = {}) {
  if (source === "mock") return createMockOverviewService(options);
  if (source === "api") return createApiOverviewService(options);
  throw new Error(`未知经营总览数据源：${source}`);
}
let activeEpoch, activeService;
/** Share demonstration mutations within one verified browser identity; reset on auth changes. */
// 原签名：export function getSessionOverviewService(epoch) {
export function getSessionOverviewService(epoch, options = {}) {
  if (activeEpoch !== epoch || !activeService) {
    activeEpoch = epoch;
    activeService = createOverviewService({
      ...options,
      showcase:presentationState.enabled,
      source:
        options.source ||
        (presentationState.enabled || appState.signedInUserId === "mock-local-experience"
          ? "mock"
          : OVERVIEW_SOURCE),
    });
  }
  return activeService;
}
