"""公开合成办公文件：格式、中文分页、字面量、快照与权限。"""

from __future__ import annotations

import asyncio
import unittest
from io import BytesIO
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import httpx
from app import main
from app.office_documents import (
    MAX_CONTENT_BYTES,
    OfficeContent,
    OfficeDocumentError,
    OfficeDocumentStore,
    content_from_response,
    office_intent,
    parse_markdown_tables,
    provided_content,
    render_pdf,
    render_xlsx,
    template_content,
)
from app.schemas import (
    ChatRequest,
    ChatResponse,
    OfficeDownloadRequest,
    OfficeTableResponse,
    SourceResponse,
)
from fastapi import HTTPException
from pypdf import PdfReader
from starlette.requests import Request

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def content(rows=None):
    rows = rows if rows is not None else [["P1001", "轻羽耳机", 399.0]]
    return OfficeContent(
        "商品数据报告",
        "查询公开合成商品",
        "公开合成结果。",
        [
            OfficeTableResponse(
                title="商品", columns=["编号", "名称", "价格"], rows=rows, total_rows=len(rows)
            )
        ],
        [{"filename": "公开合成夹具", "document_version_id": "public-v1", "text": "仅供测试。"}],
    )


def request(owner="public-a", csrf=False):
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/chat/documents/test/download",
            "headers": [(b"cookie", b"qa_core_csrf=public-csrf"), (b"x-csrf-token", b"public-csrf")]
            if csrf
            else [],
            "state": {"user_id": owner},
        }
    )


class OfficeIntentTests(unittest.TestCase):
    def test_explicit_choices(self):
        for value in ("xlsx", "pdf"):
            self.assertEqual(office_intent("P1001 的价格", value).format, value)

    def test_natural_generation(self):
        for question, expected in (
            ("生成 PDF：P1001价格", "pdf"),
            ("导出商品清单Excel", "xlsx"),
            ("帮我生成商品目录表格", "xlsx"),
            ("生成会议纪要模板", "xlsx"),
            ("制作工作周报空白模板PDF", "pdf"),
            ("导出销量表", "xlsx"),
        ):
            with self.subTest(question=question):
                self.assertEqual(office_intent(question, "auto").format, expected)

    def test_ordinary_and_negative_questions(self):
        for question in ("PDF是什么", "Excel与PDF的区别", "不要生成PDF，查询价格", "不用导出表格"):
            self.assertIsNone(office_intent(question, "auto").format)

    def test_text_choice_overrides_generation(self):
        self.assertIsNone(office_intent("生成PDF：查询价格", "text").format)

    def test_only_blank_templates_bypass_query(self):
        self.assertEqual(office_intent("生成任务清单模板", "auto").template, "tasks")
        self.assertIsNone(office_intent("生成工作周报PDF", "auto").template)

    def test_format_wrapper_preserves_identifier(self):
        self.assertEqual(office_intent("请帮我生成PDF：P1001 价格", "auto").query, "P1001 价格")

    def test_inventory_requests_use_existing_business_pipeline(self):
        self.assertFalse(office_intent("生成库存表", "auto").catalog)

    def test_filtered_catalog_is_not_silently_replaced_with_all_products(self):
        for question in ("生成在售商品清单Excel", "生成商品清单Excel价格低于100元"):
            self.assertFalse(office_intent(question, "auto").catalog)


