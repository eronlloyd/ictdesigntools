"""``ictutils``: the library's command-line utilities, for scripts, data pipelines and CI.

Each command wraps part of the library, reads files (or ``-`` for standard input) and prints
plain text, or JSON with ``--json`` for the next step of a pipeline. Exit codes are fixed, so a
job can stop on a failed check:

* 0: everything passed;
* 1: a check failed: a SKU that can't be built, a channel over its budget, a channel that
  doesn't mate, a trace that fails acceptance;
* 2: the command or its input was wrong: an unknown option, a file that can't be read or
  parsed.

Problems go to standard error, results to standard output. Run it as ``ictutils`` once the
package is installed, or as ``python -m ictdesigntools``.

>>> main(["grid", "cwdm", "--json"], out := io.StringIO())
0
>>> json.loads(out.getvalue())["channels"][:3]
[{'n': 1, 'nm': 1271}, {'n': 2, 'nm': 1291}, {'n': 3, 'nm': 1311}]
"""

import argparse
import json
import os
import sys
import tempfile
import tomllib
from pathlib import Path

from . import __version__

PASS, FAIL, USAGE = 0, 1, 2


class InputError(Exception):
    """Input the command can't use: exit 2."""


def _read(path: str, stdin) -> str:
    if path == "-":
        return stdin.read()
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}") from None


def _toml(text: str, path: str) -> dict:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise InputError(f"{path} is not valid TOML: {e}") from None


def _emit(out, data: dict, as_json: bool, text: str) -> None:
    if as_json:
        out.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    else:
        out.write(text if text.endswith("\n") else text + "\n")


def _count(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def _table(rows: list[tuple], header: tuple) -> str:
    cells = [tuple(str(c) for c in header)] + [tuple(str(c) for c in r) for r in rows]
    widths = [max(len(r[i]) for r in cells) for i in range(len(header))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip() for r in cells]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(lines)


# --- catalog ---------------------------------------------------------------------------------


def _write_atomic(cat, out: Path, page: str, pdf: bool | None) -> list[Path]:
    """Build the whole catalog in a temporary folder beside ``out``, then move each file into
    place and remove the sheets an earlier run left for SKUs no longer in the list. A failure
    while building leaves ``out`` as it was; the moves themselves go one file at a time."""
    from .cabling import catalog

    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=f".{out.name}-") as tmp:
        written = catalog.write(cat, tmp, page=page, pdf=pdf)
        final = []
        for f in written:
            dest = out / f.relative_to(tmp)
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(f, dest)
            final.append(dest)
    for stale in sorted(set((out / "sheets").glob("*.svg")) - set(final)):
        stale.unlink()
    return final


def cmd_catalog(args, out, err, stdin) -> int:
    from .cabling import catalog

    fmt = args.format or ("csv" if args.skus.lower().endswith(".csv") else "toml")
    try:
        cat = catalog.read(_read(args.skus, stdin), format=fmt)
    except tomllib.TOMLDecodeError as e:
        raise InputError(f"{args.skus} is not valid TOML: {e}") from None
    for p in cat.problems:
        err.write(f"{args.skus}, {p.table} row {p.row} ({p.sku}): {p.message}\n")
    files = []
    if args.out and not args.check:
        pdf = False if args.no_pdf else None
        files = [str(f) for f in _write_atomic(cat, Path(args.out), args.page, pdf)]
    data = {
        "title": cat.title,
        "assemblies": [{"part_number": a.part_number, "name": a.name, "type": a.type,
                        "profile": a.profile.slug, "length_m": a.length_m,
                        "polarity": a.polarity} for a in cat.assemblies],
        "kits": [{"part_number": k.part_number, "name": k.name,
                  "length_m": round(k.channel.length_m, 3)} for k in cat.kits],
        "problems": [{"table": p.table, "row": p.row, "sku": p.sku, "message": p.message}
                     for p in cat.problems],
        "files": files,
    }  # fmt: skip
    rows = [r[:3] + r[6:7] for r in catalog.index(cat)]
    text = _table(rows, ("Part number", "Description", "Type", "Length"))
    text += (
        f"\n\n{_count(len(cat.assemblies), 'assembly', 'assemblies')}, "
        f"{_count(len(cat.kits), 'kit')}, {_count(len(cat.problems), 'problem')}"
    )
    if files:
        text += f"; {len(files)} files written to {args.out}"
    _emit(out, data, args.json, text)
    return FAIL if cat.problems else PASS


