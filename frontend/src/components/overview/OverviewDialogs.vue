<script setup>
import { computed, reactive, ref, watch } from "vue";
import AppDialog from "../ui/AppDialog.vue";
import AppButton from "../ui/AppButton.vue";
import DashboardIcon from "../ui/DashboardIcon.vue";
import {
  ORDER_STATUSES,
  validateOrder,
  validateBudget,
  formatMoney,
  editableOrderFields,
} from "../../services/overview/contract.js";
const props = defineProps({
  source: { type: String, default: "demo" },
  kind: { type: String, default: "" },
  order: { type: Object, default: null },
  budget: { type: Object, default: null },
  insight: { type: Object, default: null },
  busy: Boolean,
  error: { type: String, default: "" },
});
const emit = defineEmits([
  "close",
  "edit",
  "saveOrder",
  "saveBudget",
  "followUp",
]);
const form = reactive({
  product: "",
  customer: "",
  channel: "官网商城",
  amount: "",
  quantity: 1,
  status: "paid",
});
const errors = ref({});
const planned = ref("");
const budgetError = ref("");
watch(
  () => [props.kind, props.order],
  () => {
    errors.value = {};
    budgetError.value = "";
    if (props.kind === "edit") Object.assign(form, props.order);
    if (props.kind === "create")
      Object.assign(form, {
        product: "",
        customer: "",
        channel: "官网商城",
        amount: "",
        quantity: 1,
        status: "paid",
      });
    planned.value = props.budget?.planned || "";
  },
  { immediate: true },
);
const title = computed(
  () =>
    ({
      detail: "订单详情",
      edit: "编辑演示订单",
      create: "新增演示订单",
      budget: "调整月度预算",
      insight: "AI 经营分析",
    })[props.kind] || "",
);
function submitOrder() {
  errors.value = validateOrder(form);
  if (Object.keys(errors.value).length) return;
  emit("saveOrder", {
    ...editableOrderFields(form),
    amount: Number(form.amount),
    quantity: Number(form.quantity),
  });
}
function submitBudget() {
  budgetError.value = validateBudget(planned.value, props.budget.spent);
  if (budgetError.value) return;
  emit("saveBudget", { planned: Number(planned.value) });
}
</script>
<!-- 原模板已按要求注释保留；新模板支持服务端来源与缺失值。
<template>
  <AppDialog :open="Boolean(kind)" :title="title" width="560px" @close="emit('close')">
    <div class="overview-dialog-content"><span class="dashboard-source">演示数据</span><p v-if="error" class="overview-error" role="alert">{{error}}</p>
      <template v-if="kind==='detail'&&order"><p class="overview-order-id">{{order.id}}</p><dl class="overview-detail-grid"><div><dt>商品</dt><dd>{{order.product}}</dd></div><div><dt>演示客户</dt><dd>{{order.customer}}</dd></div><div><dt>渠道</dt><dd>{{order.channel}}</dd></div><div><dt>数量</dt><dd>{{order.quantity}}</dd></div><div><dt>订单金额</dt><dd>{{formatMoney(order.amount)}}</dd></div><div><dt>付款状态</dt><dd>{{ORDER_STATUSES.find(s=>s.value===order.status)?.label}}</dd></div></dl><p class="overview-muted">{{order.note}}</p><div class="overview-dialog-actions"><AppButton variant="outline" @click="emit('close')">关闭</AppButton><AppButton variant="primary" @click="emit('edit')">编辑演示订单</AppButton></div></template>
      <form v-if="kind==='edit'||kind==='create'" class="overview-form" novalidate @submit.prevent="submitOrder"><div class="overview-form__grid"><label v-for="field in [{key:'product',label:'商品名称',type:'text'},{key:'customer',label:'演示客户',type:'text'},{key:'channel',label:'订单渠道',type:'text'},{key:'amount',label:'金额（元）',type:'number'},{key:'quantity',label:'数量',type:'number'}]" :key="field.key"><span>{{field.label}} <i>*</i></span><input v-model="form[field.key]" :type="field.type" :aria-label="field.label" :aria-invalid="Boolean(errors[field.key])" :disabled="busy" :step="field.key==='amount'?'0.01':'1'" required :maxlength="field.key==='product'?80:40" /><small v-if="errors[field.key]" class="overview-field-error">{{errors[field.key]}}</small></label><label><span>付款状态 <i>*</i></span><select v-model="form.status" aria-label="编辑付款状态" :disabled="busy"><option v-for="item in ORDER_STATUSES" :value="item.value" :key="item.value">{{item.label}}</option></select></label></div><p class="overview-muted">更改保存到当前演示会话，页面刷新后恢复初始示例。</p><div class="overview-dialog-actions"><AppButton variant="outline" :disabled="busy" @click="emit('close')">取消</AppButton><AppButton variant="primary" type="submit" :busy="busy">保存演示订单</AppButton></div></form>
      <form v-if="kind==='budget'&&budget" class="overview-form" novalidate @submit.prevent="submitBudget"><label><span>月度预算（元）</span><input v-model="planned" type="number" aria-label="月度预算（元）" :min="budget.spent" :disabled="busy" /><small v-if="budgetError" class="overview-field-error" role="alert">{{budgetError}}</small></label><p class="overview-muted">已使用 {{formatMoney(budget.spent)}}。保存后同步更新预算环形图。</p><div class="overview-dialog-actions"><AppButton variant="outline" :disabled="busy" @click="emit('close')">取消</AppButton><AppButton variant="primary" type="submit" :busy="busy">保存预算</AppButton></div></form>
      <template v-if="kind==='insight'"><p v-if="busy&&!insight" role="status" class="overview-inline-state">正在生成演示分析…</p><template v-if="insight"><div class="overview-insight-summary"><DashboardIcon name="spark" :size="26" /><p>{{insight.summary}}</p></div><article class="overview-insight" v-for="point in insight.points" :key="point.title"><h3>{{point.title}}</h3><p>{{point.detail}}</p></article><div class="overview-dialog-actions"><AppButton variant="outline" @click="emit('close')">关闭</AppButton><AppButton variant="primary" @click="emit('followUp')">查看待付款订单</AppButton></div></template></template>
    </div>
  </AppDialog>