class OfficeContentTests(unittest.TestCase):
    def test_templates_have_blank_rows(self):
        for key in ("tasks", "meeting", "weekly"):
            value = template_content("公开合成模板请求", key)
            self.assertEqual(value.kind, "template")
            self.assertTrue(all(cell == "" for row in value.tables[0].rows for cell in row))

    def test_table_preserves_pipes_and_literal_numbers(self):
        table = parse_markdown_tables("|编号|备注|\n|---|:---:|\n|0012|A\\|B|\n|=1+1|2.30|")[0]
        self.assertEqual(table.rows, [["0012", "A|B"], ["=1+1", "2.30"]])

    def test_multiple_tables_are_separate(self):
        tables = parse_markdown_tables(
            "|甲|乙|\n|---|---|\n|1|2|\n\n文字\n\n|丙|丁|\n|---|---|\n|3|4|"
        )
        self.assertEqual(len(tables), 2)
        self.assertEqual(sum(t.total_rows for t in tables), 2)

    def test_fenced_examples_not_tables(self):
        fence = chr(96) * 3
        self.assertEqual(parse_markdown_tables(f"{fence}\n|甲|乙|\n|---|---|\n|1|2|\n{fence}"), [])

    def test_malformed_rows_rejected(self):
        with self.assertRaisesRegex(OfficeDocumentError, "列数"):
            parse_markdown_tables("|甲|乙|\n|---|---|\n|1|2|3|")

    def test_provided_table_has_user_source(self):
        value = provided_content("生成PDF\n|甲|乙|\n|---|---|\n|1|2|")
        self.assertEqual(value.kind, "provided_table")
        self.assertEqual(value.sources[0]["filename"], "用户提供的表格")

    def test_report_keeps_response_and_source(self):
        response = ChatResponse(
            answer="缺少库存快照，不能计算。",
            sources=[
                SourceResponse(
                    filename="公开规则",
                    position=1,
                    text="授权说明",
                    score=1,
                    document_version_id="v1",
                )
            ],
        )
        value = content_from_response("库存", response)
        self.assertEqual(value.tables[0].rows[1][1], response.answer)
        self.assertEqual(value.sources[0]["document_version_id"], "v1")

    def test_row_limit_never_truncates(self):
        with self.assertRaisesRegex(OfficeDocumentError, "200"):
            content([["P1001", "耳机", 399]] * 201).validate()

    def test_column_limit_and_ragged_rows(self):
        for columns, rows in ((["x"] * 13, [[""] * 13]), (["x", "y"], [["x"]])):
            value = content()
            value.tables = [
                OfficeTableResponse(title="测试", columns=columns, rows=rows, total_rows=1)
            ]
            with self.assertRaises(OfficeDocumentError):
                value.validate()

    def test_nonfinite_numbers(self):
        with self.assertRaisesRegex(OfficeDocumentError, "无效数值"):
            content([["x", "x", float("nan")]]).validate()

    def test_content_capacity(self):
        value = content()
        value.answer = "x" * MAX_CONTENT_BYTES
        with self.assertRaisesRegex(OfficeDocumentError, "容量"):
            value.validate()

    def test_excel_cell_and_header_limit_rejects_instead_of_truncating(self):
        for header in (False, True):
            value = content()
            if header:
                value.tables[0].columns[0] = "x" * 32768
            else:
                value.tables[0].rows[0][0] = "x" * 32768
            with self.assertRaisesRegex(OfficeDocumentError, "32767"):
                value.validate()


