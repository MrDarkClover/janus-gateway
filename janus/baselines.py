"""Single-path baseline used in the evaluation: line-item arithmetic check on the text layer only.

This mirrors the 'cross-field arithmetic' check that production ingestion pipelines use: qty x rate x (1+GST) must
equal the line amount, and the amounts must add up to the total. It uses one source (the text layer), no second reading.
"""
import re
from .graph import build_graph


def _num(s):
    try:
        return float(re.sub(r"[^\d.\-]", "", s))
    except ValueError:
        return None


def arithmetic_check_flags(nodes) -> bool:
    """True = the baseline flags the document (some line or the total does not add up)."""
    g = build_graph(nodes)
    ids = {n.id: n for n in nodes}
    amounts, total = [], None
    for r in g.rows:
        if g.header_ids and r and r[0] in g.header_ids:
            continue
        texts = [ids[i].text for i in r]
        if len(texts) >= 6:
            qty, rate, gst, amt = _num(texts[2]), _num(texts[3]), _num(texts[4]), _num(texts[5])
            if None in (qty, rate, gst, amt):
                return True
            if abs(qty * rate * (1 + gst / 100) - amt) > 0.05:
                return True
            amounts.append(amt)
        elif texts and texts[0].lower().startswith("total") and len(texts) >= 2:
            total = _num(texts[-1])
    if total is not None and amounts and abs(sum(amounts) - total) > 0.05:
        return True
    return False
