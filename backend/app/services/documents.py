"""PDF validation, text extraction and chunking."""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass

from pypdf import PdfReader

PDF_MAGIC = b"%PDF-"
ALLOWED_TYPES = {"application/pdf": "pdf", "text/plain": "txt", "text/markdown": "md"}
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class InvalidDocument(ValueError):
    pass


def validate_upload(filename: str, content_type: str, data: bytes, max_mb: int) -> str:
    if len(data) == 0:
        raise InvalidDocument("Empty file")
    if len(data) > max_mb * 1024 * 1024:
        raise InvalidDocument(f"File exceeds {max_mb} MB")
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if "word/document.xml" not in archive.namelist():
                    raise InvalidDocument("Not a Word document")
                if len(archive.infolist()) > 2000 or sum(i.file_size for i in archive.infolist()) > 50 * 1024 * 1024:
                    raise InvalidDocument("DOCX decompressed content exceeds the safety limit")
                if any(i.filename.endswith("vbaProject.bin") for i in archive.infolist()):
                    raise InvalidDocument("Macro-enabled documents are not supported")
        except zipfile.BadZipFile as e:
            raise InvalidDocument("Invalid DOCX archive") from e
        return DOCX_TYPE
    if ext == "pdf" or content_type == "application/pdf":
        if not data.startswith(PDF_MAGIC):
            raise InvalidDocument("File content is not a valid PDF")
        return "application/pdf"
    if ext in ("txt", "md"):
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as e:
            raise InvalidDocument("Text file must be UTF-8") from e
        return "text/markdown" if ext == "md" else "text/plain"
    raise InvalidDocument("Only PDF, DOCX, TXT and MD files are supported")


@dataclass
class PageText:
    page: int
    text: str


def extract_pages(data: bytes, content_type: str, *, strict: bool = False) -> list[PageText]:
    if content_type == DOCX_TYPE:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph
        from lxml.etree import XMLSyntaxError

        try:
            doc = Document(io.BytesIO(data))
            blocks = []
            for block in doc.iter_inner_content():
                if isinstance(block, Paragraph):
                    text = block.text
                    if block.style and block.style.name.startswith("Heading"):
                        text = "## " + text
                    if block.style and "quote" in block.style.name.lower():
                        text = "> " + text
                    blocks.append(text)
                elif isinstance(block, Table):
                    blocks.extend("| " + " | ".join(c.text for c in r.cells) + " |" for r in block.rows)
            return [PageText(1, "\n\n".join(blocks))]
        except (ValueError, KeyError, zipfile.BadZipFile, XMLSyntaxError) as e:
            raise InvalidDocument("Unreadable DOCX document") from e
    if content_type != "application/pdf":
        return [PageText(1, data.decode("utf-8"))]
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001
        raise InvalidDocument(f"Unreadable PDF: {e}") from e
    if reader.is_encrypted:
        raise InvalidDocument("Encrypted PDFs are not supported")
    if strict and len(reader.pages) > 250:
        raise InvalidDocument("Assessment extraction is limited to 250 PDF pages")
    pages = []
    extracted_chars = 0
    for i, p in enumerate(reader.pages, start=1):
        try:
            t = p.extract_text() or ""
        except Exception as e:  # noqa: BLE001
            if strict:
                raise InvalidDocument(f"Could not extract PDF page {i}; assessment stopped") from e
            t = ""
        t = re.sub(r"-\n(\w)", r"\1", t)  # de-hyphenate line breaks
        t = re.sub(r"[ \t]+", " ", t)
        extracted_chars += len(t)
        if strict and extracted_chars > 200_000:
            raise InvalidDocument("Extracted text exceeds the assessment character limit")
        pages.append(PageText(i, t.strip()))
    return pages


@dataclass
class Chunk:
    index: int
    page: int
    text: str


def chunk_pages(pages: list[PageText], target_words: int = 220, overlap_words: int = 40) -> list[Chunk]:
    """Paragraph-aware chunking that keeps page numbers for evidence locators."""
    chunks: list[Chunk] = []
    buf: list[str] = []
    buf_page = 1
    for pg in pages:
        for para in re.split(r"\n\s*\n|\n(?=[A-Z0-9])", pg.text):
            words = para.split()
            if not words:
                continue
            if not buf:
                buf_page = pg.page
            buf.extend(words)
            while len(buf) >= target_words:
                chunks.append(Chunk(len(chunks), buf_page, " ".join(buf[:target_words])))
                buf = buf[target_words - overlap_words:]
                buf_page = pg.page
    if len(buf) > 20 or (buf and not chunks):
        chunks.append(Chunk(len(chunks), buf_page, " ".join(buf)))
    return chunks


def guess_title(pages: list[PageText]) -> str | None:
    if not pages:
        return None
    for line in pages[0].text.splitlines()[:8]:
        line = line.strip()
        if 15 <= len(line) <= 250 and not line.lower().startswith(("arxiv", "doi", "http", "proceedings")):
            return line
    return None


DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+[^\s\"<>.,;)])", re.I)


def find_doi(pages: list[PageText]) -> str | None:
    for pg in pages[:2]:
        m = DOI_RE.search(pg.text)
        if m:
            return m.group(1).lower()
    return None
