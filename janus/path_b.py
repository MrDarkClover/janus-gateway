"""PATH B - structural path.

Reads what the file itself declares: the embedded text layer (including invisible text) with its coordinates.
It never renders the page. Words are merged into cell-level nodes by proximity so that nodes are comparable
with Path A's OCR regions.
"""
import time
import pymupdf
from statistics import median


def _merge_words(words):
    items = [{"x0": w[0], "y0": w[1], "x1": w[2], "y1": w[3], "t": w[4]} for w in words if w[4].strip()]
    if not items:
        return []
    h = median(i["y1"] - i["y0"] for i in items)
    lines = []  # [mean_cy, [items]]
    for it in sorted(items, key=lambda i: (i["y0"] + i["y1"]) / 2):
        cy = (it["y0"] + it["y1"]) / 2
        if lines and abs(cy - lines[-1][0]) <= 0.6 * h:
            lines[-1][1].append(it)
            lines[-1][0] = sum((m["y0"] + m["y1"]) / 2 for m in lines[-1][1]) / len(lines[-1][1])
        else:
            lines.append([cy, [it]])
    nodes = []
    for _, line in lines:
        line.sort(key=lambda i: i["x0"])
        cur = None
        for it in line:
            if cur and it["x0"] - cur["x1"] < 0.6 * h:       # same cell: words separated by a normal space
                cur["t"] += " " + it["t"]
                cur["x1"] = max(cur["x1"], it["x1"])
                cur["y0"] = min(cur["y0"], it["y0"]); cur["y1"] = max(cur["y1"], it["y1"])
            else:
                if cur: nodes.append(cur)
                cur = dict(it)
        if cur: nodes.append(cur)
    return [{"text": n["t"], "bbox": (n["x0"], n["y0"], n["x1"], n["y1"])} for n in nodes]


def extract(pdf_bytes: bytes, max_pages: int = 3) -> dict:
    t0 = time.perf_counter()
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    if doc.needs_pass:
        raise ValueError("encrypted PDF")
    pages = []
    for i in range(min(len(doc), max_pages)):
        page = doc[i]
        pages.append({"width": page.rect.width, "height": page.rect.height,
                      "nodes": _merge_words(page.get_text("words"))})
    return {"pages": pages, "ms": (time.perf_counter() - t0) * 1000}
