"""Mutation check: break the code one line at a time and confirm the tests notice.

Run from the repository root:  .venv/bin/python scripts/mutate.py [core] [orbital] [api]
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
 ('model.py','    with _PLUGIN_LOCK:','    with threading.RLock():','a second thread is told a model is unknown while plugins load'),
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
 ('coverage.py','min_elevation_deg, available) > 0,','min_elevation_deg, available) >= len(ecef_km),','covered only when every satellite is in view'),
 ('coverage.py','    if run:\n        gaps.append(run * step_seconds)\n    return gaps','    return gaps','gap at the end of the window dropped'),
 ('coverage.py', '    sine = math.sin(math.radians(min_elevation_deg))', '    sine = 0.0', 'elevation mask ignored'),
 ('coverage.py','lon_min + j * resolution_deg','lon_min + i * resolution_deg','grid longitudes follow the latitude index'),
 ('passes.py','            if at(middle) >= min_elevation_deg:\n                above = middle\n            else:\n                below = middle','            if at(middle) >= min_elevation_deg:\n                below = middle\n            else:\n                above = middle','rise and set not refined'),
 ('passes.py','            rise, cut = crossing(before, after), False','            rise, cut = crossing(before, after), True','every pass marked as cut'),
 ('passes.py','            if at(low + third) < at(high - third):','            if at(low + third) > at(high - third):','peak search runs downhill'),
 ('model.py','weights.append(max(math.cos(math.radians(lat)), 1e-9))','weights.append(1.0)','grid average not weighted by area'),
 ('model.py','"worst_point_coverage_fraction": min(shares),','"worst_point_coverage_fraction": max(shares),','best point reported as the worst'),
 ('model.py','"longest_gap_minutes": max(gaps, default=0.0) / 60.0,','"longest_gap_minutes": min(gaps, default=0.0) / 60.0,','shortest gap reported as the longest'),
 ('model.py','sum(contact_minutes) / len(contact_minutes) / days,','sum(contact_minutes) / len(contact_minutes),','contact per day is a total'),
 ('model.py','station.alt_m, station.min_elevation_deg, available)','station.alt_m, inputs.min_elevation_deg, available)','station mask replaced by the grid mask'),
 ('model.py','covered_times(ecef, lat, lon, 0.0, inputs.min_elevation_deg, available)','covered_times(ecef, lat, lon, 0.0, 0.0, available)','grid mask ignored'),
 ('constellation.py','        raan_offset = turn.uniform(0.0, 360.0) if spec.unknown_start else 0.0\n        anomaly_offset = turn.uniform(0.0, 360.0) if spec.unknown_start else 0.0','        raan_offset = anomaly_offset = 0.0','unknown start never randomised'),
 ('constellation.py','satrec_from_orbit(orbit, jd + fraction, number)','satrec_from_orbit(orbit, jd + fraction - 0.01, number)','Walker elements dated before the window'),
 ('constellation.py','        if age_days > max_age_days:','        if False:','old elements accepted'),
 ('model.py','    if satellites * steps > MAX_SATELLITE_STEPS:','    if False:','no memory limit'),
 ('model.py', '        ecef = positions_ecef(sats, names, jd, fraction0 + seconds / 86400.0)', '        ecef = positions_ecef(sats, names, jd, fraction0 + seconds / 43200.0)', 'time runs at double speed'),
 ('schema.py','    altitude_km: float = Field(ge=200.0, le=2000.0)','    altitude_km: float = Field(le=2000.0)','no lower altitude limit'),
 ('schema.py','        if self.phasing >= self.planes:','        if False:','phasing not checked'),
]

# Phase 3: detail tables, the model's own check, and the comparison of stored runs
M += [
 ('tables.py','    if isinstance(value, bool):\n        return None\n','','a yes/no value accepted as a table number'),
 ('tables.py','        return number if abs(number) <= 1e300 else None  # NaN','        return number  # NaN','a table cell may be NaN'),
 ('tables.py','    if len(raw) > MAX_TABLES:','    if len(raw) >= MAX_TABLES:','table limit off by one'),
 ('tables.py','len(rows) > MAX_ROWS:','len(rows) >= MAX_ROWS:','row limit off by one'),
 ('tables.py','            if len(cells) != len(columns) or any(cell is None for cell in cells):','            if any(cell is None for cell in cells):','row width not checked'),
 ('tables.py','else f"<td>{esc(cell)}</td>"','else f"<td>{cell}</td>"','table text not escaped'),
 ('montecarlo.py','        keep_tables=index == 0,','        keep_tables=True,','every run is told to build tables'),
 ('montecarlo.py','    if first.tables:  #','    if True:  #','an empty tables block changes old result hashes'),
 ('report.py','        + (tables_html(results["tables"]) if "tables" in results else "")\n','','report drops the detail tables'),
 ('cli.py','        check_model(loaded)\n        print(f"{args.scenario.name}: valid','        print(f"{args.scenario.name}: valid','validate skips the model check'),
 ('cli.py','        check_model(loaded)\n        prepare_store(args.out)','        prepare_store(args.out)','run skips the model check'),
 ('compare.py','"better" if (change > 0) == (better == "higher") else "worse"','"worse" if (change > 0) == (better == "higher") else "better"','better and worse swapped'),
 ('compare.py','    inside = baseline["p10"] <= summary["median"] <= baseline["p90"]','    inside = baseline["p10"] < summary["median"] < baseline["p90"]','range edge not inside'),
 ('compare.py','abs(change) / abs(baseline) * 100','abs(change) / abs(baseline)','percent change is a fraction'),
 ('compare.py','        if left.get(path) != right.get(path)\n','','unchanged settings listed as differences'),
 ('compare.py','    if len(directories) < 2:','    if len(directories) < 1:','one run accepted as a comparison'),
 ('compare.py','        if results["scenario"]["model"] != first["scenario"]["model"] or results["metrics"] != first["metrics"]:','        if False:','different models compared'),
 ('compare.py','        if run.results["scenario"]["seed"] != base.results["scenario"]["seed"]:','        if run.results["scenario"]["seed"] == base.results["scenario"]["seed"]:','seed caution inverted'),
 ('compare.py','f"<h1>{esc(title)}</h1>"','f"<h1>{title}</h1>"','comparison title not escaped'),
 ('compare.py','name if names.count(name) == 1 else','name if True else','runs with one name cannot be told apart'),
 ('charts.py','        return pad + (value - low) / span * (width - 2 * pad)','        return pad + (value - low) / span * (width - 2 * pad) / 2','range bar drawn at half scale'),
]

# Phase 3: risk cases and close-approach screening
M_ORBITAL += [
 ('risk.py', '    return max(1, math.floor(fraction * total + 0.5 + 1e-9))', '    return math.floor(fraction * total + 0.5 + 1e-9)', 'a small failure fraction kills nobody'),
 ('risk.py', 'math.floor(fraction * total + 0.5 + 1e-9)', 'math.floor(fraction * total)', 'failure count rounds down'),
 ('risk.py','    if lost >= total:','    if lost > total:','a study with no satellite left is allowed'),
 ('risk.py','    launched = seconds >= delay_days * 86400.0','    launched = seconds > delay_days * 86400.0','late plane arrives one step late'),
 ('risk.py','[plane == delayed_plane for plane in planes]','[plane != delayed_plane for plane in planes]','the wrong planes are delayed'),
 ('risk.py','(seconds < start + outage.hours * 3600.0)','(seconds <= start + outage.hours * 3600.0)','outage one step too long'),
 ('risk.py','        if outage.station == station:','        if True:','an outage hits every station'),
 ('risk.py','    kept = seconds[day % every_days == 0]','    kept = seconds[day % every_days == 1]','sampling keeps the wrong days'),
 ('risk.py','ends = [int(i) + 1 for i in','ends = [int(i) for i in','block ends off by one'),
 ('model.py','        dead = set(failed)','        dead = set()','failed satellites keep working'),
 ('model.py','        available = None if delay is None else availability(planes, delay.plane, delay.days, seconds)','        available = None','launch delay ignored'),
 ('model.py','covered_times(ecef, lat, lon, 0.0, inputs.min_elevation_deg, available)','covered_times(ecef, lat, lon, 0.0, inputs.min_elevation_deg, None)','grid ignores the launch delay'),
 ('model.py','            count[in_outage(risk.station_outages, station.name, seconds)] = 0\n','','station outage ignored'),
 ('model.py','waits.extend(gaps_in_blocks(count > 0, ends, step))','waits.extend(gaps_in_blocks(count > 0, [len(seconds)], step))','station waits joined across skipped days'),
 ('model.py', '        days = len(seconds) * step / 86400.0', '        days = sim.duration_seconds / 86400.0', 'sampled contact divided by the whole window'),
 ('model.py','"satellites_failed": float(len(failed)),','"satellites_failed": 0.0,','failed count not reported'),
 ('model.py', '        check_failures(inputs.risk.failure_fraction, len(fleet.sats))\n        for outage', '        for outage', 'validate does not check failures'),
 ('model.py', '        seconds = sampled_days(every, inputs.sample_every_days)[0]\n        survivors', '        seconds = every\n        survivors', 'validate sizes a sampled study as unsampled'),
 ('model.py','        if sim.keep_tables:','        if False:','coverage tables never written'),
 ('details.py','key=lambda index: (shares[index], points[index]))','key=lambda index: (-shares[index], points[index]))','grid table lists the best points first'),
 ('details.py','    hour = np.floor(seconds / 3600.0).astype(np.int64)','    hour = np.floor(seconds / 1800.0).astype(np.int64)','in-view table uses half hours'),
 ('schema.py','            if outage.station not in names:','            if False:','outage for an unknown station accepted'),
 ('schema.py','            if delay.plane > self.constellation.planes:','            if False:','delay for a plane that does not exist accepted'),
 ('schema.py','            if not isinstance(self.constellation, WalkerInputs):','            if False:','launch delay accepted for a TLE constellation'),
 ('schema.py','        if not self.member_pairs and self.catalog is None:','        if False:','a screen with nothing to screen accepted'),
 ('coverage.py','    if available is not None:\n        above &= available\n','','availability ignored when counting satellites in view'),
 ('coverage.py','        start = end\n','        start = 0\n','gap blocks all start at zero'),
 ('constellation.py','index // spec.sats_per_plane + 1','index % spec.sats_per_plane + 1','satellites assigned to the wrong plane'),
 ('screen.py','    margin = math.sqrt(2.0 * MU_KM3_S2 / lowest_radius) * step_seconds','    margin = 0.0','samples above the limit never refined'),
 ('screen.py','        falling[:, 1:] = distance[:, 1:] <= distance[:, :-1]','        falling[:, 1:] = distance[:, 1:] >= distance[:, :-1]','screen looks for high points'),
 ('screen.py','    fine = step_seconds / FINE_POINTS\n','    fine = step_seconds\n','second refinement stage no finer than the first'),
 ('screen.py','    lowest -= np.where(fit, (y0 - y2) ** 2 / np.where(fit, 8.0 * curve, 1.0), 0.0)\n','','parabola moves the time but not the distance'),
 ('screen.py','        start = member + 1 if member_pairs else members','        start = member + 1','member pairs screened when switched off'),
 ('approach_model.py', 'if element_key(sat) not in own]', 'if True]', 'an object screened against itself'),
 ('approach_model.py','"closest_approach_km": found[0].distance_km,','"closest_approach_km": found[-1].distance_km,','farthest listed pass reported as the closest'),
 ('approach_model.py','float(len({(one.first, one.second) for one in near}))','float(len(near))','pairs counted once per pass'),
 ('approach_model.py', '        if sim.keep_tables:\n            rows = [', '        if False:\n            rows = [', 'close-pass table never written'),
]

# Phase 3 review (plans/reports/code-reviewer-261202-1045-phase3-risk-compare.md): each fix, broken again
M += [
 ('tables.py', 'return int(value) if abs(int(value)) <= 10**18 else None', 'return int(value)', 'a whole number too long to save accepted'),
 ('tables.py', '        except UnicodeEncodeError:\n            return None\n', '        except UnicodeEncodeError:\n            pass\n', 'text that cannot be written accepted'),
 ('tables.py', 'return value if len(value) <= MAX_TEXT else None', 'return value if len(value) < MAX_TEXT else None', 'cell length limit off by one'),
 ('tables.py', 'f"<th>{esc(name)}</th>" for name in table["columns"]', 'f"<th>{name}</th>" for name in table["columns"]', 'column names not escaped'),
 ('tables.py', '        empty = "" if table["rows"] else', '        empty = "" if True else', 'an empty table is not marked'),
 ('compare.py', '    if len({directory.resolve() for directory in directories}) != len(directories):', '    if False:', 'one run compared with itself'),
 ('compare.py', '            if files.get(name) != base_files.get(name):', '            if False:', 'a changed input file is not mentioned'),
 ('compare.py', '            if run.meta["code"][key] != base.meta["code"][key]:', '            if False:', 'changed code is not mentioned'),
 ('compare.py', '                and isinstance(meta["run_id"], str)\n', '', 'a run record without its id crashes the comparison'),
 ('compare.py', '        out[prefix] = json.dumps(value, ensure_ascii=False, default=str)', '        out[prefix] = "" if value is None else str(value)', 'values that print alike are not told apart'),
 ('compare.py', 'percent = f" ({sign}{share:.1f}%)" if share < 1e6 else ""', 'percent = f" ({sign}{share:.1f}%)"', 'percent of a zero baseline printed'),
 ('compare.py', 'f\'<td class="num">{esc(worst)}</td>\'', 'f\'<td class="num">{esc(format_number(s["median"]))}</td>\'', 'worst column shows the median'),
 ('compare.py', "{format_number(s['p10'])} to {format_number(s['p90'])}{tail}", "{format_number(s['p90'])} to {format_number(s['p10'])}{tail}", 'p10 and p90 swapped in the comparison text'),
 ('compare.py', '<td>{esc(a)}</td><td>{esc(b)}</td></tr>', '<td>{a}</td><td>{b}</td></tr>', 'setting values not escaped'),
 ('compare.py', 'changed.append(f"<h3>{esc(run.label)}</h3>{body}")', 'changed.append(f"<h3>{run.label}</h3>{body}")', 'run name not escaped in the differences heading'),
]
M_ORBITAL += [
 ('screen.py', 'seconds[step], step_seconds, float(seconds[0]), end_seconds', 'seconds[step], step_seconds, float(seconds[0]), float(seconds[-1])', 'the last step of the window is not searched'),
 ('screen.py', '        rising = np.ones(distance.shape, dtype=np.bool_)\n', '        rising = np.ones(distance.shape, dtype=np.bool_)\n        rising[:, -1] = False\n', 'the last sample is never a candidate'),
 ('screen.py', '        falling = np.ones(distance.shape, dtype=np.bool_)\n', '        falling = np.ones(distance.shape, dtype=np.bool_)\n        falling[:, 0] = False\n', 'the first sample is never a candidate'),
 ('constellation.py', '        if key in seen:', '        if False:', 'one element set listed twice accepted'),
 ('details.py', '    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 3] + "..."', '    return text', 'a long list of names breaks the table'),
 ('details.py', '            if one.rise_seconds >= since:\n', '            if True:\n', 'passes listed for a plane not yet launched'),
 ('details.py', '    found.sort(key=lambda item: (item[0], item[1]))\n', '', 'pass list not in time order'),
 ('details.py', '"yes" if one.cut_by_window else "no",', '"no" if one.cut_by_window else "yes",', 'cut flag inverted in the pass list'),
 ('model.py', '            if outage.start_hours * 3600.0 >= duration_seconds:', '            if False:', 'an outage after the window accepted'),
 ('model.py', '        survivors = len(fleet.sats) - failed_count(inputs.risk.failure_fraction, len(fleet.sats))', '        survivors = len(fleet.sats)', 'size limit counts dead satellites'),
 ('model.py', '            if failed or delay is not None or risk.station_outages:', '            if failed:', 'no risk table for a delay or an outage alone'),
 ('schema.py', '        if self.risk.station_outages and self.sample_every_days is not None:', '        if False:', 'an outage accepted with day sampling'),
 ('schema.py', '        if self.risk.station_outages and len(set(names)) != len(names):', '        if False:', 'an outage for one of two same-named stations accepted'),
 ('approach_model.py', '        refuse_if_too_large(len(members.sats) + len(others.sats), steps)\n        seconds', '        seconds', 'close-approach validate skips the size limit'),
]
# Residuals: faster elevation test, TLE download, element ages
M_ORBITAL += [
 ('coverage.py', '    above = (upward >= 0.0) & (upward * upward >= (sine * sine) * distance2)', '    above = upward * upward >= (sine * sine) * distance2', 'satellites below the horizon counted as in view'),
 ('coverage.py', 'distance2 = np.einsum("stk,stk->st", ecef_km, ecef_km) - 2.0 * (ecef_km @ site) + float(site @ site)', 'distance2 = np.einsum("stk,stk->st", ecef_km, ecef_km)', 'range measured from the centre of the Earth'),
 ('fetch.py', '    if not _allowed(url, local) or not port_ok or " " in url:', '    if False:', 'any address scheme fetched'),
 ('fetch.py', '    if parts.username or parts.password:', '    if False:', 'a password in the address is recorded'),
 ('fetch.py', "hold no space (got '{shown}')", "hold no space (got '{url}')", 'a refused address is printed with its query string'),
 ('fetch.py', '        if parts.query and parts.query in why:', '        if False:', 'the library error repeats the query string'),
 ('fetch.py', '    sets = parse_tle_text(text, source=shown)', '    sets = parse_tle_text(text, source=shown) if False else []', 'a page that is not a TLE file is saved'),
 ('fetch.py', '    fetched = (now or datetime.now(UTC)).replace(microsecond=0)', '    fetched = datetime(2000, 1, 1, tzinfo=UTC)', 'fetch date not recorded'),
 ('fetch.py', 'headers={"User-Agent": "simcore-orbital"}', 'headers={}', 'default client name sent'),
 ('details.py', '    )[::-1]\n    rows: Rows = [', '    )\n    rows: Rows = [', 'element ages listed newest first'),
 ('model.py', '            if any(plane == 0 for plane in fleet.planes):', '            if False:', 'element ages not shown for a TLE constellation'),
]
# The viewer
M_ORBITAL += [
 ('view.py', '    if dict(again.metrics) != results["replications"][0]["metrics"]:', '    if False:', 'a picture is drawn of a run that no longer matches its report'),
 ('view.py', '    alive = [index for index in range(len(fleet.sats)) if index not in failed]', '    alive = list(range(len(fleet.sats)))', 'dead satellites drawn as working'),
 ('view.py', '            present[row] = seconds >= delay.days * 86400.0\n', '            pass\n', 'a late plane drawn from the start'),
 ('view.py', '        count[out] = 0\n', '', 'a station in an outage drawn as in contact'),
 ('view.py', '"\\\\u003c"', '"<"', 'a scenario name can close the script block'),
 ('view.py', '    if results["scenario"]["model"] != MODEL:', '    if False:', 'the viewer accepts a run of another model'),
 ('view.py', 'if len(views) == 2 and views[0]["frame_times"] != views[1]["frame_times"]:', 'if False:', 'two runs with different timelines shown together'),
 ('view.py', 'in_view(ecef, lat, lon, 0.0, inputs.min_elevation_deg, present) > 0', 'in_view(ecef, lat, lon, 0.0, 0.0, present) > 0', 'the picture ignores the elevation mask'),
]
# Second review (plans/reports/code-reviewer-261202-1215-residuals-rereview.md)
M_ORBITAL += [
 ('fetch.py', '        if not _allowed(newurl, self.local_ok):', '        if False:', 'a redirect to a plain http address is followed'),
 ('fetch.py', '    if plain and int(expected) != len(body):', '    if False:', 'a download cut short is saved as complete'),
 ('fetch.py', '    origin = urlunsplit((final.scheme, final.netloc, final.path, "", ""))', '    origin = response.geturl()', 'a key in the address is written to the record'),
 ('details.py', '    return f"{sim.datetime_at(seconds).astimezone(UTC):%Y-%m-%d %H:%M:%S}"', '    return f"{sim.datetime_at(seconds):%Y-%m-%d %H:%M:%S}"', 'local times labelled UTC in the report'),
 ('view.py', '.astimezone(UTC).strftime("%Y-%m-%d %H:%M")', '.strftime("%Y-%m-%d %H:%M")', 'local times labelled UTC in the viewer'),
 ('view.py', '        relative = os.path.relpath(view.pop("report_path"), out.resolve().parent)', '        relative = view.pop("report_path")', 'an absolute path is written into the page'),
 ('model.py', '            positions_teme(sat, jd, fraction0 + seconds / 86400.0, name)\n', '            pass\n', 'validate does not notice an object that comes down'),
]
# Third review (plans/reports/code-reviewer-261202-1330-fix-verification.md)
M_ORBITAL += [
 ('fetch.py', 'plain = expected.isascii() and expected.isdigit()', 'plain = expected.isdigit()', 'an odd length header crashes the download'),
 ('approach_model.py', '            positions_teme(sat, jd, fraction0 + seconds / 86400.0, name)  # an object that comes down stops here\n', '            pass\n', 'approach validate does not notice an object that comes down'),
]
# The three-dimensional picture (2026-12-03): the sun, the cone, and who a station sees
M_ORBITAL += [
 ('scene.py', '    above[:, out] = False\n', '', 'lines are drawn from a station that is out of service'),
 ('scene.py', 'present[row : row + 1]) > 0', 'None) > 0', 'a station is drawn seeing a satellite not launched yet'),
 ('scene.py', '    return declination, _wrap(right_ascension - sidereal)', '    return declination, _wrap(sidereal - right_ascension)', 'the sun goes round the wrong way'),
 ('scene.py', '1.915 * math.sin(anomaly)', '0.0 * math.sin(anomaly)', 'the sun keeps mean time all year'),
 ('scene.py', '    return math.degrees(math.acos(math.cos(mask) / height) - mask)', '    return math.degrees(math.acos(math.cos(mask) / height))', 'the cone under a satellite ignores the mask'),
 ('view.py', '        grid_seen += seen\n', '        grid_seen += 1\n', 'every grid point is counted as in view'),
 ('view.py', '"sats_up": [int(v) for v in present.sum(axis=0)],', '"sats_up": [len(sats) for _ in seconds],', 'a late plane is counted as in orbit from the start'),
 ('view.py', 'station.alt_m, station.min_elevation_deg, present, out\n', 'station.alt_m, 0.0, present, out\n', 'the lines from a station ignore its mask'),
 # the review of the night pass view (2026-12-03)
 ('scene.py', '    if when.utcoffset() is None:  # a time with no zone would be read as this machine\'s local time\n        raise ValueError("the time needs a time zone")\n', '', 'the sun accepts a time with no zone'),
 ('view.py', '"shown_seconds": span,', '"shown_seconds": sim.duration_seconds,', 'the picture claims to cover the whole study'),
 ('view.py', '"study_seconds": sim.duration_seconds,', '"study_seconds": span,', 'the study is said to be as long as the picture'),
 ('view.py', '"not_shown": left_out(inputs.risk, span),', '"not_shown": [],', 'a late plane after the day shown is not mentioned'),
 ('scene.py', 'if delay is not None and delay.days * 86400.0 >= shown_seconds:', 'if delay is not None:', 'a plane that arrives during the picture is said to be absent'),
 ('scene.py', '        if outage.start_hours * 3600.0 >= shown_seconds:', '        if outage.start_hours * 3600.0 > shown_seconds + 86400.0:', 'an outage on the second day is not mentioned'),
]

API = CORE.parent / "api"
M_API = [
 ('app.py', '        if path.is_dir() and not path.is_symlink() and (path / META_FILE).is_file()', '        if path.is_dir() and (path / META_FILE).is_file()', 'a linked folder is served as a run'),
 ('app.py', '            _, stored = read_run(folder(run_id))  # refuses', '            stored = {REPORT_FILE: (folder(run_id) / REPORT_FILE).read_bytes()}  # refuses', 'an edited report is served'),
 ('app.py', '        data.pop("report_path", None)', '        pass', 'a path on this machine is sent to the page'),
 ('app.py', '"viewable": scenario["model"] == COVERAGE_MODEL,', '"viewable": True,', 'every run is offered as drawable'),
 ('app.py', 'FastAPI(title="simcore local API", docs_url=None, redoc_url=None, openapi_url=None)', 'FastAPI(title="simcore local API")', 'the API serves its own documentation pages'),
 ('app.py', '    if host.split(":")[0] not in LOCAL_NAMES:', '    if False:', 'the API answers under any host name'),
 ('app.py', '        return HTMLResponse(page, headers=AS_A_DOCUMENT)', '        return HTMLResponse(page)', 'a stored report may run script'),
 ('app.py', 'compare_html(load_runs([folder(run_id) for run_id in run])), headers=AS_A_DOCUMENT)', 'compare_html(load_runs([folder(run_id) for run_id in run])))', 'a comparison page may run script'),
 ('app.py', '            text = text.replace(root + "/", "").replace(root, "the runs folder")', '            pass', 'a refusal carries the runs folder path'),
 ('app.py', '        data["run_id"] = run_id', '        pass', 'a copied run is shown under the id in its own record'),
 ('app.py', '            data = view_data(folder(run_id))\n        except (SimcoreError, KeyError, TypeError, ValueError) as exc:', '            data = view_data(folder(run_id))\n        except SimcoreError as exc:', 'a run that cannot be read is a bare 500'),
]

# The medians the page sets side by side (2026-12-03)
M_API += [
 ('app.py', 'medians = {key: float(results["summary"][key]["median"]) for key in SUMMARY_KEYS}', 'medians = {key: float(results["summary"][key]["p90"]) for key in SUMMARY_KEYS}', 'the comparison shows the 90th percentile as the median'),
 ('app.py', '                if scenario["model"] == COVERAGE_MODEL:  # read from', '                if True:  # read from', 'medians are read from a run that has none'),
]


SUITES = {
    "core": (CORE, CORE / "src" / "simcore", M),
    "orbital": (ORBITAL, ORBITAL / "src" / "simorbital", M_ORBITAL),
    "api": (API, API / "src" / "simapi", M_API),
}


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
