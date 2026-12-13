"""Command-line verification:  python -m janus.cli verify FILE.pdf [--overlay-dir out]"""
import argparse, base64, json, sys
from pathlib import Path
from .pipeline import Verifier


def main(argv=None):
    ap = argparse.ArgumentParser(prog="janus.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verify", help="verify one PDF")
    v.add_argument("file")
    v.add_argument("--overlay-dir", help="save annotated page images (red = divergent, orange = hidden text)")
    v.add_argument("--json", action="store_true", help="print full JSON result")
    a = ap.parse_args(argv)

    data = Path(a.file).read_bytes()
    ver = Verifier()
    try:
        r = ver.verify(data, explain=bool(a.overlay_dir))
    finally:
        ver.close()
    if a.overlay_dir:
        out = Path(a.overlay_dir); out.mkdir(parents=True, exist_ok=True)
        for p in r["pages"]:
            if "overlay" in p:
                (out / f"{Path(a.file).stem}_page{p['page']}.png").write_bytes(base64.b64decode(p.pop("overlay").split(",", 1)[1]))
    if a.json:
        print(json.dumps(r, indent=2, default=str)); return 0 if r["verdict"] == "ALLOW" else 2
    print(f"file      : {a.file}")
    print(f"verdict   : {r['verdict']}")
    if r["delta"] is not None:
        print(f"divergence: {r['delta']:.3f}   (threshold {r['tau_edge']:.3f})")
        print(f"node score: {r['node_score']:.3f}   (threshold {r['tau_node']:.3f})")
    for x in r["reasons"]:
        print("reason    :", x)
    for d in r["divergences"][:12]:
        if d["kind"] == "binding_mismatch":
            print(f"  [binding] '{d['cell']}' -> {d['relation']}: render says '{d['render_says']}', text layer says '{d['text_layer_says']}'")
        elif d["kind"] == "text_mismatch":
            print(f"  [text]    render says '{d['render_says']}', text layer says '{d['text_layer_says']}'")
        elif d["kind"] == "hidden_text":
            print(f"  [hidden]  text layer contains invisible text: '{d['text']}'")
        else:
            print(f"  [missing] visible text not in text layer: '{d['text']}'")
    t = r["timing_ms"]
    print("timing ms : " + ", ".join(f"{k}={v:.0f}" for k, v in t.items()))
    return 0 if r["verdict"] == "ALLOW" else 2


if __name__ == "__main__":
    sys.exit(main())
