"""Runtime Governance panel (section 50): runs the governance scenarios and shows what actually happened.

There is no control that disables governance. The annotation selector only changes the OPTIONAL
semantic annotation; deterministic controls are always active. All data is synthetic.
"""

from __future__ import annotations

import asyncio
import json
import warnings
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from ..config import REPORTS_DIR
from ..workflow.orchestrator import Engine
from ..workflow.scenarios import SCENARIOS

STATIC = Path(__file__).parent / "static"
MODES = ("none", "reasoning", "decision")

app = FastAPI(title="Commodity Intelligence - Runtime Governance")
_lock = asyncio.Lock()


def _safe(result: dict) -> dict:
    """Agent transcripts can contain the raw proposed arguments, so they are never sent to the browser."""
    inv = result.get("investigation")
    if inv:
        result["investigation"] = {k: v for k, v in inv.items() if k != "transcript"}
    return result


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/scenarios")
def list_scenarios() -> dict:
    return {"scenarios": list(SCENARIOS), "modes": MODES}


@app.post("/api/scenarios/{scenario_id}")
async def run_scenario(scenario_id: str, mode: str = "decision") -> JSONResponse:
    if scenario_id not in SCENARIOS or mode not in MODES:
        raise HTTPException(404, "unknown scenario or annotation mode")
    async with _lock:
        async with Engine(annotation_mode=mode, use_mcp=scenario_id == "G-G") as engine:
            result = await SCENARIOS[scenario_id](engine)
    return JSONResponse(json.loads(json.dumps(_safe(result.to_dict()), default=str)))


@app.get("/api/benchmark")
def benchmark() -> JSONResponse:
    path = REPORTS_DIR / "governance_benchmark.json"
    if not path.exists():
        raise HTTPException(404, "run `commodity-intelligence benchmark` first")
    report = json.loads(path.read_text(encoding="utf-8"))
    return JSONResponse({"caveat": report["caveat"], "generated_at": report["generated_at"],
                         "variants": [{"variant": v["variant"], "annotation_source": v["annotation_source"],
                                       "summary": v["summary"]} for v in report["variants"]]})


def serve(port: int = 8765) -> None:
    import uvicorn

    warnings.simplefilter("ignore")
    print(f"Runtime Governance UI: http://127.0.0.1:{port}")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
