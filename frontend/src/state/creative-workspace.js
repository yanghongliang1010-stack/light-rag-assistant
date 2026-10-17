/** 页面间只传递选择，不复制商品/素材或运行状态。 */
import { reactive } from "vue";
import { setView } from "./app.js";
export const creativeSelection = reactive({
  product: null,
  assetIds: [],
  workflowId: "",
  assetProductId: "",
  assetProductName: "",
  mode: "image",
  revision: 0,
});
export function openCreative(product = null, assetIds = [], mode = "image") {
  creativeSelection.product = product
    ? {
        id: product.product_key || product.product_id || product.id,
        name: product.name,
        facts:
          product.description ||
          product.facts ||
          "请补充并确认商品的外观、用途和卖点。",
      }
    : null;
  creativeSelection.assetIds = [...assetIds];
  creativeSelection.mode = mode;
  creativeSelection.workflowId = "";
  creativeSelection.revision++;
  setView("creative");
}
export function openWorkflow(id = "") {
  creativeSelection.workflowId = id;
  setView("creativeFlows");
}
export function openProductAssets(product) {
  creativeSelection.assetProductId =
    product.product_key || product.product_id || product.id;
  creativeSelection.assetProductName = product.name;
  setView("assets");
}
export function clearCreativeSelection() {
  creativeSelection.product = null;
  creativeSelection.assetIds = [];
  creativeSelection.workflowId = "";
  creativeSelection.assetProductId = "";
  creativeSelection.assetProductName = "";
  creativeSelection.revision++;
}
