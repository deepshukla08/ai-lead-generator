"""Plain text out of an uploaded document.

PDF via pypdf; DOCX and PPTX by reading their XML directly (both are zip files
of XML, and the text runs are all we need). Anything else is read as UTF-8.
"""

import io
import re
import zipfile
from pathlib import PurePosixPath

from pypdf import PdfReader


class ExtractionFailed(Exception):
    pass


_TAG = re.compile(r"<[^>]+>")


def _office_xml_text(data: bytes, prefix: str) -> str:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ExtractionFailed("not a valid Office file") from exc
    parts: list[str] = []
    names = sorted(n for n in archive.namelist() if n.startswith(prefix) and n.endswith(".xml"))
    for name in names:
        # Bounded read: a zip bomb must not exhaust memory.
        xml = archive.open(name).read(5 * 1024 * 1024).decode("utf-8", errors="replace")
        xml = re.sub(r"</(w:p|a:p)>", "\n", xml)
        parts.append(_TAG.sub("", xml))
    return "\n".join(parts)


def extract_text(
    data: bytes, *, mime_type: str | None, filename: str | None, min_chars: int = 20
) -> str:
    suffix = PurePosixPath(filename or "").suffix.lower()
    mime = mime_type or ""
    if mime == "application/pdf" or suffix == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(data))
            text = "\n".join(page.extract_text() or "" for page in reader.pages[:100])
        except Exception as exc:  # pypdf raises many types for malformed files
            raise ExtractionFailed(f"could not read PDF: {exc.__class__.__name__}") from exc
    elif suffix == ".docx" or "wordprocessingml" in mime:
        text = _office_xml_text(data, "word/document")
    elif suffix == ".pptx" or "presentationml" in mime:
        text = _office_xml_text(data, "ppt/slides/slide")
    elif suffix in (".doc", ".ppt") or mime in (
        "application/msword",
        "application/vnd.ms-powerpoint",
    ):
        raise ExtractionFailed("legacy .doc/.ppt files are not supported; save as DOCX/PPTX or PDF")
    else:
        text = data.decode("utf-8", errors="replace")

    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < min_chars:
        raise ExtractionFailed("no readable text found")
    return text
