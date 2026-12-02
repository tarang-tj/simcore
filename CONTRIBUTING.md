# Contributing

Thanks for looking. This is a small project with strict habits, because its only value is
that the numbers can be trusted and traced.

## Set up

Needs Python 3.12.

```
python3 -m venv .venv
.venv/bin/python -m pip install -e "core[dev]" -e orbital
bash scripts/gate.sh
```

The gate runs lint, a format check, strict type checking and the tests for both packages.
Every line it prints must say PASS.

## Before you open a pull request

1. `bash scripts/gate.sh` passes.
2. A change in behaviour comes with a test that fails without it. Compare against a number
   worked out some other way (by hand, from a published case, or by a slower independent
   method), not against the code's own earlier output.
3. If you changed physics, geometry, statistics or a rule in the risk module, add a line to
   `scripts/mutate.py` that breaks your change, and check that
   `.venv/bin/python scripts/mutate.py` still catches everything. It takes a while.
4. A new dependency is listed in `DEPENDENCIES.md` with its version and license before it is
   installed. Permissive licenses only (MIT, BSD, Apache-2.0, PSF and similar).
5. Commit messages follow Conventional Commits (`feat(orbital): ...`, `fix(core): ...`).

## What will not be merged

- A number in a report that cannot be traced to a scenario file, a seed and a data source.
- Synthetic data that is not labelled synthetic, in a file, a test or a screenshot.
- A physics shortcut that is not named in the README with its effect on accuracy.
- A hand-written orbit propagator. Positions come from the `sgp4` library.
- Anything that presents this as a flight-safety, conjunction-assessment or operational
  tool. See "What this is not" in the README.

## Reporting a wrong number

Open an issue with the run folder (or its `scenario.yaml` and `run.json`) and what you
expected. `simcore replay <run folder>` tells you whether the run still reproduces on your
machine, which is the first thing anyone will ask.

## License

By contributing you agree that your contribution is released under the MIT License in
`LICENSE`.
