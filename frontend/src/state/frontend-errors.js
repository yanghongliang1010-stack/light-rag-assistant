/** 页面运行异常只记录类型/编号，不记录用户输入、堆栈或凭据。 */
import { reactive } from "vue";
export const frontendFault = reactive({ active: false, id: "", kind: "" });
export function captureFrontendFault(kind = "runtime") {
  frontendFault.active = true;
  frontendFault.id = `页面-${Date.now().toString(36)}`;
  frontendFault.kind = kind;
}
export function clearFrontendFault() {
  frontendFault.active = false;
  frontendFault.id = "";
  frontendFault.kind = "";
}
export function installFrontendErrors(app) {
  app.config.errorHandler = () => captureFrontendFault("vue");
  window.addEventListener("error", (event) => {
    if (event.target === window) captureFrontendFault("runtime");
  });
  window.addEventListener("unhandledrejection", (event) => {
    if (event.reason?.name === "AbortError") return;
    captureFrontendFault("promise");
    event.preventDefault();
  });
}
