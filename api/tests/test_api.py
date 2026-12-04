"""The local API, called over real HTTP on 127.0.0.1 with the standard library."""

from __future__ import annotations

import hashlib
import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn
import yaml
from simcore.montecarlo import run_monte_carlo
from simcore.scenario import load_scenario
from simcore.store import RESULTS_FILE, save_run

from simapi.app import create_app, run_folders

Site = tuple[str, Path, dict[str, str]]  # (address, runs folder, run ids by name)
REPO = Path(__file__).resolve().parent.parent.parent
COVERAGE: dict[str, Any] = {
    "schema_version": 1,
    "name": "API test <b>",
    "model": "orbital.constellation_coverage",
    "seed": 5,
    "window": {"start": "2027-03-01T00:00:00Z", "days": 1},
    "monte_carlo": {"runs": 2},
    "inputs": {
        "constellation": {
            "kind": "walker",
            "planes": 2,
            "sats_per_plane": 2,
            "altitude_km": 550.0,
            "inclination_deg": 53.0,
            "phasing": 0,
        },
        "min_elevation_deg": 10.0,
        "step_seconds": 60.0,
        "grid": {
            "lat_min_deg": 40.0,
            "lat_max_deg": 41.0,
            "lon_min_deg": -100.0,
            "lon_max_deg": -100.0,
            "resolution_deg": 1.0,
        },
        "stations": [{"name": "Mid", "lat_deg": 40.0, "lon_deg": -100.0, "min_elevation_deg": 10.0}],
    },
    "assumptions": ["A test scenario."],
    "data_sources": [],
}


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, Path, dict[str, str]]]:
    root = tmp_path_factory.mktemp("site")
    runs = root / "runs"
    ids = {}
    for key, change in (("plain", {}), ("broken", {"risk": {"failure_fraction": 0.25}})):
        data = json.loads(json.dumps(COVERAGE))
        data["inputs"].update(change)
        data["name"] = f"API test <b> {key}"
        path = root / f"{key}.yaml"
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        ids[key] = save_run(run_monte_carlo(load_scenario(path)), runs).name
    queue = save_run(run_monte_carlo(load_scenario(REPO / "core" / "examples" / "help-desk.yaml")), runs)
    ids["queue"] = queue.name
    (runs / "not-a-run").mkdir()
    (root / "secret.txt").write_text("outside the runs folder", encoding="utf-8")
    ui = root / "ui"
    (ui / "assets").mkdir(parents=True)
    (ui / "index.html").write_text("<!doctype html><title>ui</title>", encoding="utf-8")
    config = uvicorn.Config(create_app(runs, ui), host="127.0.0.1", port=0, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}", runs, ids
    server.should_exit = True
    thread.join(timeout=5)