# --- budget ------------------------------------------------------------------------------------


def _power(preset: str, loss: float, args):
    from .optical.budget import PowerInput, calculate_power

    inp = PowerInput.from_preset(
        preset, attenuation_max_db=loss, attenuation_min_db=getattr(args, "loss_min", None),
        margin_db=args.margin, path_penalty_db=args.penalty,
    )  # fmt: skip
    return calculate_power(inp)


def _power_data(r) -> dict:
    return {
        "preset": r.inp.preset, "label": r.preset.label,
        "attenuation_db": r.inp.attenuation_max_db,
        "max_attenuation_db": round(r.max_attenuation_db, 3),
        "min_attenuation_db": round(r.min_attenuation_db, 3),
        "rx_power_min_dbm": _r(r.rx_power_min_dbm), "rx_power_max_dbm": _r(r.rx_power_max_dbm),
        "sensitivity_margin_db": _r(r.sensitivity_margin_db),
        "overload_headroom_db": _r(r.overload_headroom_db),
        "used_pct": _r(r.used_pct, 1), "passes": r.passes, "problem": r.problem,
    }  # fmt: skip


def _r(v, n: int = 3):
    return None if v is None else round(v, n)


def _power_text(r, wavelength_nm: int | None = None) -> str:
    at = f" at {wavelength_nm} nm" if wavelength_nm else ""
    rows = [
        ("Equipment", r.preset.label),
        ("Path attenuation", f"{r.inp.attenuation_max_db:.2f} dB{at}"),
        ("Supported attenuation", f"{r.min_attenuation_db:.2f} to {r.max_attenuation_db:.2f} dB"),
        ("Received power", f"{r.rx_power_min_dbm:.2f} to {r.rx_power_max_dbm:.2f} dBm"),
        ("Sensitivity margin", f"{r.sensitivity_margin_db:.2f} dB"),
        ("Budget used", f"{r.used_pct:.0f} %"),
        ("Result", "pass" if r.passes else f"FAIL: {r.problem}"),
    ]
    w = max(len(k) for k, _ in rows)
    return "\n".join(f"{k.ljust(w)}  {v}" for k, v in rows)


def cmd_budget(args, out, err, stdin) -> int:
    from .optical.budget import POWER_PRESETS

    if args.list:
        rows = [(k, p.label) for k, p in POWER_PRESETS.items()]
        _emit(out, {"presets": [{"preset": k, "label": v} for k, v in rows]}, args.json,
              _table(rows, ("Preset", "Equipment")))  # fmt: skip
        return PASS
    if args.preset is None or args.loss is None:
        raise InputError("budget needs --preset and --loss (or --list).")
    r = _power(args.preset, args.loss, args)
    _emit(out, _power_data(r), args.json, _power_text(r))
    if not r.passes:
        err.write(f"budget: {r.problem}\n")
    return PASS if r.passes else FAIL


# --- channel -----------------------------------------------------------------------------------


def _budget_loss(ch, preset: str, waves) -> tuple[int, float]:
    """The wavelength the power budget is checked at and the channel's loss there: the
    preset's own wavelength, or for a preset without one the listed wavelength with the most
    loss."""
    from .optical.budget import POWER_PRESETS

    p = POWER_PRESETS.get(preset)
    if p is not None and p.wavelength_nm:
        return p.wavelength_nm, ch.total_loss(p.wavelength_nm)
    return max(((int(nm), ch.total_loss(int(nm))) for nm in waves), key=lambda w: w[1])


