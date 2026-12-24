"""PDF handling: render pages to colour PNG masters (pypdfium2) and read the text layer (pypdf).

Uploaded PDFs are untrusted: page count and size are capped, and nothing in them is executed.
"""
from __future__ import annotations

import io
import threading

MAX_PAGES = 64
MAX_IMAGE_PIXELS = 60_000_000
# PDFium is not thread-safe: concurrent use (an upload request while the background job renders) crashed the
# process-wide library with an access violation. Every PDFium call goes through this lock.
_PDFIUM_LOCK = threading.Lock()


class PdfError(ValueError):
    pass


def render_pages(data: bytes, dpi: int) -> list[bytes]:
    with _PDFIUM_LOCK:
        return _render_pages(data, dpi)


def _render_pages(data: bytes, dpi: int) -> list[bytes]:
    import pypdfium2 as pdfium
    try:
        doc = pdfium.PdfDocument(data)
    except Exception as e:                                   # malformed or encrypted file
        raise PdfError(f"cannot open PDF: {e}") from e
    try:
        if len(doc) == 0:
            raise PdfError("PDF has no pages")
        if len(doc) > MAX_PAGES:
            raise PdfError(f"PDF has {len(doc)} pages; the limit is {MAX_PAGES}")
        out = []
        for page in doc:
            buf = io.BytesIO()
            page.render(scale=dpi / 72).to_pil().convert("RGB").save(buf, "PNG")   # colour kept
            out.append(buf.getvalue())
        return out
    finally:
        doc.close()


def check_page_sizes(data: bytes, dpi: int) -> None:
    """Refuse a PDF with too many pages, or a page that would render to too many pixels, before rendering any."""
    import pypdfium2 as pdfium
    with _PDFIUM_LOCK:
        try:
            doc = pdfium.PdfDocument(data)
        except Exception as e:
            raise PdfError("this PDF is damaged, locked or cannot be read") from e
        try:
            if len(doc) > MAX_PAGES:
                raise PdfError(f"PDF has {len(doc)} pages; the limit is {MAX_PAGES}")
            for i in range(len(doc)):
                w, h = doc.get_page_size(i)
                if w * h * (dpi / 72) ** 2 > MAX_IMAGE_PIXELS:
                    raise PdfError(f"page {i + 1} is too large")
        finally:
            doc.close()


def image_to_png(data: bytes) -> bytes:
    """Accept a single rescanned page as PNG/JPEG/TIFF and store it as a colour PNG master."""
    from PIL import Image
    try:
        img = Image.open(io.BytesIO(data))
        img.verify()
        img = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception as e:
        raise PdfError(f"not a readable image: {e}") from e
    if img.width * img.height > MAX_IMAGE_PIXELS:
        raise PdfError("image too large")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def images_to_pdf(pngs: list[bytes]) -> bytes:
    """Wrap scanned page images (already normalised PNG) as a PDF, so image uploads use the same pipeline."""
    from PIL import Image
    imgs = [Image.open(io.BytesIO(p)).convert("RGB") for p in pngs]
    buf = io.BytesIO()
    imgs[0].save(buf, "PDF", save_all=True, append_images=imgs[1:], resolution=200.0)
    return buf.getvalue()


def text_layer(data: bytes, max_chars: int = 200_000) -> str:
    """Text of a born-digital PDF. Scanned PDFs have no text layer and return '' (no OCR here)."""
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
        parts = []
        for p in reader.pages[:MAX_PAGES]:
            parts.append(p.extract_text() or "")
            if sum(map(len, parts)) > max_chars:
                break
        return "\n".join(parts)[:max_chars]
    except Exception:
        return ""


def simple_text_pdf(pages: list[list[str]]) -> bytes:
    """Minimal born-digital PDF (Helvetica) for synthetic question papers and schemes in demos and tests."""
    objs: list[bytes] = []
    kids = []
    for i, lines in enumerate(pages):
        body = "BT /F1 11 Tf 50 800 Td 14 TL " + " ".join(
            "(" + ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") Tj T*" for ln in lines) + " ET"
        content_no = 4 + 2 * i
        page_no = content_no + 1
        objs.append(f"<< /Length {len(body)} >>\nstream\n{body}\nendstream".encode("latin-1"))
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {content_no} 0 R "
                    f"/Resources << /Font << /F1 3 0 R >> >> >>".encode())
        kids.append(f"{page_no} 0 R")
    head = [b"<< /Type /Catalog /Pages 2 0 R >>",
            f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>".encode(),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    all_objs = head + objs
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for n, o in enumerate(all_objs, 1):
        offsets.append(out.tell())
        out.write(f"{n} 0 obj\n".encode() + o + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(all_objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(all_objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def text_pieces(data: bytes) -> list[tuple]:
    """Every piece of text with its place: (page, x0, y0, x1, y1, text) in page fractions from the top left."""
    import pypdfium2 as pdfium
    out = []
    try:
        with _PDFIUM_LOCK:
            doc = pdfium.PdfDocument(data)
            try:
                for number in range(min(len(doc), MAX_PAGES)):
                    page = doc[number]
                    w, h = page.get_size()
                    layer = page.get_textpage()
                    for i in range(min(layer.count_rects(), 5000)):
                        left, bottom, right, top = layer.get_rect(i)
                        text = " ".join(layer.get_text_bounded(left, bottom, right, top).split())
                        if text and w > 0 and h > 0:
                            out.append((number + 1, left / w, 1 - top / h, right / w, 1 - bottom / h, text))
                    layer.close()
                    page.close()
            finally:
                doc.close()
    except pdfium.PdfiumError:
        return []
    return out


def page_texts(data: bytes) -> list[str]:
    """Text layer per page ('' for scanned pages). Used to decide per page between PDF text and OCR."""
    import logging
    from pypdf import PdfReader
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        return [(p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages[:MAX_PAGES]]
    except Exception:
        return []
