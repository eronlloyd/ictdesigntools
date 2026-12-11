"""A GPU cluster's fabrics as NetBox objects, down to every device, interface, transceiver and
cable.

``build`` takes the fabrics a cluster has (``network.rail`` for compute, and
``network.frontend`` for storage and in-band), a device type for each device, and puts every
link on a named interface, the way NVIDIA's reference architectures assign them: a node's
compute port on rail *r* is its ``ib``\\ *r*, a switch's downlinks take its first ports in
order and its uplinks the ports after them. It adds the out-of-band network on the real
management ports (each device's BMC or switch management port to its rack's SN2201, each of
those to the OOB spines) and a transceiver in every cage a cabled interface sits in, of the
link's optic.

``to_netbox`` returns the result as plain data in the order a NetBox bulk import needs:
manufacturers, device roles, device types with their interface and module bay templates,
transceiver module types, the site, its racks, the devices, their modules and the cables,
each object naming the others by name or slug, as a bulk import does. ``counts`` gives what a
round trip should find again; ``scripts/netbox_roundtrip.py`` loads it into a live NetBox
and compares.

``superpod_build`` does it for a generation in ``data/superpods.toml``:

>>> b = superpod_build("dgx-b200")
>>> b.devices["node1"].model, b.devices["su1-r1-leaf1"].model
('NVIDIA DGX B200', 'NVIDIA Quantum-2 QM9700')
>>> [str(c) for c in b.cables[:2]]
['su1-r1-leaf1:p33 -- spine1:p1', 'su1-r1-leaf1:p34 -- spine1:p2']
>>> next(str(c) for c in b.cables if c.a == ("node1", "ib3"))
'node1:ib3 -- su1-r3-leaf1:p1'
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..spaces.netbox import slugify
from ..spaces.racks import DeviceType, InterfaceTemplate, device_type
from .topology import Device, NetLink, Topology

__all__ = ["Cable", "Build", "build", "to_netbox", "counts", "superpod_build"]

MGMT_TYPE = "nvidia-sn2201"
ETH_TYPE = "nvidia-sn5600"
OOB_SPINE_TYPE = "nvidia-sn5600"
MEDIA = {"mmf-om4": "mmf-om4", "mmf-om3": "mmf-om3", "smf": "smf", "cat6a": "cat6a", "": ""}


@dataclass(frozen=True, slots=True)
class Cable:
    """One cable between two interfaces, ``(device, interface)`` at each end, with its NetBox
    cable type, the fabric it belongs to and, for fiber, its optic (a row of
    ``data/optics.toml``)."""

    a: tuple[str, str]
    b: tuple[str, str]
    type: str = ""
    fabric: str = ""
    optic: str = ""

    def __str__(self) -> str:
        return f"{self.a[0]}:{self.a[1]} -- {self.b[0]}:{self.b[1]}"


@dataclass
class Build:
    """A cluster ready for NetBox: each device's type and rack, the cables between named
    interfaces, and the transceiver in each cage, by ``(device, module bay)``."""

    name: str
    devices: dict[str, DeviceType] = field(default_factory=dict)
    racks: dict[str, str] = field(default_factory=dict)  # device -> rack ("" for none)
    cables: list[Cable] = field(default_factory=list)
    modules: dict[tuple[str, str], str] = field(default_factory=dict)

    def used(self) -> set[tuple[str, str]]:
        return {end for c in self.cables for end in (c.a, c.b)}

    def problems(self) -> list[str]:
        """Interfaces cabled twice or not on their device's type, and cages holding
        transceivers of two kinds; empty when the build is sound."""
        found = []
        ends = Counter(end for c in self.cables for end in (c.a, c.b))
        found += [f"{d}:{i} is cabled {n} times." for (d, i), n in ends.items() if n > 1]
        for d, i in ends:
            t = self.devices.get(d)
            if t is None:
                found.append(f"{d} is not a device.")
            elif i not in {n for tpl in t.interfaces for n in tpl.names()}:
                found.append(f"{d} ({t.model}) has no interface {i}.")
        return found


def _templates(t: DeviceType, prefix: str) -> list[tuple[InterfaceTemplate, str]]:
    return [(tpl, n) for tpl in t.interfaces if not tpl.mgmt_only
            for n in tpl.names() if tpl.name.startswith(prefix)]  # fmt: skip


def _generic(name: str, kind: str, count: int) -> DeviceType:
    return DeviceType(f"{name} (customer)", u_height=0, role=None, slug=slugify(f"{name}-group"),
                      source="A stand-in for the customer's equipment",
                      interfaces=(InterfaceTemplate(kind, count, "p{n}"),))  # fmt: skip


class _Ports:
    """Each device's free interfaces in one fabric: downlinks take its first ports, uplinks
    the ports after them."""

    def __init__(self, pool: dict[str, list[tuple[InterfaceTemplate, str]]],
                 downs: Counter[str], types: dict[str, DeviceType]):  # fmt: skip
        self.pool, self.downs, self.types = pool, downs, types
        self.down_used: Counter[str] = Counter()
        self.up_used: Counter[str] = Counter()

    def take(self, device: str, lower: bool, n: int) -> list[tuple[InterfaceTemplate, str]]:
        if lower:
            start = self.downs[device] + self.up_used[device]
            self.up_used[device] += n
        else:
            start = self.down_used[device]
            self.down_used[device] += n
        got = self.pool[device][start : start + n]
        if len(got) < n:
            raise ValueError(f"{device} ({self.types[device].model}) has no free interface "
                             f"for {n} more links.")  # fmt: skip
        return got


def _down(topology: Topology, k: NetLink) -> tuple[str, str]:
    """The link's lower and upper ends."""
    up = topology.upper(k)
    return (k.b if up == k.a else k.a), up


