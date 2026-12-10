"""Synthetic traces: license-clean test data, from a list of events or from a designed channel.

``synthesize()`` builds a trace from events along a fiber: a backscatter line falling with the
fiber's attenuation, a step down at each event's loss, a Fresnel peak at each reflective event
sized from its reflectance and the pulse width, the end of the fiber, and the noise floor
after it, with Gaussian noise from a seeded generator. ``synthetic()`` takes the events from a
designed ``Channel`` through ``optical.testing.otdr_events()``. Both write a version 2 file
with the library's field table and read it back, so a synthetic trace is exactly what
``read()`` gives for its bytes, and the same arguments always give the same bytes.

The curve is a model for tests, not a simulation: a peak is a rectangle one pulse long, and
the noise does not grow with depth until the end of the fiber.
"""

import math
import random
from array import array
from collections.abc import Sequence
from dataclasses import dataclass

from ._decode import SPEED_OF_LIGHT_M_PER_S
from ._encode import Part, assemble
from ._layout import Layout
from ._model import OtdrError, Trace

# The end of a fiber cleaved or left at an open PC connector reflects about this much.
OPEN_END_REFLECTANCE_DB = -14.7
SCALE_FACTOR = 1000  # samples in 0.001 dB, as most instruments write them
MAX_POINTS = 65_536
MEASURED_AT = 1_767_225_600  # 2026-01-01T00:00:00Z: a fixed date keeps the bytes the same


@dataclass(frozen=True, slots=True)
class SyntheticEvent:
    """An event to plant in a synthetic trace. ``reflectance_db`` None is a non-reflective
    event (a splice, a bend); a number is a reflective one (a connection)."""

    position_m: float
    loss_db: float = 0.0
    reflectance_db: float | None = None
    name: str = ""