def cmd_channel(args, out, err, stdin) -> int:
    from .cabling.catalog import channel, wavelengths_for

    spec = _toml(_read(args.file, stdin), args.file)
    if "items" not in spec:
        raise InputError(f"{args.file} needs items = [...] (part numbers or join slugs).")
    ch = channel(spec["items"], spec.get("name", ""))
    waves = args.wavelength or spec.get("wavelengths_nm") or list(wavelengths_for(ch))
    problems = [p.message for p in ch.problems()]
    for p in problems:
        err.write(f"{args.file}: {p}\n")
    data = {"name": ch.name, "length_m": round(ch.length_m, 3), "problems": problems,
            "loss": []}  # fmt: skip
    lines = [f"{ch.name or 'Channel'}: {ch.length_m:g} m"]
    for nm in waves:
        rows = ch.loss(int(nm))
        total = ch.total_loss(int(nm))
        data["loss"].append(
            {
                "wavelength_nm": int(nm),
                "total_db": round(total, 3),
                "rows": [{"what": r.what, "db": round(r.db, 3)} for r in rows],
            }
        )
        lines += ["", f"Loss at {nm} nm (TIA-568.3 maxima)"]
        lines += [f"  {r.what}: {r.db:.2f} dB" for r in rows]
        lines.append(f"  Total: {total:.2f} dB")
    ok = not problems
    preset = args.preset or spec.get("preset")
    if preset and not problems:
        nm, loss_db = _budget_loss(ch, preset, waves)
        r = _power(preset, round(loss_db, 2), args)
        data["budget"] = {**_power_data(r), "wavelength_nm": nm}
        lines += ["", _power_text(r, nm)]
        if not r.passes:
            err.write(f"{args.file}: {r.problem}\n")
        ok = r.passes
    data["passes"] = ok
    _emit(out, data, args.json, "\n".join(lines))
    return PASS if ok else FAIL


# --- otdr --------------------------------------------------------------------------------------


def _traces(paths, what: str, analyze: bool = False) -> dict:
    from .optical import otdr

    out = {}
    for path in paths or ():
        try:
            t = otdr.read(path)
        except OSError as e:
            raise InputError(f"cannot read {path}: {e.strerror}") from None
        except otdr.OtdrError as e:
            raise InputError(f"{path}: {e}") from None
        if t.wavelength_nm is None:
            raise InputError(f"{path} gives no wavelength")
        if t.wavelength_nm in out:
            raise InputError(f"two {what} traces at {t.wavelength_nm:g} nm")
        if analyze:
            t = otdr.analyze(t).apply(t)
        out[t.wavelength_nm] = (path, t)
    return out


def cmd_otdr(args, out, err, stdin) -> int:
    from .cabling.catalog import channel
    from .optical import otdr

    spec = _toml(_read(args.channel, stdin), args.channel)
    if "items" not in spec:
        raise InputError(f"{args.channel} needs items = [...] (part numbers or join slugs).")
    ch = channel(spec["items"], spec.get("name", ""))
    a_to_b = _traces(args.traces, "A-to-B", args.analyze)
    b_to_a = _traces(args.b_to_a, "B-to-A", args.analyze)
    unpaired = sorted(b_to_a.keys() - a_to_b.keys())
    if unpaired:
        raise InputError(f"the B-to-A trace at {unpaired[0]:g} nm has no A-to-B trace to pair with")
    results, lines = [], []
    for nm, (path, t) in sorted(a_to_b.items()):
        others = [o for n, (_, o) in sorted(a_to_b.items()) if n != nm]
        b = b_to_a.get(nm)
        r = otdr.compare(t, ch, b_to_a=b[1] if b else None, other=others[0] if others else None,
                         grade=args.grade, rl_grade=args.rl_grade)  # fmt: skip
        for p in r.problems:
            if p.severity == "error":
                err.write(f"{path}: {p.message}\n")
        results.append({"file": path, "b_to_a_file": b[0] if b else None, **r.to_dict()})
        lines += ([""] if lines else []) + [f"{path}"] + r.lines()
    ok = all(r["passes"] for r in results)
    data = {"name": ch.name, "passes": ok, "traces": results}
    _emit(
        out, data, args.json, "\n".join([f"{ch.name or 'Channel'}: {ch.length_m:g} m", ""] + lines)
    )
    return PASS if ok else FAIL


# --- grid --------------------------------------------------------------------------------------


