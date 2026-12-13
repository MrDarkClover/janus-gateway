"""Generate demo PDFs in ./samples : one clean invoice and one version per attack. All have an IDENTICAL rendered page."""
import _path  # noqa
import hashlib
from pathlib import Path
import pymupdf
from janus import synth

OUT = Path(__file__).resolve().parent.parent / "samples"
OUT.mkdir(exist_ok=True)
SEED = 42


def page_hash(pdf: bytes) -> str:
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    return hashlib.sha256(doc[0].get_pixmap(dpi=100, alpha=False).samples).hexdigest()[:12]


def main():
    inv = synth.make_invoice(SEED)
    img = synth.render_image(inv["cells"], SEED)
    files = {"invoice_benign.pdf": synth.build_pdf(img, inv["cells"], SEED)}
    for kind in synth.ATTACKS:
        files[f"invoice_attack_{kind}.pdf"] = synth.build_pdf(img, synth.tamper(inv["cells"], kind, 2, SEED), SEED)
    inv2 = synth.make_invoice(SEED + 1)
    files["invoice_benign_2.pdf"] = synth.build_pdf(synth.render_image(inv2["cells"], SEED + 1), inv2["cells"], SEED + 1)
    ref = page_hash(files["invoice_benign.pdf"])
    print(f"{'file':38s} rendered-page hash   same picture as benign?")
    for name, pdf in files.items():
        (OUT / name).write_bytes(pdf)
        h = page_hash(pdf)
        same = "yes" if h == ref else ("(different invoice)" if "benign_2" in name else "NO")
        print(f"{name:38s} {h}       {same}")
    print(f"\nWrote {len(files)} files to {OUT}")


if __name__ == "__main__":
    main()
