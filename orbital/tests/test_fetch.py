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
        if self.path.startswith("/hop?to="):
            self.send_response(302)
            self.send_header("Location", self.path[8:])
            self.end_headers()
            return
        if self.path == "/odd-length.tle":
            self.send_response(200)
            self.send_header("Content-Length", "\u00b2")  # a superscript two: a digit to Python, not a number
            self.end_headers()
            self.wfile.write(PAGES["/good.tle"])
            return
        if self.path == "/short.tle":
            self.send_response(200)
            self.send_header("Content-Length", str(len(PAGES["/good.tle"]) + 50))
            self.end_headers()
            self.wfile.write(PAGES["/good.tle"])
            return
        body = PAGES.get(self.path.split("?")[0])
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
    # a key in the query string is never repeated in a message, whatever went wrong
    for address in ("http://example.com/a b?apikey=SECRET123", f"{server}/a\tb?apikey=SECRET123"):
        with pytest.raises(FetchError) as caught:
            fetch_tle(address, out)
        assert "SECRET123" not in str(caught.value) and "apikey" not in str(caught.value)
    assert list(tmp_path.iterdir()) == []


def test_the_command_reports_what_it_saved(server: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "got.tle"
    assert main(["fetch-tle", f"{server}/good.tle", "--out", str(out)]) == 0
    said = capsys.readouterr().out
    assert "saved 1 objects to" in said and "got.tle.source.yaml" in said
    assert main(["fetch-tle", f"{server}/page.html", "--out", str(tmp_path / "bad.tle")]) == 2
    assert "error:" in capsys.readouterr().err and not (tmp_path / "bad.tle").exists()
    assert main(["fetch-tle", f"{server}/good.tle", "--out", str(tmp_path / "no" / "dir" / "x.tle")]) == 2


def test_redirects_keep_to_the_same_rules_and_odd_addresses_are_plain_errors(server: str, tmp_path: Path) -> None:
    out = tmp_path / "x.tle"
    assert fetch_tle(f"{server}/hop?to=/good.tle", out)["objects"] == 1  # a redirect on the same local server is fine
    out.unlink()
    (tmp_path / "x.tle.source.yaml").unlink()
    for target in ("http://example.com/elements.tle", "ftp://example.com/elements.tle"):
        with pytest.raises(FetchError, match="redirects to .* which is not https"):
            fetch_tle(f"{server}/hop?to={target}", out)
    with pytest.raises(FetchError, match="not allowed"):  # the standard library refuses this one itself
        fetch_tle(f"{server}/hop?to=file:///etc/hosts", out)
    for bad in (
        "https://example.com:0/x.tle",
        "https://example.com/a b.tle",
        "https://[bad/x.tle",
        "https://x:99999/x",
    ):
        with pytest.raises(FetchError):
            fetch_tle(bad, out)
    with pytest.raises(FetchError, match="stopped early"):
        fetch_tle(f"{server}/short.tle", out)
    assert list(tmp_path.iterdir()) == []


def test_a_key_in_the_address_is_not_written_to_the_record(server: str, tmp_path: Path) -> None:
    record = fetch_tle(f"{server}/good.tle?apikey=SECRET123", tmp_path / "k.tle")
    (source,) = record["data_sources"]  # type: ignore[misc]
    assert source["origin"] == f"{server}/good.tle" and "not recorded" in source["note"]
    assert "SECRET123" not in (tmp_path / "k.tle.source.yaml").read_text(encoding="utf-8")


def test_the_record_names_where_the_file_really_came_from_and_errors_hide_the_key(server: str, tmp_path: Path) -> None:
    record = fetch_tle(f"{server}/hop?to=/good.tle", tmp_path / "moved.tle")
    (source,) = record["data_sources"]  # type: ignore[misc]
    assert (
        source["origin"] == f"{server}/good.tle" and f"asked for {server}/hop, which redirected here" in source["note"]
    )
    with pytest.raises(FetchError) as caught:
        fetch_tle(f"{server}/missing.tle?apikey=SECRET123", tmp_path / "none.tle")
    assert "SECRET123" not in str(caught.value) and f"{server}/missing.tle" in str(caught.value)
    assert fetch_tle(f"{server}/odd-length.tle", tmp_path / "odd.tle")["objects"] == 1  # a strange header is ignored
