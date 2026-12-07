"""Offline evaluation reports (FR-09), auditors only.

Reports are produced by `python -m evaluation.run_evaluation` and stored as JSON in
evaluation/results/. These endpoints only read them.
"""
import json
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from backend.core.config import PROJECT_ROOT
from backend.core.security import require_auditor

router = APIRouter(prefix="/api/evaluation", tags=["evaluation"])

RESULTS_DIR = PROJECT_ROOT / "evaluation" / "results"


def _reports() -> list[Path]:
    return sorted(RESULTS_DIR.glob("eval_*.json")) if RESULTS_DIR.exists() else []


@router.get("/runs")
def list_runs(role: Annotated[str, Depends(require_auditor)]) -> list[dict]:
    runs = []
    for path in reversed(_reports()):
        data = json.loads(path.read_text(encoding="utf-8"))
        runs.append({"run_id": path.stem, "run_at": data["run_at"], "llm_model": data["config"]["llm_model"],
                     "full": "ask" in data, "metrics": data["metrics"]})
    return runs


@router.get("/runs/{run_id}")
def get_run(run_id: str, role: Annotated[str, Depends(require_auditor)]) -> dict:
    path = RESULTS_DIR / f"{run_id}.json"
    if not run_id.startswith("eval_") or path not in _reports():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluation run not found")
    return json.loads(path.read_text(encoding="utf-8"))
