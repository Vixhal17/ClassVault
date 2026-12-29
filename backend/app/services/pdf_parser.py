import re
from typing import List, Tuple, Optional
import pymupdf

from app.core.config import get_settings
from app.services.vector_store import DocumentChunk

settings = get_settings()


class PermanentPdfError(Exception):
    """Errors that should NOT be retried (corrupt, encrypted, empty/scanned)."""
    pass


class TransientPdfError(Exception):
    """Errors that can be retried (network glitches, timeouts)."""
    pass


def clean_text(text: str) -> str:
    """Normalize whitespace and remove zero-width / non-printable obfuscation characters."""
    if not text:
        return ""
    # Strip zero-width & BOM characters often used to obfuscate prompt injections
    text = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]", "", text)
    # Replace non-breaking spaces and tabs with standard space
    text = text.replace("\xa0", " ").replace("\t", " ")
    # Replace multiple spaces/newlines with single space/newline
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def chunk_page_text(
    text: str,
    chunk_size: Optional[int] = None,
    overlap: Optional[int] = None,
) -> List[str]:
    """
    Split page text into chunks of at most `chunk_size` tokens with `overlap` tokens overlap,
    counting tokens using the configured embedding model's own tokenizer.
    """
    if chunk_size is None:
        chunk_size = settings.CHUNK_SIZE
    if overlap is None:
        overlap = settings.CHUNK_OVERLAP

    text = clean_text(text)
    if not text:
        return []

    from app.services.vector_store import EmbeddingService
    embedder = EmbeddingService.get_instance()

    if embedder.count_tokens(text) <= chunk_size:
        return [text]

    # Split into clean paragraphs and sentences
    raw_segments = re.split(r'(\n\n+|(?<=[.!?])\s+)', text)
    segments: List[str] = []
    i = 0
    while i < len(raw_segments):
        seg = raw_segments[i]
        if i + 1 < len(raw_segments):
            seg += raw_segments[i + 1]
            i += 2
        else:
            i += 1
        if seg.strip():
            # If a single segment exceeds chunk_size, split by words
            if embedder.count_tokens(seg) > chunk_size:
                words = seg.split(" ")
                curr_word_seg: List[str] = []
                for w in words:
                    test_seg = " ".join(curr_word_seg + [w])
                    if embedder.count_tokens(test_seg) > chunk_size and curr_word_seg:
                        segments.append(" ".join(curr_word_seg))
                        curr_word_seg = [w]
                    else:
                        curr_word_seg.append(w)
                if curr_word_seg:
                    segments.append(" ".join(curr_word_seg))
            else:
                segments.append(seg)

    chunks: List[str] = []
    seg_idx = 0
    n = len(segments)

    while seg_idx < n:
        curr_chunk_segs: List[str] = []
        curr_tokens = 0
        end_idx = seg_idx

        while end_idx < n:
            seg = segments[end_idx]
            seg_tok = embedder.count_tokens(seg)
            if curr_tokens + seg_tok > chunk_size and curr_chunk_segs:
                break
            curr_chunk_segs.append(seg)
            curr_tokens = embedder.count_tokens(" ".join(curr_chunk_segs))
            end_idx += 1

        chunk_str = " ".join(s.strip() for s in curr_chunk_segs if s.strip()).strip()
        if chunk_str:
            chunks.append(chunk_str)

        if end_idx >= n:
            break

        # Calculate overlap step-back
        overlap_tokens = 0
        step_back_idx = end_idx
        while step_back_idx > seg_idx:
            prev_seg = segments[step_back_idx - 1]
            tok = embedder.count_tokens(prev_seg)
            if overlap_tokens + tok > overlap:
                break
            overlap_tokens += tok
            step_back_idx -= 1

        # Advance at least one segment to avoid infinite loop
        seg_idx = max(step_back_idx, seg_idx + 1)

    return chunks


def extract_and_chunk_pdf(
    pdf_bytes: bytes,
    course_id: str,
    unit_id: str,
    file_id: str,
    file_name: str,
    max_pages: int = 150,
    chunk_size: Optional[int] = None,
    overlap: Optional[int] = None,
) -> Tuple[int, List[DocumentChunk]]:
    """
    Extracts text from PDF, validates encryption and page limits,
    chunks text per page with page metadata preservation.
    """
    if not pdf_bytes:
        raise PermanentPdfError("Uploaded PDF file is empty (0 bytes).")

    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as e:
        raise PermanentPdfError(f"Corrupt or unreadable PDF: {str(e)}")

    try:
        if doc.is_encrypted:
            raise PermanentPdfError("PDF is password-protected/encrypted and cannot be processed.")

        page_count = doc.page_count
        if page_count == 0:
            raise PermanentPdfError("PDF has 0 pages.")

        if page_count > max_pages:
            raise PermanentPdfError(
                f"PDF exceeds the maximum limit of {max_pages} pages (contains {page_count} pages)."
            )

        chunks: List[DocumentChunk] = []
        total_text_length = 0
        chunk_counter = 0

        for page_idx in range(page_count):
            page_num = page_idx + 1
            page = doc.load_page(page_idx)
            page_text = page.get_text("text") or ""
            cleaned = clean_text(page_text)
            total_text_length += len(cleaned)

            page_chunks = chunk_page_text(cleaned, chunk_size=chunk_size, overlap=overlap)
            for chunk_str in page_chunks:
                chunks.append(
                    DocumentChunk(
                        chunk_index=chunk_counter,
                        text=chunk_str,
                        page=page_num,
                        file_id=str(file_id),
                        file_name=file_name,
                        unit_id=str(unit_id),
                        course_id=str(course_id),
                    )
                )
                chunk_counter += 1

        if total_text_length < 20 or len(chunks) == 0:
            raise PermanentPdfError(
                "PDF contains no extractable text (image-only or scanned document). OCR is not supported."
            )

        return page_count, chunks

    except PermanentPdfError:
        raise
    except Exception as e:
        raise PermanentPdfError(f"Corrupt or unreadable PDF: {str(e)}")
    finally:
        try:
            doc.close()
        except Exception:
            pass
