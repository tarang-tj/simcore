"""Detail tables: rows a model wants shown beside its numbers (a pass list, the closest approaches).

A model adds one with ``sim.table(title, columns, rows)``. Only the tables of run 0 are kept:
they show one run in detail, and the page says which. They are part of the results file, so
replay checks them along with the numbers.
"""

from __future__ import annotations

import numbers
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .charts import esc, format_number
from .errors import ModelError

MAX_TABLES = 12
MAX_ROWS = 500
MAX_COLUMNS = 12
MAX_TEXT = 200

Cell = str | int | float


@dataclass(frozen=True)
class Table:
    title: str
    columns: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]


def _cell(value: object) -> Cell | None:
    """A short text or a finite number; anything else is refused (None)."""
    if isinstance(value, str):
        try:
            value.encode("utf-8")  # a lone surrogate cannot be written to a file
        except UnicodeEncodeError:
            return None
        return value if len(value) <= MAX_TEXT else None
    if isinstance(value, bool):
        return None
    if isinstance(value, numbers.Integral):
        return int(value) if abs(int(value)) <= 10**18 else None  # larger whole numbers do not survive JSON readers
    if isinstance(value, numbers.Real):
        number = float(value)
        return number if abs(number) <= 1e300 else None  # NaN and infinity fail this comparison too
    return None


def checked_tables(model_name: str, raw: Sequence[tuple[object, object, object]]) -> tuple[Table, ...]:
    """The tables a model added, each with a title, named columns and rows of that width."""
    if len(raw) > MAX_TABLES:
        raise ModelError(f"model '{model_name}' added {len(raw)} detail tables; the limit is {MAX_TABLES}")
    tables: list[Table] = []
    for title, columns, rows in raw:
        where = f"model '{model_name}', detail table {title!r:.60}"
        if not (isinstance(title, str) and 0 < len(title) <= MAX_TEXT):
            raise ModelError(f"{where}: the title must be a short text")
        if not (isinstance(columns, (list, tuple)) and 0 < len(columns) <= MAX_COLUMNS):
            raise ModelError(f"{where}: it needs 1 to {MAX_COLUMNS} named columns")
        if not all(isinstance(name, str) and 0 < len(name) <= MAX_TEXT for name in columns):
            raise ModelError(f"{where}: every column name must be a short text")
        if not isinstance(rows, (list, tuple)):
            raise ModelError(f"{where}: the rows must be a list of lists")
        if len(rows) > MAX_ROWS:
            raise ModelError(f"{where}: it can hold at most {MAX_ROWS} rows")
        checked: list[tuple[Cell, ...]] = []
        for number, row in enumerate(rows, start=1):
            cells = [_cell(value) for value in row] if isinstance(row, (list, tuple)) else []
            if len(cells) != len(columns) or any(cell is None for cell in cells):
                raise ModelError(
                    f"{where}: row {number} must have {len(columns)} values, each a short text or a finite number"
                )
            checked.append(tuple(cell for cell in cells if cell is not None))
        tables.append(Table(title, tuple(columns), tuple(checked)))
    return tuple(tables)


def tables_json(tables: Sequence[Table]) -> list[dict[str, Any]]:
    return [
        {"title": table.title, "columns": list(table.columns), "rows": [list(row) for row in table.rows]}
        for table in tables
    ]


def _shown(cell: object) -> str:
    if isinstance(cell, float):
        return format_number(cell)
    return str(cell)


def tables_html(block: Mapping[str, Any]) -> str:
    """The "details" section of the report, from the ``tables`` block of a results file."""
    parts = [
        f"<h2>Details from run {esc(block['run'])}</h2>"
        f'<p class="note">These rows come from one run only (run {esc(block["run"])}, seed {esc(block["seed"])}). '
        "The other runs differ; the ranges above are the summary of all of them.</p>"
    ]
    for table in block["items"]:
        head = "".join(f"<th>{esc(name)}</th>" for name in table["columns"])
        body = "".join(
            "<tr>"
            + "".join(
                f'<td class="num">{esc(_shown(cell))}</td>' if not isinstance(cell, str) else f"<td>{esc(cell)}</td>"
                for cell in row
            )
            + "</tr>"
            for row in table["rows"]
        )
        empty = "" if table["rows"] else '<p class="flat">No rows.</p>'
        parts.append(
            f"<h3>{esc(table['title'])}</h3><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>{empty}"
        )
    return "".join(parts)