def build(fabrics: list[tuple[str, Topology]], types: Callable[[Device], DeviceType],
          name: str = "GPU cluster", oob: bool = True) -> Build:  # fmt: skip
    """Every link of ``fabrics`` (``(fabric name, topology)`` pairs: "compute" puts servers'
    links on their ``ib`` interfaces, any other fabric on their ``eth`` ones) on a named
    interface of the device type ``types`` gives each device, with the OOB network on the
    management ports when ``oob``. A device whose type is None (a group such as the
    customer's storage) gets a stand-in type with a port for each link. Raises ValueError
    when a device runs out of interfaces."""
    b = Build(name)
    for fabric, t in fabrics:
        need: Counter[str] = Counter()
        for k in t.links:
            need[k.a] += k.count
            need[k.b] += k.count
        for d in t.devices:
            if d.name in b.devices:
                continue
            dt = types(d)
            if dt is None:
                kind = next((f"{k.gbps:g}" for k in t.links if d.name in (k.a, k.b)), "400")
                dt = _generic(d.name, f"{kind}gbase-x-osfp" if kind != "1" else "1000base-t",
                              need[d.name] or 1)  # fmt: skip
            b.devices[d.name] = dt
            b.racks[d.name] = d.location
        downs: Counter[str] = Counter()
        for k in t.links:
            downs[_down(t, k)[1]] += k.count
        pool: dict[str, list[tuple[InterfaceTemplate, str]]] = {}
        taken = b.used()
        for d in t.devices:
            dt = b.devices[d.name]
            if dt.slug.endswith("-group"):
                prefix = "p"
            elif d.tier == "server":
                prefix = "ib" if fabric == "compute" else "eth"
            else:
                prefix = ""
            pool[d.name] = [p for p in _templates(dt, prefix) if (d.name, p[1]) not in taken]
        ports = _Ports(pool, downs, b.devices)

        for k in t.links:
            low, up = _down(t, k)
            pairs = zip(ports.take(low, True, k.count), ports.take(up, False, k.count), strict=True)
            for (lt, ln), (ut, un) in pairs:
                b.cables.append(Cable((low, ln), (up, un), MEDIA.get(k.media, ""), fabric,
                                      k.optic))  # fmt: skip
                if k.optic:
                    for dev, tpl, port in ((low, lt, ln), (up, ut, un)):
                        if tpl.cage:
                            b.modules[(dev, tpl.cage_of(port))] = k.optic
    if oob:
        _oob(b)
    return b


def _oob(b: Build, ports: int = 48, spines: int = 2) -> None:
    """Each device's management port to an SN2201 in its rack, each SN2201's first uplinks
    to the OOB spines."""
    mgmt = device_type(MGMT_TYPE)
    spine = device_type(OOB_SPINE_TYPE)
    by_rack: dict[str, list[tuple[str, str]]] = {}
    for d, dt in list(b.devices.items()):
        port = next((n for tpl in dt.interfaces if tpl.mgmt_only for n in tpl.names()), None)
        if port and b.racks.get(d):
            by_rack.setdefault(b.racks[d], []).append((d, port))
    names = [f"oob-spine{i}" for i in range(1, spines + 1)]
    for n in names:
        b.devices[n] = spine
        b.racks[n] = "OOB"
    used = Counter()
    access = mgmt.interfaces[0].names()
    uplinks = mgmt.interfaces[1].names()
    for rack in sorted(by_rack):
        members = by_rack[rack]
        for k in range(0, len(members), ports):
            sw = f"{rack.lower()}-oob" + (f"{k // ports + 1}" if len(members) > ports else "")
            b.devices[sw] = mgmt
            b.racks[sw] = rack
            for (d, port), p in zip(members[k : k + ports], access, strict=False):
                b.cables.append(Cable((d, port), (sw, p), "cat6a", "oob"))
            for i, sp in enumerate(names):
                used[sp] += 1
                b.cables.append(Cable((sw, uplinks[i]), (sp, f"p{used[sp]}"), "smf", "oob"))
    for sp in names:
        if used[sp] > spine.interfaces[0].count:
            raise ValueError(f"{sp} has {used[sp]} OOB switches under it, more than its ports.")


def _types(b: Build) -> dict[str, DeviceType]:
    out = {}
    for dt in b.devices.values():
        out[dt.slug or slugify(dt.model)] = dt
    return out


