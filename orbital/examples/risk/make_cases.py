"""Write the six risk cases from baseline.yaml: run  python make_cases.py  in this folder.

Each case is the baseline with one risk block added, a new name and one more assumption.
A test checks that the files in the repository are exactly what this script writes.
"""

from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent
ANCHOR = "  sample_every_days: 30\n"
LAST_ASSUMPTION = "  - The Bothell station position is approximate.\n"

CASES: dict[str, tuple[str, str, str]] = {
    "fail-01": (
        "1 percent of satellites failed",
        "  risk:\n    failure_fraction: 0.01\n",
        "Failure case: 1 percent of 24 satellites is less than one, and the rule is never fewer than one, "
        "so one satellite chosen at random is dead for the whole year in each run.",
    ),
    "fail-05": (
        "5 percent of satellites failed",
        "  risk:\n    failure_fraction: 0.05\n",
        "Failure case: 5 percent of 24 satellites rounds to one, so this case is the same as the 1 percent case. "
        "One satellite chosen at random is dead for the whole year in each run.",
    ),
    "fail-10": (
        "10 percent of satellites failed",
        "  risk:\n    failure_fraction: 0.1\n",
        "Failure case: 10 percent of 24 satellites rounds to two. "
        "Two satellites chosen at random are dead for the whole year in each run.",
    ),
    "delay-030": (
        "plane 2 launched 30 days late",
        "  risk:\n    launch_delay:\n      plane: 2\n      days: 30.0\n",
        "Delay case: the six satellites of plane 2 are absent for the first 30 days, which is 1 of the 13 simulated days.",
    ),
    "delay-090": (
        "plane 2 launched 90 days late",
        "  risk:\n    launch_delay:\n      plane: 2\n      days: 90.0\n",
        "Delay case: the six satellites of plane 2 are absent for the first 90 days, which is 3 of the 13 simulated days.",
    ),
    "delay-180": (
        "plane 2 launched 180 days late",
        "  risk:\n    launch_delay:\n      plane: 2\n      days: 180.0\n",
        "Delay case: the six satellites of plane 2 are absent for the first 180 days, which is 6 of the 13 simulated days.",
    ),
}


def case_text(baseline: str, key: str) -> str:
    title, risk, assumption = CASES[key]
    header, body = baseline.split("schema_version: 1\n", 1)
    assert ANCHOR in body and LAST_ASSUMPTION in body and "name: PNW year, baseline\n" in body
    body = body.replace("name: PNW year, baseline\n", f"name: PNW year, {title}\n")
    body = body.replace(ANCHOR, ANCHOR + risk)
    body = body.replace(LAST_ASSUMPTION, LAST_ASSUMPTION + f"  - \"{assumption}\"\n")
    note = f"# Risk set, case {key}: written by make_cases.py from baseline.yaml. Do not edit by hand.\n"
    return note + "schema_version: 1\n" + body


def main() -> None:
    baseline = (HERE / "baseline.yaml").read_text(encoding="utf-8")
    for key in CASES:
        (HERE / f"{key}.yaml").write_text(case_text(baseline, key), encoding="utf-8")
        print(f"wrote {key}.yaml")


if __name__ == "__main__":
    main()
