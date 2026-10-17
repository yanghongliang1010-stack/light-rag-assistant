import MarkdownIt from "markdown-it";

// Model output remains text: HTML is disabled and no image node is ever created.
const parser = new MarkdownIt({ html: false, linkify: false, typographer: false, maxNesting: 20 });
const tags = new Set(["p", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "ul", "ol", "li", "table", "thead", "tbody", "tr", "th", "td", "strong", "em", "s"]);

export function safeAnswerLink(value) {
  if (typeof value !== "string") return null;
  try {
    const parsed = new URL(value, "http://127.0.0.1/");
    if (!["http:", "https:"].includes(parsed.protocol) || parsed.username || parsed.password) return null;
    const external = parsed.origin !== "http://127.0.0.1";
    return { href: external ? parsed.href : `${parsed.pathname}${parsed.search}${parsed.hash}`, external };
  } catch { return null; }
}

function nodesFromTokens(tokens) {
  const root = { children: [] };
  const stack = [root];
  for (const token of tokens || []) {
    const parent = stack.at(-1);
    if (token.type === "inline") { parent.children.push(...nodesFromTokens(token.children)); continue; }
    if (token.nesting === -1) { if (stack.length > 1) stack.pop(); continue; }
    if (token.nesting === 1) {
      let node;
      if (token.type === "link_open") {
        const link = safeAnswerLink(token.attrGet("href"));
        node = { tag: link ? "a" : "span", attrs: link ? { href: link.href, ...(link.external ? { target: "_blank", rel: "noopener noreferrer" } : {}) } : {}, children: [] };
      } else {
        node = { tag: tags.has(token.tag) ? token.tag : "span", attrs: {}, children: [] };
        if (token.tag === "ol" && token.attrGet("start")) node.attrs.start = Number(token.attrGet("start"));
        const alignment = token.attrGet("style")?.match(/^text-align:(left|right|center)$/)?.[1];
        if (["td", "th"].includes(token.tag) && alignment) node.attrs.style = { textAlign: alignment };
      }
      parent.children.push(node); stack.push(node); continue;
    }
    if (["fence", "code_block"].includes(token.type)) {
      parent.children.push({ tag: "code-block", text: token.content.replace(/\n$/, ""), language: token.info.trim().split(/\s+/)[0].slice(0, 30) });
    } else if (token.type === "code_inline") parent.children.push({ tag: "code", text: token.content });
    else if (token.type === "hardbreak") parent.children.push({ tag: "br" });
    else if (token.type === "softbreak") parent.children.push({ text: "\n" });
    else if (token.type === "hr") parent.children.push({ tag: "hr" });
    else if (token.type === "image") parent.children.push({ text: token.content ? `[图片：${token.content}]` : "[图片]" });
    else parent.children.push({ text: token.content || "" });
  }
  return root.children;
}

export function parseAnswerMarkdown(value) {
  return nodesFromTokens(parser.parse(typeof value === "string" ? value : "", {}));
}