def get(url: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(url, timeout=30) as response:  # noqa: S310 - a local test server
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


def test_the_run_list_names_every_stored_run_and_says_which_can_be_drawn(
    site: tuple[str, Path, dict[str, str]],
) -> None:
    base, runs, ids = site
    status, body = get(f"{base}/api/runs")
    rows = {row["id"]: row for row in json.loads(body)}
    assert status == 200 and set(rows) == set(ids.values())  # the folder that is not a run is left out
    plain = rows[ids["plain"]]
    stored = json.loads((runs / ids["plain"] / "run.json").read_text(encoding="utf-8"))
    assert plain["name"] == "API test <b> plain" and plain["seed"] == "5" and plain["runs"] == 2
    assert plain["results_sha256"] == stored["results_sha256"] and plain["viewable"] is True
    assert rows[ids["queue"]]["viewable"] is False and rows[ids["queue"]]["model"] == "reference.single_server_queue"
    # the medians the page sets side by side are the stored ones, for coverage runs only
    for key in ("plain", "broken"):
        summary = json.loads((runs / ids[key] / RESULTS_FILE).read_text(encoding="utf-8"))["summary"]
        assert rows[ids[key]]["medians"] == {
            "longest_gap_minutes": summary["longest_gap_minutes"]["median"],
            "grid_coverage_fraction": summary["grid_coverage_fraction"]["median"],
            "station_contact_minutes_per_day": summary["station_contact_minutes_per_day"]["median"],
        }
    assert rows[ids["plain"]]["medians"]["longest_gap_minutes"] > 0.0  # a real number, not a placeholder
    assert rows[ids["queue"]]["medians"] == {}
    assert set(run_folders(runs)) == set(ids.values())


def test_the_view_is_the_stored_runs_picture_and_points_at_its_report(site: tuple[str, Path, dict[str, str]]) -> None:
    base, runs, ids = site
    status, body = get(f"{base}/api/runs/{ids['broken']}/view")
    view = json.loads(body)
    results = json.loads((runs / ids["broken"] / RESULTS_FILE).read_text(encoding="utf-8"))
    assert status == 200 and view["name"] == "API test <b> broken" and len(view["failed"]) == 1
    assert len(view["sats"]) == 3 and len(view["frame_times"]) == 288
    assert view["run_seed"] == results["replications"][0]["seed"]
    assert (
        view["medians"]["Grid coverage (median of all runs)"] == results["summary"]["grid_coverage_fraction"]["median"]
    )
    assert view["report"] == f"/api/runs/{ids['broken']}/report" and "report_path" not in view
    station = view["stations"][0]  # what the three-dimensional scene draws, sent with the picture
    assert [len(rows) for rows in station["visible"]] == station["count"] and max(station["count"]) >= 1
    assert len(view["sun"]["lat"]) == len(view["sun"]["lon"]) == 288 and view["runs"] == 2
    assert view["summary"]["longest_gap_minutes"] == results["summary"]["longest_gap_minutes"]["median"]
    assert str(runs.parent) not in body  # no path on this machine is sent to the page
    status, page = get(base + view["report"])
    assert status == 200 and page == (runs / ids["broken"] / "report.html").read_text(encoding="utf-8")


def test_two_runs_are_compared_from_their_stored_files(site: tuple[str, Path, dict[str, str]]) -> None:
    base, _, ids = site
    status, page = get(f"{base}/api/compare?run={ids['plain']}&run={ids['broken']}")
    assert status == 200 and "API test &lt;b&gt; plain" in page and "<b>" not in page
    assert "inputs.risk.failure_fraction" in page and "satellites_failed" in page
    status, body = get(f"{base}/api/compare?run={ids['plain']}")
    assert status == 400 and "at least two run folders" in json.loads(body)["detail"]
    status, body = get(f"{base}/api/compare?run={ids['plain']}&run={ids['queue']}")
    assert status == 400 and "do not report the same measures" in json.loads(body)["detail"]


@pytest.mark.parametrize("bad", ["nope", "..", "%2e%2e", "..%2fsecret.txt", "not-a-run", "%2Fetc", "a%00b"])
def test_a_run_id_is_a_folder_name_and_nothing_else(site: tuple[str, Path, dict[str, str]], bad: str) -> None:
    base, _, _ = site
    for tail in ("view", "report"):
        status, body = get(f"{base}/api/runs/{bad}/{tail}")
        assert status in (400, 404) and "outside the runs folder" not in body


def test_refusals_are_plain_messages_and_the_interface_is_served(site: tuple[str, Path, dict[str, str]]) -> None:
    base, runs, ids = site
    status, body = get(f"{base}/api/runs/{ids['queue']}/view")
    assert status == 400 and "the viewer draws orbital.constellation_coverage runs only" in json.loads(body)["detail"]
    report = runs / ids["queue"] / "report.html"
    original = report.read_text(encoding="utf-8")
    report.write_text(original + "<!-- edited -->", encoding="utf-8")
    try:
        status, body = get(f"{base}/api/runs/{ids['queue']}/report")
        assert status == 400 and "report.html was changed after the run" in json.loads(body)["detail"]
    finally:
        report.write_text(original, encoding="utf-8")
    assert get(f"{base}/")[1] == "<!doctype html><title>ui</title>"
    assert get(f"{base}/docs")[0] == 404 and get(f"{base}/openapi.json")[0] == 404


def test_a_link_inside_the_runs_folder_is_not_followed(site: Site, tmp_path: Path) -> None:
    base, runs, ids = site
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    for item in (runs / ids["plain"]).iterdir():  # a complete, valid run that lives outside the runs folder
        (outside / item.name).write_bytes(item.read_bytes())
    link = runs / "linked-run"
    link.symlink_to(outside, target_is_directory=True)
    try:
        listed = {row["id"] for row in json.loads(get(f"{base}/api/runs")[1])}
        assert "linked-run" not in listed and "linked-run" not in run_folders(runs)
        assert get(f"{base}/api/runs/linked-run/view")[0] == 404
        assert get(f"{base}/api/runs/linked-run/report")[0] == 404
    finally:
        link.unlink()


def test_only_a_local_name_is_answered_and_stored_pages_run_no_script(site: Site) -> None:
    base, runs, ids = site
    port = base.rsplit(":", 1)[1]

    def as_host(host: str) -> tuple[int, str]:
        request = urllib.request.Request(f"{base}/api/runs", headers={"Host": host})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 - a local test server
                return response.status, response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")

    # another site's name pointed at this machine: the request carries that name, and is refused
    for host in ("attacker.example", f"attacker.example:{port}", "127.0.0.1.attacker.example"):
        status, body = as_host(host)
        assert status == 400 and ids["plain"] not in body
    assert as_host(f"localhost:{port}")[0] == 200 and as_host(f"127.0.0.1:{port}")[0] == 200

    for path in (f"/api/runs/{ids['plain']}/report", f"/api/compare?run={ids['plain']}&run={ids['broken']}"):
        with urllib.request.urlopen(base + path, timeout=30) as response:  # noqa: S310 - a local test server
            policy = response.headers["Content-Security-Policy"]
            assert "sandbox" in policy and "default-src 'none'" in policy and "script" not in policy
            assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_a_refusal_carries_no_path_and_a_run_that_cannot_be_read_is_a_plain_refusal(site: Site) -> None:
    base, runs, ids = site
    status, body = get(f"{base}/api/runs/{ids['queue']}/view")  # not a coverage run
    assert status == 400 and str(runs) not in body and str(runs.resolve()) not in body and ids["queue"] in body

    copy = runs / "copied-from-a-colleague"
    copy.mkdir()
    for item in (runs / ids["plain"]).iterdir():
        (copy / item.name).write_bytes(item.read_bytes())
    status, body = get(f"{base}/api/runs/copied-from-a-colleague/view")
    assert status == 200 and json.loads(body)["run_id"] == "copied-from-a-colleague"  # the folder asked for

    # files that agree with their hashes and still are not a run: answered in words, not with a 500
    results = json.loads((copy / "results.json").read_text(encoding="utf-8"))
    del results["replications"]
    text = json.dumps(results)
    (copy / "results.json").write_text(text, encoding="utf-8")
    (copy / "report.html").write_bytes(b"\xff\xfe not text")
    meta = json.loads((copy / "run.json").read_text(encoding="utf-8"))
    for name in ("results.json", "report.html"):
        meta["files"][name] = hashlib.sha256((copy / name).read_bytes()).hexdigest()
    if "results_sha256" in meta:
        meta["results_sha256"] = meta["files"]["results.json"]
    (copy / "run.json").write_text(json.dumps(meta), encoding="utf-8")
    for tail in ("view", "report"):
        status, body = get(f"{base}/api/runs/copied-from-a-colleague/{tail}")
        assert status == 400 and str(runs) not in body
        assert "could not be read as a run" in body  # past the hash check, and still answered in words
    for item in copy.iterdir():
        item.unlink()
    copy.rmdir()
