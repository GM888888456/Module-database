from __future__ import annotations

import hashlib
import re
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from io import BytesIO
from pathlib import PurePath
from xml.etree import ElementTree

import jieba
from pypdf import PdfReader


MAX_DOCUMENT_BYTES = 25 * 1024 * 1024
MAX_ARCHIVE_EXPANDED_BYTES = 100 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 5000
MAX_PDF_PAGES = 10000
CHUNK_TARGET_CHARS = 1800
CHUNK_OVERLAP_CHARS = 180
SUPPORTED_EXTENSIONS = {".txt", ".md", ".markdown", ".html", ".htm", ".pdf", ".docx", ".epub", ".csv", ".json", ".xml"}


@dataclass(frozen=True)
class ExtractedSection:
    text: str
    page: int | None = None
    title: str | None = None


@dataclass(frozen=True)
class ExtractedDocument:
    sha256: str
    byte_size: int
    parser_name: str
    parser_version: str
    sections: tuple[ExtractedSection, ...]


class _TextHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self.skip_depth += 1
        elif tag in {"p", "div", "section", "article", "h1", "h2", "h3", "li", "tr", "br"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self.skip_depth:
            self.skip_depth -= 1
        elif tag in {"p", "div", "section", "article", "h1", "h2", "h3", "li", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip_depth:
            self.parts.append(data)


def _clean(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _xml_text(raw: bytes, tags: set[str]) -> str:
    root = ElementTree.fromstring(raw)
    values = []
    for node in root.iter():
        local = node.tag.rsplit("}", 1)[-1].lower()
        if local in tags and node.text and node.text.strip():
            values.append(node.text.strip())
    return "\n".join(values)



def _safe_archive_infos(archive: zipfile.ZipFile):
    infos = archive.infolist()
    if len(infos) > MAX_ARCHIVE_ENTRIES:
        raise ValueError("archive_contains_too_many_entries")
    if sum(info.file_size for info in infos) > MAX_ARCHIVE_EXPANDED_BYTES:
        raise ValueError("archive_expands_beyond_100_mib")
    return infos


def extract_document(file_name: str, raw: bytes) -> ExtractedDocument:
    if not raw:
        raise ValueError("empty_document")
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise ValueError("document_exceeds_25_mib_limit")
    ext = PurePath(file_name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError("unsupported_document_type")
    sections: list[ExtractedSection] = []

    if ext == ".pdf":
        reader = PdfReader(BytesIO(raw), strict=False)
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ValueError("pdf_contains_too_many_pages")
        for number, page in enumerate(reader.pages, start=1):
            text = _clean(page.extract_text() or "")
            if text:
                sections.append(ExtractedSection(text=text, page=number))
        parser_name, parser_version = "pypdf", "5.x"
    elif ext == ".docx":
        with zipfile.ZipFile(BytesIO(raw)) as archive:
            _safe_archive_infos(archive)
            text = _xml_text(archive.read("word/document.xml"), {"t"})
        if text.strip():
            sections.append(ExtractedSection(_clean(text)))
        parser_name, parser_version = "python-stdlib-zip+xml", "1"
    elif ext == ".epub":
        with zipfile.ZipFile(BytesIO(raw)) as archive:
            infos = _safe_archive_infos(archive)
            names = sorted(info.filename for info in infos if info.filename.lower().endswith((".xhtml", ".html", ".htm")))
            for name in names:
                parser = _TextHTMLParser()
                parser.feed(archive.read(name).decode("utf-8", errors="replace"))
                text = _clean("".join(parser.parts))
                if text:
                    sections.append(ExtractedSection(text=text, title=PurePath(name).name))
        parser_name, parser_version = "python-stdlib-epub-html", "1"
    elif ext in {".html", ".htm"}:
        parser = _TextHTMLParser()
        parser.feed(raw.decode("utf-8-sig", errors="replace"))
        text = _clean("".join(parser.parts))
        sections.append(ExtractedSection(text=text))
        parser_name, parser_version = "python-stdlib-html", "1"
    elif ext == ".xml":
        text = _clean(_xml_text(raw, {"title", "h1", "h2", "h3", "p", "text", "description"}))
        sections.append(ExtractedSection(text=text))
        parser_name, parser_version = "python-stdlib-xml", "1"
    else:
        text = _clean(raw.decode("utf-8-sig", errors="replace"))
        sections.append(ExtractedSection(text=text))
        parser_name, parser_version = "python-stdlib-text", "1"

    sections = [section for section in sections if section.text]
    if not sections:
        raise ValueError("no_extractable_text_scanned_pdf_requires_local_ocr")
    return ExtractedDocument(
        sha256=hashlib.sha256(raw).hexdigest(),
        byte_size=len(raw),
        parser_name=parser_name,
        parser_version=parser_version,
        sections=tuple(sections),
    )


def tokenize_local_text(text: str) -> list[str]:
    """Tokenize Chinese and mixed-language text locally; never downloads a model."""
    tokens = []
    seen = set()
    for raw_token in jieba.cut_for_search(text, HMM=False):
        token = re.sub(r"[^0-9A-Za-z_\\u4e00-\\u9fff]+", "", raw_token).strip()
        if token and token not in seen:
            seen.add(token)
            tokens.append(token)
    return tokens


def chunk_document(document: ExtractedDocument):
    chunks = []
    global_offset = 0
    index = 0
    for section in document.sections:
        text = section.text
        start = 0
        while start < len(text):
            hard_end = min(len(text), start + CHUNK_TARGET_CHARS)
            end = hard_end
            if hard_end < len(text):
                boundary = max(text.rfind("\n", start + CHUNK_TARGET_CHARS // 2, hard_end),
                               text.rfind("。", start + CHUNK_TARGET_CHARS // 2, hard_end),
                               text.rfind(". ", start + CHUNK_TARGET_CHARS // 2, hard_end))
                if boundary > start:
                    end = boundary + 1
            piece = text[start:end].strip()
            if piece:
                chunks.append({
                    "chunk_index": index,
                    "section_title": section.title,
                    "page_start": section.page,
                    "page_end": section.page,
                    "character_start": global_offset + start,
                    "character_end": global_offset + end,
                    "content": piece,
                    "search_text": " ".join(tokenize_local_text(piece)),
                })
                index += 1
            if end >= len(text):
                break
            start = max(start + 1, end - CHUNK_OVERLAP_CHARS)
        global_offset += len(text) + 1
    return chunks
