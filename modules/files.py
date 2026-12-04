"""Pengolahan file upload: simpan, deteksi jenis, ekstraksi konten."""
import io
import os
import zipfile

from docx import Document
from pypdf import PdfReader
import openpyxl
from pptx import Presentation

from modules.config import MAX_EXTRACT_CHARS
from modules.db import (
    save_file_hybrid,
    get_folder_category,
    STORAGE_SUBDIRS,
)

MAX_OOXML_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MB batas total isi tak terkompresi
MAX_OOXML_COMPRESSION_RATIO = 100.0              # Maksimal rasio kompresi 100x


def _validate_ooxml_zip_safe(file_bytes: bytes) -> None:
    """Inspeksi zip OOXML (.docx/.xlsx/.pptx) terhadap serangan zip-bomb sebelum diparsing."""
    compressed_total = max(1, len(file_bytes))
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes), "r") as zf:
            total_uncompressed = 0
            for info in zf.infolist():
                if info.file_size < 0:
                    raise ValueError("Ukuran entri arsip ZIP tidak valid.")
                total_uncompressed += info.file_size
                if total_uncompressed > MAX_OOXML_UNCOMPRESSED_BYTES:
                    raise ValueError(
                        f"Arsip ditolak (zip-bomb guard): ukuran tak terkompresi melebihi {MAX_OOXML_UNCOMPRESSED_BYTES // (1024 * 1024)} MB."
                    )
            ratio = total_uncompressed / compressed_total
            if ratio > MAX_OOXML_COMPRESSION_RATIO:
                raise ValueError(
                    f"Arsip ditolak (zip-bomb guard): rasio kompresi terlalu ekstrem ({ratio:.1f}x > {MAX_OOXML_COMPRESSION_RATIO:.0f}x)."
                )
    except zipfile.BadZipFile:
        raise ValueError("Berkas OOXML rusak atau bukan arsip ZIP yang valid.")


def save_uploaded_file(
    filename: str,
    file_bytes: bytes,
    mime_type: str = "",
    uploader_id: str = "default",
    platform: str = "web",
) -> str:
    """Menyimpan file yang diupload ke storage terpisah berdasarkan folder kategori
    dengan deduplikasi hash SHA-256 dan pencatatan ke files.db.
    Mengembalikan path fisik tempat file disimpan.
    """
    res = save_file_hybrid(
        filename=filename,
        file_bytes=file_bytes,
        mime_type=mime_type,
        uploader_id=uploader_id,
        platform=platform,
    )
    return res["stored_path"]


def detect_file_info(filename: str, mime_type: str = "") -> dict:
    """Mendeteksi kategori detail dan subfolder penyimpanan fisik file."""
    ext = os.path.splitext(filename)[1].lower()
    folder_cat = get_folder_category(filename, mime_type)

    image_exts = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg"}
    code_exts = {
        ".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".htm", ".css", ".scss",
        ".json", ".xml", ".yaml", ".yml", ".c", ".cpp", ".h", ".hpp", ".cs",
        ".java", ".php", ".rb", ".go", ".rs", ".sh", ".bash", ".bat", ".cmd",
        ".ps1", ".sql", ".ini", ".env", ".toml", ".vue", ".svelte", ".dart",
        ".lua", ".swift", ".kt",
    }

    if ext in image_exts or (mime_type and mime_type.startswith("image/")):
        category = "image"
        description = f"File Gambar ({ext.upper() if ext else mime_type})"
    elif ext == ".pdf" or mime_type == "application/pdf":
        category = "pdf"
        description = "Dokumen PDF"
    elif ext in {".docx", ".doc"}:
        category = "word"
        description = f"Dokumen Microsoft Word ({ext.upper()})"
    elif ext in {".xlsx", ".xls", ".csv", ".tsv"}:
        category = "excel"
        description = f"Data Spreadsheet / Excel ({ext.upper()})"
    elif ext in {".pptx", ".ppt"}:
        category = "powerpoint"
        description = f"Presentasi PowerPoint ({ext.upper()})"
    elif ext in code_exts:
        category = "code"
        description = f"File Kode Sumber ({ext.upper()})"
    elif ext in {".txt", ".md", ".markdown", ".log", ".rtf"}:
        category = "text"
        description = f"File Dokumen Teks ({ext.upper()})"
    else:
        category = "other"
        description = f"Berkas Data ({ext.upper() if ext else 'Unknown'})"

    return {
        "category": category,
        "folder_category": folder_cat,
        "extension": ext,
        "description": description,
    }


