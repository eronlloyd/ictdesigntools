"""The committed synthetic OTDR fixtures: 50 designed links, some with a planted fault.

``scripts/make_otdr_fixtures.py`` writes each case to ``tests/data/otdr/synthetic/`` with a
``manifest.json`` of what was planted, and the tests check that the committed files are still
what these cases give. The faults are the four the M3 acceptance tests must find: an extra
splice, a high-loss connector, a bend (worse at 1550 nm than at 1310 nm) and a short fiber.
"""

from dataclasses import dataclass

from ictdesigntools.cabling.assemblies import End
from ictdesigntools.cabling.channels import Bulk, Channel, Equipment, Part
from ictdesigntools.optical import otdr
from ictdesigntools.optical.testing import otdr_events


def link(feeder_m: float, spans: int = 1, osp: bool = True) -> Channel:
    """An OTDR shot through a launch cord, a patch panel, ``spans`` spliced feeder lengths, a
    far patch panel and a tail cord."""
    items: list = [Equipment("OTDR", "lc"),
                   Bulk("Launch cord", "smf-os2", 3, a=End("lc"), b=End("lc")),
                   Part("lc-adapter"), Bulk("Pigtail A", "smf-os2", 2, a=End("lc")),
                   Part("fusion-splice-40")]  # fmt: skip
    for i in range(spans):
        if i:
            items.append(Part("fusion-splice-40"))
        items.append(Bulk(f"Feeder {i + 1}", "smf-os2", feeder_m / spans, outside_plant=osp))
    items += [Part("fusion-splice-40"), Bulk("Pigtail B", "smf-os2", 2, b=End("lc")),
              Part("lc-adapter"), Bulk("Tail cord", "smf-os2", 3, a=End("lc"), b=End("lc")),
              Equipment("Far end", "lc")]  # fmt: skip
    return Channel(tuple(items))


@dataclass(frozen=True, slots=True)
class Case:
    name: str
    feeder_m: float
    spans: int
    wavelength_nm: int
    pulse_width_ns: int
    fault: str = ""  # "", "extra-splice", "high-loss-connector", "bend" or "short-fiber"
    seed: int = 0

    @property
    def channel(self) -> Channel:
        return link(self.feeder_m, self.spans)

    def fault_position_m(self) -> float | None:
        """Where the planted fault is, along the fiber from the A end."""
        if not self.fault:
            return None
        if self.fault == "high-loss-connector":
            return otdr_events(self.channel, self.wavelength_nm)[-1].position_m
        return round(5 + self.feeder_m * 0.6, 1)

    def trace(self) -> otdr.Trace:
        extra, omit, length_m = [], [], None
        at = self.fault_position_m()
        if self.fault == "extra-splice":
            extra = [otdr.SyntheticEvent(at, 0.25, None, "unplanned splice")]
        elif self.fault == "bend":
            loss = 0.8 if self.wavelength_nm >= 1550 else 0.15
            extra = [otdr.SyntheticEvent(at, loss, None, "bend")]
        elif self.fault == "high-loss-connector":
            events = otdr_events(self.channel, self.wavelength_nm)
            omit = [len(events) - 1]
            extra = [otdr.SyntheticEvent(at, 1.6, -35.0, "dirty connector")]
        elif self.fault == "short-fiber":
            length_m = at
        spacing_m = max(0.5, (self.feeder_m + 10) * 1.25 / 6000)
        return otdr.synthetic(self.channel, self.wavelength_nm, self.pulse_width_ns,
                              extra=extra, omit=omit, length_m=length_m, seed=self.seed,
                              sample_spacing_m=spacing_m)  # fmt: skip


def _cases() -> list[Case]:
    out = []
    lengths = [(500, 1), (1200, 1), (2500, 1), (5000, 2), (12000, 3)]
    pulses = {500: 10, 1200: 10, 2500: 30, 5000: 30, 12000: 100}
    faults = ["", "extra-splice", "high-loss-connector", "bend", "short-fiber"]
    n = 0
    for feeder_m, spans in lengths:
        for wavelength_nm in (1310, 1550):
            for fault in faults:
                n += 1
                name = f"{n:02d}-{feeder_m}m-{wavelength_nm}-{fault or 'clean'}"
                out.append(Case(name, feeder_m, spans, wavelength_nm, pulses[feeder_m], fault,
                                seed=n))  # fmt: skip
    return out


CASES = _cases()