def synthesize(events: Sequence[SyntheticEvent], length_m: float, *,
               wavelength_nm: int = 1310, pulse_width_ns: int = 30,
               attenuation_db_per_km: float | Sequence[tuple[float, float]] = 0.33,
               group_index: float = 1.4682, sample_spacing_m: float | None = None,
               noise_db: float = 0.02, seed: int = 0, backscatter_db: float = -80.0,
               end_reflectance_db: float = OPEN_END_REFLECTANCE_DB,
               launch_reflectance_db: float | None = -45.0, cable_id: str = "",
               fiber_id: str = "", comment: str = "synthetic trace",
               layout: Layout | None = None) -> Trace:  # fmt: skip
    """A synthetic trace of a fiber ``length_m`` long with ``events`` along it.

    Parameters
    ----------
    events
        The events to plant, in any order; the end of the fiber is added at ``length_m``.
    length_m
        Where the fiber ends.
    attenuation_db_per_km
        One value for the whole fiber, or ``(length_m, db_per_km)`` sections from the A end;
        the last section runs on to the end.
    sample_spacing_m
        The distance between samples; by default the coarsest of 0.25 m and what keeps the
        trace (1.25 times the fiber) within 16,000 samples.
    noise_db
        The standard deviation of the noise on the backscatter, in dB.
    backscatter_db
        The fiber's backscatter coefficient for a 1 ns pulse, which sizes the Fresnel peaks.
    launch_reflectance_db
        The front panel's reflection, drawn at 0 m but not listed as an event; None for none.
    layout
        The field table to write with; the library's ``data/sor.toml`` by default.

    Raises
    ------
    OtdrError
        An event outside the fiber, or a trace too long for 65,536 samples at the spacing given.
    """
    from . import read
    from ._layout import library_layout

    table = layout if layout is not None else library_layout()
    if length_m <= 0:
        raise OtdrError("length_m must be more than 0")
    plan = sorted(events, key=lambda e: e.position_m)
    for e in plan:
        if not 0 <= e.position_m < length_m:
            raise OtdrError(f"event {e.name or e.position_m} at {e.position_m} m is outside "
                            f"the fiber (0 to {length_m} m)")  # fmt: skip
    sections = _sections(attenuation_db_per_km)
    spacing_m = sample_spacing_m or max(0.25, length_m * 1.25 / 16_000)
    # The file stores the spacing as time in units of 1e-14 s (data/sor.toml).
    spacing_raw = round(spacing_m * group_index / SPEED_OF_LIGHT_M_PER_S / 1e-14)
    spacing_m = spacing_raw * 1e-14 * SPEED_OF_LIGHT_M_PER_S / group_index
    points = math.ceil(length_m * 1.25 / spacing_m) + 1
    if points > MAX_POINTS:
        raise OtdrError(f"{points} samples at {spacing_m:.3f} m: give a coarser sample_spacing_m")

    pulse_m = SPEED_OF_LIGHT_M_PER_S * pulse_width_ns * 1e-9 / group_index / 2
    peak_ref = backscatter_db + 10 * math.log10(pulse_width_ns)
    end = SyntheticEvent(length_m, 0.0, end_reflectance_db, "end")
    peaks = [(e.position_m, _peak_db(e.reflectance_db, peak_ref)) for e in plan + [end]
             if e.reflectance_db is not None]  # fmt: skip
    if launch_reflectance_db is not None:
        peaks.append((0.0, _peak_db(launch_reflectance_db, peak_ref)))
    top_db = max([h for _, h in peaks], default=0.0) + 1.0

    rng = random.Random(seed)
    raw = array("H")
    end_loss_db = _loss_at(length_m, plan, sections)
    floor_db = -(top_db + end_loss_db + 25.0)
    for i in range(points):
        x = i * spacing_m
        if x <= length_m:
            level = -(top_db + _loss_at(x, plan, sections)) + rng.gauss(0.0, noise_db)
        else:
            level = floor_db + rng.gauss(0.0, noise_db * 10)
        for at, height in peaks:
            if at <= x < at + pulse_m:
                level = max(level, -(top_db + _loss_at(at, plan, sections)) + height)
        raw.append(min(65_535, max(0, round(-level * 1e6 / SCALE_FACTOR))))

    def time_ps(position_m: float) -> float:
        # Event times are one-way, in units of 100 ps (data/sor.toml).
        return round(position_m * group_index / SPEED_OF_LIGHT_M_PER_S * 1e12 / 100) * 100.0

    records = []
    previous_m = 0.0
    for n, e in enumerate(plan + [end], 1):
        is_end = e is end
        reflective = e.reflectance_db is not None
        records.append({
            "event.number": n,
            "event.time_ps": time_ps(e.position_m),
            "event.slope_db_per_km": round(_mean_db_per_km(previous_m, e.position_m, sections), 3),
            "event.loss_db": round(e.loss_db, 3),
            "event.reflectance_db": round(e.reflectance_db, 3) if reflective else 0.0,
            "event.code": f"{1 if reflective else 0}{'E' if is_end else 'F'}9999",
            "event.loss_technique": "LS",
            "event.comment": e.name,
        })  # fmt: skip
        previous_m = e.position_m
    roles = {
        "language": "EN", "cable_id": cable_id, "fiber_id": fiber_id, "fiber_type": 652,
        "wavelength_nm": wavelength_nm, "build_condition": "BC", "comment": comment,
        "maker": "ictdesigntools", "model": "synthetic", "software_version": "synthetic 1",
        "measured_at": MEASURED_AT, "distance_units": "mt",
        "actual_wavelength_nm": float(wavelength_nm), "pulse_width_ns": (pulse_width_ns,),
        "sample_spacing_ps": (spacing_raw / 100,), "point_count": points,
        "group_index": group_index, "backscatter_db": backscatter_db, "averages": 1000,
        "averaging_time_s": 30.0, "acquisition_range_ps": round(
            points * spacing_raw / 100 / 100) * 100.0,
        "loss_threshold_db": 0.05, "reflectance_threshold_db": -65.0,
        "end_of_fiber_threshold_db": 3.0, "trace_type": "ST",
        "summary.loss_db": round(end_loss_db, 3), "summary.loss_finish_ps": time_ps(length_m),
        "summary.orl_db": round(_orl_db(plan + [end], sections), 3),
        "summary.orl_finish_ps": time_ps(length_m),
        "samples.scale_factor": SCALE_FACTOR, "samples.raw": raw,
    }  # fmt: skip
    data = _assemble(table, roles, records)
    return read(data, layout=table)


def _assemble(layout: Layout, roles: dict, event_records: list[dict]) -> bytes:
    """A version 2 file from values keyed by the table's maps_to names."""
    version = 2
    parts = []
    dir_values: dict = {}
    for name, (versions, _, decode) in layout.blocks.items():
        if version not in versions or not decode:
            continue
        values = {}
        for f in layout.fields_for(name, version):
            if f.role in roles:
                v = roles[f.role]
                is_array = f.type.endswith("]")
                values[f.name] = (v,) if is_array and not isinstance(v, tuple | array) else v
        groups = [g for g in layout.groups_for(name, version) if g.maps_to]
        records: list[dict] = []
        for g in groups:
            fields = layout.fields_for(name, version, g.name)
            if g.maps_to == "events":
                source = event_records
            elif g.maps_to == "samples":
                source = [roles]
            else:
                continue
            records = [{f.name: r[f.role] for f in fields if f.role in r} for r in source]
        if name == layout.directory_block:
            dir_values = values | {f.name: 2.0 for f in layout.fields_for(name, version)
                                   if f.role == "format_revision"}  # fmt: skip
            continue
        parts.append(Part(name, 2.0, values, records))
    return assemble(layout, version, parts, dir_values)


def _peak_db(reflectance_db: float | None, peak_ref_db: float) -> float:
    """How far a Fresnel peak rises above the backscatter, on the one-way dB scale."""
    if reflectance_db is None:
        return 0.0
    return 5 * math.log10(1 + 10 ** ((reflectance_db - peak_ref_db) / 10))


