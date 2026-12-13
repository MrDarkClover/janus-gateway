"""Policy and tunable parameters for JANUS. Thresholds live in config/policy.json (written by tools/calibrate.py)."""
from dataclasses import dataclass, asdict
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent.parent
POLICY_FILE = ROOT / "config" / "policy.json"
DATA_DIR = ROOT / "data"


@dataclass
class Policy:
    # alignment cost = lam_geo * geometric + lam_txt * textual  (lam_geo + lam_txt = 1)
    lam_geo: float = 0.3
    lam_txt: float = 0.7
    geo_norm_pt: float = 60.0      # distance (points) at which geometric cost saturates at 1
    max_pair_cost: float = 0.75    # pairs costing more than this are left unmatched
    # detection thresholds (replaced by calibrated values in config/policy.json)
    tau_edge: float = 0.02         # threshold on Structural Divergence Score
    tau_node: float = 0.05         # threshold on node-content mismatch score
    # rendering / limits
    render_dpi: int = 150
    max_pages: int = 3
    max_bytes: int = 20 * 1024 * 1024
    max_nodes: int = 600
    timeout_s: int = 90
    fail_mode: str = "closed"      # "closed": quarantine on any internal failure; "open": allow with a warning


def load_policy() -> Policy:
    p = Policy()
    if POLICY_FILE.exists():
        for k, v in json.loads(POLICY_FILE.read_text()).items():
            if k in asdict(p):
                setattr(p, k, v)
    return p
