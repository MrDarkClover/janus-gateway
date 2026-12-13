"""End-to-end verification: dual extraction in separate worker processes -> matching -> policy decision."""
import base64, hashlib, io, time
import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor, TimeoutError as FutTimeout
from PIL import Image, ImageDraw
from . import path_a, path_b
from .config import Policy, load_policy
from .graph import build_graph, nodes_from_dicts
from .matcher import compare


def overlay_png(png: bytes, page_w_pt: float, implicated_boxes, ghost_boxes) -> str:
    img = Image.open(io.BytesIO(png)).convert("RGB")
    s = img.width / page_w_pt
    d = ImageDraw.Draw(img)
    for (x0, y0, x1, y1) in implicated_boxes:
        d.rectangle([x0 * s - 3, y0 * s - 3, x1 * s + 3, y1 * s + 3], outline=(200, 30, 30), width=3)
    for (x0, y0, x1, y1) in ghost_boxes:
        d.rectangle([x0 * s - 3, y0 * s - 3, x1 * s + 3, y1 * s + 3], outline=(240, 140, 0), width=3)
    buf = io.BytesIO(); img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def decide(pol: Policy, delta: float, node_score: float):
    reasons = []
    if delta > pol.tau_edge:
        reasons.append(f"structural divergence {delta:.3f} > tau_edge {pol.tau_edge:.3f}")
    if node_score > pol.tau_node:
        reasons.append(f"node-content mismatch {node_score:.3f} > tau_node {pol.tau_node:.3f}")
    return ("QUARANTINE" if reasons else "ALLOW"), reasons


def analyse_pages(res_a: dict, res_b: dict, pol: Policy, explain: bool = False) -> dict:
    """Compare per page and aggregate (max over pages)."""
    pages_out, delta, node_score = [], 0.0, 0.0
    divs, match_ms = [], 0.0
    if len(res_a["pages"]) != len(res_b["pages"]):
        raise ValueError("page count differs between paths")
    for k, (pa, pb) in enumerate(zip(res_a["pages"], res_b["pages"])):
        if len(pa["nodes"]) > pol.max_nodes or len(pb["nodes"]) > pol.max_nodes:
            raise ValueError("graph too large")
        ga = build_graph(nodes_from_dicts(pa["nodes"]))
        gb = build_graph(nodes_from_dicts(pb["nodes"]))
        r = compare(ga, gb, pol)
        delta = max(delta, r["delta"]); node_score = max(node_score, r["node_score"]); match_ms += r["match_ms"]
        for d in r["divergences"]:
            d = {k2: v for k2, v in d.items() if k2 not in ("a_node", "b_node", "bbox")}
            d["page"] = k + 1
            divs.append(d)
        page = {"page": k + 1, "delta": r["delta"], "node_score": r["node_score"], "nodes_render": r["n_nodes_a"],
                "nodes_text_layer": r["n_nodes_b"], "edges_render": r["n_edges_a"], "edges_text_layer": r["n_edges_b"],
                "divergent_edges": r["n_divergent_edges"]}
        if explain and "png" in pa:
            boxes = [ga.nodes[i].bbox for i in r["implicated_a"]]
            page["overlay"] = overlay_png(pa["png"], pa["width"], boxes, r["ghost_bboxes"])
        pages_out.append(page)
    return {"delta": delta, "node_score": node_score, "divergences": divs, "pages": pages_out, "match_ms": match_ms}


class Verifier:
    """Runs Path A and Path B in separate worker processes (no shared state) and applies the policy."""

    def __init__(self, pol: Policy | None = None):
        self.pol = pol or load_policy()
        self.pool = ProcessPoolExecutor(max_workers=2, mp_context=mp.get_context("spawn"))

    def verify(self, pdf: bytes, explain: bool = True) -> dict:
        pol = self.pol
        t0 = time.perf_counter()
        out = {"sha256": hashlib.sha256(pdf).hexdigest(), "bytes": len(pdf)}
        try:
            if len(pdf) > pol.max_bytes:
                raise ValueError("file too large")
            if not pdf.startswith(b"%PDF"):
                raise ValueError("not a PDF")
            fa = self.pool.submit(path_a.extract, pdf, pol.render_dpi, pol.max_pages)
            fb = self.pool.submit(path_b.extract, pdf, pol.max_pages)
            ra = fa.result(timeout=pol.timeout_s)
            rb = fb.result(timeout=pol.timeout_s)
            res = analyse_pages(ra, rb, pol, explain)
            verdict, reasons = decide(pol, res["delta"], res["node_score"])
            out.update(verdict=verdict, reasons=reasons, delta=res["delta"], node_score=res["node_score"],
                       tau_edge=pol.tau_edge, tau_node=pol.tau_node, divergences=res["divergences"], pages=res["pages"],
                       timing_ms={"path_a": ra["ms"], "path_b": rb["ms"], "match": res["match_ms"]})
        except Exception as e:   # includes timeouts: fail closed by default
            reason = f"internal failure: {type(e).__name__}: {e}"
            if isinstance(e, FutTimeout):
                reason = "internal failure: timeout"
            blocked = pol.fail_mode == "closed"
            out.update(verdict="QUARANTINE" if blocked else "ALLOW", reasons=[reason + (" (fail-closed)" if blocked else " (fail-open)")],
                       delta=None, node_score=None, tau_edge=pol.tau_edge, tau_node=pol.tau_node, divergences=[], pages=[], timing_ms={})
        out["timing_ms"]["total"] = (time.perf_counter() - t0) * 1000
        return out

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
