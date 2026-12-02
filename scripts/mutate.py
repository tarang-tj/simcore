"""Mutation check: break the code one line at a time and confirm the tests notice.

Run from the repository root:  .venv/bin/python scripts/mutate.py [core] [orbital]
Each entry is (file under the package's source folder, exact text, replacement, what breaks). Bytecode
caching is off for every run (a stale .pyc once hid a result). A mutation counts as caught only
when pytest ran and a test failed (exit code 1 with a FAILED line); a syntax error, an import
error or a time out is reported as BROKEN and fails the check. Exit code 0 only when the baseline
is green before and after, no pattern is stale, and every mutation is caught. Do not edit the
source while this runs: each file is put back after its mutation.
"""

import os
import pathlib
import subprocess
import sys

CORE = pathlib.Path(__file__).resolve().parent.parent / "core"
ORBITAL = CORE.parent / "orbital"
PY = str(CORE.parent / ".venv" / "bin" / "python")
ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
TIMEOUT_SECONDS = 180  # a mutation that makes the suite hang is reported, not waited for
M = [
 ('rng.py','    text = "".join(f"{len(part)}:{part}" for part in parts)','    text = "|".join(parts)','seed derivation loses its length prefix'),
 ('stats.py','    position = q * (len(ordered) - 1)','    position = q * (len(ordered) - 1) * 0.999','percentile rank off'),
 ('engine.py','if next_time is None or next_time >= self.duration_seconds:','if next_time is None or next_time > self.duration_seconds:','window end included'),
 ('schema.py','    if value.utcoffset() is None:\n        raise ValueError(f"needs a time zone; {_WHEN_HINT}")\n    return value','    return value','time zone no longer required'),
 ('reference/queue.py','DEPARTURE_FIRST = 0\nARRIVAL_SECOND = 1','DEPARTURE_FIRST = 1\nARRIVAL_SECOND = 0','arrival before departure on a tie'),
 ('montecarlo.py','    return derive_seed(root_seed, "replication", index)','    return derive_seed(root_seed, "replication")','every run gets the same seed'),
 ('charts.py','    return html.escape(str(value), quote=True)','    return str(value)','report text not escaped'),
 ('schema.py','    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)','    model_config = ConfigDict(extra="forbid", frozen=True)','silent type coercion allowed'),
 ('events.py','        heapq.heappush(self._heap, (time, priority, self._next_seq, handle))','        heapq.heappush(self._heap, (time, priority, -self._next_seq, handle))','ties fire newest first'),
 ('reference/inventory.py','            if on_hand + on_order <= inputs.reorder_point:','            if on_hand + on_order < inputs.reorder_point:','reorder one unit late'),
 ('scenario.py','                if key in seen:','                if False:','duplicate keys accepted'),
 ('montecarlo.py','                "p10": s.p10,\n                "p90": s.p90,','                "p10": s.p90,\n                "p90": s.p10,','p10 and p90 swapped in the results file'),
 ('stats.py','    worst = None if better == "neutral" else (ordered[0] if better == "higher" else ordered[-1])','    worst = None if better == "neutral" else (ordered[-1] if better == "higher" else ordered[0])','worst case points the wrong way'),
 ('montecarlo.py','    for path in sorted(loaded.scenario.monte_carlo.vary):','    for path in loaded.scenario.monte_carlo.vary:','vary order not fixed'),
 ('scenario.py','            digest.update(f"\\n{item.name}\\0{item.sha256}".encode())','            pass','inputs hash ignores the input files'),
 ('schema.py','    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)','    model_config = ConfigDict(extra="ignore", strict=True, frozen=True)','unknown fields silently ignored'),
 ('rng.py','        span = high - low + 1','        span = high - low','integer draw never reaches the top value'),
 ('engine.py','(time := index * step_seconds)','(time := __import__("functools").reduce(lambda a, b: a + b, [step_seconds] * index, 0.0))','step times accumulate rounding error'),
 ('report.py','    if runs < SMALL_STUDY:','    if False:','no warning on a small study'),
 ('cli.py','            print(f"  - {problem}", file=sys.stderr)\n        return 2','            print(f"  - {problem}", file=sys.stderr)\n        return 0','a broken scenario exits 0'),
 ('schema.py','        if self.kind == "real" and self.fetched_at is None:','        if False:','real data accepted without a fetch date'),
 ('scenario.py','    problems.extend(_vary_problems(scenario))\n','','vary paths not checked at load'),
 ('reference/queue.py','            busy_seconds += sim.now - busy_since\n        if not waits:','            pass\n        if not waits:','busy time at the window end dropped'),
 ('reference/inventory.py','                arrival_day = day + inputs.lead_time_days','                arrival_day = day + inputs.lead_time_days + 1','orders arrive a day late'),
 ('scenario.py','    return f" (got {given!r})"','    return ""','error lines hide the value given'),
 ('model.py','    if existing is not None and existing is not cls:','    if False:','a model name can be taken over'),
 ('schema.py','    seed: int = Field(ge=0, lt=MAX_SEED)','    seed: int = Field(ge=0)','no upper limit on the seed'),
 ('montecarlo.py','            if spec.min is not None:\n                value = max(value, spec.min)\n','','lower clip limit ignored'),
 ('cli.py','        if args.debug:\n            raise\n','','debug flag ignored'),
 ('store.py','        "results_sha256": digest,','        "results_sha256": digest[::-1],','wrong results hash stored'),
 # patterns rewritten after the review fixes
 ('store.py','        if hashlib.sha256(data).hexdigest() != meta["files"][name]:','        if False:','replay skips the stored-file hash checks'),
 ('store.py','            directory.mkdir(parents=True, exist_ok=False)','            directory.mkdir(parents=True, exist_ok=True)','a second run in the same second overwrites'),
 ('montecarlo.py','        seed=seed,\n','        seed=loaded.scenario.seed,\n','every run uses the root seed'),
 ('model.py','        except Exception as exc:','        except ZeroDivisionError as exc:','one broken plugin breaks every model lookup'),
 # the 18 wiring mutations from the Phase 1 review (plans/reports/code-reviewer-261202-0330-core-phase1.md)
 ('scenario.py','        for path, value in overrides.items():\n            _assign(data, path, value)','        for path, value in overrides.items():\n            pass','R-M1 varied inputs never reach the model'),
 ('montecarlo.py','.run(sim, inputs, loaded.file_paths())','.run(sim, inputs, {})','R-M2 input files never reach the model'),
 ('montecarlo.py','duration_seconds=loaded.scenario.window.duration_seconds,','duration_seconds=loaded.scenario.window.duration_seconds * 2,','R-M3 every run simulates twice the window'),
 ('report.py',"worst = f\"{format_number(summary['worst'])} (worst","worst = f\"{format_number(summary['max'])} (worst",'R-M4 report prints the maximum as the worst'),
 ('report.py','{esc(format_number(summary["median"]))}','{esc(format_number(summary["mean"]))}','R-M5 report prints the mean in the Median column'),
 ('report.py','{esc(source.origin)}','{source.origin}','R-M6 data source origin not escaped'),
 ('charts.py','    size = abs(value)','    size = value','R-M7 negative numbers formatted by sign'),
 ('charts.py','    median_x = x(summary["median"])','    median_x = x(summary["p10"])','R-M8 chart median line drawn at p10'),
 ('store.py','            digest.update(path.read_bytes() + b"\\0")','            digest.update(b"\\0")','R-M9 code hash ignores file contents'),
 ('store.py','"inputs_sha256": loaded.inputs_sha256,','"inputs_sha256": loaded.sha256,','R-M10 inputs hash recorded as the scenario hash'),
 ('engine.py','            self._now = time\n','','R-M11 clock not advanced while stepping'),
 ('cli.py','format_number(s.worst)}','format_number(s.maximum)}','R-M12 command line prints the maximum as the worst'),
 ('schema.py','            _require_zone(self.fetched_at)','            pass','R-M13 real source accepted without a time zone'),
 ('montecarlo.py','                not isinstance(value, bool)\n                and isinstance','                isinstance','R-M14 boolean accepted as a metric'),
 ('engine.py','derive_seed(self.seed, "stream", name)','derive_seed(self.seed, "streams", name)','R-M15 stream seed label changed'),
 ('montecarlo.py','    return derive_seed(root_seed, "replication", index)','    return derive_seed(root_seed, "rep", index)','R-M16 replication seed label changed'),
 ('report.py','.total_seconds() / 86400','.total_seconds() / 3600','R-M17 data age in hours shown as days'),
 ('store.py','    if platform.python_version() != meta.get("python_version"):','    if False:','R-M18 no note when Python differs on replay'),
 # behaviour added by the review fixes
 ('store.py','        if now_sha != item.sha256:','        if False:','input file changed mid-study still saved'),
 ('store.py','    if not complete:','    if False:','damaged run.json not detected'),
 ('store.py','    if platform.platform() != meta.get("platform"):','    if False:','no note when the machine differs on replay'),
 ('store.py','    if code["simcore_sha256"] != meta["code"]["simcore_sha256"]:','    if False:','no note when simcore code changed'),
 ('store.py','    if hasattr(module, "__path__"):','    if True:','plain module hashed with its whole folder'),
 ('store.py','        digest.update(Path(file).read_bytes())','        pass','plain module hash ignores its content'),
 ('cli.py','        prepare_store(args.out)','        pass','save location not checked before running'),
 ('cli.py','        return 130','        return 3','keyboard stop reported as internal error'),
 ('report.py','value[:1] in ("=", "+", "-", "@", "\\t", "\\r")','value[:1] in ("=",)','csv guard covers only the equals sign'),
 ('engine.py','        if self._style is not None and self._style != style:','        if False:','events and steps can be mixed'),
 ('rng.py','        if seed < 0:','        if False:','negative seed accepted'),
 ('scenario.py','        data = copy.deepcopy(self.scenario.inputs)','        data = self.scenario.inputs','runs share one inputs object'),
 # survivors found by the second review (plans/reports/code-reviewer-261202-0345-core-phase1-rereview.md)
 ('store.py','    if meta["files"][RESULTS_FILE] != meta["results_sha256"]:','    if False:','N1 run record may disagree with itself'),
 ('store.py','            digest.update(path.relative_to(root).as_posix().encode("utf-8") + b"\\0")','            pass','N3 renamed code file not noticed'),
 ('store.py','        and isinstance(meta.get("results_sha256"), str)\n','','N5 missing results hash not detected'),
 ('store.py','        and all(key in code for key in ("simcore_sha256", "model_package_sha256"))\n','','N6 missing code hashes not detected'),
 ('store.py','else bool(status))','else not bool(status))','N7 clean tree reported as changed'),
 ('report.py','    if code["git_commit"] and code["git_dirty"]:','    if False:','N8 uncommitted changes not shown'),
 ('report.py','("Seed", scenario.seed)','("Seed", 0)','N9 report prints seed 0'),
 ('report.py','{item["size_bytes"]:,} bytes','{item["size_bytes"] * 2:,} bytes','N11 input file size doubled on the report'),
 ('report.py','("=", "+", "-", "@", "\\t", "\\r")','("=", "+", "@", "\\t", "\\r")','N12 csv guard misses a leading minus'),
 ('report.py','"@", "\\t", "\\r")','"@")','csv guard misses tab and carriage return'),
 ('charts.py','counts[min(int((value - low) / (high - low) * bins), bins - 1)] += 1','counts[0] += 1','N13 every run in the first bar'),
 ('montecarlo.py','raise ModelError(f"run {index} (seed {seed}): {exc}") from None','raise','N21 model refusal loses its run and seed'),
 ('schema.py','        if self.min is not None and self.max is not None and not self.min < self.max:','        if False:','N28 normal min at or above max accepted'),
 ('schema.py','    name: str = Field(min_length=1, max_length=120)','    name: str = Field(min_length=1)','N29 no limit on the scenario name'),
 ('scenario.py','        return [(spec.mean, ""), low, high]','        return [(spec.mean, ""), low]','N34 upper end of a normal not checked'),
 ('model.py','    if len(set(names)) != len(names):','    if False:','N39 a metric declared twice accepted'),
 ('report.py','with seed {source.seed}','with seed {scenario.seed}','N42 synthetic source shown with the scenario seed'),
 ('report.py','("Scenario plus input files SHA-256", results["scenario"]["inputs_sha256"])','("Scenario plus input files SHA-256", results["scenario"]["sha256"])','N47 inputs hash row shows the scenario hash'),
 ('report.py',"f\"{meta['python_version']} on {meta['platform']}\"","f\"{meta['platform']}\"",'N51 Python version missing from the report'),
 ('store.py','"size_bytes": item.size_bytes}','"size_bytes": 0}','N53 input file size recorded as 0'),
 # behaviour added by the second round of fixes
 ('scenario.py','        if self.check_event(yaml.AliasEvent):','        if False:','aliases accepted'),
 ('scenario.py','            if key_node.tag == _MERGE_TAG:','            if False:','merge keys accepted'),
 ('scenario.py','        except Exception as exc:  # whatever','        except ValueError as exc:  # whatever','a bad explicit tag crashes the loader'),
 ('scenario.py','        if plain is not None and not plain.match(node.value):','        if False:','odd number forms accepted'),
 ('scenario.py','        except ValueError:  # for example','        except ZeroDivisionError:  # for example','unusable file name crashes the loader'),
 ('scenario.py','spec.mean - NORMAL_TAIL_SDS * spec.sd','spec.mean','lower tail of a normal not checked'),
 ('scenario.py','    if isinstance(value, dict | list):\n        return f"a','    if False:\n        return f"a','error line prints a whole container'),
 ('schema.py','        if self.duration_seconds < 1.0:','        if False:','window of no length accepted'),
 ('reference/queue.py','Field(gt=0, allow_inf_nan=False)','Field(gt=0)','infinite service time accepted'),
 ('montecarlo.py','    if not isinstance(raw, Mapping):','    if False:','a model may return a list'),
 ('montecarlo.py','                and abs(float(value)) <= LARGEST_METRIC  #','                #','NaN, infinite and oversized metrics accepted'),
 ('montecarlo.py','        except OverflowError:  # a whole','        except ZeroDivisionError:  # a whole','huge whole number crashes the check'),
 ('store.py','    except (ValueError, RecursionError):  # not JSON','    except json.JSONDecodeError:  # not JSON','unreadable run record crashes replay'),
 ('store.py','isinstance(item, dict) and isinstance(item.get("name"), str) and','isinstance(item, dict) and','input file name in a run record not checked'),
 ('store.py','        with tempfile.TemporaryFile(dir=root):','        with tempfile.TemporaryFile():','save location not really tested'),
]