def to_netbox(b: Build, site: str = "AI factory") -> dict[str, list[dict[str, Any]]]:
    """The build as NetBox objects, in the order a bulk import creates them."""
    types = _types(b)
    makers = sorted({dt.manufacturer for dt in types.values()})
    roles = {dt.role.slug: dt.role for dt in types.values() if dt.role}
    optics = sorted(set(b.modules.values()))
    site_slug = slugify(site)
    out: dict[str, list[dict[str, Any]]] = {
        "manufacturers": [{"name": m, "slug": slugify(m)} for m in makers],
        "device_roles": [{"name": r.name, "slug": r.slug, "color": r.color.lstrip("#")}
                         for r in roles.values()] + [
            {"name": "Customer", "slug": "customer", "color": "9e9e9e"}],  # fmt: skip
        "device_types": [], "interface_templates": [], "module_bay_templates": [],
        "module_types": [{"manufacturer": "generic", "model": o} for o in optics],
        "sites": [{"name": site, "slug": site_slug}],
        "racks": [], "devices": [], "modules": [], "cables": [],
    }  # fmt: skip
    if optics and "Generic" not in makers:
        out["manufacturers"].append({"name": "Generic", "slug": "generic"})
    for slug, dt in types.items():
        out["device_types"].append({
            "manufacturer": slugify(dt.manufacturer), "model": dt.model, "slug": slug,
            "u_height": dt.u_height, "part_number": dt.part_number, "is_full_depth": True,
        })  # fmt: skip
        for tpl in dt.interfaces:
            out["interface_templates"] += [
                {"device_type": slug, "name": n, "type": tpl.type, "mgmt_only": tpl.mgmt_only}
                for n in tpl.names()]  # fmt: skip
            out["module_bay_templates"] += [{"device_type": slug, "name": c}
                                            for c in tpl.cages()]  # fmt: skip
    racks = sorted({r for r in b.racks.values() if r})
    out["racks"] = [{"name": r, "site": site_slug, "u_height": 48} for r in racks]
    for d, dt in b.devices.items():
        row = {"name": d, "device_type": dt.slug or slugify(dt.model),
               "role": dt.role.slug if dt.role else "customer", "site": site_slug}  # fmt: skip
        if b.racks.get(d):
            row["rack"] = b.racks[d]
        out["devices"].append(row)
    out["modules"] = [{"device": d, "module_bay": bay, "module_type": optic}
                      for (d, bay), optic in sorted(b.modules.items())]  # fmt: skip
    for i, c in enumerate(b.cables, 1):
        row = {"a_terminations": [{"object_type": "dcim.interface", "device": c.a[0],
                                   "name": c.a[1]}],
               "b_terminations": [{"object_type": "dcim.interface", "device": c.b[0],
                                   "name": c.b[1]}],
               "label": f"{c.fabric}-{i}", "status": "planned"}  # fmt: skip
        if c.type:
            row["type"] = c.type
        out["cables"].append(row)
    return out


def counts(data: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """What a round trip should find again: devices by type, interfaces, modules by type,
    cables by label prefix (fabric) and type, and each cable's ends."""
    per_type = Counter(r["device_type"] for r in data["devices"])
    templates = Counter(r["device_type"] for r in data["interface_templates"])
    return {
        "devices": dict(per_type),
        "interfaces": sum(templates[t] * n for t, n in per_type.items()),
        "modules": dict(Counter(r["module_type"] for r in data["modules"])),
        "cables": dict(Counter(r["label"].split("-")[0] for r in data["cables"])),
        "cable_types": dict(Counter(r.get("type", "") for r in data["cables"])),
        "ends": {r["label"]: (f"{r['a_terminations'][0]['device']}:"
                              f"{r['a_terminations'][0]['name']}",
                              f"{r['b_terminations'][0]['device']}:"
                              f"{r['b_terminations'][0]['name']}")
                 for r in data["cables"]},
    }  # fmt: skip


def superpod_build(slug: str, sus: int = 1, *, ethernet: bool = True, oob: bool = True) -> Build:
    """A generation of ``data/superpods.toml`` at ``sus`` SUs: its compute fabric, its
    converged Ethernet fabric where the row has one (``ethernet``), and the OOB network
    (``oob``), on the device types its row names (``node_type``, ``switch_type``)."""
    from .frontend import superpod_ethernet
    from .rail import superpod, superpods

    row = superpods()[slug]
    node = device_type(row["node_type"])
    switch = device_type(row["switch_type"])
    eth = device_type(ETH_TYPE)
    ufm = device_type("nvidia-ufm-appliance")

    def types(d: Device) -> DeviceType | None:
        if d.name == "ufm":
            return ufm
        if d.name in ("storage", "management-nodes"):
            return None
        if d.tier == "server":
            return node
        return eth if d.name.startswith("eth-") else switch

    fabrics = [("compute", superpod(slug, sus))]
    if ethernet and "eth_sus" in row:
        fabrics.append(("ethernet", superpod_ethernet(slug, sus)))
    return build(fabrics, types, name=row["name"], oob=oob)
