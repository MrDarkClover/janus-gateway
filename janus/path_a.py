"""PATH A - visual path.

Renders the page to pixels and reads it with OCR. It never looks at the PDF's text layer, so it sees only what a
human reading the page would see. Output: text nodes with bounding boxes (in points) + the rendered page image.
"""
import time
import numpy as np
import pymupdf

_ENGINE = None


def _engine():
    global _ENGINE
    if _ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR
        _ENGINE = RapidOCR()
    return _ENGINE


def extract(pdf_bytes: bytes, dpi: int = 150, max_pages: int = 3) -> dict:
    t0 = time.perf_counter()
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    if doc.needs_pass:
        raise ValueError("encrypted PDF")
    scale = dpi / 72.0
    pages = []
    for i in range(min(len(doc), max_pages)):
        page = doc[i]
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        result, _ = _engine()(img)
        nodes = []
        for box, text, score in (result or []):
            xs = [p[0] for p in box]; ys = [p[1] for p in box]
            nodes.append({"text": text.strip(),
                          "bbox": (min(xs) / scale, min(ys) / scale, max(xs) / scale, max(ys) / scale),
                          "conf": float(score)})
        pages.append({"width": page.rect.width, "height": page.rect.height,
                      "png": pix.tobytes("png"), "nodes": nodes})
    return {"pages": pages, "ms": (time.perf_counter() - t0) * 1000}
