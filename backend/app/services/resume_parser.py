import io
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from typing import Dict, Any, Optional
from fastapi import HTTPException
from app.utils.logger import logger

try:
    import pypdf
except ImportError:
    pypdf = None

try:
    import docx
except ImportError:
    docx = None


def clean_extracted_text(text: str) -> str:
    """Normalize whitespace and remove non-printable characters."""
    if not text:
        return ""
    # Replace non-breaking spaces and carriage returns
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    # Replace sequences of empty lines with at most 2 newlines
    text = re.sub(r"\n{3,}", "\n\n", text)
    # Strip trailing and leading whitespace
    return text.strip()


def extract_text_from_pdf(file_bytes: bytes) -> str:
    """
    Extract text from a PDF file using pypdf, with error handling.
    """
    if not pypdf:
        raise HTTPException(
            status_code=500,
            detail="PDF parsing library (pypdf) is not available on server.",
        )

    try:
        pdf_stream = io.BytesIO(file_bytes)
        reader = pypdf.PdfReader(pdf_stream)
        
        extracted_pages = []
        for idx, page in enumerate(reader.pages):
            try:
                page_text = page.extract_text() or ""
                if page_text.strip():
                    extracted_pages.append(page_text.strip())
            except Exception as page_err:
                logger.warning(f"Failed extracting text from PDF page {idx+1}: {page_err}")

        full_text = "\n\n".join(extracted_pages)
        return clean_extracted_text(full_text)
    except Exception as e:
        logger.error(f"Error parsing PDF: {str(e)}")
        raise HTTPException(
            status_code=400,
            detail=f"Unable to read PDF file. It might be corrupted or encrypted: {str(e)}",
        )


def extract_text_from_docx_zip(file_bytes: bytes) -> str:
    """
    Fallback parser using Python's standard zipfile and xml parsing.
    Extracts text from word/document.xml without external dependencies.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as docx_zip:
            xml_content = docx_zip.read("word/document.xml")
            tree = ET.fromstring(xml_content)
            
            # XML namespace for WordprocessingML
            namespaces = {
                "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
            }
            
            paragraphs = []
            for p in tree.iterfind(".//w:p", namespaces):
                texts = [node.text for node in p.iterfind(".//w:t", namespaces) if node.text]
                if texts:
                    paragraphs.append("".join(texts))
            
            return clean_extracted_text("\n".join(paragraphs))
    except Exception as e:
        logger.warning(f"Zipfile/XML docx fallback parsing failed: {e}")
        return ""


def extract_text_from_docx(file_bytes: bytes) -> str:
    """
    Extract text from a .docx file using python-docx, including tables and paragraphs.
    Falls back to direct XML extraction if python-docx encounters an issue.
    """
    text_parts = []
    
    if docx:
        try:
            doc = docx.Document(io.BytesIO(file_bytes))
            # Extract paragraphs
            for para in doc.paragraphs:
                if para.text and para.text.strip():
                    text_parts.append(para.text.strip())
            
            # Extract table cells (resumes often use tables for layouts)
            for table in doc.tables:
                for row in table.rows:
                    row_texts = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if row_texts:
                        text_parts.append(" | ".join(dict.fromkeys(row_texts)))  # dedupe merged cells
            
            extracted = "\n".join(text_parts)
            if extracted.strip():
                return clean_extracted_text(extracted)
        except Exception as e:
            logger.warning(f"python-docx extraction failed, falling back to zipfile extraction: {e}")

    # Fallback to pure zipfile XML extraction
    fallback_text = extract_text_from_docx_zip(file_bytes)
    if fallback_text.strip():
        return fallback_text

    raise HTTPException(
        status_code=400,
        detail="Unable to parse .docx file. Please ensure it is a valid Microsoft Word document.",
    )


def extract_text_from_txt(file_bytes: bytes) -> str:
    """Extract text from plain text or markdown resume."""
    for encoding in ["utf-8", "latin-1", "utf-16", "cp1252"]:
        try:
            return clean_extracted_text(file_bytes.decode(encoding))
        except UnicodeDecodeError:
            continue
    raise HTTPException(status_code=400, detail="Unable to decode text file. Ensure it is UTF-8 encoded.")


def parse_resume_file(filename: str, file_bytes: bytes) -> Dict[str, Any]:
    """
    Main extraction dispatcher for resume files (.pdf, .docx, .txt).
    Returns extracted raw text and metadata.
    """
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    max_size_bytes = 15 * 1024 * 1024  # 15 MB
    if len(file_bytes) > max_size_bytes:
        raise HTTPException(
            status_code=400,
            detail="File size exceeds maximum allowed limit (15 MB).",
        )

    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in [".pdf", ".docx", ".txt", ".md"]:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '{ext}'. Please upload a .pdf, .docx, or .txt file.",
        )

    raw_text = ""
    if ext == ".pdf":
        raw_text = extract_text_from_pdf(file_bytes)
    elif ext == ".docx":
        raw_text = extract_text_from_docx(file_bytes)
    elif ext in [".txt", ".md"]:
        raw_text = extract_text_from_txt(file_bytes)

    word_count = len(re.findall(r"\b\w+\b", raw_text))
    char_count = len(raw_text)

    # Detect if PDF might be scanned or image-only
    is_scanned_or_empty = False
    warning_message = None
    if word_count < 30:
        is_scanned_or_empty = True
        warning_message = (
            "Very little or no readable text was detected. "
            "If your resume is a scanned image, please upload a searchable PDF or DOCX file."
        )

    logger.info(
        f"Parsed resume '{filename}' ({ext}): {char_count} chars, {word_count} words. Scanned/empty warning: {is_scanned_or_empty}"
    )

    return {
        "raw_text": raw_text,
        "filename": filename,
        "extension": ext,
        "char_count": char_count,
        "word_count": word_count,
        "is_scanned_or_empty": is_scanned_or_empty,
        "warning": warning_message,
    }
