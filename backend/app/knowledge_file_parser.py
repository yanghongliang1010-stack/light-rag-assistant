"""办公资料本地预览：有限输入、ZIP/XML、独立 CPU 预算；不发布或外发。"""

import io
import multiprocessing
import posixpath
import re
import threading
import xml.etree.ElementTree as ET
import zipfile
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import PurePosixPath

MAX_BYTES = 2_000_000
MAX_CHARACTERS = 200_000
_slots = threading.BoundedSemaphore(2)


class KnowledgeFileError(ValueError):
    pass


def _xml(archive, name):
    data = archive.read(name)
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise KnowledgeFileError("文件含不支持的 XML 声明。")
    return ET.fromstring(data)


def _excel_value(value, format_code, date1904):
    # 去掉文字常量和颜色／区域标记，避免把货币单位误判为日期。
    cleaned = re.sub(r'"[^"]*"|\\.|\[[^]]+\]', "", format_code).lower()
    date_part = bool(re.search(r"[yd]", cleaned))
    time_part = bool(re.search(r"[hs]", cleaned))
    if not value or not (date_part or time_part):
        return value
    try:
        days = float(value)
        if not date1904 and date_part and 60 <= days < 61:
            raise KnowledgeFileError("Excel 含无效的 1900 年闰日，请确认日期后重新导出。")
        epoch = datetime(1904, 1, 1) if date1904 else datetime(1899, 12, 30)
        if not date1904 and 0 < days < 60:
            days += 1
        result = epoch + timedelta(days=days)
        if re.search(r"\[(?:h|m|s)\]", format_code, re.I):
            seconds = round(float(value) * 86400)
            hours, seconds = divmod(seconds, 3600)
            minutes, seconds = divmod(seconds, 60)
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return (
            result.isoformat(sep=" ")
            if date_part and time_part
            else result.date().isoformat()
            if date_part
            else result.time().isoformat()
        )
    except (ValueError, OverflowError) as error:
        raise KnowledgeFileError("Excel 日期或时间值无效。") from error


def _office(data, kind):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 300 or sum(item.file_size for item in entries) > 8_000_000:
            raise KnowledgeFileError("文件展开后超过处理容量，请拆分资料。")
        if any(
            item.file_size > 3_000_000
            or item.flag_bits & 1
            or ".." in PurePosixPath(item.filename).parts
            for item in entries
        ):
            raise KnowledgeFileError("文件结构或容量不符合处理要求。")
        if kind == ".docx":
            root = _xml(archive, "word/document.xml")
            w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            body = root.find(w + "body")
            if body is None:
                raise KnowledgeFileError("Word 文件没有可读取正文。")
            result = []
            for block in body:
                if block.tag == w + "p":
                    result.append("".join(item.text or "" for item in block.iter(w + "t")))
                elif block.tag == w + "tbl":
                    for row in block.findall(w + "tr"):
                        result.append(
                            "\t".join(
                                "".join(item.text or "" for item in cell.iter(w + "t"))
                                for cell in row.findall(w + "tc")
                            )
                        )
            return "\n".join(result)
        s = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        relns = "{http://schemas.openxmlformats.org/package/2006/relationships}"
        relationships = _xml(archive, "xl/_rels/workbook.xml.rels")
        targets = {}
        for item in relationships.findall(relns + "Relationship"):
            if item.get("TargetMode") == "External":
                raise KnowledgeFileError("Excel 外部链接不参与知识导入。")
            target = item.get("Target", "")
            name = posixpath.normpath(
                target.lstrip("/") if target.startswith("/") else "xl/" + target
            )
            if not name.startswith("xl/"):
                raise KnowledgeFileError("Excel 工作表引用无效。")
            targets[item.get("Id")] = name
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            shared = [
                "".join(node.text or "" for node in item.iter(s + "t"))
                for item in _xml(archive, "xl/sharedStrings.xml").findall(s + "si")
            ]
        workbook = _xml(archive, "xl/workbook.xml")
        properties = workbook.find(s + "workbookPr")
        date1904 = properties is not None and properties.get("date1904") in {"1", "true"}
        formats = {
            **{index: "yyyy-mm-dd" for index in (*range(14, 18), *range(27, 37), *range(50, 59))},
            **{index: "hh:mm:ss" for index in range(18, 22)},
            22: "yyyy-mm-dd hh:mm:ss",
            45: "mm:ss",
            46: "[h]:mm:ss",
            47: "mm:ss",
        }
        styles = []
        if "xl/styles.xml" in archive.namelist():
            style_root = _xml(archive, "xl/styles.xml")
            formats.update(
                {
                    int(item.get("numFmtId")): item.get("formatCode", "")
                    for item in style_root.findall(s + "numFmts/" + s + "numFmt")
                }
            )
            styles = [
                formats.get(int(item.get("numFmtId", "0")), "")
                for item in style_root.findall(s + "cellXfs/" + s + "xf")
            ]
        sheets = workbook.findall(s + "sheets/" + s + "sheet")
        if len(sheets) > 20:
            raise KnowledgeFileError("工作表超过 20 个，请拆分文件。")
        result = []
        for sheet in sheets:
            reference = sheet.get(
                "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
            )
            root = _xml(archive, targets[reference])
            result.append("工作表：" + sheet.get("name", ""))
            for row in root.findall(s + "sheetData/" + s + "row"):
                cells = {}
                for cell in row.findall(s + "c"):
                    label = re.match(r"([A-Z]+)", cell.get("r", ""))
                    if label is None:
                        raise KnowledgeFileError("Excel 单元格引用无效。")
                    column = 0
                    for letter in label.group(1):
                        column = column * 26 + ord(letter) - 64
                    if column > 100:
                        raise KnowledgeFileError("Excel 表格超过 100 列。")
                    value = cell.find(s + "v")
                    text = value.text or "" if value is not None else ""
                    if cell.get("t") == "s":
                        if not 0 <= int(text) < len(shared):
                            raise KnowledgeFileError("Excel 共享文本引用无效。")
                        text = shared[int(text)]
                    elif cell.get("t") == "inlineStr":
                        text = "".join(item.text or "" for item in cell.iter(s + "t"))
                    elif cell.find(s + "f") is not None and not text:
                        raise KnowledgeFileError(
                            "Excel 公式缺少保存后的计算结果，请先在办公软件计算并保存。"
                        )
                    if cell.get("t", "n") == "n" and styles:
                        style = int(cell.get("s", "0"))
                        if not 0 <= style < len(styles):
                            raise KnowledgeFileError("Excel 单元格样式引用无效。")
                        text = _excel_value(text, styles[style], date1904)
                    cells[column] = text
                if cells:
                    result.append(
                        "\t".join(cells.get(index, "") for index in range(1, max(cells) + 1))
                    )
        return "\n".join(result)


