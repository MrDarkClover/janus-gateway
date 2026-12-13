"""JANUS gateway: an HTTP interception proxy in front of a document-ingestion endpoint.

POST /ingest   upload a PDF as if sending it to the ERP/RAG ingestion API. JANUS verifies it first:
               ALLOW -> forwarded to the upstream (mock ERP by default), QUARANTINE -> blocked (HTTP 403) and stored.
POST /verify   analysis only (no forwarding, nothing stored). Used by the web UI.
GET  /         web UI.   GET /quarantine  list blocked files.   GET /erp/inbox  what the mock ERP received.
"""
import json, os, time, uuid
from contextlib import asynccontextmanager
from pathlib import Path
import httpx
from fastapi import FastAPI, File, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from .config import DATA_DIR
from .pipeline import Verifier

QUAR = DATA_DIR / "quarantine"; INBOX = DATA_DIR / "erp_inbox"
UPSTREAM = os.environ.get("JANUS_UPSTREAM", "internal")      # "internal" = built-in mock ERP, or e.g. http://erp.local/upload
STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app):
    QUAR.mkdir(parents=True, exist_ok=True); INBOX.mkdir(parents=True, exist_ok=True)
    app.state.verifier = Verifier()
    yield
    app.state.verifier.close()


app = FastAPI(title="JANUS gateway", lifespan=lifespan)


@app.get("/")
def index(): return FileResponse(STATIC / "index.html")


@app.get("/health")
def health(): return {"status": "ok", "upstream": UPSTREAM, "tau_edge": app.state.verifier.pol.tau_edge, "tau_node": app.state.verifier.pol.tau_node}


@app.post("/verify")
async def verify(file: UploadFile = File(...)):
    data = await file.read()
    r = await run_in_threadpool(app.state.verifier.verify, data, True)
    r["filename"] = file.filename
    return r


@app.post("/ingest")
async def ingest(file: UploadFile = File(...)):
    data = await file.read()
    r = await run_in_threadpool(app.state.verifier.verify, data, False)
    r["filename"] = file.filename
    job = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    if r["verdict"] == "QUARANTINE":
        (QUAR / f"{job}.pdf").write_bytes(data)
        (QUAR / f"{job}.json").write_text(json.dumps(r, indent=2, default=str))
        return JSONResponse(status_code=403, content={"status": "blocked", "job": job, "reasons": r["reasons"],
                                                      "delta": r["delta"], "node_score": r["node_score"], "divergences": r["divergences"][:10]})
    if UPSTREAM == "internal":
        (INBOX / f"{job}_{Path(file.filename or 'doc.pdf').name}").write_bytes(data)
        up = {"status": "posted to mock ERP", "job": job}
    else:
        async with httpx.AsyncClient(timeout=60) as c:
            resp = await c.post(UPSTREAM, files={"file": (file.filename, data, "application/pdf")})
        up = {"status": "forwarded", "upstream_status": resp.status_code, "job": job}
    return {"status": "allowed", "delta": r["delta"], "node_score": r["node_score"], "upstream": up}


@app.get("/quarantine")
def quarantine():
    items = []
    for f in sorted(QUAR.glob("*.json"), reverse=True):
        j = json.loads(f.read_text())
        items.append({"job": f.stem, "filename": j.get("filename"), "delta": j.get("delta"), "node_score": j.get("node_score"), "reasons": j.get("reasons")})
    return items


@app.get("/erp/inbox")
def erp_inbox(): return sorted(p.name for p in INBOX.glob("*.pdf"))
