"""The API the web interface talks to. It only reads stored runs.

    GET /api/runs                    every run folder under the runs root, newest first; a coverage run
                                     carries its stored medians, so the page can set runs side by side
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

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from simcore.compare import compare_html, load_runs
from simcore.errors import SimcoreError
from simcore.store import META_FILE, REPORT_FILE, read_meta, read_run
from simorbital.view import MODEL as COVERAGE_MODEL
from simorbital.view import SUMMARY_KEYS, view_data
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

LOCAL_NAMES = ("127.0.0.1", "localhost")
# A stored report is HTML from a run folder, which may have come from someone else. It is shown with no
# script, no requests and no origin of its own, so it cannot call this API.
AS_A_DOCUMENT = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox",
    "X-Content-Type-Options": "nosniff",
}


async def local_only(request: Request, call_next: RequestResponseEndpoint) -> Response:
    """Answer only when called as 127.0.0.1 or localhost, and change nothing for a page from elsewhere.

    A web page on another site can point its own name at 127.0.0.1 and call this server from the
    browser. Its requests carry that other name in Host, so they are refused here.
    """
    host = request.headers.get("host", "")
    if host.split(":")[0] not in LOCAL_NAMES:
        return JSONResponse({"detail": "this server answers only as 127.0.0.1 or localhost"}, status_code=400)
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin is not None and origin != f"http://{host}":
        return JSONResponse({"detail": "this request came from another page and was refused"}, status_code=403)
    return await call_next(request)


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
    app.add_middleware(BaseHTTPMiddleware, dispatch=local_only)

    def folder(run_id: str) -> Path:
        found = run_folders(runs_root).get(run_id)
        if found is None:
            raise HTTPException(status_code=404, detail=f"there is no stored run named '{run_id}'")
        return found

    def refuse(exc: Exception) -> HTTPException:
        if not isinstance(exc, SimcoreError):
            return HTTPException(status_code=400, detail="the stored files of this run could not be read as a run")
        text = str(exc)
        for root in sorted({str(runs_root.resolve()), str(runs_root)}, key=len, reverse=True):
            text = text.replace(root + "/", "").replace(root, "the runs folder")  # no path on this machine is sent
        return HTTPException(status_code=400, detail=text)

    @app.get("/api/runs")
    def list_runs() -> list[dict[str, Any]]:
        rows = []
        for name, path in run_folders(runs_root).items():
            try:
                meta = read_meta(path)
                results = json.loads((path / "results.json").read_text(encoding="utf-8"))
                scenario = results["scenario"]
                medians = {}
                if scenario["model"] == COVERAGE_MODEL:  # read from the stored summary, never worked out here
                    medians = {key: float(results["summary"][key]["median"]) for key in SUMMARY_KEYS}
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
                        "medians": medians,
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
                        "medians": {},
                        "damaged": True,
                    }
                )
        return sorted(rows, key=lambda row: row["created_at"], reverse=True)

    @app.get("/api/runs/{run_id}/view")
    def view(run_id: str) -> dict[str, Any]:
        try:
            data = view_data(folder(run_id))
        except (SimcoreError, KeyError, TypeError, ValueError) as exc:
            raise refuse(exc) from None
        data.pop("report_path", None)  # a path on this machine is of no use to the page
        data["run_id"] = run_id  # the folder asked for, whatever a copied run.json says
        data["report"] = f"/api/runs/{run_id}/report"
        return data

    @app.get("/api/runs/{run_id}/report", response_class=HTMLResponse)
    def report(run_id: str) -> HTMLResponse:
        try:
            _, stored = read_run(folder(run_id))  # refuses a report that was edited after the run
            page = stored[REPORT_FILE].decode("utf-8")
        except (SimcoreError, KeyError, TypeError, ValueError) as exc:
            raise refuse(exc) from None
        return HTMLResponse(page, headers=AS_A_DOCUMENT)

    @app.get("/api/compare", response_class=HTMLResponse)
    def compare(run: list[str] = Query(default=[])) -> HTMLResponse:  # noqa: B008 - how FastAPI declares a query list
        try:
            return HTMLResponse(compare_html(load_runs([folder(run_id) for run_id in run])), headers=AS_A_DOCUMENT)
        except (SimcoreError, KeyError, TypeError, ValueError) as exc:
            raise refuse(exc) from None

    if ui_dir is not None and (ui_dir / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=ui_dir / "assets"), name="assets")

        @app.get("/")
        def index() -> FileResponse:
            return FileResponse(ui_dir / "index.html")

    return app