# Same idea for the orbital package (files under orbital/src/simorbital).
M_ORBITAL = [
 ('tle.py','(1 if c == "-" else 0)','0','checksum ignores minus signs'),
 ('tle.py','        if line[2:7] != line2[2:7]:','        if False:','two objects accepted as one element set'),
 ('tle.py','int(line[LINE_LENGTH - 1]) != checksum(line):','False:','checksum not checked'),
 ('walker.py','plane * phasing * 360.0 / total','plane * phasing * 360.0 / planes','Walker phasing uses the wrong divisor'),
 ('walker.py','plane * raan_spread_deg / planes','plane * raan_spread_deg / total','Walker planes spaced wrongly'),
 ('walker.py','slot * 360.0 / sats_per_plane','slot * 360.0 / total','satellites bunched within a plane'),
 ('walker.py','        math.radians(orbit.inclination_deg),','        orbit.inclination_deg,','inclination given in degrees'),
 ('walker.py','(EARTH_RADIUS_KM + altitude_km) ** 3','(EARTH_RADIUS_KM + 2 * altitude_km) ** 3','orbit twice as high as asked'),
 ('frames.py','[cos * x + sin * y, -sin * x + cos * y, z]','[cos * x - sin * y, sin * x + cos * y, z]','Earth turned the wrong way'),
 ('frames.py','(prime_vertical * (1.0 - e2) + height) * up[2]','(prime_vertical + height) * up[2]','Earth treated as a sphere'),
 ('frames.py','67310.54841 +','67310.0 +','sidereal angle constant changed'),
 ('frames.py','(delta.seconds + delta.microseconds / 1e6) / 86400.0','delta.seconds / 86400.0 / 2','time of day halved'),
 ('frames.py','    line_of_sight = satellite_ecef_km - site_km','    line_of_sight = satellite_ecef_km','elevation measured from the Earth centre'),
 ('propagate.py','    if np.any(errors != 0):','    if False:','SGP4 errors ignored'),
 ('propagate.py','(radius < LOWEST_RADIUS_KM) |','','re-entered positions accepted'),
 ('propagate.py','| (radius > FARTHEST_RADIUS_KM)','','runaway positions accepted'),
 ('propagate.py','    return teme_to_ecef(teme, angle)','    return teme','positions left in the non-rotating frame'),
 ('coverage.py','above.any(axis=0)','above.all(axis=0)','covered only when every satellite is in view'),
 ('coverage.py','    if run:\n        gaps.append(run * step_seconds)\n    return gaps','    return gaps','gap at the end of the window dropped'),
 ('coverage.py','>= min_elevation_deg','>= 0.0','elevation mask ignored'),
 ('coverage.py','lon_min + j * resolution_deg','lon_min + i * resolution_deg','grid longitudes follow the latitude index'),
 ('passes.py','            if at(middle) >= min_elevation_deg:\n                above = middle\n            else:\n                below = middle','            if at(middle) >= min_elevation_deg:\n                below = middle\n            else:\n                above = middle','rise and set not refined'),
 ('passes.py','            rise, cut = crossing(before, after), False','            rise, cut = crossing(before, after), True','every pass marked as cut'),
 ('passes.py','            if at(low + third) < at(high - third):','            if at(low + third) > at(high - third):','peak search runs downhill'),
 ('model.py','weights.append(max(math.cos(math.radians(lat)), 1e-9))','weights.append(1.0)','grid average not weighted by area'),
 ('model.py','"worst_point_coverage_fraction": min(shares),','"worst_point_coverage_fraction": max(shares),','best point reported as the worst'),
 ('model.py','"longest_gap_minutes": max(gaps, default=0.0) / 60.0,','"longest_gap_minutes": min(gaps, default=0.0) / 60.0,','shortest gap reported as the longest'),
 ('model.py','sum(contact_minutes) / len(contact_minutes) / days,','sum(contact_minutes) / len(contact_minutes),','contact per day is a total'),
 ('model.py','station.alt_m, station.min_elevation_deg)','station.alt_m, inputs.min_elevation_deg)','station mask replaced by the grid mask'),
 ('model.py','covered_times(ecef, lat, lon, 0.0, inputs.min_elevation_deg)','covered_times(ecef, lat, lon, 0.0, 0.0)','grid mask ignored'),
 ('model.py','            raan_offset = turn.uniform(0.0, 360.0) if spec.unknown_start else 0.0\n            anomaly_offset = turn.uniform(0.0, 360.0) if spec.unknown_start else 0.0','            raan_offset = anomaly_offset = 0.0','unknown start never randomised'),
 ('model.py','satrec_from_orbit(orbit, start_jd, number)','satrec_from_orbit(orbit, start_jd - 0.01, number)','Walker elements dated before the window'),
 ('model.py','            if age_days > spec.max_element_age_days:','            if False:','old elements accepted'),
 ('model.py','        if len(sats) * len(seconds) > MAX_SATELLITE_STEPS:','        if False:','no memory limit'),
 ('model.py','fraction0 + seconds / 86400.0','fraction0 + seconds / 43200.0','time runs at double speed'),
 ('schema.py','    altitude_km: float = Field(ge=200.0, le=2000.0)','    altitude_km: float = Field(le=2000.0)','no lower altitude limit'),
 ('schema.py','        if self.phasing >= self.planes:','        if False:','phasing not checked'),
]