class OfficeRenderingTests(unittest.TestCase):
    def test_long_report_and_sources_preserve_every_character(self):
        value = content()
        value.answer = "公开报告" * 9000 + "ANSWER-END"
        value.sources = [{"filename": "长来源", "text": "依据" * 17000 + "SOURCE-END"}]
        value.validate()
        with ZipFile(BytesIO(render_xlsx(value))) as archive:
            strings = [
                "".join(item.itertext())
                for item in ET.fromstring(archive.read("xl/sharedStrings.xml"))
            ]

            def cells(sheet_name):
                sheet = ET.fromstring(archive.read(sheet_name))
                return {
                    cell.get("r"): strings[int(cell.find("m:v", NS).text)]
                    for cell in sheet.findall(".//m:c", NS)
                    if cell.get("t") == "s"
                }

            report = cells("xl/worksheets/sheet2.xml")
            answer_parts = [
                report["B" + ref[1:]]
                for ref, label in report.items()
                if ref.startswith("A") and label.startswith("回答")
            ]
            self.assertEqual("".join(answer_parts), value.answer)
            sources = cells("xl/worksheets/sheet3.xml")
            self.assertEqual(
                "".join(text for ref, text in sources.items() if ref != "A1"),
                "长来源：" + value.sources[0]["text"],
            )

    def test_pdf_keeps_fenced_example_and_removes_duplicate_table(self):
        value = content()
        fence = chr(96) * 3
        value.answer = f"{fence}\n|甲|乙|\n|---|---|\n|1|2|\n{fence}"
        text = "".join(page.extract_text() for page in PdfReader(BytesIO(render_pdf(value))).pages)
        self.assertIn("|甲|乙|", text)
        value = provided_content("生成PDF\n|甲|乙|\n|---|---|\n|UNIQUE-ROW|2|")
        text = "".join(page.extract_text() for page in PdfReader(BytesIO(render_pdf(value))).pages)
        self.assertEqual(text.count("UNIQUE-ROW"), 1)

    def test_xlsx_literal_values_types_filters_and_freeze(self):
        data = render_xlsx(content([["0012", '=HYPERLINK("https://example.test", "bad")', 399.25]]))
        self.assertTrue(data.startswith(b"PK"))
        with ZipFile(BytesIO(data)) as archive:
            values = [
                "".join(item.itertext())
                for item in ET.fromstring(archive.read("xl/sharedStrings.xml"))
            ]
            self.assertIn("0012", values)
            self.assertIn('=HYPERLINK("https://example.test", "bad")', values)
            self.assertIn("公开合成夹具", "".join(values))
            sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            self.assertEqual(
                sheet.find("m:sheetViews/m:sheetView/m:pane", NS).get("state"), "frozen"
            )
            self.assertIsNotNone(sheet.find("m:autoFilter", NS))
            self.assertEqual(sheet.findall(".//m:f", NS), [])
            self.assertNotIn("xl/worksheets/_rels/sheet1.xml.rels", archive.namelist())
            self.assertIn("399.25", [value.text for value in sheet.findall(".//m:v", NS)])
            workbook = archive.read("xl/workbook.xml").decode()
            self.assertIn("报告", workbook)
            self.assertIn("来源", workbook)

    def test_pdf_chinese_source_page_number(self):
        data = render_pdf(content())
        self.assertTrue(data.startswith(b"%PDF-"))
        text = "\n".join(p.extract_text() for p in PdfReader(BytesIO(data)).pages)
        for marker in ("商品数据报告", "轻羽耳机", "399", "公开合成夹具", "public-v1", "第 1 页"):
            self.assertIn(marker, text)

    def test_pdf_pagination_no_missing_rows(self):
        value = content(
            [[f"ROW-{index:03}", "公开合成中文长描述" * 3, index] for index in range(100)]
        )
        pages = PdfReader(BytesIO(render_pdf(value))).pages
        self.assertGreater(len(pages), 1)
        text = "\n".join(p.extract_text() for p in pages)
        for index in range(100):
            self.assertIn(f"ROW-{index:03}", text)
        self.assertGreater(text.count("编号"), 1)

    def test_pdf_escapes_markup_and_long_text(self):
        value = content()
        value.answer = "<script>测试</script>\n" + "这是公开合成长段落。" * 300
        text = "".join(p.extract_text() for p in PdfReader(BytesIO(render_pdf(value))).pages)
        self.assertIn("<script>", text)
        self.assertIn("这是公开合成长段落", text)


class OfficeStoreTests(unittest.TestCase):
    def test_copy_format_switch_and_owner(self):
        store, value = OfficeDocumentStore(), content()
        preview = store.create("a", value, "xlsx")
        value.tables[0].rows[0][1] = "后续修改"
        data, name, mime = store.download(preview.id, "a", "pdf")
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertTrue(name.endswith(".pdf"))
        self.assertEqual(mime, "application/pdf")
        self.assertIn("轻羽耳机", PdfReader(BytesIO(data)).pages[0].extract_text())
        with self.assertRaises(OfficeDocumentError) as caught:
            store.download(preview.id, "b", "xlsx")
        self.assertEqual(caught.exception.status_code, 404)

    def test_expiry_and_logout(self):
        now = [0.0]
        store = OfficeDocumentStore(ttl_seconds=2, clock=lambda: now[0])
        first, other = store.create("a", content(), "xlsx"), store.create("b", content(), "xlsx")
        store.discard_owner("a")
        with self.assertRaises(OfficeDocumentError):
            store.download(first.id, "a", "xlsx")
        self.assertTrue(store.download(other.id, "b", "xlsx")[0])
        now[0] = 3
        with self.assertRaises(OfficeDocumentError) as caught:
            store.download(other.id, "b", "pdf")
        self.assertEqual(caught.exception.status_code, 410)

    def test_eviction_and_preview_total(self):
        store = OfficeDocumentStore(max_entries=1)
        first = store.create("a", content(), "xlsx")
        second = store.create("a", content([["P", "N", 1]] * 11), "xlsx")
        self.assertEqual(len(second.tables[0].rows), 10)
        self.assertEqual(second.tables[0].total_rows, 11)
        with self.assertRaises(OfficeDocumentError):
            store.download(first.id, "a", "xlsx")

    def test_bad_format_and_tiny_capacity(self):
        with self.assertRaises(OfficeDocumentError):
            OfficeDocumentStore().create("a", content(), "html")
        with self.assertRaises(OfficeDocumentError):
            OfficeDocumentStore(max_bytes=1).create("a", content(), "xlsx")

    def test_filename_no_path_or_header_injection(self):
        name = OfficeDocumentStore.filename("../../报告\r\nInjected: x", "pdf")
        for forbidden in ("/", "\r", "\n"):
            self.assertNotIn(forbidden, name)


