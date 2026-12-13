"""Graph matching engine: node alignment (Hungarian), Structural Divergence Score, node-content mismatch."""
import time
from difflib import SequenceMatcher
import numpy as np
from scipy.optimize import linear_sum_assignment
from .graph import Graph, norm


def _sim(a: str, b: str) -> float:
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def align(ga: Graph, gb: Graph, pol):
    """Return phi: {A node id -> B node id}. Pairs whose cost exceeds pol.max_pair_cost stay unmatched."""
    na, nb = ga.nodes, gb.nodes
    if not na or not nb:
        return {}
    ta = [norm(n.text) for n in na]; tb = [norm(n.text) for n in nb]
    ca = np.array([[n.cx, n.cy] for n in na]); cb = np.array([[n.cx, n.cy] for n in nb])
    geo = np.minimum(np.linalg.norm(ca[:, None, :] - cb[None, :, :], axis=2) / pol.geo_norm_pt, 1.0)
    txt = np.empty_like(geo)
    for i in range(len(na)):
        for j in range(len(nb)):
            txt[i, j] = 1.0 - _sim(ta[i], tb[j])
    cost = pol.lam_geo * geo + pol.lam_txt * txt
    r, c = linear_sum_assignment(cost)
    return {int(i): int(j) for i, j in zip(r, c) if cost[i, j] <= pol.max_pair_cost}


def compare(ga: Graph, gb: Graph, pol) -> dict:
    """Compare the visual graph (ga = G_R) with the structural graph (gb = G_S) for one page."""
    t0 = time.perf_counter()
    phi = align(ga, gb, pol)
    inv = {j: i for i, j in phi.items()}

    # map G_S edges into G_R's node space; an edge with an unmatched endpoint stays distinct (always divergent)
    eb = set()
    for (u, v, t) in gb.edges:
        if u in inv and v in inv:
            eb.add((inv[u], inv[v], t))
        else:
            eb.add((("B", u), ("B", v), t))
    ea = set(ga.edges)
    sym = ea ^ eb
    union = ea | eb
    delta = len(sym) / len(union) if union else 0.0

    # ---- node-content comparison -------------------------------------------------------------------------
    mismatches, ghosts, missing = [], [], []
    for i, j in phi.items():
        if norm(ga.nodes[i].text) != norm(gb.nodes[j].text):
            mismatches.append({"kind": "text_mismatch", "render_says": ga.nodes[i].text,
                               "text_layer_says": gb.nodes[j].text, "a_node": i})
    for j, n in enumerate(gb.nodes):
        if j not in inv:
            ghosts.append({"kind": "hidden_text", "text": n.text, "bbox": n.bbox, "b_node": j})
    for i, n in enumerate(ga.nodes):
        if i not in phi:
            missing.append({"kind": "unmatched_visible_text", "text": n.text, "a_node": i})
    denom = max(1, max(len(ga.nodes), len(gb.nodes)))
    node_score = (len(mismatches) + len(ghosts) + len(missing)) / denom

    # ---- human-readable explanation of divergent edges -------------------------------------------------
    a_only = ea - eb
    b_only = {e for e in eb - ea if not isinstance(e[0], tuple)}
    names = {"col": "column header", "row": "row item"}
    binds = []
    keys = {(u, t) for (u, v, t) in a_only} | {(u, t) for (u, v, t) in b_only}
    for (u, t) in sorted(keys, key=lambda k: (k[0], k[1])):
        vis = [v for (uu, v, tt) in a_only if uu == u and tt == t]
        nat = [v for (uu, v, tt) in b_only if uu == u and tt == t]
        binds.append({"kind": "binding_mismatch", "cell": ga.nodes[u].text, "relation": names[t],
                      "render_says": ga.nodes[vis[0]].text if vis else "(no such binding)",
                      "text_layer_says": ga.nodes[nat[0]].text if nat else "(no such binding)", "a_node": u})

    implicated = sorted({b["a_node"] for b in binds} | {m["a_node"] for m in mismatches} | {m["a_node"] for m in missing})
    return {
        "delta": delta, "node_score": node_score,
        "n_nodes_a": len(ga.nodes), "n_nodes_b": len(gb.nodes),
        "n_edges_a": len(ea), "n_edges_b": len(gb.edges), "n_divergent_edges": len(sym),
        "aligned": len(phi),
        "divergences": binds + mismatches + ghosts + missing,
        "implicated_a": implicated, "ghost_bboxes": [g["bbox"] for g in ghosts],
        "match_ms": (time.perf_counter() - t0) * 1000,
    }