def _sections(attenuation) -> list[tuple[float, float]]:
    """(end_m, db_per_km) sections; the last runs on forever."""
    if isinstance(attenuation, int | float):
        return [(math.inf, float(attenuation))]
    out, at = [], 0.0
    for length_m, db_per_km in attenuation:
        at += length_m
        out.append((at, float(db_per_km)))
    if not out:
        raise OtdrError("attenuation_db_per_km needs at least one section")
    out[-1] = (math.inf, out[-1][1])
    return out


def _fiber_db(x: float, sections: list[tuple[float, float]]) -> float:
    db, start = 0.0, 0.0
    for end, per_km in sections:
        stop = min(x, end)
        if stop > start:
            db += (stop - start) / 1000 * per_km
        if x <= end:
            break
        start = end
    return db


def _loss_at(x: float, plan: list[SyntheticEvent], sections) -> float:
    """The one-way loss from the A end to just past ``x``."""
    return _fiber_db(x, sections) + sum(e.loss_db for e in plan if e.position_m < x)


def _mean_db_per_km(a: float, b: float, sections) -> float:
    if b <= a:
        return _fiber_db(a + 1, sections) - _fiber_db(a, sections)
    return (_fiber_db(b, sections) - _fiber_db(a, sections)) / (b - a) * 1000


def _orl_db(events: list[SyntheticEvent], sections) -> float:
    """Optical return loss: the reflections, each seen through the loss before it and back,
    plus the fiber's integrated backscatter (about -32 dB for a long fiber)."""
    total = 0.0
    for e in events:
        if e.reflectance_db is not None:
            before = _loss_at(e.position_m, events, sections)
            total += 10 ** ((e.reflectance_db - 2 * before) / 10)
    fiber = _fiber_db(events[-1].position_m, sections)
    total += 10 ** (-32 / 10) * (1 - 10 ** (-2 * fiber / 10))
    return -10 * math.log10(total)


def synthetic(channel, wavelength_nm: int = 1310, pulse_width_ns: int = 30, *,
              grade: str = "", rl_grade: str = "", loss_fraction: float = 0.5,
              attenuation_fraction: float = 0.4, reflectance_db: float = -55.0,
              extra: Sequence[SyntheticEvent] = (), omit: Sequence[int] = (),
              length_m: float | None = None, noise_db: float = 0.02, seed: int = 0,
              group_index: float = 1.4682, sample_spacing_m: float | None = None,
              layout: Layout | None = None) -> Trace:  # fmt: skip
    """A synthetic trace of a designed ``channel``, measured from its A end.

    Each event of ``optical.testing.otdr_events()`` loses ``loss_fraction`` of its limit;
    connections reflect ``reflectance_db`` (or 5 dB better than the ``rl_grade`` limit); each
    fiber attenuates ``attenuation_fraction`` of its design maximum. ``extra`` plants events
    the design doesn't have, ``omit`` leaves out designed events by their index, and
    ``length_m`` ends the fiber early, so a test can plant each kind of fault.
    """
    from ...cabling import channels as chn
    from .. import media
    from ..testing import otdr_events

    expected = otdr_events(channel, wavelength_nm, grade, rl_grade)
    sections = []
    for it in channel.items:
        t = getattr(it, "type", "")
        if not isinstance(it, chn.Assembly | chn.Bulk) or not t.startswith(("smf", "mmf")):
            continue
        family = "mmf" if t.startswith("mmf") else "smf"
        if family == "smf" and isinstance(it, chn.Bulk) and it.outside_plant:
            family = "smf-osp"
        per_km = media.cabling_attenuation_db_per_km(family, wavelength_nm)
        sections.append((it.length_m, round(per_km * attenuation_fraction, 4)))
    if not sections:
        raise OtdrError("the channel has no optical fiber to synthesize a trace of")
    design_m = sum(m for m, _ in sections)
    end_m = length_m if length_m is not None else design_m
    events = []
    for i, e in enumerate(expected):
        if i in omit or e.position_m <= 0 or e.position_m >= end_m:
            continue
        refl = None
        if e.kind == "connection":
            refl = (e.reflectance_db - 5.0) if e.reflectance_db is not None else reflectance_db
        events.append(SyntheticEvent(e.position_m, round(e.loss_db * loss_fraction, 3), refl,
                                     e.name or e.kind))  # fmt: skip
    events += [e for e in extra if e.position_m < end_m]
    return synthesize(events, end_m, wavelength_nm=wavelength_nm, pulse_width_ns=pulse_width_ns,
                      attenuation_db_per_km=sections, group_index=group_index,
                      sample_spacing_m=sample_spacing_m, noise_db=noise_db, seed=seed,
                      comment="synthetic trace of a designed channel", layout=layout)  # fmt: skip
