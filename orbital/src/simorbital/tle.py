"""Read two-line element sets (TLEs).

Accepts the two-line form and the three-line form with a name line (with or without a
leading "0 "). Blank lines and lines starting with "#" are skipped. Every element line is
checked: length, line number, checksum, and that both lines name the same object. A file
that fails is refused with the line number, never half-read.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sgp4.api import WGS72, Satrec

from .errors import TleError

LINE_LENGTH = 69


@dataclass(frozen=True)
class Tle:
    name: str
    line1: str
    line2: str

    @property
    def catalog_number(self) -> str:
        return self.line1[2:7].strip()


def checksum(line: str) -> int:
    """The TLE checksum of the first 68 characters: digits add their value, a minus sign adds 1."""
    return sum(int(c) if c.isdigit() else (1 if c == "-" else 0) for c in line[: LINE_LENGTH - 1]) % 10


def _check_line(line: str, number: str, line_no: int, source: str) -> None:
    where = f"{source}, line {line_no}"
    if len(line) < LINE_LENGTH:
        raise TleError(f"{where}: an element line has {LINE_LENGTH} characters, this one has {len(line)}")
    if not line.isascii():
        raise TleError(f"{where}: an element line holds plain ASCII characters only")
    if line[0] != number or line[1] != " ":
        raise TleError(f"{where}: expected element line {number} here, got a line starting {line[:2]!r}")
    if not line[LINE_LENGTH - 1].isdigit() or int(line[LINE_LENGTH - 1]) != checksum(line):
        raise TleError(
            f"{where}: the checksum does not match (last digit is {line[LINE_LENGTH - 1]!r}, "
            f"the line adds up to {checksum(line)}); the line was probably edited or cut"
        )


def parse_tle_text(text: str, source: str = "TLE text") -> list[Tle]:
    """Every element set in ``text``, in file order. Raises TleError on the first bad line."""
    rows = [(n, raw.rstrip()) for n, raw in enumerate(text.splitlines(), start=1)]
    rows = [(n, line) for n, line in rows if line.strip() and not line.lstrip().startswith("#")]
    sets: list[Tle] = []
    index = 0
    while index < len(rows):
        line_no, line = rows[index]
        name = ""
        if not line.startswith("1 "):  # a name line comes first in the three-line form
            name = line[2:].strip() if line.startswith("0 ") else line.strip()
            index += 1
            if index >= len(rows):
                raise TleError(f"{source}, line {line_no}: the name {name!r} is not followed by element lines")
            line_no, line = rows[index]
        _check_line(line, "1", line_no, source)
        if index + 1 >= len(rows):
            raise TleError(f"{source}, line {line_no}: element line 1 is not followed by line 2")
        line2_no, line2 = rows[index + 1]
        _check_line(line2, "2", line2_no, source)
        if line[2:7] != line2[2:7]:
            raise TleError(
                f"{source}, line {line2_no}: line 2 is for object {line2[2:7].strip()!r} "
                f"but line 1 is for {line[2:7].strip()!r}"
            )
        sets.append(Tle(name or f"object {line[2:7].strip()}", line[:LINE_LENGTH], line2[:LINE_LENGTH]))
        index += 2
    if not sets:
        raise TleError(f"{source}: no element sets found")
    return sets


def satrec_from_tle(tle: Tle) -> Satrec:
    """The SGP4 object for one element set (WGS-72 constants, as the elements were fitted)."""
    try:
        sat = Satrec.twoline2rv(tle.line1, tle.line2, WGS72)
    except ValueError as exc:
        raise TleError(f"{tle.name}: the element lines could not be read ({exc})") from None
    if sat.error != 0:
        raise TleError(f"{tle.name}: the elements are not a usable orbit (SGP4 error {sat.error})")
    return sat


def epoch_of(sat: Satrec) -> datetime:
    """The time the elements describe, as a UTC datetime."""
    days = (sat.jdsatepoch - 2440587.5) + sat.jdsatepochF
    return datetime(1970, 1, 1, tzinfo=UTC) + timedelta(days=days)
