<script>
import { computed, defineComponent, h, reactive } from "vue";
import { parseAnswerMarkdown } from "../../state/answer-markdown.js";

export default defineComponent({
  name: "AnswerContent",
  props: { content: { type: String, default: "" } },
  emits: ["copy-error"],
  setup(props, { emit }) {
    const copied = reactive(new Set());
    const nodes = computed(() => parseAnswerMarkdown(props.content));
    async function copyCode(text, key) {
      try { await navigator.clipboard.writeText(text); copied.add(key); }
      catch { emit("copy-error"); }
    }
    function renderNode(node, key) {
      if (!node.tag) return node.text;
      if (node.tag === "code-block") return h("div", { class: "answer-code", key }, [
        h("div", { class: "answer-code__head" }, [h("span", node.language || "代码"), h("button", {
          type: "button", "aria-label": copied.has(key) ? "代码已复制" : "复制代码", onClick: () => copyCode(node.text, key),
        }, copied.has(key) ? "已复制" : "复制")]),
        h("pre", { tabindex: 0 }, [h("code", node.text)]),
      ]);
      const children = node.children ? node.children.map((child, index) => renderNode(child, `${key}-${index}`)) : node.text;
      const element = h(node.tag, { ...node.attrs, key }, children);
      return node.tag === "table" ? h("div", { class: "answer-table", tabindex: 0, role: "region", "aria-label": "回答表格", key }, [element]) : element;
    }
    return () => h("div", { class: "answer-content markdown-body" }, nodes.value.map((node, index) => renderNode(node, String(index))));
  },
});
</script>

<style scoped>
.answer-content { line-height: inherit; font-size: inherit; overflow-wrap: anywhere; }
.answer-content :deep(p) { margin: 0 0 1em; white-space: pre-wrap; }
.answer-content :deep(p:last-child) { margin-bottom: 0; }
.answer-content :deep(h1), .answer-content :deep(h2), .answer-content :deep(h3), .answer-content :deep(h4), .answer-content :deep(h5), .answer-content :deep(h6) { font-size: 1.15em; font-weight: 650; line-height: 1.5; margin: 1.5em 0 .55em; }
.answer-content :deep(h1), .answer-content :deep(h2) { font-size: 1.3em; }
.answer-content :deep(:first-child) { margin-top: 0; }
.answer-content :deep(ul), .answer-content :deep(ol) { display: block; margin: .6em 0 1em; padding-left: 1.8em; }
.answer-content :deep(ul) { list-style: disc; }.answer-content :deep(ol) { list-style: decimal; }
.answer-content :deep(li) { display: list-item; list-style: inherit; margin: .35em 0; }
.answer-content :deep(li > p) { margin-bottom: .3em; }
.answer-content :deep(blockquote) { margin: 1em 0; padding: .25em 1em; border-left: 1px solid var(--line-strong); color: var(--ink-soft); }
.answer-content :deep(code) { font: .88em/1.7 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; background: var(--surface-hover); padding: .12em .35em; border-radius: 4px; }
.answer-content :deep(a) { color: var(--seal-deep); text-decoration: underline; text-underline-offset: 3px; }
.answer-content :deep(hr) { border: 0; border-top: 1px solid var(--line); margin: 1.5em 0; }
.answer-content :deep(.answer-code) { margin: 1em 0; background: var(--paper); border: 1px solid var(--line-soft); border-radius: 10px; overflow: hidden; }
.answer-content :deep(.answer-code__head) { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 7px 13px; border-bottom: 1px solid var(--line-soft); font-size: var(--text-sm); color: var(--ink-soft); }
.answer-content :deep(.answer-code__head button) { padding: 4px 7px; border-radius: 5px; }.answer-content :deep(.answer-code__head button:hover) { background: var(--surface-hover); }
.answer-content :deep(pre) { overflow: auto; padding: 13px 16px; margin: 0; white-space: pre; max-height: 420px; }
.answer-content :deep(pre code) { padding: 0; background: transparent; font-size: var(--text-sm); }
.answer-content :deep(.answer-table) { max-width: 100%; overflow: auto; margin: 1em 0; }
.answer-content :deep(table) { width: max-content; min-width: 100%; border-collapse: collapse; font-size: var(--text-base); }
.answer-content :deep(th), .answer-content :deep(td) { border-bottom: 1px solid var(--line); padding: 9px 13px; text-align: left; white-space: normal; min-width: 80px; }
.answer-content :deep(th) { font-weight: 600; background: var(--paper); }
.answer-content :deep(button:focus-visible), .answer-content :deep(a:focus-visible), .answer-content :deep([tabindex]:focus-visible) { outline: 2px solid var(--seal); outline-offset: 3px; }
</style>
