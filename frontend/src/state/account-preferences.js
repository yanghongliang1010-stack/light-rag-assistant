/** Theme preferences contain only a visual choice, never account or business data. */
import { reactive } from "vue";
const KEY = "qa-core-spatial-theme-v1";
const VALID = ["light", "dark", "system"];
let media;
function storedTheme() {
  try { const value = localStorage.getItem(KEY); return VALID.includes(value) ? value : null; } catch { return null; }
}
export const themeState = reactive({ preference: storedTheme() || "dark", resolved: "dark" });
function resolveTheme() {
  themeState.resolved = themeState.preference === "system" ? (media?.matches ? "dark" : "light") : themeState.preference;
  if (typeof document !== "undefined") document.documentElement.dataset.theme = themeState.resolved;
}
export function applyThemePreference(theme = "system", { persist = false } = {}) {
  themeState.preference = VALID.includes(theme) ? theme : "light";
  resolveTheme();
  if (persist) { try { localStorage.setItem(KEY, themeState.preference); } catch {} }
  return themeState.preference;
}
export function restoreThemePreference(serverTheme = "system") {
  return applyThemePreference(storedTheme() || (serverTheme==='system'?'dark':serverTheme));
}
export function initializeThemePreference() {
  media = window.matchMedia("(prefers-color-scheme: dark)");
  media.addEventListener("change", resolveTheme);
  resolveTheme();
}
export function disposeThemePreference() { media?.removeEventListener("change", resolveTheme); }
export function applyInterfaceLanguage(language = "system") {
  if (typeof document === "undefined") return;
  document.documentElement.lang = language === "en-US" ? "en-US" : "zh-CN";
}
