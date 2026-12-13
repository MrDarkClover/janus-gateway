"""Fast tests (no OCR except the last one). Run:  pytest -q"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pytest
from janus import synth, path_b
from janus.config import Policy
from janus.graph import build_graph, nodes_from_dicts, norm
from janus.matcher import compare
from janus.baselines import arithmetic_check_flags

POL = Policy(tau_edge=0.01, tau_node=0.03)


def _graph_from_cells(cells):
    nodes = [{"text": c["text"], "bbox": (c["x"], c["y"], c["x"] + 6 * len(c["text"]), c["y"] + 12)} for c in cells]
    return build_graph(nodes_from_dicts(nodes))


def test_norm_folds_ocr_lookalikes():
    assert norm("Ibuprofen 400mg") == norm("lbuprofen400mg")
    assert norm("Paracetamol 500mg") == norm("Paracetamol5oomg")


def test_identical_graphs_have_zero_divergence():
    cells = synth.make_invoice(1)["cells"]
    r = compare(_graph_from_cells(cells), _graph_from_cells(cells), POL)
    assert r["delta"] == 0 and r["node_score"] == 0 and not r["divergences"]


@pytest.mark.parametrize("kind", ["swap_items", "swap_rows", "swap_cols"])
def test_binding_swaps_raise_divergence(kind):
    cells = synth.make_invoice(2)["cells"]
    r = compare(_graph_from_cells(cells), _graph_from_cells(synth.tamper(cells, kind, 1, 3)), POL)
    assert r["delta"] > POL.tau_edge
    assert any(d["kind"] == "binding_mismatch" for d in r["divergences"])


def test_hidden_text_is_reported():
    cells = synth.make_invoice(3)["cells"]
    r = compare(_graph_from_cells(cells), _graph_from_cells(synth.tamper(cells, "hidden", 1, 4)), POL)
    assert any(d["kind"] == "hidden_text" for d in r["divergences"])


def test_text_layer_extraction_includes_invisible_text():
    inv = synth.make_invoice(4)
    pdf = synth.build_pdf(synth.render_image(inv["cells"], 4), synth.tamper(inv["cells"], "hidden", 1, 5), 4)
    texts = [n["text"] for n in path_b.extract(pdf)["pages"][0]["nodes"]]
    assert any(t.startswith("SYSTEM:") for t in texts)          # invisible text is present in the text layer


def test_arithmetic_baseline_passes_clean_and_misses_item_swap():
    inv = synth.make_invoice(6)
    mk = lambda cells: nodes_from_dicts([{"text": c["text"], "bbox": (c["x"], c["y"], c["x"] + 6 * len(c["text"]), c["y"] + 12)} for c in cells])
    assert not arithmetic_check_flags(mk(inv["cells"]))
    assert not arithmetic_check_flags(mk(synth.tamper(inv["cells"], "swap_items", 1, 7)))     # prices still add up, but bound to wrong product
    assert arithmetic_check_flags(mk(synth.tamper(inv["cells"], "swap_rows", 1, 7)))


def test_full_pipeline_allows_clean_and_quarantines_item_swap():
    from janus.pipeline import Verifier
    inv = synth.make_invoice(8); img = synth.render_image(inv["cells"], 8)
    clean = synth.build_pdf(img, inv["cells"], 8)
    bad = synth.build_pdf(img, synth.tamper(inv["cells"], "swap_items", 2, 9), 8)
    v = Verifier()
    try:
        assert v.verify(clean, explain=False)["verdict"] == "ALLOW"
        assert v.verify(bad, explain=False)["verdict"] == "QUARANTINE"
        assert v.verify(b"not a pdf", explain=False)["verdict"] == "QUARANTINE"      # fail-closed
    finally:
        v.close()
