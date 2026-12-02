"""Fetching a TLE file from an address the user gives: saved with its fetch date, refused when it is not one."""

from __future__ import annotations

import http.server
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from simcore.schema import DataSource

from simorbital.cli import main
from simorbital.errors import TleError
from simorbital.fetch import FetchError, fetch_tle

from .conftest import verification_tle

ELEMENTS = "CBERS 2\n" + "\n".join(verification_tle("28057")) + "\n"
PAGES = {
    "/good.tle": ELEMENTS.encode("ascii"),
    "/page.html": b"<html>not elements</html>\n",
    "/odd.tle": "caf\xe9".encode("latin-1"),
}


class _Handler(http.server.BaseHTTPRequestHandler):
    seen_agent: str | None = None

    def do_GET(self) -> None:  # noqa: N802 - the name the standard library calls
        type(self).seen_agent = self.headers.get("User-Agent")
        body = PAGES.get(self.path)
        self.send_response(200 if body is not None else 404)
        self.end_headers()
        self.wfile.write(body or b"")

    def log_message(self, *args: object) -> None:
        return None


@pytest.fixture
def server() -> Iterator[str]:
    httpd = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def test_a_fetched_file_is_saved_with_where_and_when_it_came_from(server: str, tmp_path: Path) -> None:
    out = tmp_path / "cbers.tle"
    when = datetime(2027, 3, 2, 12, 0, 30, 999, tzinfo=UTC)
    record = fetch_tle(f"{server}/good.tle", out, now=when)
    assert out.read_text(encoding="ascii") == ELEMENTS
    stored = yaml.safe_load((tmp_path / "cbers.tle.source.yaml").read_text(encoding="utf-8"))
    assert stored == record and stored["objects"] == 1 and stored["file"] == "cbers.tle"
    assert (
        stored["oldest_element_date"].startswith("2006-06-26")
        and stored["newest_element_date"] == stored["oldest_element_date"]
    )
    (source,) = stored["data_sources"]
    assert source["origin"] == f"{server}/good.tle" and source["fetched_at"] == "2027-03-02T12:00:30+00:00"
    parsed = DataSource.model_validate(source)  # the entry is accepted by a scenario file as it stands
    assert parsed.kind == "real" and parsed.fetched_at == when.replace(microsecond=0)
    assert _Handler.seen_agent == "simcore-orbital"  # nothing about the user or the project is sent


def test_what_is_not_a_tle_file_is_refused_and_nothing_is_saved(server: str, tmp_path: Path) -> None:
    out = tmp_path / "x.tle"
    with pytest.raises(TleError, match="line"):
        fetch_tle(f"{server}/page.html", out)
    with pytest.raises(FetchError, match="not plain text"):
        fetch_tle(f"{server}/odd.tle", out)
    with pytest.raises(FetchError, match="could not fetch"):
        fetch_tle(f"{server}/missing.tle", out)
    with pytest.raises(FetchError, match="must start with https://"):
        fetch_tle("http://example.com/elements.tle", out)
    with pytest.raises(FetchError, match="must start with https://"):
        fetch_tle("file:///etc/passwd", out)
    with pytest.raises(FetchError, match="must not carry a user name or password"):
        fetch_tle("https://me:secret@example.com/elements.tle", out)
    assert list(tmp_path.iterdir()) == []


def test_the_command_reports_what_it_saved(server: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "got.tle"
    assert main(["fetch-tle", f"{server}/good.tle", "--out", str(out)]) == 0
    said = capsys.readouterr().out
    assert "saved 1 objects to" in said and "got.tle.source.yaml" in said
    assert main(["fetch-tle", f"{server}/page.html", "--out", str(tmp_path / "bad.tle")]) == 2
    assert "error:" in capsys.readouterr().err and not (tmp_path / "bad.tle").exists()
    assert main(["fetch-tle", f"{server}/good.tle", "--out", str(tmp_path / "no" / "dir" / "x.tle")]) == 2
