import assert from "node:assert/strict";
import { test } from "node:test";
import { createSSRApp, h } from "vue";
import { renderToString } from "vue/server-renderer";
import { parseAnswerMarkdown, safeAnswerLink } from "../src/state/answer-markdown.js";

function flatten(nodes) { return nodes.flatMap(node => [node, ...flatten(node.children || [])]); }

test("answers parse headings, lists, inline code, fenced code and tables", () => {
  const nodes = flatten(parseAnswerMarkdown("## 标题\n\n- 第一项\n- `第二项`\n\n```js\nconst value = 1;\n```\n\n| 商品 | 数量 |\n| --- | ---: |\n| P1001 | 2 |"));
  for (const tag of ["h2", "ul", "li", "code", "code-block", "table", "th", "td"]) assert.equal(nodes.some(node => node.tag === tag), true, tag);
  assert.equal(nodes.find(node => node.tag === "code-block").text, "const value = 1;");
  assert.equal(nodes.find(node => node.tag === "code-block").language, "js");
  assert.equal(nodes.some(node => node.attrs?.style?.textAlign === "right"), true);
});

test("HTML stays escaped text and model images never become outbound image nodes", async () => {
  const nodes = parseAnswerMarkdown('<script>alert(1)</script>\n\n<img src="https://example.com/private" onerror="alert(2)">\n\n![合成图片](https://example.com/tracker.png)');
  const all = flatten(nodes);
  assert.equal(all.some(node => ["img", "script"].includes(node.tag)), false);
  assert.equal(all.some(node => node.text === "[图片：合成图片]"), true);
  const render = node => node.tag ? h(node.tag, node.attrs || {}, node.children?.map(render) || node.text) : node.text;
  const html = await renderToString(createSSRApp({ render: () => h("div", nodes.map(render)) }));
  assert.equal(html.includes("<script>"), false);
  assert.equal(html.includes("<img"), false);
  assert.equal(html.includes("&lt;script&gt;"), true);
});

test("unsafe schemes and credential links are rejected; external links receive safe attributes", () => {
  for (const link of ["javascript:alert(1)", "data:text/html,<script>1</script>", "file:///private/data", "https://owner:secret@example.com/", "vbscript:alert(1)"]) assert.equal(safeAnswerLink(link), null, link);
  assert.deepEqual(safeAnswerLink("/docs"), { href: "/docs", external: false });
  const link = flatten(parseAnswerMarkdown("[文档](https://example.com/docs)")).find(node => node.tag === "a");
  assert.equal(link.attrs.rel, "noopener noreferrer");
  assert.equal(link.attrs.target, "_blank");
  assert.equal(flatten(parseAnswerMarkdown("[危险](javascript:alert(1))")).some(node => node.tag === "a"), false);
});
