"""Reading two-line element files: good ones in every accepted layout, bad ones refused with the line number."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from simorbital.errors import TleError
from simorbital.tle import checksum, epoch_of, parse_tle_text, satrec_from_tle

from .conftest import verification_tle

CBERS1, CBERS2 = verification_tle("28057")
GPS1, GPS2 = verification_tle("28129")


def test_two_line_and_three_line_files_are_read() -> None:
    text = f"# a comment\n\nCBERS 2\n{CBERS1}\n{CBERS2}\n0 NAVSTAR 53\n{GPS1}\n{GPS2}   trailing\n"
    sets = parse_tle_text(text, "sample.tle")
    assert [(s.name, s.catalog_number) for s in sets] == [("CBERS 2", "28057"), ("NAVSTAR 53", "28129")]
    assert (sets[0].line1, sets[0].line2) == (CBERS1, CBERS2)
    bare = parse_tle_text(f"{CBERS1}\n{CBERS2}\n{GPS1}\n{GPS2}")
    assert [s.name for s in bare] == ["object 28057", "object 28129"]


def test_the_checksum_rule() -> None:
    assert CBERS1[68] == "6" and checksum(CBERS1) == 6  # the published line carries its own check digit
    assert checksum("1 " + "-" * 10) == 1  # a digit counts its value, a minus sign counts 1
    assert checksum("9" * 80) == (9 * 68) % 10  # column 69 and beyond are not summed


def test_the_epoch_is_read_as_a_date() -> None:
    """CBERS 2: epoch 06177.78615833 is day 177 of 2006 (June 26) plus 0.78615833 of a day (18:52:04.08)."""
    epoch = epoch_of(satrec_from_tle(parse_tle_text(f"{CBERS1}\n{CBERS2}")[0]))
    assert abs((epoch - datetime(2006, 6, 26, 18, 52, 4, 80000, tzinfo=UTC)).total_seconds()) < 0.01


def edited(line: str, column: int, char: str) -> str:
    return line[:column] + char + line[column + 1 :]


BAD_FILES = [
    ("checksum-1", f"{edited(CBERS1, 20, '9')}\n{CBERS2}", "bad.tle, line 1: the checksum does not match"),
    ("checksum-2", f"NAME\n{CBERS1}\n{edited(CBERS2, 30, '7')}", "bad.tle, line 3: the checksum does not match"),
    ("two-objects", f"{CBERS1}\n{GPS2}", "bad.tle, line 2: line 2 is for object '28129' but line 1 is for '28057'"),
    ("line-1-twice", f"{CBERS1}\n{CBERS1}", "bad.tle, line 2: expected element line 2 here, got a line starting '1 '"),
    ("no-line-2", f"{CBERS1}", "bad.tle, line 1: element line 1 is not followed by line 2"),
    ("short", f"{CBERS1[:60]}\n{CBERS2}", "bad.tle, line 1: an element line has 69 characters, this one has 60"),
    ("name-only", "JUST A NAME", "bad.tle, line 1: the name 'JUST A NAME' is not followed by element lines"),
    ("two-names", f"NAME\nNAME AGAIN\n{CBERS1}\n{CBERS2}", "bad.tle, line 2: an element line has 69 characters"),
    ("empty", "# nothing here\n\n", "bad.tle: no element sets found"),
    ("non-ascii", f"{CBERS1}\n{edited(CBERS2, 40, 'é')}", "bad.tle, line 2: an element line holds plain ASCII"),
]


@pytest.mark.parametrize(("text", "message"), [case[1:] for case in BAD_FILES], ids=[case[0] for case in BAD_FILES])
def test_a_bad_file_is_refused_with_the_line_number(text: str, message: str) -> None:
    with pytest.raises(TleError) as caught:
        parse_tle_text(text, "bad.tle")
    assert message in str(caught.value)
