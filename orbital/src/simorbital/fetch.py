"""Fetch a TLE file from a public source the user names, and keep it with its fetch date.

    simorbital fetch-tle <https URL> --out elements.tle      (the command is in cli.py)

Nothing is fetched unless this command is run, and no provider is built in. The file is saved
only if it parses as two-line elements. Beside it goes ``<name>.source.yaml``: the URL, the
fetch time, the file's SHA-256, how many objects it holds and the dates of the oldest and newest
element sets. Its ``data_sources`` entry can be pasted into a scenario, so the report shows
where the elements came from and how old they were when the study ran.
"""

from __future__ import annotations

import hashlib
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import yaml
from simcore.errors import SimcoreError

from .tle import epoch_of, parse_tle_text, satrec_from_tle

MAX_BYTES = 20_000_000
TIMEOUT_SECONDS = 30.0
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def _allowed(url: str, local_ok: bool) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" or (local_ok and parts.scheme == "http" and parts.hostname in LOCAL_HOSTS)


class _SameRules(urllib.request.HTTPRedirectHandler):
    """A redirect is followed only to an address the first request would have been allowed to use."""

    def __init__(self, local_ok: bool) -> None:
        self.local_ok = local_ok

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        if not _allowed(newurl, self.local_ok):
            raise FetchError(f"the address redirects to '{newurl}', which is not https, so it was not followed")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class FetchError(SimcoreError):
    """The elements could not be fetched or are not usable. The message says which."""


def fetch_tle(url: str, out: Path, *, now: datetime | None = None) -> dict[str, object]:
    """Download ``url`` to ``out`` and write ``out`` + '.source.yaml'. Returns what was recorded."""
    try:
        parts = urlsplit(url)
        local = parts.hostname in LOCAL_HOSTS
        port_ok = parts.port is None or parts.port > 0
    except ValueError:
        raise FetchError(f"'{url}' is not an address this can fetch") from None
    if parts.username or parts.password:
        raise FetchError("the address must not carry a user name or password; they would be written to the source file")
    # a query string often carries a key or a token, so messages and the record show the address without it
    shown = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    if not _allowed(url, local) or not port_ok or " " in url:
        raise FetchError(f"the address must start with https:// and hold no space (got '{shown}')")
    request = urllib.request.Request(url, headers={"User-Agent": "simcore-orbital"})
    opener = urllib.request.build_opener(_SameRules(local))
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read(MAX_BYTES + 1)
            expected = response.headers.get("Content-Length") or ""
            final = urlsplit(response.geturl())  # where the file really came from, after any redirect
    except FetchError:
        raise
    except Exception as exc:  # the network fails in many ways; none of them should show a stack trace
        why = str(getattr(exc, "reason", None) or exc or type(exc).__name__)
        if parts.query and parts.query in why:  # the library quotes the address it was given
            why = type(exc).__name__
        raise FetchError(f"could not fetch {shown}: {why}") from None
    if len(body) > MAX_BYTES:
        raise FetchError(f"the file at {shown} is larger than {MAX_BYTES:,} bytes; fetch a smaller group")
    plain = expected.isascii() and expected.isdigit() and len(expected) <= 12  # the server chooses this text
    if plain and int(expected) != len(body):
        got = f"{len(body):,} of {int(expected):,} bytes"
        raise FetchError(f"the download from {shown} stopped early ({got}); try again")
    try:
        text = body.decode("ascii")
    except UnicodeDecodeError:
        raise FetchError(f"what came back from {shown} is not plain text, so it is not a TLE file") from None
    sets = parse_tle_text(text, source=shown)  # raises TleError, naming the line, if this is not a TLE file
    epochs = sorted(epoch_of(satrec_from_tle(one)) for one in sets)
    fetched = (now or datetime.now(UTC)).replace(microsecond=0)
    origin = urlunsplit((final.scheme, final.netloc, final.path, "", ""))
    note = f"{len(sets)} objects; element dates {epochs[0]:%Y-%m-%d} to {epochs[-1]:%Y-%m-%d}"
    if parts.query or final.query:
        note += "; the address had a query string, which is not recorded"
    if origin != shown:
        note += f"; asked for {shown}, which redirected here"
    record: dict[str, object] = {
        "file": out.name,
        "sha256": hashlib.sha256(body).hexdigest(),
        "objects": len(sets),
        "oldest_element_date": epochs[0].isoformat(),
        "newest_element_date": epochs[-1].isoformat(),
        "data_sources": [
            {"name": out.stem, "kind": "real", "origin": origin, "fetched_at": fetched.isoformat(), "note": note}
        ],
    }
    try:
        out.write_bytes(body)
        Path(f"{out}.source.yaml").write_text(yaml.safe_dump(record, sort_keys=False), encoding="utf-8")
    except OSError as exc:
        raise FetchError(f"could not save {out}: {exc.strerror or exc}") from None
    return record
