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
from urllib.parse import urlsplit

import yaml
from simcore.errors import SimcoreError

from .tle import epoch_of, parse_tle_text, satrec_from_tle

MAX_BYTES = 20_000_000
TIMEOUT_SECONDS = 30.0
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


class FetchError(SimcoreError):
    """The elements could not be fetched or are not usable. The message says which."""


def fetch_tle(url: str, out: Path, *, now: datetime | None = None) -> dict[str, object]:
    """Download ``url`` to ``out`` and write ``out`` + '.source.yaml'. Returns what was recorded."""
    parts = urlsplit(url)
    local = parts.hostname in LOCAL_HOSTS
    if parts.scheme != "https" and not (parts.scheme == "http" and local):
        raise FetchError(f"the address must start with https:// (got '{url}')")
    if parts.username or parts.password:
        raise FetchError("the address must not carry a user name or password; they would be written to the source file")
    request = urllib.request.Request(url, headers={"User-Agent": "simcore-orbital"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 - scheme checked above
            body = response.read(MAX_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise FetchError(f"could not fetch {url}: {getattr(exc, 'reason', exc)}") from None
    if len(body) > MAX_BYTES:
        raise FetchError(f"the file at {url} is larger than {MAX_BYTES:,} bytes; fetch a smaller group")
    try:
        text = body.decode("ascii")
    except UnicodeDecodeError:
        raise FetchError(f"what came back from {url} is not plain text, so it is not a TLE file") from None
    sets = parse_tle_text(text, source=url)  # raises TleError, naming the line, if this is not a TLE file
    epochs = sorted(epoch_of(satrec_from_tle(one)) for one in sets)
    fetched = (now or datetime.now(UTC)).replace(microsecond=0)
    record: dict[str, object] = {
        "file": out.name,
        "sha256": hashlib.sha256(body).hexdigest(),
        "objects": len(sets),
        "oldest_element_date": epochs[0].isoformat(),
        "newest_element_date": epochs[-1].isoformat(),
        "data_sources": [
            {
                "name": out.stem,
                "kind": "real",
                "origin": url,
                "fetched_at": fetched.isoformat(),
                "note": f"{len(sets)} objects; element dates {epochs[0]:%Y-%m-%d} to {epochs[-1]:%Y-%m-%d}",
            }
        ],
    }
    try:
        out.write_bytes(body)
        Path(f"{out}.source.yaml").write_text(yaml.safe_dump(record, sort_keys=False), encoding="utf-8")
    except OSError as exc:
        raise FetchError(f"could not save {out}: {exc.strerror or exc}") from None
    return record
