"""Calibrate tau_edge / tau_node on benign synthetic invoices and write config/policy.json.

    python tools/calibrate.py --n 40
tau is the (1 - alpha) quantile of the benign score distribution (alpha = target false-quarantine rate), with a small floor.
"""
import _path  # noqa
import argparse, json, time
import numpy as np
from janus import synth, path_a, path_b
from janus.config import POLICY_FILE, Policy
from janus.graph import build_graph, nodes_from_dicts
from janus.matcher import compare


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=40); ap.add_argument("--seed0", type=int, default=1000)
    ap.add_argument("--alpha", type=float, default=0.005)
    a = ap.parse_args()
    pol = Policy()
    deltas, nodes_s, t0 = [], [], time.time()
    for i in range(a.n):
        seed = a.seed0 + i
        inv = synth.make_invoice(seed)
        pdf = synth.build_pdf(synth.render_image(inv["cells"], seed), inv["cells"], seed)
        ra, rb = path_a.extract(pdf), path_b.extract(pdf)
        r = compare(build_graph(nodes_from_dicts(ra["pages"][0]["nodes"])), build_graph(nodes_from_dicts(rb["pages"][0]["nodes"])), pol)
        deltas.append(r["delta"]); nodes_s.append(r["node_score"])
        print(f"[{i + 1:3d}/{a.n}] delta={r['delta']:.3f} node={r['node_score']:.3f}   ({time.time() - t0:.0f}s)", flush=True)
    tau_e = float(max(0.01, np.quantile(deltas, 1 - a.alpha)))
    tau_n = float(max(0.01, np.quantile(nodes_s, 1 - a.alpha)))
    cfg = json.loads(POLICY_FILE.read_text()) if POLICY_FILE.exists() else {}
    cfg.update(tau_edge=round(tau_e, 4), tau_node=round(tau_n, 4), calibrated_on=a.n, alpha=a.alpha)
    POLICY_FILE.parent.mkdir(exist_ok=True); POLICY_FILE.write_text(json.dumps(cfg, indent=2))
    print(f"\nbenign delta: mean={np.mean(deltas):.4f} max={np.max(deltas):.4f}; node: mean={np.mean(nodes_s):.4f} max={np.max(nodes_s):.4f}")
    print(f"wrote {POLICY_FILE}: tau_edge={tau_e:.4f} tau_node={tau_n:.4f}")


if __name__ == "__main__":
    main()
