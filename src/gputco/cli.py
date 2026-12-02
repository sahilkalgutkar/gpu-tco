"""gputco: build, check and release the GPU TCO model.

gputco show                 cost per GPU-hour for every system, with rental comparisons
gputco check [--strict]     run every check; --strict also fails on open warnings
gputco build --out FILE     checked release document for the dashboard
gputco release              build, require a clean check, write releases/<version>.json
gputco sensitivity SYSTEM   which inputs move one system's cost the most
gputco vectors --out FILE   test vectors for the dashboard's TypeScript model
gputco sources              every source with its accessed date, oldest first
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

from .analysis import sensitivity
from .checks import FAIL, PASS, WARN, Finding, has_failures, open_warnings
from .inputs import InputError, ModelInputs, load
from .release import build, dumps, latest_release
from .vectors import generate

DEFAULT_INPUTS = Path("inputs")
DEFAULT_RELEASES = Path("releases")

# Generated files are compared as JSON, with floats allowed to differ by this much. The model
# uses exp, log1p and expm1, which come from the platform's maths library and can round the
# last bit differently on Linux and macOS; a file generated on one has to check clean on the
# other. This is far below anything the numbers are used for (the dashboard's own parity
# test allows 1e-9) and far above that rounding (about 2e-14 at worst).
FLOAT_TOLERANCE = 1e-12

_COLOR = {PASS: "\033[32m", WARN: "\033[33m", FAIL: "\033[31m"}
_RESET = "\033[0m"


def _status(status: str, acknowledged: bool, color: bool) -> str:
    label = "ack" if acknowledged else status
    if not color:
        return f"{label:<5}"
    return f"{_COLOR[status]}{label:<5}{_RESET}"


def _print_findings(findings: list[dict], color: bool, verbose: bool) -> None:
    order = {FAIL: 0, WARN: 1, PASS: 2}
    for f in sorted(findings, key=lambda f: (order[f["status"]], f["id"])):
        if f["status"] == PASS and not verbose:
            continue
        print(f"{_status(f['status'], bool(f['acknowledged']), color)} {f['id']}")
        print(f"      {f['message']}")
        if f["acknowledged"]:
            print(f"      acknowledged: {f['acknowledged']}")
    counts = {s: sum(1 for f in findings if f["status"] == s) for s in (PASS, WARN, FAIL)}
    acked = sum(1 for f in findings if f["acknowledged"])
    print(
        f"\n{counts[PASS]} passed, {counts[WARN]} warnings ({acked} acknowledged), "
        f"{counts[FAIL]} failed"
    )


def _fmt(value: float, unit: str) -> str:
    """An input value the way a person writes it: 8.95¢/kWh, 6 yr, $5.0M."""
    if unit == "USD/kWh":
        return f"{value * 100:.2f}¢/kWh"
    if unit == "USD/kW/month":
        return f"${value:,.2f}/kW/mo".replace(".00/", "/")
    if unit == "fraction":
        return f"{value:.1%}" if 0 < value < 0.1 else f"{value:.0%}"
    if unit == "fraction/year":
        return f"{value:.2%}/yr"
    if unit == "years":
        return f"{value:g} yr"
    if unit == "ratio":
        return f"{value:.2f}"
    if unit == "USD":
        return f"${value / 1e6:.2f}M" if value >= 1e6 else f"${value / 1e3:,.0f}k"
    if unit == "kW":
        return f"{value:,.1f} kW".replace(".0 kW", " kW")
    return f"{value:g}"


def _first_difference(a: Any, b: Any, path: str = "$") -> str | None:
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
        if (found := _first_difference(x, y, where)) is not None:
            return found
    return None


def _stale(path: Path, text: str) -> str | None:
    """Why the file at `path` does not hold `text`'s document, or None if it does."""
    if not path.exists():
        return "it does not exist"
    try:
        current = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        return f"it is not valid JSON ({exc})"
    return _first_difference(current, json.loads(text))


