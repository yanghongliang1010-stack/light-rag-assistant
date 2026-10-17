<!--
  QA Core 模块说明：frontend/src/components/CommandPalette.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 命令面板（⌘K）：快速跳转视图与常用动作，键盘可达。 */
import { computed, nextTick, ref, watch } from "vue";

import { appState, isSignedIn, setView, openStudioSection } from "../state/app.js";
import { WORKSPACE_NAVIGATION } from "../state/labels.js";
import { navigationForRole } from "../state/account-access.js";
import AppDialog from "./ui/AppDialog.vue";
import AppIcon from "./ui/AppIcon.vue";

const emit = defineEmits(["action"]);

const query = ref("");
const cursor = ref(0);
const input = ref(null);

const commands = computed(() => {
  const items = navigationForRole(WORKSPACE_NAVIGATION, appState.accountRole).flatMap((section) =>
    section.items.map((item) => ({
      id: item.section ? `studio:${item.section}` : `view:${item.view}`,
      group: section.label || "导航",
      label: item.label,
      hint: item.hint,
      icon: item.icon,
      run: () => item.section ? openStudioSection(item.section) : setView(item.view),
    })),
  );
  if(!items.some(item=>item.id==='view:profile'))items.push(
    {
      id: "view:profile",
      group: "账号",
      label: "个人中心",
      hint: "查看账号资料、偏好与安全会话",
      icon: "user",
      run: () => setView("profile"),
    });
  if (!isSignedIn.value) return items;
  items.push(
    {
      id: "action:refresh",
      group: "动作",
      label: "刷新当前视图",
      hint: "重新读取当前页面的数据",
      icon: "refresh",
      run: () => emit("action", "refresh"),
    },
    {
      id: "action:new-session",
      group: "动作",
      label: "新建问答会话",
      hint: "开始独立对话，保留现有记录",
      icon: "plus",
      run: () => emit("action", "new-session"),
    },
    {
      id: "action:copy-report",
      group: "动作",
      label: "复制诊断信息",
      hint: "复制当前视图、数据模式与服务状态",
      icon: "copy",
      run: () => emit("action", "copy-report"),
    },
  );
  return items;
});

const filtered = computed(() => {
  const keyword = query.value.trim().toLowerCase();
  if (!keyword) return commands.value;
  return commands.value.filter(
    (command) =>
      command.label.toLowerCase().includes(keyword) || command.hint.toLowerCase().includes(keyword),
  );
});

watch(
  () => appState.paletteOpen,
  async (open) => {
    if (!open) return;
    query.value = "";
    cursor.value = 0;
    await nextTick();
    input.value?.focus();
  },
);

watch(filtered, () => { cursor.value = 0; });
watch(cursor, async () => {
  await nextTick();
  document.getElementById(`command-${cursor.value}`)?.scrollIntoView({ block: "nearest" });
});

function runCommand(command) {
  if (!command) return;
  appState.paletteOpen = false;
  command.run();

}

function onKeydown(event) {
  if (event.isComposing || event.keyCode === 229) return;
  if (event.key === "ArrowDown") {
    event.preventDefault();
    cursor.value = (cursor.value + 1) % Math.max(filtered.value.length, 1);
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    cursor.value = (cursor.value - 1 + filtered.value.length) % Math.max(filtered.value.length, 1);
  } else if (event.key === "Enter") {
    event.preventDefault();
    runCommand(filtered.value[cursor.value]);
  }
}

</script>

<template>
  <AppDialog
    :open="appState.paletteOpen"
    title="快速操作"
    width="520px"
    @close="appState.paletteOpen = false"
  >
    <div class="palette">
      <div class="palette__search">
        <AppIcon name="search" :size="15" />
        <input
          ref="input"
          v-model="query"
          type="search"
          aria-label="搜索页面或操作"
          aria-controls="workspace-commands"
          :aria-activedescendant="filtered.length ? `command-${cursor}` : undefined"
          role="combobox"
          aria-expanded="true"
          placeholder="搜索页面或操作"
          autocomplete="off"
          @keydown="onKeydown"
        />
      </div>
      <ul v-if="filtered.length" id="workspace-commands" class="palette__list" role="listbox">
        <li v-for="(command, index) in filtered" :key="command.id">
          <button
            class="palette__item"
            :id="`command-${index}`"
            role="option"
            :aria-selected="index === cursor"
            :class="{ 'is-current': index === cursor }"
            type="button"
            @mouseenter="cursor = index"
            @click="runCommand(command)"
          >
            <AppIcon :name="command.icon" :size="15" />
            <span class="palette__label">{{ command.label }}</span>
            <span class="palette__hint">{{ command.hint }}</span>
            <span class="palette__group">{{ command.group }}</span>
          </button>
        </li>
      </ul>
      <p v-else class="helper-text">未找到匹配的页面或操作。</p>
    </div>
  </AppDialog>
</template>

<style scoped>
.palette {
  display: grid;
  gap: var(--space-3);
}

.palette__search {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: 0 var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface-warm);
  color: var(--ink-muted);
}

.palette__search input {
  flex: 1 1 auto;
  min-height: 38px;
  border: 0;
  background: transparent;
  color: var(--ink);
  outline: none;
}

.palette__list {
  display: grid;
  gap: 2px;
  max-height: 52vh;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.palette__item {
  display: grid;
  grid-template-columns: 18px minmax(0, auto) minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-3);
  width: 100%;
  padding: var(--space-2) var(--space-3);
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  color: var(--ink-soft);
  text-align: left;
}

/* 当前项与侧栏同一枚书签语言，保持"当前在哪"的一致性。 */
.palette__item.is-current {
  border-color: var(--seal-line);
  background: var(--seal-wash);
  box-shadow: inset 3px 0 0 var(--seal);
  color: var(--seal-deep);
}

.palette__label {
  font-weight: 600;
  white-space: nowrap;
}

.palette__hint {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--ink-muted);
  font-size: var(--text-sm);
}

.palette__group {
  color: var(--ink-faint);
  font-size: var(--text-xs);
}
</style>
