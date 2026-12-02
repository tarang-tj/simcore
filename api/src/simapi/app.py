"""The API the web interface talks to. It only reads stored runs.

    GET /api/runs                    every run folder under the runs root, newest first
    GET /api/runs/{id}/view          the picture of a coverage run: run 0, frame by frame
    GET /api/runs/{id}/report        that run's one-page HTML report, as stored
    GET /api/compare?run=a&run=b     stored runs side by side (the first is the baseline)

Nothing is computed for the interface except the picture of run 0, and that is checked against
the stored numbers before it is sent. A run id is the name of a folder directly under the runs
root and nothing else: no path can be passed through it. The server listens on 127.0.0.1 only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from simcore.compare import compare_html, load_runs
from simcore.errors import SimcoreError
from simcore.store import META_FILE, REPORT_FILE, read_meta, read_run
from simorbital.view import MODEL as COVERAGE_MODEL
from simorbital.view import view_data


def run_folders(root: Path) -> dict[str, Path]:
    """Run folders directly under the root, by name. A link is never followed out of the root."""
    if not root.is_dir():
        return {}
    return {
        path.name: path
        for path in sorted(root.iterdir())
        if path.is_dir() and not path.is_symlink() and (path / META_FILE).is_file()
    }


def create_app(runs_root: Path, ui_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="simcore local API", docs_url=None, redoc_url=None, openapi_url=None)

    def folder(run_id: str) -> Path:
        found = run_folders(runs_root).get(run_id)
        if found is None:
            raise HTTPException(status_code=404, detail=f"there is no stored run named '{run_id}'")
        return found

    def refuse(exc: SimcoreError) -> HTTPException:
        return HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/runs")
    def list_runs() -> list[dict[str, Any]]:
        rows = []
        for name, path in run_folders(runs_root).items():
            try:
                meta = read_meta(path)
                results = json.loads((path / "results.json").read_text(encoding="utf-8"))
                scenario = results["scenario"]
                rows.append(
                    {
                        "id": name,
                        "name": str(scenario["name"]),
                        "model": str(scenario["model"]),
                        "seed": str(scenario["seed"]),
                        "runs": int(results["runs"]),
                        "created_at": str(meta.get("created_at", "")),
                        "results_sha256": str(meta["results_sha256"]),
                        "viewable": scenario["model"] == COVERAGE_MODEL,
                    }
                )
            except (SimcoreError, OSError, ValueError, KeyError, TypeError):
                rows.append(
                    {
                        "id": name,
                        "name": name,
                        "model": "",
                        "seed": "",
                        "runs": 0,
                        "created_at": "",
                        "results_sha256": "",
                        "viewable": False,
                        "damaged": True,
                    }
                )
        return sorted(rows, key=lambda row: row["created_at"], reverse=True)

    @app.get("/api/runs/{run_id}/view")
    def view(run_id: str) -> dict[str, Any]:
        try:
            data = view_data(folder(run_id))
        except SimcoreError as exc:
            raise refuse(exc) from None
        data.pop("report_path", None)  # a path on this machine is of no use to the page
        data["report"] = f"/api/runs/{run_id}/report"
        return data

    @app.get("/api/runs/{run_id}/report", response_class=HTMLResponse)
    def report(run_id: str) -> HTMLResponse:
        try:
            _, stored = read_run(folder(run_id))  # refuses a report that was edited after the run
        except SimcoreError as exc:
            raise refuse(exc) from None
        return HTMLResponse(stored[REPORT_FILE].decode("utf-8"))

    @app.get("/api/compare", response_class=HTMLResponse)
    def compare(run: list[str] = Query(default=[])) -> HTMLResponse:  # noqa: B008 - how FastAPI declares a query list
        try:
            return HTMLResponse(compare_html(load_runs([folder(run_id) for run_id in run])))
        except SimcoreError as exc:
            raise refuse(exc) from None

    if ui_dir is not None and (ui_dir / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=ui_dir / "assets"), name="assets")

        @app.get("/")
        def index() -> FileResponse:
            return FileResponse(ui_dir / "index.html")

    return app