SUITES = {"core": (CORE, CORE / "src" / "simcore", M), "orbital": (ORBITAL, ORBITAL / "src" / "simorbital", M_ORBITAL)}


def check(package: str) -> int:
    folder, source_dir, mutations = SUITES[package]

    def run() -> tuple[int, str]:
        """(pytest exit code, output). 1 means tests ran and one failed; anything else non-zero means the
        suite itself broke (syntax or import error, time out), which is not a test noticing a change."""
        cmd = [PY, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"]
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, env=ENV, cwd=folder, timeout=TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            return -1, "timed out"
        return done.returncode, done.stdout

    print(f"== {package} ==")
    code, output = run()
    print("baseline before:", output.strip().splitlines()[-1])
    if code != 0:
        print("baseline is not green; fix the tests first")
        return 1
    caught = stale = 0
    for file, find, replacement, name in mutations:
        path = source_dir / file
        source = path.read_text(encoding="utf-8")
        if source.count(find) != 1:
            stale += 1
            print(f"STALE   {name} (pattern found {source.count(find)} times)")
            continue
        mutated = source.replace(find, replacement)
        path.write_text(mutated, encoding="utf-8")
        try:
            code, output = run()
        finally:
            if path.read_text(encoding="utf-8") != mutated:
                print(f"STOP    {path} was changed by something else during the run; it was left as found")
                return 1
            path.write_text(source, encoding="utf-8")
        failed = [line[7:95] for line in output.splitlines() if line.startswith("FAILED")][:1]
        ok = code == 1 and bool(failed)
        caught += ok
        verdict = "CAUGHT  " if ok else ("MISSED  " if code == 0 else "BROKEN  ")
        print(verdict + name + (" -> " + failed[0] if failed else "") + ("" if code in (0, 1) else f" (pytest exit {code})"))
    code, output = run()
    print(f"{caught} of {len(mutations)} caught, {stale} stale")
    print("baseline after:", output.strip().splitlines()[-1])
    return 0 if caught == len(mutations) and stale == 0 and code == 0 else 1


def main() -> int:
    wanted = sys.argv[1:] or list(SUITES)
    unknown = [name for name in wanted if name not in SUITES]
    if unknown:
        print(f"unknown package {unknown[0]!r}; choose from {', '.join(SUITES)}")
        return 2
    return max(check(name) for name in wanted)


if __name__ == "__main__":
    sys.exit(main())