class OfficeApiTests(unittest.TestCase):
    def test_malformed_table_is_controlled_validation_error(self):
        with self.assertRaises(HTTPException) as caught:
            main._run_chat_with_document(
                ChatRequest(
                    question="生成Excel\n|甲|乙|\n|---|---|\n|1|2|3|",
                    output_format="auto",
                ),
                cache_scope="public-a",
            )
        self.assertEqual(caught.exception.status_code, 400)
        self.assertIn("列数", caught.exception.detail)

    def test_template_without_model(self):
        with patch.object(main, "_run_chat_request", side_effect=AssertionError("no model")):
            response = main._run_chat_with_document(
                ChatRequest(question="生成会议纪要模板PDF", output_format="auto"),
                cache_scope="public-a",
            )
        self.assertEqual(response.document.kind, "template")
        self.assertEqual(response.document.format, "pdf")

    def test_catalog_real_values_without_live_inventory(self):
        response = main._run_chat_with_document(
            ChatRequest(question="生成商品清单Excel", output_format="auto"), cache_scope="public-a"
        )
        self.assertEqual(
            response.document.tables[0].total_rows, len(main.commerce_store.list_products())
        )
        self.assertEqual(
            response.document.tables[0].rows[0][2], main.commerce_store.list_products()[0].price
        )
        self.assertNotIn("库存", "".join(response.document.tables[0].columns))

    def test_business_pipeline_once_and_same_session(self):
        original = ChatResponse(
            answer="公开合成价格399.00元。", sources=[], session_id="web-public"
        )
        with patch.object(main, "_run_chat_request", return_value=original) as run:
            result = main._run_chat_with_document(
                ChatRequest(
                    question="生成PDF：P1001 价格", session_id="web-public", output_format="auto"
                ),
                cache_scope="public-a",
            )
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0].question, "P1001 价格")
        self.assertEqual(result.answer, original.answer)
        self.assertEqual(result.session_id, "web-public")

    def test_download_csrf_signature_and_headers(self):
        preview = main.office_documents.create("public-a", content(), "pdf")
        with patch.object(main, "auth_service", object()):
            with self.assertRaises(HTTPException) as caught:
                main.download_office_document(
                    preview.id, OfficeDownloadRequest(format="pdf"), request()
                )
            self.assertEqual(caught.exception.status_code, 403)
            result = main.download_office_document(
                preview.id, OfficeDownloadRequest(format="pdf"), request(csrf=True)
            )
        self.assertTrue(result.body.startswith(b"%PDF"))
        self.assertEqual(result.headers["cache-control"], "private, no-store")
        self.assertIn("filename*=UTF-8", result.headers["content-disposition"])

    def test_asgi_unknown_and_invalid_format(self):
        async def run():
            with patch.object(main, "auth_service", None):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=main.app), base_url="http://public.test"
                ) as client:
                    missing = await client.post(
                        "/api/v1/chat/documents/no-file/download", json={"format": "pdf"}
                    )
                    invalid = await client.post(
                        "/api/v1/chat/documents/no-file/download", json={"format": "exe"}
                    )
                    self.assertEqual(missing.status_code, 410)
                    self.assertEqual(invalid.status_code, 422)

        asyncio.run(run())
