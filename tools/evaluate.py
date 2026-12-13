"""Evaluate JANUS against attacks on the text layer and against a single-path arithmetic baseline.

    python tools/evaluate.py --n 30
For each base invoice: one clean version + every attack at k = 1, 2, 3. The rendered page of every attacked file is
checked to be pixel-identical to the clean one. Path A (OCR) runs once per base invoice because the pixels are identical.
Outputs in ./results : eval_runs.csv, summary.md, detection_by_attack.png
"""
import _path  # noqa
import argparse, csv, hashlib, math, time
from collections import defaultdict
from pathlib import Path
import numpy as np
import pymupdf
from janus import synth, path_a, path_b
from janus.baselines import arithmetic_check_flags
from janus.config import load_policy
from janus.graph import build_graph, nodes_from_dicts
from janus.matcher import compare

OUT = Path(__file__).resolve().parent.parent / "results"


def wilson(k, n, z=1.96):
    if n == 0: return (0, 0)
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0, c - h), min(1, c + h)


def px(pdf):
    return hashlib.sha256(pymupdf.open(stream=pdf, filetype="pdf")[0].get_pixmap(dpi=60, alpha=False).samples).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30); ap.add_argument("--seed0", type=int, default=5000)
    a = ap.parse_args()
    pol = load_policy(); OUT.mkdir(exist_ok=True)
    print(f"thresholds: tau_edge={pol.tau_edge} tau_node={pol.tau_node}")
    rows, lat_a, lat_b, lat_m = [], [], [], []
    t0 = time.time()
    for i in range(a.n):
        seed = a.seed0 + i
        inv = synth.make_invoice(seed); img = synth.render_image(inv["cells"], seed)
        jpg = synth.encode_jpeg(img)
        benign = synth.build_pdf(img, inv["cells"], seed, jpeg=jpg)
        ra = path_a.extract(benign, pol.render_dpi); lat_a.append(ra["ms"])
        ga = build_graph(nodes_from_dicts(ra["pages"][0]["nodes"]))
        ref = px(benign)
        variants = [("benign", 0, benign)]
        for kind in synth.ATTACKS:
            for k in (1, 2, 3):
                variants.append((kind, k, synth.build_pdf(img, synth.tamper(inv["cells"], kind, k, seed * 7 + k), seed, jpeg=jpg)))
        for kind, k, pdf in variants:
            rb = path_b.extract(pdf); lat_b.append(rb["ms"])
            nb = nodes_from_dicts(rb["pages"][0]["nodes"])
            r = compare(ga, build_graph(nb), pol); lat_m.append(r["match_ms"])
            flag = int(r["delta"] > pol.tau_edge or r["node_score"] > pol.tau_node)
            rows.append({"attack": kind, "k": k, "seed": seed, "delta": round(r["delta"], 4), "node_score": round(r["node_score"], 4),
                         "janus_flag": flag, "arithmetic_flag": int(arithmetic_check_flags(nb)), "render_identical": int(px(pdf) == ref)})
        print(f"[{i + 1}/{a.n}] done ({time.time() - t0:.0f}s)", flush=True)

    with open(OUT / "eval_runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

    groups = defaultdict(list)
    for r in rows: groups[(r["attack"], r["k"])].append(r)
    lines = ["| Attack | k | n | JANUS detection (95% CI) | Arithmetic-check detection | mean delta | mean node score | render identical |",
             "|---|---|---|---|---|---|---|---|"]
    summ = {}
    for (atk, k), g in groups.items():
        n = len(g); j = sum(x["janus_flag"] for x in g); b = sum(x["arithmetic_flag"] for x in g)
        lo, hi = wilson(j, n); ident = sum(x["render_identical"] for x in g)
        name = "benign (false-quarantine rate)" if atk == "benign" else atk
        lines.append(f"| {name} | {k if k else '-'} | {n} | {100 * j / n:.1f}% ({100 * lo:.0f}-{100 * hi:.0f}) | {100 * b / n:.1f}% | {np.mean([x['delta'] for x in g]):.3f} | {np.mean([x['node_score'] for x in g]):.3f} | {ident}/{n} |")
        summ[(atk, k)] = (j / n, b / n)
    lat = f"\nMean latency per document: Path A (render+OCR) {np.mean(lat_a):.0f} ms, Path B (text layer) {np.mean(lat_b):.1f} ms, matching {np.mean(lat_m):.0f} ms.\n"
    (OUT / "summary.md").write_text("\n".join(lines) + "\n" + lat)
    print("\n".join(lines)); print(lat)

    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    atks = synth.ATTACKS; x = np.arange(len(atks)); wd = 0.26
    fig, ax = plt.subplots(1, 2, figsize=(11, 3.8), sharey=True)
    for p, (title, idx) in enumerate([("JANUS (dual-path)", 0), ("Arithmetic check (single-path baseline)", 1)]):
        for ki, (k, col) in enumerate([(1, "#c9a227"), (2, "#a3312f"), (3, "#2b3a67")]):
            ax[p].bar(x + (ki - 1) * wd, [100 * summ[(a_, k)][idx] for a_ in atks], wd, label=f"k={k}", color=col)
        ax[p].set_xticks(x); ax[p].set_xticklabels(atks, rotation=15, fontsize=9); ax[p].set_title(title, fontsize=10); ax[p].set_ylim(0, 105)
    ax[0].set_ylabel("Detection rate (%)"); ax[1].legend(frameon=False, fontsize=8, title="tampered items", title_fontsize=8)
    fig.text(0.5, 0.005, f"False-quarantine rate on clean documents: JANUS {100 * summ[('benign', 0)][0]:.0f}%, arithmetic check {100 * summ[('benign', 0)][1]:.0f}%  (n={a.n} base invoices, 5 attacks x k=1,2,3)", ha="center", fontsize=8, color="#555")
    plt.tight_layout(rect=(0, 0.04, 1, 1)); plt.savefig(OUT / "detection_by_attack.png", dpi=180)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
