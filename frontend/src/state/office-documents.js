export const OFFICE_OUTPUT_MODES = [
  { value: "auto", label: "自动" }, { value: "text", label: "普通回答" },
  { value: "xlsx", label: "Excel 表格" }, { value: "pdf", label: "PDF 报告" },
];
const MIME = {
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  pdf: "application/pdf",
};
export function officeOutputMode(value) {
  return OFFICE_OUTPUT_MODES.some(mode => mode.value === value) ? value : "auto";
}
export function officeFilename(disposition, format) {
  if (!MIME[format]) throw new Error("请选择 Excel 或 PDF。");
  let name = "";
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition || "");
  try { if (encoded) name = decodeURIComponent(encoded[1]); } catch { /* Use safe fallback. */ }
  if (!name) name = /filename="?([^";]+)"?/i.exec(disposition || "")?.[1] || "";
  name = name.replace(/[\\/\u0000-\u001f\u007f]/g, "").replace(/^\.+/, "").trim().slice(0, 180);
  return name.toLowerCase().endsWith("." + format) ? name : "办公文件." + format;
}
export async function validateOfficeBlob(blob, format) {
  if (!MIME[format] || blob.type.split(";")[0].toLowerCase() !== MIME[format]) throw new Error("文件格式异常，请重新生成。");
  if (blob.size < 5 || blob.size > 8_000_000) throw new Error("文件大小异常，请重新生成。");
  const bytes = new Uint8Array(await blob.slice(0, 5).arrayBuffer());
  const signature = String.fromCharCode(...bytes);
  if (format === "pdf" ? signature !== "%PDF-" : bytes[0] !== 80 || bytes[1] !== 75) throw new Error("文件内容异常，请重新生成。");
}
export function saveOfficeBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url; link.download = filename;
  document.body.appendChild(link);
  try { link.click(); }
  finally { link.remove(); setTimeout(() => URL.revokeObjectURL(url), 30000); }
}