def _load(args) -> ModelInputs:
    return load(args.inputs)


def _build(args, inputs: ModelInputs) -> dict:
    previous = latest_release(args.releases, inputs.release.version)
    return build(inputs, previous)


def _as_findings(release: dict) -> list[Finding]:
    return [
        Finding(f["id"], f["family"], f["status"], f["message"], f["acknowledged"])
        for f in release["checks"]
    ]


def cmd_check(args) -> int:
    release = _build(args, _load(args))
    _print_findings(release["checks"], args.color, args.verbose)
    findings = _as_findings(release)
    if has_failures(findings):
        return 1
    if args.strict and open_warnings(findings):
        print("--strict: unacknowledged warnings")
        return 1
    return 0


def cmd_show(args) -> int:
    release = _build(args, _load(args))
    if release["results"] is None:
        _print_findings(release["checks"], args.color, verbose=False)
        return 1
    m = release["model"]
    print(f"GPU TCO model {m['version']} (as of {m['as_of']})\n")
    header = (
        f"{'system':<26}{'capex/GPU':>11}{'$/GPU-h':>9}{'capital':>9}{'power':>8}"
        f"{'colo':>8}{'support':>9}"
    )
    print(header)
    print("-" * len(header))
    for s in release["results"]["systems"]:
        c = s["cost"]
        h = c["per_gpu_hour"]
        print(
            f"{s['name']:<26}{c['capex_per_gpu']:>11,.0f}{c['per_gpu_hour_total']:>9.2f}"
            f"{h['depreciation'] + h['financing']:>9.2f}{h['power']:>8.2f}"
            f"{h['colocation']:>8.2f}{h['support']:>9.2f}"
        )
    print("\nPer sold GPU-hour at the model's utilization. Capital = depreciation + financing.")
    if release["results"]["rentals"]:
        print(
            f"\n{'rental quote':<32}{'$/GPU-h':>9}{'margin':>9}{'break-even util':>17}"
            f"{'payback':>10}"
        )
        for r in release["results"]["rentals"]:
            e = r["economics"]
            payback = f"{e['payback_months']:.0f} mo" if e["payback_months"] else "never"
            label = f"{r['provider']} {r['system']} ({r['term']})"
            print(
                f"{label:<32}{e['usd_per_gpu_hour']:>9.2f}{e['gross_margin']:>9.0%}"
                f"{e['breakeven_utilization']:>17.0%}{payback:>10}"
            )
    print()
    _print_findings(release["checks"], args.color, verbose=False)
    return 1 if has_failures(_as_findings(release)) else 0


def cmd_build(args) -> int:
    release = _build(args, _load(args))
    text = dumps(release)
    findings = _as_findings(release)
    if has_failures(findings):
        _print_findings(release["checks"], args.color, verbose=False)
        print(f"\nnot writing {args.out}: checks failed")
        return 1
    if args.check:
        if (why := _stale(args.out, text)) is not None:
            print(f"{args.out} is out of date: run `gputco build --out {args.out}`\n  {why}")
            return 1
        print(f"{args.out} is up to date")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text)
    print(f"wrote {args.out} ({release['model']['version']})")
    return 0


def cmd_release(args) -> int:
    inputs = _load(args)
    release = _build(args, inputs)
    findings = _as_findings(release)
    _print_findings(release["checks"], args.color, verbose=False)
    if has_failures(findings):
        print("\nrelease blocked: checks failed")
        return 1
    if open_warnings(findings):
        print("\nrelease blocked: acknowledge each warning in model.yaml with a reason, or fix it")
        return 1
    out = args.releases / f"{inputs.release.version}.json"
    text = dumps(release)
    if out.exists():
        # A published release is never rewritten, even with numbers equal to the last bit.
        if (why := _stale(out, text)) is not None:
            print(f"\n{out} exists with different contents: bump the version in model.yaml")
            print(f"  {why}")
            return 1
        print(f"\n{out} is already published with these numbers")
        return 0
    args.releases.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    print(f"\nreleased {out}")
    return 0