def parse_knowledge_file(filename, data):
    if not data or len(data) > MAX_BYTES:
        raise KnowledgeFileError("资料文件为空或超过 2 MB。")
    extension = PurePosixPath(filename.lower()).suffix
    if extension == ".txt":
        text = data.decode("utf-8-sig")
    elif extension in {".docx", ".xlsx"}:
        text = _office(data, extension)
    elif extension == ".pdf":
        from pypdf import Configuration, PdfReader

        Configuration.zlib_maximum_output_length = 8_000_000
        if not data.startswith(b"%PDF-"):
            raise KnowledgeFileError("PDF 文件签名无效。")
        reader = PdfReader(io.BytesIO(data), strict=True)
        if reader.is_encrypted:
            raise KnowledgeFileError("请先解除 PDF 密码保护。")
        if len(reader.pages) > 50:
            raise KnowledgeFileError("PDF 超过 50 页，请拆分文件。")
        pages = []
        for page in reader.pages:
            content = page.get_contents()
            if content and len(content.get_data()) > 2_000_000:
                raise KnowledgeFileError("PDF 页面超过处理容量，请拆分文件。")
            extracted = page.extract_text() or ""
            if not extracted.strip():
                raise KnowledgeFileError(
                    "PDF 含无文字页面，请先提供可复制文字的版本；当前不执行 OCR。"
                )
            pages.append(extracted)
        text = "\n\n".join(pages)
    else:
        raise KnowledgeFileError("请选择 TXT、PDF、DOCX 或 XLSX 文件。")
    text = text.strip()
    if not text or len(text) > MAX_CHARACTERS:
        raise KnowledgeFileError("提取正文为空或超过 200,000 字符，请拆分文件。")
    return text


def _child(sender, filename, data):
    try:
        import logging

        logging.disable(logging.CRITICAL)
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (5, 6))
        sender.send({"text": parse_knowledge_file(filename, data)})
    except KnowledgeFileError as error:
        sender.send({"error": str(error)})
    except Exception:
        sender.send({"error": "文件无法解析，请检查格式或重新导出。"})
    finally:
        sender.close()


def preview_knowledge_file(filename, data):
    if len(data) > MAX_BYTES:
        raise KnowledgeFileError("资料文件超过 2 MB。")
    if not _slots.acquire(blocking=False):
        raise KnowledgeFileError("资料解析繁忙，请稍后重试。")
    receiver = sender = process = None
    try:
        context = multiprocessing.get_context("spawn")
        receiver, sender = context.Pipe(duplex=False)
        process = context.Process(target=_child, args=(sender, filename, data), daemon=True)
        process.start()
        sender.close()
        if not receiver.poll(10):
            raise KnowledgeFileError("资料解析超时，请拆分文件后重试。")
        try:
            result = receiver.recv()
        except EOFError as error:
            raise KnowledgeFileError("资料超过处理预算，请拆分文件后重试。") from error
        if "error" in result:
            raise KnowledgeFileError(result["error"])
        return {"text": result["text"], "character_count": len(result["text"])}
    except (OSError, RuntimeError) as error:
        raise KnowledgeFileError("资料解析服务无法启动，请稍后重试。") from error
    finally:
        try:
            if process is not None and process.pid:
                process.join(0.2)
                if process.is_alive():
                    process.terminate()
                    process.join(1)
                if process.is_alive():
                    process.kill()
                    process.join(1)
                if not process.is_alive():
                    process.close()
        finally:
            for pipe in (receiver, sender):
                if pipe is not None:
                    with suppress(OSError):
                        pipe.close()
            _slots.release()