def cmd_grid(args, out, err, stdin) -> int:
    from .optical import grid

    if args.kind == "cwdm":
        chans = [{"n": i, "nm": nm} for i, nm in enumerate(grid.cwdm_channels(), 1)]
        text = _table([(c["n"], c["nm"]) for c in chans], ("Channel", "nm"))
        _emit(out, {"grid": "cwdm", "channels": chans}, args.json, text)
        return PASS
    freqs = grid.fixed_grid(args.spacing, args.band)
    chans = [{"n": grid.channel_number(f, args.spacing), "thz": round(f, 4),
              "nm": round(grid.wavelength_nm(f), 3)} for f in freqs]  # fmt: skip
    text = _table([(c["n"], f"{c['thz']:.4f}", f"{c['nm']:.3f}") for c in chans],
                  ("n", "THz", "nm"))  # fmt: skip
    text += f"\n\n{len(chans)} channels at {args.spacing:g} GHz in the {args.band} band"
    _emit(out, {"grid": "dwdm", "spacing_ghz": args.spacing, "band": args.band,
                "channels": chans}, args.json, text)  # fmt: skip
    return PASS


# --- the parser --------------------------------------------------------------------------------


# --- plan --------------------------------------------------------------------------------------


def cmd_plan(args, out, err, stdin) -> int:
    from .planning import case as cases
    from .planning.reference import PlanningError

    try:
        c = cases.loads(_read(args.case, stdin))
    except tomllib.TOMLDecodeError as e:
        raise InputError(f"{args.case} is not valid TOML: {e}") from None
    except (PlanningError, TypeError) as e:
        raise InputError(f"{args.case}: {e}") from None
    if args.no_fit:
        from dataclasses import replace

        c = replace(c, fit=False)
    study = cases.run(c)
    files = []
    if args.out:
        files = [str(f) for f in cases.write(study, Path(args.out), pdf=args.pdf)]
    o = study.chosen
    for f in study.failures:
        for p in f.problems:
            err.write(f"N-1: {p.message}\n")
    data = {
        "name": c.requirement.name,
        "options": [{"settings": x.settings, "feasible": x.feasible, "scores": x.scores,
                     "error": x.error} for x in study.options],
        "front": [x.label() for x in study.front],
        "chosen": o.settings if o else None,
        "failures": [list(f.failed) for f in study.failures],
        "files": files,
    }  # fmt: skip
    keys = list(c.objectives or ("floor_m2", "facility_kw", "ups_modules", "stranded_power_kw"))
    rows = [(x.label() or "as stated", "yes" if x.feasible else "no",
             *(f"{x.scores[k]:,.0f}" if k in x.scores else "-" for k in keys),
             "*" if x is o else "") for x in study.options]  # fmt: skip
    text = _table(rows, ("Option", "Feasible", *keys, "Chosen"))
    text += (f"\n\n{_count(len(study.options), 'option')}, {len(study.front)} on the front; "
             + (f"chosen: {o.label() or 'as stated'}" if o else "nothing feasible"))  # fmt: skip
    if o:
        text += f"; {_count(len(study.failures), 'N-1 failure')} not carried"
    if files:
        text += f"; {len(files)} files written to {args.out}"
    _emit(out, data, args.json, text)
    return PASS if o else FAIL


