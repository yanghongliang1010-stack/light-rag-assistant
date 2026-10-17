const DOCUMENT_KINDS = new Set(["POLICY", "FAQ", "SOP", "PRODUCT_MATERIAL", "METRIC_DEFINITION"]);
const BLOCK_KINDS = new Set(["text", "table", "image"]);
const FORBIDDEN_ASSET_SCHEMES = new Set(["http", "https", "file", "data", "ftp", "mailto", "javascript", "blob"]);
const trimmed = value => String(value ?? "").trim();
// Python/Pydantic count Unicode code points; a surrogate pair is one character.
const characters = value => value.length - (value.match(/[\uD800-\uDBFF][\uDC00-\uDFFF]/g)?.length || 0);
// JS Unicode letters/numbers mirror Python's Unicode \w for controlled identifiers.
const ASSET_REFERENCE = /^[\p{L}\p{N}_.-]+(?::[\p{L}\p{N}_.-]+)?$/u;

export function validKnowledgeAssetReference(value) {
  const reference = trimmed(value);
  return Boolean(reference && characters(reference) <= 128 && ![".", ".."].includes(reference)
    && ASSET_REFERENCE.test(reference)
    && !(reference.includes(":") && FORBIDDEN_ASSET_SCHEMES.has(reference.split(":", 1)[0].toLowerCase())));
}

/** Submit only the selected content mode; switching modes keeps the other editor draft locally. */
export function knowledgeDocumentPayloads(documents) {
  return documents.map(document => ({
    source_name: trimmed(document.source_name),
    document_kind: document.document_kind,
    authorization_scope_ref: trimmed(document.authorization_scope_ref),
    text: document.content_mode === "blocks" ? "" : trimmed(document.text),
    content_blocks: document.content_mode === "blocks" ? document.content_blocks.map(block => ({
      kind: block.kind,
      title: trimmed(block.title) || null,
      text: trimmed(block.text),
      asset_ref: trimmed(block.asset_ref) || null,
    })) : [],
  }));
}

/** Filling fields is not publication approval; authorization and duplicate checks remain server-side. */
export function inspectKnowledgeDraft({ versionKey, documents, versions = [], retainedDocuments = [] }) {
  const issues = [];
  const key = trimmed(versionKey);
  if (!key) issues.push({ field: "version_key", message: "填写知识库版本。" });
  else if (!/^[a-z0-9][a-z0-9._-]{2,127}$/.test(key)) {
    issues.push({ field: "version_key", message: "版本名用 3–128 个小写字母、数字、点、下划线或连字符，以字母或数字开头。" });
  } else if (versions.some(version => version.version_key === key)) {
    issues.push({ field: "version_key", message: "版本名已存在，填写新的版本名。" });
  }
  if (!documents.length && !retainedDocuments.length || documents.length + retainedDocuments.length > 20) issues.push({ field: "documents", message: "每个版本需要 1–20 份资料。" });
  const names = new Map(retainedDocuments.map(document => [document.source_name, {id: "retained"}]));
  for (const [index, document] of documents.entries()) {
    const name = trimmed(document.source_name);
    const label = name || `资料 ${index + 1}`;
    const add = (field, message, blockId) => issues.push({ documentId: document.id, documentLabel: label, field, message, ...(blockId ? { blockId } : {}) });
    if (characters(name) < 3 || characters(name) > 256) add("source_name", "资料名称需要 3–256 个字符。");
    if (name && names.has(name)) {
      add("source_name", "同一版本内的资料名称不能重复。");
      const previous = names.get(name);
      if (previous.id !== "retained" && !issues.some(issue => issue.documentId === previous.id && issue.field === "source_name")) {
        issues.push({ documentId: previous.id, documentLabel: name, field: "source_name", message: "同一版本内的资料名称不能重复。" });
      }
    } else names.set(name, document);
    const authorization = trimmed(document.authorization_scope_ref);
    if (characters(authorization) < 3 || characters(authorization) > 128) add("authorization_scope_ref", "授权登记编号需要 3–128 个字符。");
    if (!DOCUMENT_KINDS.has(document.document_kind)) add("document_kind", "选择资料类型。");
    if (document.content_mode === "text") {
      const text = trimmed(document.text);
      if (!text) add("text", "填写资料内容或载入 TXT 文件。");
      else if (characters(text) > 200000) add("text", "资料内容最多 200,000 字符。");
    } else if (document.content_mode === "blocks") {
      if (!document.content_blocks.length) add("content_blocks", "添加内容块并填写内容。");
      else if (document.content_blocks.length > 200) add("content_blocks", "每份资料最多 200 个内容块。");
      for (const [blockIndex, block] of document.content_blocks.entries()) {
        const blockLabel = `内容块 ${blockIndex + 1}`;
        if (!BLOCK_KINDS.has(block.kind)) add("kind", `${blockLabel}：选择内容类型。`, block.id);
        if (!trimmed(block.text)) add("text", `${blockLabel}：填写${block.kind === "image" ? "图片说明" : "内容文本"}。`, block.id);
        else if (characters(trimmed(block.text)) > 200000) add("text", `${blockLabel}：内容最多 200,000 字符。`, block.id);
        if (characters(trimmed(block.title)) > 256) add("title", `${blockLabel}：标题最多 256 字符。`, block.id);
        if ((block.kind === "image" || trimmed(block.asset_ref)) && !validKnowledgeAssetReference(block.asset_ref)) {
          add("asset_ref", `${blockLabel}：填写受控素材编号，不使用网址或文件路径。`, block.id);
        }
      }
    } else add("content_mode", "选择内容格式。");
  }
  const incompleteIds = new Set(issues.filter(issue => issue.documentId).map(issue => issue.documentId));
  return { issues, filledDocumentCount: documents.filter(document => !incompleteIds.has(document.id)).length };
}

/** Directory search never reads document bodies or changes editor identity/order. */
export function filterKnowledgeDocuments(documents, query) {
  const term = trimmed(query).toLocaleLowerCase();
  return documents.map((document, index) => ({ document, index })).filter(({ document, index }) =>
    !term || `${document.source_name || `资料 ${index + 1}`} ${document.authorization_scope_ref}`.toLocaleLowerCase().includes(term));
}
