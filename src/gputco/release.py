"""Build a release (inputs + outputs + check results) and compare it with the last one.

Between two releases a number may only move for a documented reason:

* every input whose value changed is listed in model.yaml `changes`, and
* the previous release, replayed through today's code from its own recorded inputs,
  reproduces its own outputs. If it does not, the code changed the numbers, and that is
  only allowed with a `methodology_version` bump.

Together these mean any movement on the dashboard traces to a listed input change or a
declared methodology change, never to an accident.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from . import __version__
from .analysis import assumptions_from, compare_benchmark, hardware_from, sensitivity
from .checks import FAIL, PASS, WARN, Finding, apply_acknowledgements, run_checks
from .inputs import GLOBAL_FIELDS, SYSTEM_FIELDS, ModelInputs
from .model import Assumptions, Hardware, compute, rental_economics

SCHEMA_VERSION = 1
REPLAY_TOLERANCE = 1e-9


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _inputs_json(inputs: ModelInputs) -> dict[str, Any]:
    return {
        "global": {
            key: {"label": GLOBAL_FIELDS[key].label, **inp.to_json()}
            for key, inp in inputs.globals.items()
        },
        "systems": {
            sid: {
                "name": s.name,
                "gpu": s.gpu,
                "vendor": s.vendor,
                "fields": {
                    key: {"label": SYSTEM_FIELDS[key].label, **s.field(key).to_json()}
                    for key in SYSTEM_FIELDS
                },
            }
            for sid, s in inputs.systems.items()
        },
    }


def _results_json(inputs: ModelInputs) -> dict[str, Any]:
    a = assumptions_from(inputs)
    costs = {sid: compute(a, hardware_from(s)) for sid, s in inputs.systems.items()}
    systems = [
        {
            "id": sid,
            "name": s.name,
            "gpu": s.gpu,
            "cost": costs[sid].to_json(),
            "sensitivity": [sw.to_json() for sw in sensitivity(inputs, sid)],
        }
        for sid, s in inputs.systems.items()
    ]
    rentals = [
        {
            "provider": q.provider,
            "system": q.system,
            "term": q.term,
            "quoted_usd_per_hour": q.quoted_usd_per_hour,
            "quoted_per": q.quoted_per,
            "gpus_per_instance": q.gpus_per_instance,
            "source": q.source.to_json(),
            "economics": rental_economics(a, costs[q.system], q.usd_per_gpu_hour).to_json(),
        }
        for q in inputs.rentals
        if q.system in costs
    ]
    benchmarks = [
        compare_benchmark(inputs, b).to_json()
        for b in inputs.benchmarks
        if b.system in inputs.systems
    ]
    return {"systems": systems, "rentals": rentals, "benchmarks": benchmarks}


def flat_inputs(release: dict[str, Any]) -> dict[str, float]:
    """Every input value in a release, keyed as model.yaml `changes` names them."""
    out = {f"global.{k}": v["value"] for k, v in release["inputs"]["global"].items()}
    for sid, s in release["inputs"]["systems"].items():
        out.update({f"{sid}.{k}": f["value"] for k, f in s["fields"].items()})
    for r in release["results"]["rentals"]:
        out[f"rental.{r['provider']}.{r['system']}"] = r["economics"]["usd_per_gpu_hour"]
    return out


def system_costs(release: dict[str, Any]) -> dict[str, float]:
    return {s["id"]: s["cost"]["per_gpu_hour_total"] for s in release["results"]["systems"]}


def replay(release: dict[str, Any]) -> dict[str, float]:
    """Recompute a release's cost per GPU-hour from its recorded inputs with today's code."""
    g = {k: v["value"] for k, v in release["inputs"]["global"].items()}
    a = Assumptions(**{k: g[k] for k in GLOBAL_FIELDS})
    out = {}
    for sid, s in release["inputs"]["systems"].items():
        f = {k: v["value"] for k, v in s["fields"].items()}
        h = Hardware(f["gpus_per_system"], f["system_price_usd"], f["system_power_kw"])
        out[sid] = compute(a, h).per_gpu_hour_total
    return out


def compare_releases(
    previous: dict[str, Any], current: dict[str, Any], inputs: ModelInputs
) -> list[Finding]:
    findings: list[Finding] = []
    meta = inputs.release
    prev_model = previous["model"]

    if version_key(meta.version) <= version_key(prev_model["version"]):
        findings.append(
            Finding(
                "release.version",
                "release.version",
                FAIL,
                f"version {meta.version} is not newer than {prev_model['version']}",
            )
        )

    # 1. Replay: does today's code reproduce the previous release from its own inputs?
    replayed = replay(previous)
    recorded = system_costs(previous)
    drift = {
        sid: replayed[sid] / recorded[sid] - 1
        for sid in recorded
        if sid in replayed
        and not math.isclose(replayed[sid], recorded[sid], rel_tol=REPLAY_TOLERANCE)
    }
    methodology_bumped = meta.methodology_version > prev_model["methodology_version"]
    if drift and not methodology_bumped:
        detail = ", ".join(f"{sid} {d:+.3%}" for sid, d in sorted(drift.items()))
        findings.append(
            Finding(
                "release.replay",
                "release.replay",
                FAIL,
                f"the code now gives different numbers for {prev_model['version']}'s own "
                f"inputs ({detail}); bump methodology_version and say why in the README",
            )
        )
    elif drift:
        detail = ", ".join(f"{sid} {d:+.3%}" for sid, d in sorted(drift.items()))
        findings.append(
            Finding(
                "release.replay",
                "release.replay",
                PASS,
                f"methodology v{meta.methodology_version} moves {prev_model['version']}'s "
                f"numbers: {detail}",
            )
        )
    else:
        findings.append(
            Finding(
                "release.replay",
                "release.replay",
                PASS,
                f"today's code reproduces {prev_model['version']} exactly",
            )
        )

    # 2. Every changed input is documented, and every documented change happened.
    before, after = flat_inputs(previous), flat_inputs(current)
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    documented = {c.input for c in meta.changes}
    undocumented = sorted(changed - documented)
    for key in undocumented:
        findings.append(
            Finding(
                f"release.undocumented_change.{key}",
                "release.undocumented_change",
                FAIL,
                f"{key} changed from {before.get(key)!r} to {after.get(key)!r} with no "
                "entry in model.yaml `changes`",
            )
        )
    if not undocumented:
        findings.append(
            Finding(
                "release.undocumented_change",
                "release.undocumented_change",
                PASS,
                f"{len(changed)} changed input(s), all documented",
            )
        )
    for key in sorted(documented - changed):
        findings.append(
            Finding(
                f"release.unused_change.{key}",
                "release.unused_change",
                WARN,
                f"model.yaml lists a change to {key}, but its value did not change",
            )
        )

    # 3. If nothing changed and the methodology is the same, nothing may move.
    moves = {
        sid: system_costs(current)[sid] / cost - 1
        for sid, cost in recorded.items()
        if sid in system_costs(current)
    }
    big = {sid: m for sid, m in moves.items() if abs(m) > meta.max_unexplained_move}
    if big and not changed and not methodology_bumped:
        detail = ", ".join(f"{sid} {m:+.2%}" for sid, m in sorted(big.items()))
        findings.append(
            Finding(
                "release.unexplained_move",
                "release.unexplained_move",
                FAIL,
                f"costs moved with no input or methodology change: {detail}",
            )
        )
    return findings


def latest_release(releases_dir: Path, before_version: str) -> dict[str, Any] | None:
    """The newest published release older than `before_version`."""
    candidates = []
    for path in releases_dir.glob("*.json"):
        try:
            key = version_key(path.stem)
        except ValueError:
            continue
        if key < version_key(before_version):
            candidates.append((key, path))
    if not candidates:
        return None
    return json.loads(max(candidates)[1].read_text())


def build(inputs: ModelInputs, previous: dict[str, Any] | None = None) -> dict[str, Any]:
    """The full release document the dashboard reads. Contains no timestamps, so building
    the same inputs twice gives byte-identical output."""
    meta = inputs.release
    findings = run_checks(inputs)
    release: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_by": f"gputco {__version__}",
        "model": {
            "version": meta.version,
            "as_of": meta.as_of.isoformat(),
            "methodology_version": meta.methodology_version,
        },
        "changes": [{"input": c.input, "reason": c.reason} for c in meta.changes],
        "inputs": _inputs_json(inputs),
        "results": None,
        "previous": None,
        "checks": [],
    }
    if any(f.status == FAIL for f in findings):
        # Inputs failed basic checks: report them, publish no numbers.
        acked = apply_acknowledgements(inputs, findings, report_unused=False)
        release["checks"] = [f.to_json() for f in acked]
        return release
    release["results"] = _results_json(inputs)
    if previous is not None:
        findings += compare_releases(previous, release, inputs)
        release["previous"] = {
            "version": previous["model"]["version"],
            "as_of": previous["model"]["as_of"],
            "costs": system_costs(previous),
        }
    release["checks"] = [f.to_json() for f in apply_acknowledgements(inputs, findings)]
    return release


# Generated files are compared as JSON, with floats allowed to differ by this much. The model
# uses exp, log1p and expm1, which come from the platform's maths library and can round the
# last bit differently on Linux and macOS; a file generated on one has to check clean on the
# other. This is far below anything the numbers are used for (the dashboard's own parity
# test allows 1e-9) and far above that rounding (about 2e-14 at worst).
FLOAT_TOLERANCE = 1e-12


def first_difference(a: Any, b: Any, path: str = "$") -> str | None:
    """Where two parsed JSON documents differ, or None if they match within FLOAT_TOLERANCE."""
    if isinstance(a, float) or isinstance(b, float):
        numbers = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (a, b))
        if numbers and math.isclose(a, b, rel_tol=FLOAT_TOLERANCE, abs_tol=FLOAT_TOLERANCE):
            return None
        return f"{path}: {a!r} != {b!r}"
    if type(a) is not type(b):
        return f"{path}: {a!r} != {b!r}"
    if isinstance(a, dict):
        if a.keys() != b.keys():
            return f"{path}: keys differ: {sorted(a.keys() ^ b.keys())}"
        pairs = [(a[k], b[k], f"{path}.{k}") for k in a]
    elif isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: {len(a)} items != {len(b)}"
        pairs = [(x, y, f"{path}[{i}]") for i, (x, y) in enumerate(zip(a, b, strict=True))]
    else:
        return None if a == b else f"{path}: {a!r} != {b!r}"
    for x, y, where in pairs:
        if (found := first_difference(x, y, where)) is not None:
            return found
    return None


def dumps(release: dict[str, Any]) -> str:
    return json.dumps(release, indent=2, ensure_ascii=False) + "\n"
