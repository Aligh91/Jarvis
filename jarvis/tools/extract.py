"""Text extraction for PDF, DOCX, XLSX/CSV, TXT/MD, and metadata for DWG."""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

TEXT_EXT = {".txt", ".md", ".csv", ".log", ".json", ".xml", ".html", ".htm", ".scr", ".lsp", ".py", ".ps1", ".ini",
            ".yaml", ".yml", ".rtf", ".eml", ".srt", ".vtt"}
DOC_EXT = {".pdf", ".docx", ".xlsx", ".xlsm", ".dxf"} | TEXT_EXT
CAD_EXT = {".dwg", ".dxf", ".dwt", ".dgn"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac", ".wma", ".mp4", ".mkv", ".webm", ".mov"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff"}


def extract_text(path: str | Path, max_chars: int = 2_000_000) -> str:
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".pdf":
        return _pdf(p, max_chars)
    if ext == ".docx":
        return _docx(p)[:max_chars]
    if ext in (".xlsx", ".xlsm"):
        return _xlsx(p, max_chars)
    if ext == ".csv":
        return _csv(p, max_chars)
    if ext == ".dxf":
        return _dxf_text(p, max_chars)
    if ext in TEXT_EXT:
        raw = p.read_bytes()[: max_chars * 2]
        for enc in ("utf-8", "cp1252", "latin-1"):
            try:
                return raw.decode(enc)[:max_chars]
            except UnicodeDecodeError:
                continue
    if ext == ".dwg":
        return _dwg_strings(p, max_chars)
    raise ValueError(f"Formato no soportado para extracción de texto: {ext}")


def _pdf(p: Path, max_chars: int) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(p))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as e:  # noqa: BLE001
            raise ValueError("PDF protegido con contraseña") from e
    parts, total = [], 0
    for n, page in enumerate(reader.pages, 1):
        try:
            t = page.extract_text() or ""
        except Exception:  # noqa: BLE001
            t = ""
        parts.append(f"\n[Página {n}]\n{t}")
        total += len(t)
        if total > max_chars:
            break
    text = "".join(parts)
    if len(text.strip()) < 20 * max(1, len(reader.pages)) and len(reader.pages) > 0:
        text += "\n[Aviso: el PDF parece escaneado (poco texto). Usa el análisis de imagen/OCR para mejores resultados.]"
    return text[:max_chars]


def _docx(p: Path) -> str:
    import docx

    d = docx.Document(str(p))
    parts = [para.text for para in d.paragraphs]
    for table in d.tables:
        for row in table.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(parts)


def _xlsx(p: Path, max_chars: int) -> str:
    import openpyxl

    wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
    out, total = [], 0
    for ws in wb.worksheets:
        out.append(f"\n[Hoja: {ws.title}]")
        for row in ws.iter_rows(values_only=True):
            vals = ["" if v is None else str(v) for v in row]
            if any(vals):
                line = " | ".join(vals)
                out.append(line)
                total += len(line)
                if total > max_chars:
                    break
    wb.close()
    return "\n".join(out)[:max_chars]


def _csv(p: Path, max_chars: int) -> str:
    raw = p.read_bytes()[: max_chars * 2].decode("utf-8", errors="replace")
    rows = csv.reader(io.StringIO(raw))
    return "\n".join(" | ".join(r) for r in rows)[:max_chars]


def _dxf_text(p: Path, max_chars: int) -> str:
    """Pull TEXT/MTEXT values out of an ASCII DXF without extra deps."""
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    texts = []
    for idx in range(len(lines) - 1):
        if lines[idx].strip() in ("1", "3") and idx > 0:
            val = lines[idx + 1].strip()
            if val and not re.fullmatch(r"[\d.\-]+", val):
                texts.append(re.sub(r"\\[A-Za-z][^;]*;|\\P|[{}]", " ", val))
    return "\n".join(texts)[:max_chars]


def _dwg_strings(p: Path, max_chars: int) -> str:
    """DWG is binary/proprietary; extract printable UTF-16/ASCII strings as a hint."""
    data = p.read_bytes()[:20_000_000]
    ascii_strings = re.findall(rb"[ -~]{6,}", data)
    utf16 = re.findall(rb"(?:[ -~]\x00){6,}", data)
    out = [s.decode("ascii", "ignore") for s in ascii_strings[:2000]]
    out += [s.decode("utf-16le", "ignore") for s in utf16[:2000]]
    return "\n".join(out)[:max_chars]


def file_kind(path: str | Path) -> str:
    ext = Path(path).suffix.lower()
    if ext in CAD_EXT:
        return "cad"
    if ext == ".pdf":
        return "pdf"
    if ext in (".xlsx", ".xlsm", ".xls", ".csv"):
        return "excel"
    if ext in (".docx", ".doc"):
        return "word"
    if ext in AUDIO_EXT:
        return "audio"
    if ext in IMAGE_EXT:
        return "image"
    if ext in (".blend",):
        return "blender"
    return "other"
