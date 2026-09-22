/**
 * QA Core 模块说明：frontend/src/main.js
 * 模块职责：承载运营控制台的应用装配、状态或样式逻辑。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
import { createApp } from "vue";

import App from "./App.vue";
import "./styles/tokens.css";
import "./styles/base.css";

createApp(App).mount("#app");