def extract_file_content(filepath: str, filename: str, file_bytes: bytes, category: str) -> str:
    """Mengekstrak isi dokumen/kode/spreadsheet menjadi teks yang siap dibaca AI."""
    max_chars = MAX_EXTRACT_CHARS

    try:
        if category == "pdf":
            reader = PdfReader(io.BytesIO(file_bytes))
            total_pages = len(reader.pages)
            extracted_pages = []
            for i, page in enumerate(reader.pages):
                page_text = page.extract_text() or ""
                if page_text.strip():
                    extracted_pages.append(f"--- [Halaman {i + 1}] ---\n{page_text.strip()}")

            combined = "\n\n".join(extracted_pages)
            if not combined.strip():
                return f"[PDF terdeteksi ({total_pages} halaman), namun halaman berupa gambar/scan atau tidak memiliki teks yang dapat disalin langsung.]"
            if len(combined) > max_chars:
                combined = combined[:max_chars] + f"\n\n[Catatan: Teks PDF dipotong karena melebihi batas {max_chars} karakter]"
            return f"[Total Halaman: {total_pages}]\n\n" + combined

        elif category == "word":
            if filename.lower().endswith(".docx"):
                _validate_ooxml_zip_safe(file_bytes)
                doc = Document(io.BytesIO(file_bytes))
                paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]

                table_texts = []
                for t_idx, table in enumerate(doc.tables):
                    rows = []
                    for row in table.rows:
                        row_vals = [cell.text.strip() for cell in row.cells]
                        rows.append(" | ".join(row_vals))
                    if rows:
                        table_texts.append(f"[Tabel {t_idx + 1}]:\n" + "\n".join(rows))

                combined = "\n\n".join(paragraphs)
                if table_texts:
                    combined += "\n\n" + "\n\n".join(table_texts)

                if not combined.strip():
                    return "[Dokumen Word kosong atau tidak memiliki teks terdeteksi.]"
                if len(combined) > max_chars:
                    combined = combined[:max_chars] + f"\n\n[Catatan: Teks dipotong karena melebihi {max_chars} karakter]"
                return combined
            else:
                # Format .doc lama
                text = file_bytes.decode("latin-1", errors="ignore")
                readable = "".join([c for c in text if c.isprintable() or c in "\n\r\t"])
                return readable[:max_chars]

        elif category == "excel":
            ext = os.path.splitext(filename)[1].lower()
            if ext in {".csv", ".tsv"}:
                text = file_bytes.decode("utf-8", errors="replace")
                lines = text.splitlines()
                preview = lines[:100]
                res = "\n".join(preview)
                if len(lines) > 100:
                    res += f"\n... (Total {len(lines)} baris data)"
                return res
            else:
                _validate_ooxml_zip_safe(file_bytes)
                wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
                sheets_data = []
                for sheet_name in wb.sheetnames[:5]:
                    ws = wb[sheet_name]
                    rows_preview = []
                    for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
                        if r_idx >= 50:
                            rows_preview.append(f"... (Dipratinjau 50 baris dari total {ws.max_row} baris)")
                            break
                        row_vals = [str(v) if v is not None else "" for v in row]
                        if any(row_vals):
                            rows_preview.append(" | ".join(row_vals))
                    sheets_data.append(f"=== Sheet: {sheet_name} ===\n" + "\n".join(rows_preview))
                return "\n\n".join(sheets_data)

        elif category == "powerpoint":
            _validate_ooxml_zip_safe(file_bytes)
            prs = Presentation(io.BytesIO(file_bytes))
            slide_texts = []
            for s_idx, slide in enumerate(prs.slides):
                s_lines = []
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        for paragraph in shape.text_frame.paragraphs:
                            t = "".join(run.text for run in paragraph.runs).strip()
                            if t:
                                s_lines.append(t)
                if s_lines:
                    slide_texts.append(f"--- [Slide {s_idx + 1}] ---\n" + "\n".join(s_lines))
            combined = "\n\n".join(slide_texts)
            if not combined.strip():
                return f"[Presentasi PowerPoint terdeteksi ({len(prs.slides)} slide), tanpa teks langsung.]"
            if len(combined) > max_chars:
                combined = combined[:max_chars] + f"\n\n[Catatan: Teks dipotong karena melebihi {max_chars} karakter]"
            return f"[Total Slide: {len(prs.slides)}]\n\n" + combined

        elif category in {"code", "text"}:
            for encoding in ("utf-8", "utf-8-sig", "latin-1", "cp1252"):
                try:
                    text = file_bytes.decode(encoding)
                    if len(text) > max_chars:
                        text = text[:max_chars] + f"\n\n[Catatan: Isi file dipotong karena melebihi {max_chars} karakter]"
                    return text
                except UnicodeDecodeError:
                    continue
            return "[Gagal mendekode teks dari file ini]"

        else:
            # Fallback untuk file biner lain
            for encoding in ("utf-8", "latin-1"):
                try:
                    text = file_bytes.decode(encoding)
                    printable = "".join([c for c in text[:2000] if c.isprintable() or c in "\n\t"])
                    if len(printable) > 200:
                        return printable
                except Exception:
                    pass
            return f"[File biner/arsip {filename} berukuran {len(file_bytes)} byte. Disimpan di server tanpa ekstraksi teks.]"

    except Exception as ex:
        print(f"Error ekstraksi konten file ({filename}): {ex}")
        return f"[Gagal mengekstrak isi file secara mendalam: {ex}]"
