"""本机办公文件：同一内容快照的 Excel/PDF、短时内存保留及身份隔离。"""

from __future__ import annotations

import json
import math
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from io import BytesIO
from threading import RLock
from time import monotonic
from typing import Callable
from uuid import uuid4
from xml.sax.saxutils import escape

from app.schemas import ChatResponse, OfficeDocumentResponse, OfficeTableResponse

MAX_ROWS = 200
MAX_COLUMNS = 12
MAX_CONTENT_BYTES = 256_000
MAX_FILE_BYTES = 8_000_000
MIME_TYPES = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}
TEMPLATES = {
    "tasks": ("任务清单", ["任务", "负责人", "截止日期", "状态", "备注"]),
    "meeting": ("会议纪要", ["议题", "讨论要点", "决定", "负责人", "截止日期"]),
    "weekly": ("工作周报", ["工作事项", "本周进展", "问题与风险", "下周计划", "负责人"]),
}


class OfficeDocumentError(ValueError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class OfficeIntent:
    format: str | None
    query: str
    template: str | None = None
    provided: bool = False
    catalog: bool = False


def office_intent(question: str, output_format: str) -> OfficeIntent:
    """显式选择优先；自动仅识别有生成动作的格式或空白模板请求。"""
    if output_format == "text":
        return OfficeIntent(None, question)
    negative = bool(re.search(r"(不要|不用|不需要|无需|别).{0,10}(生成|导出|制作)", question))
    action = bool(re.search(r"生成|导出|制作|做成|整理成|输出为|做一份", question))
    template = None
    if re.search(r"模板|空白", question):
        for key, words in (
            ("tasks", r"任务清单|任务表|待办"),
            ("meeting", r"会议纪要"),
            ("weekly", r"周报"),
        ):
            if re.search(words, question):
                template = key
                break
    if output_format == "auto":
        if negative or re.search(
            r"^(如何|怎么|怎样).{0,12}(生成|导出|制作).{0,12}(PDF|Excel|表格)", question, re.I
        ):
            return OfficeIntent(None, question)
        if re.search(r"PDF", question, re.I) and action:
            format_name = "pdf"
        elif action and re.search(r"Excel|xlsx|表格|数据表|库存表|商品清单|销量表", question, re.I):
            format_name = "xlsx"
        elif template and action:
            format_name = "xlsx"
        else:
            return OfficeIntent(None, question)
    else:
        format_name = output_format
    query = re.sub(r"Excel|xlsx|PDF", "", question, flags=re.I)
    query = re.sub(r"(?:(?:请|帮我|给我)\s*)*(生成|导出|制作|整理成|输出为)(一份|一个)?", "", query)
    query = query.strip(" ，,。：:；;")
    catalog = bool(
        re.fullmatch(
            r"(商品目录|商品清单|所有商品|全部商品)(?:[的\s]*(表格|数据表|报告|价格|价格表))?",
            query,
        )
    )
    provided = bool(parse_markdown_tables(question))
    return OfficeIntent(format_name, query or question, template, provided, catalog)


def _cells(line: str) -> list[str]:
    parts = re.split(r"(?<!\\)\|", line.strip().strip("|"))
    return [part.replace(r"\|", "|").strip() for part in parts]


def parse_markdown_tables(text: str) -> list[OfficeTableResponse]:
    """仅解析明确的 Markdown 表头/分隔符；保留字面量与行，不推测数值。"""
    lines = text.splitlines()
    tables = []
    index = 0
    fenced = False
    while index < len(lines):
        if lines[index].lstrip().startswith(chr(96) * 3):
            fenced = not fenced
            index += 1
            continue
        if (
            not fenced
            and index + 1 < len(lines)
            and "|" in lines[index]
            and all(re.fullmatch(r":?-{3,}:?", value) for value in _cells(lines[index + 1]))
        ):
            columns = _cells(lines[index])
            if len(columns) != len(_cells(lines[index + 1])) or not all(columns):
                raise OfficeDocumentError("表格表头与分隔列不一致，请检查表格。")
            index += 2
            rows = []
            while index < len(lines) and "|" in lines[index] and lines[index].strip():
                row = _cells(lines[index])
                if len(row) != len(columns):
                    raise OfficeDocumentError("表格行的列数与表头不一致，请检查表格。")
                rows.append(row)
                index += 1
            tables.append(
                OfficeTableResponse(
                    title=f"数据表{len(tables) + 1}",
                    columns=columns,
                    rows=rows,
                    total_rows=len(rows),
                )
            )
        else:
            index += 1
    return tables


@dataclass
class OfficeContent:
    title: str
    question: str
    answer: str
    tables: list[OfficeTableResponse]
    sources: list[dict[str, object]]
    kind: str = "report"
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def validate(self) -> None:
        if sum(len(table.rows) for table in self.tables) > MAX_ROWS:
            raise OfficeDocumentError(f"文件超过 {MAX_ROWS} 行，请缩小查询范围。")
        for table in self.tables:
            if not 1 <= len(table.columns) <= MAX_COLUMNS:
                raise OfficeDocumentError(f"表格最多支持 {MAX_COLUMNS} 列，请减少列数。")
            if any(len(row) != len(table.columns) for row in table.rows):
                raise OfficeDocumentError("表格行的列数与表头不一致。")
            if any(
                len(str(cell or "")) > 32767 for row in [table.columns, *table.rows] for cell in row
            ):
                raise OfficeDocumentError("单元格超过 Excel 32767 字符上限，请拆分内容。")
            if any(
                isinstance(cell, float) and not math.isfinite(cell)
                for row in table.rows
                for cell in row
            ):
                raise OfficeDocumentError("表格包含无效数值，请核对数据。")
        if self.size() > MAX_CONTENT_BYTES:
            raise OfficeDocumentError("文件内容超过容量，请缩小查询范围。")

    def size(self) -> int:
        return len(
            json.dumps(
                [
                    self.title,
                    self.question,
                    self.answer,
                    [table.model_dump() for table in self.tables],
                    self.sources,
                ],
                ensure_ascii=False,
                default=str,
            ).encode("utf-8")
        )


def content_from_response(question: str, response: ChatResponse) -> OfficeContent:
    tables = parse_markdown_tables(response.answer)
    if not tables:
        tables = [
            OfficeTableResponse(
                title="问答报告",
                columns=["项目", "内容"],
                rows=[["问题", question], ["回答", response.answer]],
                total_rows=2,
            )
        ]
    sources = [source.model_dump(mode="json") for source in response.sources]
    if response.metric_evidence:
        sources.append({"filename": "指标依据", **response.metric_evidence.model_dump(mode="json")})
    if response.rag_evidence:
        sources.append({"filename": "知识版本", **response.rag_evidence.model_dump(mode="json")})
    return OfficeContent("问答数据报告", question, response.answer, tables, sources)


def template_content(question: str, key: str) -> OfficeContent:
    title, columns = TEMPLATES[key]
    rows = [[""] * len(columns) for _ in range(8)]
    return OfficeContent(
        f"{title}模板",
        question,
        f"已生成{title}空白模板，下载 Excel 后填写。",
        [OfficeTableResponse(title=title, columns=columns, rows=rows, total_rows=len(rows))],
        [{"filename": "本系统办公模板", "text": "空白字段由使用者填写。"}],
        "template",
    )


def provided_content(question: str) -> OfficeContent:
    return OfficeContent(
        "表格整理",
        question,
        "已按提供的表格生成文件。",
        parse_markdown_tables(question),
        [{"filename": "用户提供的表格", "text": "按输入原文整理，未核验为经营账本。"}],
        "provided_table",
    )


def _source_lines(content: OfficeContent) -> list[str]:
    lines = []
    for source in content.sources:
        name = str(source.get("filename", "来源"))
        version = (
            source.get("data_version_key")
            or source.get("knowledge_base_version_key")
            or source.get("document_version_id")
        )
        details = str(source.get("text", ""))
        if source.get("metric"):
            details = "；".join(
                str(source.get(key, ""))
                for key in ("metric", "formula", "business_dates", "source_system", "status_filter")
            )
        lines.append(
            name + (f" · {version}" if version else "") + (f"：{details}" if details else "")
        )
    return lines


def _without_tables(text: str) -> str:
    """已单独排版的数据表不再作为原始 Markdown 重复打印。"""
    lines, output = text.splitlines(), []
    index, fenced = 0, False
    while index < len(lines):
        if lines[index].lstrip().startswith(chr(96) * 3):
            fenced = not fenced
            output.append(lines[index])
            index += 1
            continue
        if (
            not fenced
            and index + 1 < len(lines)
            and "|" in lines[index]
            and all(re.fullmatch(r":?-{3,}:?", cell) for cell in _cells(lines[index + 1]))
        ):
            index += 2
            while index < len(lines) and "|" in lines[index] and lines[index].strip():
                index += 1
        else:
            output.append(lines[index])
            index += 1
    return "\n".join(output)


def _text_chunks(text: str, limit: int):
    """报告长文本分行存储，避免 Excel 单元格上限造成静默截断。"""
    return [text[index : index + limit] for index in range(0, len(text), limit)] or [""]


def render_xlsx(content: OfficeContent) -> bytes:
    import xlsxwriter

    output = BytesIO()
    workbook = xlsxwriter.Workbook(
        output,
        {
            "in_memory": True,
            "strings_to_formulas": False,
            "strings_to_urls": False,
        },
    )
    body = workbook.add_format(
        {"font_name": "Microsoft YaHei", "font_size": 11, "text_wrap": True, "valign": "top"}
    )
    heading = workbook.add_format(
        {"bold": True, "font_name": "Microsoft YaHei", "bg_color": "#F7E8DE", "text_wrap": True}
    )
    for index, table in enumerate(content.tables):
        sheet = workbook.add_worksheet(f"数据表{index + 1}")
        sheet.freeze_panes(1, 0)
        sheet.set_default_row(30)
        sheet.set_row(0, 34, heading)
        for column, name in enumerate(table.columns):
            sheet.write_string(0, column, name, heading)
            sheet.set_column(column, column, min(48, max(18, len(name) * 2 + 4)), body)
        for row_index, row in enumerate(table.rows, 1):
            lines = max(
                (len(str(cell or "")) // 12 + str(cell or "").count("\n") + 1 for cell in row),
                default=1,
            )
            sheet.set_row(row_index, min(409, max(30, lines * 16)))
            for column, value in enumerate(row):
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    sheet.write_number(row_index, column, value, body)
                else:
                    sheet.write_string(row_index, column, "" if value is None else str(value), body)
        sheet.autofilter(0, 0, len(table.rows), len(table.columns) - 1)
        sheet.repeat_rows(0)
        sheet.set_landscape()
        sheet.fit_to_pages(1, 0)
        sheet.print_area(0, 0, max(1, len(table.rows)), len(table.columns) - 1)
    report = workbook.add_worksheet("报告")
    report.set_column(0, 0, 18, body)
    report.set_column(1, 1, 90, body)
    report_rows = [
        (name if index == 0 else name + "（续）", part)
        for name, value in [
            ("标题", content.title),
            ("生成时间", content.created_at.isoformat()),
            ("问题", content.question),
            ("回答", content.answer),
        ]
        for index, part in enumerate(_text_chunks(value, 500))
    ]
    for index, (name, value) in enumerate(report_rows):
        report.write_string(index, 0, name, heading)
        report.write_string(index, 1, value, body)
        report.set_row(index, min(240, max(32, (len(value) // 55 + value.count("\n") + 1) * 18)))
    sources = workbook.add_worksheet("来源")
    sources.set_column(0, 0, 100, body)
    sources.write_string(0, 0, "来源与版本", heading)
    source_rows = [part for line in _source_lines(content) for part in _text_chunks(line, 600)]
    for index, line in enumerate(source_rows, 1):
        sources.write_string(index, 0, line, body)
        sources.set_row(index, min(240, max(32, (len(line) // 65 + 1) * 18)))
    sources.freeze_panes(1, 0)
    workbook.close()
    return output.getvalue()


def render_pdf(content: OfficeContent) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

    font = "STSong-Light"
    # Registration is protected by the renderer lock shared by the store.
    if font not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont(font))
    wide = any(len(table.columns) > 5 for table in content.tables)
    size = landscape(A4) if wide else A4
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=size,
        leftMargin=36,
        rightMargin=36,
        topMargin=42,
        bottomMargin=42,
        title=content.title,
        author="NES AI",
    )
    normal = ParagraphStyle(
        "OfficeBody", fontName=font, fontSize=10, leading=16, wordWrap="CJK", splitLongWords=True
    )
    title_style = ParagraphStyle(
        "OfficeTitle", parent=normal, fontSize=20, leading=28, spaceAfter=10
    )
    heading_style = ParagraphStyle(
        "OfficeHeading", parent=normal, fontSize=12, leading=20, spaceBefore=14, spaceAfter=6
    )

    def paragraph(value: object, style=normal):
        return Paragraph(escape("" if value is None else str(value)).replace("\n", "<br/>"), style)

    story = [
        paragraph(content.title, title_style),
        paragraph("生成时间：" + content.created_at.strftime("%Y-%m-%d %H:%M UTC")),
        Spacer(1, 12),
        paragraph("提问", heading_style),
        paragraph(_without_tables(content.question)),
        paragraph("回答", heading_style),
        paragraph(_without_tables(content.answer)),
    ]
    for table in content.tables:
        if table.title == "问答报告" and table.rows == [
            ["问题", content.question],
            ["回答", content.answer],
        ]:
            continue
        story.append(paragraph(table.title, heading_style))
        rows = [[paragraph(value) for value in table.columns]]
        rows += [[paragraph(value) for value in row] for row in table.rows]
        flow = LongTable(
            rows,
            colWidths=[document.width / len(table.columns)] * len(table.columns),
            repeatRows=1,
            splitByRow=1,
            splitInRow=1,
        )
        flow.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F7E8DE")),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D8C7BA")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 7),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )
        story.append(flow)
    story.append(paragraph("来源与版本", heading_style))
    for line in _source_lines(content):
        story.append(paragraph(line))
        story.append(Spacer(1, 6))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(font, 9)
        canvas.drawString(36, 22, "NES AI · 办公文件")
        canvas.drawRightString(size[0] - 36, 22, f"第 {doc.page} 页")
        canvas.restoreState()

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()


@dataclass
class _Entry:
    owner: str
    content: OfficeContent
    deadline: float
    expires_at: datetime
    files: dict[str, bytes]

    def size(self):
        return self.content.size() + sum(len(value) for value in self.files.values())


class OfficeDocumentStore:
    """仅内存保留，有限容量、30 分钟有效、下载时再次检查身份。"""

    def __init__(
        self, *, ttl_seconds=1800, max_entries=96, max_bytes=32_000_000, clock: Callable = monotonic
    ):
        self.ttl_seconds, self.max_entries, self.max_bytes = ttl_seconds, max_entries, max_bytes
        self.clock = clock
        self._entries: OrderedDict[str, _Entry] = OrderedDict()
        self._lock = RLock()
        self._render_lock = RLock()

    def _prune(self):
        for key in list(self._entries):
            if self._entries[key].deadline <= self.clock():
                del self._entries[key]

    def _render(self, content, format_name):
        if format_name not in MIME_TYPES:
            raise OfficeDocumentError("请选择 Excel 或 PDF 格式。")
        with self._render_lock:
            data = render_xlsx(content) if format_name == "xlsx" else render_pdf(content)
        if len(data) > MAX_FILE_BYTES:
            raise OfficeDocumentError("生成文件超过容量，请缩小查询范围。")
        return data

    def create(
        self, owner: str, content: OfficeContent, format_name: str
    ) -> OfficeDocumentResponse:
        content.validate()
        # Copy before publication; caller-owned rows cannot change the saved snapshot.
        from copy import deepcopy

        content = deepcopy(content)
        data = self._render(content, format_name)
        document_id = str(uuid4())
        expires = datetime.now(UTC) + timedelta(seconds=self.ttl_seconds)
        entry = _Entry(
            owner, content, self.clock() + self.ttl_seconds, expires, {format_name: data}
        )
        with self._lock:
            self._prune()
            if entry.size() > self.max_bytes:
                raise OfficeDocumentError("文件超过保留容量，请缩小查询范围。")
            while self._entries and (
                len(self._entries) >= self.max_entries
                or sum(item.size() for item in self._entries.values()) + entry.size()
                > self.max_bytes
            ):
                self._entries.popitem(last=False)
            self._entries[document_id] = entry
        return OfficeDocumentResponse(
            id=document_id,
            title=content.title,
            format=format_name,
            filename=self.filename(content.title, format_name),
            created_at=content.created_at,
            expires_at=expires,
            kind=content.kind,
            tables=[table.model_copy(update={"rows": table.rows[:10]}) for table in content.tables],
        )

    @staticmethod
    def filename(title, format_name):
        safe = re.sub(r"[^\w\u4e00-\u9fff -]", "", title).strip()[:64] or "办公文件"
        return f"{safe}.{format_name}"

    def download(self, document_id: str, owner: str, format_name: str):
        with self._lock:
            self._prune()
            entry = self._entries.get(document_id)
            if entry is None:
                raise OfficeDocumentError("文件已过期或服务已重启，请重新生成。", 410)
            if entry.owner != owner:
                raise OfficeDocumentError("文件不存在或无权访问。", 404)
            self._entries.move_to_end(document_id)
            content = entry.content
            data = entry.files.get(format_name)
        if data is None:
            data = self._render(content, format_name)
            with self._lock:
                self._prune()
                if self._entries.get(document_id) is not entry:
                    raise OfficeDocumentError("文件已过期，请重新生成。", 410)
                if (
                    sum(item.size() for item in self._entries.values()) + len(data)
                    <= self.max_bytes
                ):
                    entry.files[format_name] = data
        return data, self.filename(content.title, format_name), MIME_TYPES[format_name]

    def discard_owner(self, owner: str):
        with self._lock:
            for key in list(self._entries):
                if self._entries[key].owner == owner:
                    del self._entries[key]
