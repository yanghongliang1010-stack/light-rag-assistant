"""纯本地办公解析：正文、表格、恶意结构与容量边界。"""

import io
import unittest
import zipfile
from datetime import datetime
from unittest.mock import patch

from app.knowledge_file_parser import (
    KnowledgeFileError,
    parse_knowledge_file,
    preview_knowledge_file,
)
from app.office_documents import OfficeContent, render_xlsx
from app.schemas import OfficeTableResponse
from pypdf import PdfWriter
from reportlab.pdfgen import canvas


def word_archive(xml):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", xml)
    return data.getvalue()


class KnowledgeFileParserTests(unittest.TestCase):
    def test_excel_1900_and_1904_date_systems_preserve_civil_dates(self):
        import xlsxwriter

        for date1904 in (False, True):
            with self.subTest(date1904=date1904):
                data = io.BytesIO()
                workbook = xlsxwriter.Workbook(data, {"in_memory": True, "date_1904": date1904})
                sheet = workbook.add_worksheet()
                sheet.write_datetime(
                    0, 0, datetime(2026, 10, 7), workbook.add_format({"num_format": "yyyy-mm-dd"})
                )
                sheet.write_datetime(
                    0,
                    1,
                    datetime(2026, 10, 7, 9, 30),
                    workbook.add_format({"num_format": "yyyy-mm-dd hh:mm:ss"}),
                )
                workbook.close()
                text = parse_knowledge_file("public.xlsx", data.getvalue())
                self.assertIn("2026-10-07\t2026-10-07 09:30:00", text)

    def test_excel_duration_and_plain_numbers_are_not_confused(self):
        from app.knowledge_file_parser import _excel_value

        self.assertEqual(_excel_value("1.5", "[h]:mm:ss", False), "36:00:00")
        self.assertEqual(_excel_value("12.5", "0.00", False), "12.5")
        self.assertEqual(_excel_value("12.5", '[Red]0.00 "USD"', False), "12.5")
        with self.assertRaises(KnowledgeFileError):
            _excel_value("60", "yyyy-mm-dd", False)

    def test_utf8_bom_and_unicode(self):
        self.assertEqual(
            parse_knowledge_file("public.TXT", "\ufeff公开说明：验收正常。".encode()),
            "公开说明：验收正常。",
        )

    def test_docx_paragraphs_and_table_preserve_cell_order(self):
        xml = '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>授权规则</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>商品</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>价格</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>'
        self.assertEqual(
            parse_knowledge_file("public.docx", word_archive(xml)), "授权规则\n商品\t价格"
        )

    def test_xlsx_preserves_sheet_headers_rows_and_numbers(self):
        data = render_xlsx(
            OfficeContent(
                title="公开表格",
                question="公开表格",
                answer="",
                sources=[],
                kind="provided",
                tables=[
                    OfficeTableResponse(
                        title="目录",
                        columns=["名称", "价格", "备注"],
                        rows=[["公开商品", 12.5, "说明"]],
                        total_rows=1,
                    )
                ],
            )
        )
        text = parse_knowledge_file("public.xlsx", data)
        self.assertIn("名称\t价格\t备注", text)
        self.assertIn("公开商品\t12.5\t说明", text)

    def test_pdf_text_and_order(self):
        data = io.BytesIO()
        pdf = canvas.Canvas(data)
        pdf.drawString(40, 700, "Public synthetic first page")
        pdf.showPage()
        pdf.drawString(40, 700, "Public synthetic second page")
        pdf.save()
        text = parse_knowledge_file("public.pdf", data.getvalue())
        self.assertLess(text.index("first"), text.index("second"))

    def test_image_only_or_empty_pdf_rejected_without_fake_content(self):
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        data = io.BytesIO()
        writer.write(data)
        with self.assertRaisesRegex(KnowledgeFileError, "OCR"):
            parse_knowledge_file("public.pdf", data.getvalue())

    def test_encrypted_pdf_rejected(self):
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.encrypt("public-test")
        data = io.BytesIO()
        writer.write(data)
        with self.assertRaisesRegex(KnowledgeFileError, "密码"):
            parse_knowledge_file("public.pdf", data.getvalue())

    def test_page_limit_rejected(self):
        writer = PdfWriter()
        for _ in range(51):
            writer.add_blank_page(width=100, height=100)
        data = io.BytesIO()
        writer.write(data)
        with self.assertRaisesRegex(KnowledgeFileError, "50"):
            parse_knowledge_file("public.pdf", data.getvalue())

    def test_doctype_and_entities_rejected(self):
        with self.assertRaisesRegex(KnowledgeFileError, "XML"):
            parse_knowledge_file(
                "public.docx", word_archive('<!DOCTYPE x [<!ENTITY a "x">]><x>&a;</x>')
            )

    def test_zip_bomb_metadata_rejected_before_expansion(self):
        with self.assertRaisesRegex(KnowledgeFileError, "容量"):
            parse_knowledge_file("public.docx", word_archive("a" * 8_000_001))

    def test_zip_traversal_rejected(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("../public.txt", "public")
        with self.assertRaisesRegex(KnowledgeFileError, "结构"):
            parse_knowledge_file("public.docx", data.getvalue())

    def test_empty_oversized_and_unsupported_rejected(self):
        for filename, data in [
            ("public.txt", b""),
            ("public.txt", b"x" * 2_000_001),
            ("public.exe", b"public"),
        ]:
            with (
                self.subTest(filename=filename, size=len(data)),
                self.assertRaises(KnowledgeFileError),
            ):
                parse_knowledge_file(filename, data)

    def test_character_limit_counts_unicode_not_only_bytes(self):
        with self.assertRaisesRegex(KnowledgeFileError, "200,000"):
            parse_knowledge_file("public.txt", ("中" * 200001).encode())

    def test_child_process_preview_is_bounded_and_returns_only_content(self):
        self.assertEqual(
            preview_knowledge_file("public.txt", "公开正文".encode()),
            {"text": "公开正文", "character_count": 4},
        )

    def test_child_process_normalizes_corrupt_input_errors(self):
        with self.assertRaisesRegex(KnowledgeFileError, "无法解析"):
            preview_knowledge_file("public.xlsx", b"invalid-public")

    def test_pipe_creation_failure_releases_admission_for_following_requests(self):
        with patch("app.knowledge_file_parser.multiprocessing.get_context") as factory:
            factory.return_value.Pipe.side_effect = OSError("synthetic-descriptor-pressure")
            for _ in range(2):
                with self.assertRaisesRegex(KnowledgeFileError, "无法启动"):
                    preview_knowledge_file("public.txt", b"public")
        self.assertEqual(preview_knowledge_file("public.txt", b"public")["text"], "public")