</template>
-->
<template>
  <AppDialog
    :open="Boolean(kind)"
    :title="title"
    width="560px"
    @close="emit('close')"
  >
    <div class="overview-dialog-content">
      <span
        v-if="
          order?.source === 'demo' ||
          insight?.source === 'demo' ||
          (!order && !insight && source === 'demo')
        "
        class="dashboard-source"
        >演示数据</span
      >
      <p v-if="error" class="overview-error" role="alert">{{ error }}</p>
      <template v-if="kind === 'detail' && order"
        ><p class="overview-order-id">{{ order.id }}</p>
        <dl class="overview-detail-grid">
          <div>
            <dt>商品</dt>
            <dd>{{ order.product }}</dd>
          </div>
          <div>
            <dt>演示客户</dt>
            <dd>{{ order.customer }}</dd>
          </div>
          <div>
            <dt>渠道</dt>
            <dd>{{ order.channel }}</dd>
          </div>
          <div>
            <dt>数量</dt>
            <dd>{{ order.quantity }}</dd>
          </div>
          <div>
            <dt>订单金额</dt>
            <dd>{{ formatMoney(order.amount) }}</dd>
          </div>
          <div>
            <dt>付款状态</dt>
            <dd>
              {{ ORDER_STATUSES.find((s) => s.value === order.status)?.label }}
            </dd>
          </div>
        </dl>
        <p class="overview-muted">{{ order.note }}</p>
        <div class="overview-dialog-actions">
          <AppButton variant="outline" @click="emit('close')">关闭</AppButton
          ><AppButton
            v-if="order.editable !== false"
            variant="primary"
            @click="emit('edit')"
            >编辑演示订单</AppButton
          >
        </div></template
      >
      <form
        v-if="kind === 'edit' || kind === 'create'"
        class="overview-form"
        novalidate
        @submit.prevent="submitOrder"
      >
        <div class="overview-form__grid">
          <label
            v-for="field in [
              { key: 'product', label: '商品名称', type: 'text' },
              { key: 'customer', label: '演示客户', type: 'text' },
              { key: 'channel', label: '订单渠道', type: 'text' },
              { key: 'amount', label: '金额（元）', type: 'number' },
              { key: 'quantity', label: '数量', type: 'number' },
            ]"
            :key="field.key"
            ><span>{{ field.label }} <i>*</i></span
            ><input
              v-model="form[field.key]"
              :type="field.type"
              :aria-label="field.label"
              :aria-invalid="Boolean(errors[field.key])"
              :disabled="busy"
              :step="field.key === 'amount' ? '0.01' : '1'"
              required
              :maxlength="field.key === 'product' ? 80 : 40"
            /><small v-if="errors[field.key]" class="overview-field-error">{{
              errors[field.key]
            }}</small></label
          ><label
            ><span>付款状态 <i>*</i></span
            ><select
              v-model="form.status"
              aria-label="编辑付款状态"
              :disabled="busy"
            >
              <option
                v-for="item in ORDER_STATUSES"
                :value="item.value"
                :key="item.value"
              >
                {{ item.label }}
              </option>
            </select></label
          >
        </div>
        <p class="overview-muted">
          接口模式保存至服务端；公开体验保存至当前演示会话。
        </p>
        <div class="overview-dialog-actions">
          <AppButton variant="outline" :disabled="busy" @click="emit('close')"
            >取消</AppButton
          ><AppButton variant="primary" type="submit" :busy="busy"
            >保存演示订单</AppButton
          >
        </div>
      </form>
      <form
        v-if="kind === 'budget' && budget"
        class="overview-form"
        novalidate
        @submit.prevent="submitBudget"
      >
        <label
          ><span>月度预算（元）</span
          ><input
            v-model="planned"
            type="number"
            aria-label="月度预算（元）"
            :min="budget.spent"
            :disabled="busy"
          /><small
            v-if="budgetError"
            class="overview-field-error"
            role="alert"
            >{{ budgetError }}</small
          ></label
        >
        <p class="overview-muted">
          已使用 {{ formatMoney(budget.spent) }}。保存后同步更新预算环形图。
        </p>
        <div class="overview-dialog-actions">
          <AppButton variant="outline" :disabled="busy" @click="emit('close')"
            >取消</AppButton
          ><AppButton variant="primary" type="submit" :busy="busy"
            >保存预算</AppButton
          >
        </div>
      </form>
      <template v-if="kind === 'insight'"
        ><p v-if="busy && !insight" role="status" class="overview-inline-state">
          正在生成演示分析…
        </p>
        <template v-if="insight"
          ><div class="overview-insight-summary">
            <DashboardIcon name="spark" :size="26" />
            <p>{{ insight.summary }}</p>
          </div>
          <article
            class="overview-insight"
            v-for="point in insight.points"
            :key="point.title"
          >
            <h3>{{ point.title }}</h3>
            <p>{{ point.detail }}</p>
          </article>
          <div class="overview-dialog-actions">
            <AppButton variant="outline" @click="emit('close')">关闭</AppButton
            ><AppButton variant="primary" @click="emit('followUp')"
              >查看待付款订单</AppButton
            >
          </div></template
        ></template
      >
    </div>
  </AppDialog>
</template>