def _budget_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--margin", type=float, help="system margin, dB (default: the preset's)")
    p.add_argument("--penalty", type=float, help="optical path penalty, dB (default: the preset's)")


def parser() -> argparse.ArgumentParser:
    """The ``ictutils`` argument parser, with a subparser per command."""
    top = argparse.ArgumentParser(
        prog="ictutils", description="Command-line utilities from ictdesigntools.",
        epilog="Exit codes: 0 pass, 1 a check failed, 2 bad usage or input.",
    )  # fmt: skip
    top.add_argument("--version", action="version", version=f"ictutils {__version__}")
    sub = top.add_subparsers(dest="command", required=True, metavar="command")

    def command(name: str, help: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help, description=help)
        p.add_argument("--json", action="store_true", help="print JSON instead of text")
        return p

    p = command("catalog", "Build a cable assembly catalog from a SKU list.")
    p.add_argument("skus", help="the SKU list, TOML or CSV (- for standard input)")
    p.add_argument("-o", "--out", help="folder to write the index, sheets and PDF to")
    p.add_argument("--format", choices=("toml", "csv"), help="input format (default: by name)")
    p.add_argument("--page", choices=("Letter", "A4"), default="Letter", help="sheet size")
    p.add_argument("--no-pdf", action="store_true", help="write no PDF")
    p.add_argument("--check", action="store_true", help="only check the SKUs; write nothing")
    p.set_defaults(run=cmd_catalog)

    p = command("budget", "Check an optical power budget for a path attenuation.")
    p.add_argument("--preset", help="equipment preset, such as 10gbase-lr (see --list)")
    p.add_argument("--loss", type=float, help="worst-case path attenuation, dB")
    p.add_argument("--loss-min", type=float, help="best-case path attenuation, dB")
    _budget_options(p)
    p.add_argument("--list", action="store_true", help="list the equipment presets")
    p.set_defaults(run=cmd_budget)

    p = command("channel", "Loss budget and checks for a channel described in TOML.")
    p.add_argument("file", help="TOML with name, items and wavelengths_nm (- for standard input)")
    p.add_argument(
        "-w",
        "--wavelength",
        type=int,
        action="append",
        help="wavelength in nm, repeatable (default: the file's, else 850 and 1300 for "
        "multimode, 1310 and 1550 for single-mode)",
    )
    p.add_argument(
        "--preset", help="also check the power budget for this equipment preset, at its wavelength"
    )
    _budget_options(p)
    p.set_defaults(run=cmd_channel)

    p = command("otdr", "Accept a link from its OTDR traces: events against the design.")
    p.add_argument("traces", nargs="+", help="A-to-B trace files (.sor), one per wavelength")
    p.add_argument(
        "-c",
        "--channel",
        required=True,
        help="the designed channel, TOML with name and items (- for standard input)",
    )
    p.add_argument(
        "--b-to-a",
        nargs="+",
        metavar="TRACE",
        help="the traces from the B end, for bidirectional losses",
    )
    p.add_argument("--grade", default="", help="connection attenuation grade (default: TIA)")
    p.add_argument("--rl-grade", default="", help="return loss grade, for reflectance limits")
    p.add_argument(
        "--analyze",
        action="store_true",
        help="find the events in the samples instead of using the instrument's",
    )
    p.set_defaults(run=cmd_otdr)

    p = command("grid", "List WDM channels: a DWDM fixed grid or the CWDM wavelengths.")
    p.add_argument("kind", choices=("dwdm", "cwdm"), help="which grid")
    p.add_argument("--spacing", type=float, default=100.0, help="DWDM spacing, GHz")
    p.add_argument("--band", default="C", help="DWDM band (O, E, S, C, L, U)")
    p.set_defaults(run=cmd_grid)

    p = command("plan", "Run a planning case: sweep, choose, check N-1, draw the review.")
    p.add_argument("case", help="the case file, TOML (- for standard input)")
    p.add_argument("-o", "--out", help="folder for the options, plan, summary and drawings")
    p.add_argument("--pdf", action="store_true", help="also write the review set as one PDF")
    p.add_argument("--no-fit", action="store_true", help="skip the test fit of each option")
    p.set_defaults(run=cmd_plan)
    return top


def main(argv: list[str] | None = None, out=None, err=None, stdin=None) -> int:
    """Run ``ictutils`` with ``argv``; returns the exit code."""
    out, err, stdin = out or sys.stdout, err or sys.stderr, stdin or sys.stdin
    try:
        args = parser().parse_args(argv)
    except SystemExit as e:  # --help, --version, or a usage error argparse has reported
        return PASS if e.code in (0, None) else USAGE
    try:
        return args.run(args, out, err, stdin)
    except (InputError, ValueError, KeyError) as e:
        msg = f"missing field {e}" if isinstance(e, KeyError) else str(e)
        err.write(f"ictutils {args.command}: error: {msg}\n")
        return USAGE


def run() -> None:  # pragma: no cover - the console script
    sys.exit(main())


__all__ = ["FAIL", "PASS", "USAGE", "main", "parser"]
