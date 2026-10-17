/**
 * QA Core 模块说明：frontend/src/main.js
 * 模块职责：承载运营控制台的应用装配、状态或样式逻辑。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
import { createApp } from "vue";

import App from "./App.vue";
import { initializeThemePreference } from "./state/account-preferences.js";
import "./styles/tokens.css";
import "./styles/base.css";
import '@fontsource/roboto/latin-400.css';
import '@fontsource/roboto/latin-500.css';
import '@fontsource/roboto/latin-700.css';
import './styles/ecommerce.css';
import './styles/creative.css';
// 原经营布局保留为历史基线；当前共享工作台样式在下方装配。
import './styles/atelier.css';
// C方案工作台限定样式，登录／注册不继承。
import './styles/workbench-c.css';
import { explainDirective } from './components/ui/explain.js';
import { installFrontendErrors } from './state/frontend-errors.js';
import { installLedFeedback } from './state/led-feedback.js';
import {initializeCustomization} from './state/style-customization.js';

initializeThemePreference();
// 原入口仅挂载应用，未安装页面运行异常兜底。
// createApp(App).mount("#app");
const app = createApp(App);
app.directive('explain', explainDirective);
installFrontendErrors(app);
// 原仅聊天输入具备LED反馈；全局装配只管理装饰层。
const disposeLedFeedback=installLedFeedback();
app.onUnmount(disposeLedFeedback);
app.mount("#app");
app.onUnmount(initializeCustomization());
