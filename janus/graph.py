"""Graph construction shared by both extraction paths.

Both paths produce a list of text 'nodes' (text + bounding box in PDF points, origin top-left).
build_graph() turns nodes into a relational graph with two edge types:
    col : cell -> the column header it sits under
    row : cell -> the row key (left-most cell of its row)
The same rule is applied to Path A and Path B, so any difference between the two graphs comes from the
two *sources* (rendered pixels vs. embedded text layer), not from different graph-building logic.
"""
from dataclasses import dataclass
from statistics import median
import re
import bisect


_FOLD = str.maketrans({"o": "0", "l": "1", "i": "1", "|": "1"})


def norm(s: str) -> str:
    """Normalise text for comparison. OCR drops spaces and confuses look-alike glyphs (O/0, l/1/I),
    so spaces and case are ignored and the common look-alikes are folded together on both sides."""
    return re.sub(r"\s+", "", s).lower().translate(_FOLD)


@dataclass
class Node:
    id: int
    text: str
    bbox: tuple  # (x0, y0, x1, y1) in points

    @property
    def cx(self): return (self.bbox[0] + self.bbox[2]) / 2

    @property
    def cy(self): return (self.bbox[1] + self.bbox[3]) / 2

    @property
    def h(self): return max(1e-6, self.bbox[3] - self.bbox[1])


@dataclass
class Graph:
    nodes: list
    edges: set          # {(src_id, dst_id, type)}
    header_ids: list
    rows: list          # list of lists of node ids

    def text_of(self, i): return self.nodes[i].text


def nodes_from_dicts(items):
    return [Node(i, d["text"], tuple(d["bbox"])) for i, d in enumerate(items)]


def group_rows(nodes, tol_factor=0.6):
    if not nodes:
        return []
    tol = tol_factor * median(n.h for n in nodes)
    rows = []  # [mean_cy, [nodes]]
    for n in sorted(nodes, key=lambda n: n.cy):
        if rows and abs(n.cy - rows[-1][0]) <= tol:
            rows[-1][1].append(n)
            rows[-1][0] = sum(m.cy for m in rows[-1][1]) / len(rows[-1][1])
        else:
            rows.append([n.cy, [n]])
    return [sorted(r[1], key=lambda n: n.bbox[0]) for r in rows]


def build_graph(nodes) -> Graph:
    rows = group_rows(nodes)
    hdr_idx = next((i for i, r in enumerate(rows) if len(r) >= 3), None)
    if hdr_idx is None:
        return Graph(nodes, set(), [], [[n.id for n in r] for r in rows])
    header = rows[hdr_idx]
    centers = [h.cx for h in header]
    bounds = [(centers[i] + centers[i + 1]) / 2 for i in range(len(centers) - 1)]
    edges = set()
    for r in rows[hdr_idx + 1:]:
        key = r[0]
        for n in r:
            col = bisect.bisect(bounds, n.cx)
            edges.add((n.id, header[col].id, "col"))
            if n.id != key.id:
                edges.add((n.id, key.id, "row"))
    return Graph(nodes, edges, [h.id for h in header], [[n.id for n in r] for r in rows])
