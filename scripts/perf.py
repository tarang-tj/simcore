"""Time the orbital coverage model at several constellation sizes and print a table.

    .venv/bin/python scripts/perf.py

Every case is the made-up Walker pattern of orbital/examples/perf-500-sats-90-days.yaml with a
different number of satellites: 90 days represented by 9 sampled days at a 120-second step, 80
grid points, one station, TWO runs (the fewest a scenario may ask for). Each case runs in its own process, so the peak memory is that
case's alone. The numbers are for the machine this is run on; LIMITATIONS.md says which machine
the published table came from.
"""

from __future__ import annotations

import copy
import json
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "orbital" / "examples" / "perf-500-sats-90-days.yaml"
SIZES = ((6, 11), (10, 20), (20, 25), (24, 25), (40, 25))  # planes, satellites in each
CHILD = """
import json, resource, sys, time
from pathlib import Path
from simcore.montecarlo import run_monte_carlo
from simcore.scenario import load_scenario
begin = time.perf_counter()
result = run_monte_carlo(load_scenario(Path(sys.argv[1])))
seconds = time.perf_counter() - begin
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps({"seconds": seconds, "peak": peak, "runs": len(result.replications)}))
"""


def main() -> int:
    base = yaml.safe_load(BASE.read_text(encoding="utf-8"))
    per_mb = (
        1024 * 1024 if platform.system() == "Darwin" else 1024
    )  # ru_maxrss: bytes on macOS, kB on Linux
    print(f"{platform.platform()}, Python {platform.python_version()}")
    print(
        "| Satellites | Satellite positions in each run | Seconds for two runs | Peak memory (MB) |"
    )
    print("|---|---|---|---|")
    with tempfile.TemporaryDirectory() as folder:
        for planes, each in SIZES:
            case = copy.deepcopy(base)
            case["name"] = f"Speed check, {planes * each} satellites"
            case["monte_carlo"] = {"runs": 2}
            case["inputs"]["constellation"].update(planes=planes, sats_per_plane=each)
            path = Path(folder) / f"perf-{planes * each}.yaml"
            path.write_text(yaml.safe_dump(case, sort_keys=False), encoding="utf-8")
            positions = planes * each * 9 * int(86400 / case["inputs"]["step_seconds"])
            done = subprocess.run(
                [sys.executable, "-c", CHILD, str(path)],
                capture_output=True,
                text=True,
                check=False,
            )
            if done.returncode != 0:
                why = done.stderr.strip().splitlines()[-1]
                if "more than this model holds in memory" in why:
                    why = "refused before starting: more positions than the model holds in memory at once"
                print(f"| {planes * each} | {positions:,} | {why} | |")
                continue
            got = json.loads(done.stdout.strip().splitlines()[-1])
            print(
                f"| {planes * each} | {positions:,} | {got['seconds']:.1f} | {got['peak'] / per_mb:,.0f} |"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