def cmd_sensitivity(args) -> int:
    inputs = _load(args)
    if args.system not in inputs.systems:
        print(f"unknown system '{args.system}'; one of: {', '.join(inputs.systems)}")
        return 2
    swings = sensitivity(inputs, args.system)
    base = swings[0].base_cost
    print(f"{inputs.systems[args.system].name}: ${base:.3f} per GPU-hour\n")
    print(f"{'input':<30}{'low → high':>30}{'cost low':>10}{'cost high':>11}  basis")
    for s in swings:
        span = f"{_fmt(s.low_value, s.unit)} → {_fmt(s.high_value, s.unit)}"
        basis = "input file" if s.range_basis == "range" else "±20%"
        print(f"{s.label:<30}{span:>30}{s.cost_at_low:>10.3f}{s.cost_at_high:>11.3f}  {basis}")
    return 0


def cmd_vectors(args) -> int:
    text = json.dumps(generate(_load(args)), separators=(",", ":")) + "\n"
    if args.check:
        if (why := _stale(args.out, text)) is not None:
            print(f"{args.out} is out of date: run `gputco vectors --out {args.out}`\n  {why}")
            return 1
        print(f"{args.out} is up to date")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text)
    print(f"wrote {args.out}")
    return 0


def cmd_sources(args) -> int:
    inputs = _load(args)
    rows = []
    for key, inp in inputs.globals.items():
        rows += [(s.accessed, f"global.{key}", s) for s in inp.sources]
    for sid, system in inputs.systems.items():
        for key in ("gpus_per_system", "system_price_usd", "system_power_kw"):
            rows += [(s.accessed, f"{sid}.{key}", s) for s in system.field(key).sources]
    rows += [
        (q.source.accessed, f"rental.{q.provider}.{q.system}", q.source) for q in inputs.rentals
    ]
    rows += [(b.source.accessed, f"benchmark.{b.id}", b.source) for b in inputs.benchmarks]
    for accessed, name, s in sorted(rows, key=lambda r: (r[0] is not None, r[0] or "", r[1])):
        if not s.url:
            continue
        print(f"{accessed}  {name:<40} {s.url}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="gputco", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--inputs", type=Path, default=DEFAULT_INPUTS, help="inputs directory (default: inputs)"
    )
    parser.add_argument(
        "--releases",
        type=Path,
        default=DEFAULT_RELEASES,
        help="published releases directory (default: releases)",
    )
    parser.add_argument(
        "--no-color", dest="color", action="store_false", default=sys.stdout.isatty()
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("check", help="run every check")
    p.add_argument("--strict", action="store_true", help="also fail on open warnings")
    p.add_argument("-v", "--verbose", action="store_true", help="list passing checks too")
    p.set_defaults(func=cmd_check)

    sub.add_parser("show", help="cost per GPU-hour for every system").set_defaults(func=cmd_show)

    p = sub.add_parser("build", help="write the release document for the dashboard")
    p.add_argument("--out", type=Path, default=Path("build/release.json"))
    p.add_argument("--check", action="store_true", help="fail if --out is not up to date")
    p.set_defaults(func=cmd_build)

    sub.add_parser("release", help="publish releases/<version>.json").set_defaults(func=cmd_release)

    p = sub.add_parser("sensitivity", help="which inputs matter most for one system")
    p.add_argument("system")
    p.set_defaults(func=cmd_sensitivity)

    p = sub.add_parser("vectors", help="test vectors for the TypeScript model")
    p.add_argument("--out", type=Path, default=Path("dashboard/data/parity-vectors.json"))
    p.add_argument("--check", action="store_true", help="fail if --out is not up to date")
    p.set_defaults(func=cmd_vectors)

    sub.add_parser("sources", help="every source and when it was checked").set_defaults(
        func=cmd_sources
    )

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except InputError as exc:
        print(f"fail  inputs could not be loaded\n      {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
