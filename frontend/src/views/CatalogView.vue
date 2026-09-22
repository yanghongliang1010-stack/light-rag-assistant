<!--
  QA Core 模块说明：frontend/src/views/CatalogView.vue
  模块职责：承载运营控制台的独立业务页面与用户操作流程。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 商品与库存：按编号或名称检索当前目录，只读展示价格、库存与状态。 */
import { computed, onMounted, ref } from "vue";

import { api } from "../api/client.js";
import { isSignedIn, openLogin } from "../state/app.js";
import AppButton from "../components/ui/AppButton.vue";
import AppCard from "../components/ui/AppCard.vue";
import AppEmpty from "../components/ui/AppEmpty.vue";
import AppIcon from "../components/ui/AppIcon.vue";
import AppTag from "../components/ui/AppTag.vue";

const keyword = ref("");
const products = ref([]);
const loading = ref(false);
const error = ref("");
const loaded = ref(false);

const summary = computed(() => {
  if (!isSignedIn.value) return "登录后可查看商品目录。";
  if (error.value) return error.value;
  if (!loaded.value) return "输入关键词后回车，或直接查询全部商品。";
  if (!products.value.length) return keyword.value ? "没有找到匹配商品，请更换编号或名称。" : "当前目录为空。";
  return keyword.value
    ? `找到 ${products.value.length} 个匹配商品。`
    : `当前目录共 ${products.value.length} 个商品。`;
});

async function search() {
  if (!isSignedIn.value) {
    openLogin("请先登录管理员账号，再查看商品目录。");
    return;
  }
  loading.value = true;
  error.value = "";
  try {
    products.value = await api.products(keyword.value.trim());
    loaded.value = true;
  } catch (failure) {
    error.value = failure.message;
    products.value = [];
  } finally {
    loading.value = false;
  }
}

function stockTone(stock) {
  const value = Number(stock);
  if (!Number.isFinite(value)) return "neutral";
  if (value <= 0) return "brick";
  if (value < 10) return "amber";
  return "olive";
}

onMounted(() => {
  if (isSignedIn.value) search();
});

defineExpose({ search });
</script>

<template>
  <div class="view-root">
    <AppCard
      eyebrow="商品目录"
      title="查询已接入商品"
      description="按商品编号或名称搜索；结果展示当前目录中的价格、库存与状态，不会推断缺失字段。"
    >
      <template #actions>
        <form class="catalog__search" @submit.prevent="search">
          <AppIcon name="search" :size="15" />
          <input v-model="keyword" maxlength="100" placeholder="例如：DUMMY-1 或 保温杯" autocomplete="off" />
          <AppButton variant="primary" size="sm" type="submit" :busy="loading">查询</AppButton>
        </form>
      </template>

      <p class="helper-text catalog__summary" role="status">{{ summary }}</p>

      <div v-if="products.length" class="catalog__grid">
        <article v-for="product in products" :key="product.product_id" class="product">
          <header class="product__head">
            <span class="product__id">{{ product.product_id }}</span>
            <AppTag :tone="stockTone(product.stock)">库存 {{ product.stock }}</AppTag>
          </header>
          <h3 class="product__name">{{ product.name }}</h3>
          <dl class="product__facts">
            <div>
              <dt>价格</dt>
              <dd class="product__price">{{ Number(product.price).toFixed(2) }}</dd>
            </div>
            <div>
              <dt>状态</dt>
              <dd>{{ product.status }}</dd>
            </div>
          </dl>
        </article>
      </div>

      <AppEmpty
        v-else-if="!loading && loaded && !error"
        icon="catalog"
        title="没有可展示的商品"
        :description="keyword ? '换个编号或名称再试；目录只包含已接入来源的商品。' : '当前目录为空，请先通过数据导入发布商品主表。'"
      />
      <AppEmpty v-else-if="error" icon="alert" tone="error" title="商品目录暂时不可用" :description="error" />
    </AppCard>
  </div>
</template>

<style scoped>
.catalog__search {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: 0 var(--space-2) 0 var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface);
  color: var(--ink-muted);
}

.catalog__search input {
  min-width: 220px;
  min-height: 36px;
  border: 0;
  background: transparent;
  color: var(--ink);
  outline: none;
}

.catalog__summary {
  margin-bottom: var(--space-4);
}

.catalog__grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(232px, 1fr));
  gap: var(--space-4);
}

.product {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-warm);
}

.product__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}

.product__id {
  color: var(--ink-muted);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
}

.product__name {
  font-size: var(--text-md);
  font-weight: 600;
}

.product__facts {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--space-4);
  margin: 0;
  padding-top: var(--space-3);
  border-top: 1px solid var(--line-soft);
}

.product__facts dt {
  color: var(--ink-faint);
  font-size: var(--text-xs);
}

.product__facts dd {
  margin: 2px 0 0;
  color: var(--ink-soft);
  font-size: var(--text-sm);
}

.product__price {
  font-family: var(--font-serif);
  font-size: var(--text-lg);
  font-variant-numeric: tabular-nums;
  color: var(--ink) !important;
}
</style>
