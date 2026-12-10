"""A Division 27 construction drawing set for one NVIDIA DGX H100 scalable unit (SU) in a small,
fictional colocation data center, drawn with ``ictdesigntools.draw.sheets``.

    python examples/sheets/h100_su.py [out_dir]

Writes ``h100-su-division-27.pdf`` (every sheet at its scale on ARCH D paper, layers
switchable), a PNG of each sheet, ``checks.txt`` (the layout's and the set's checks) and
``schedules.csv``.

The SU follows NVIDIA's DGX SuperPOD reference architecture and data center design guide for
DGX H100: 32 DGX H100 less one for the UFM (31), four to a rack in eight 800 × 1200 mm, 48U
racks with three rack PDUs on an N+1 scheme, eight compute leaves and four spines (Quantum
QM9700, NDR 400 Gb/s), storage, in-band and out-of-band management, InfiniBand runs of 50 m at
most and trays at 50 % fill. The fiber cabling follows Corning's H100 Cabling Guide (AEN185,
February 2026), with its part numbers: OM4 with 800G-2xSR4 twin-port OSFP optics, MTP APC
connectors and Type-B polarity; Level A (DGX to leaf) point-to-point, one 32-leg bundled
jumper from each compute rack to each network rack (Scenario 1); Level B (leaf to spine)
structured where it crosses between the network racks, 144-fiber trunks between EDGE8
housings (Scenario 2), and jumpers within a rack. Everything else (the building, the colocation
provider, the tenant, products named only by type, the support spaces and the MEP sizing
rules) is invented for the example and marked as such: it is not a design to build from.
"""

import contextlib
import csv
import math
import sys
from pathlib import Path

from ictdesigntools.draw import Drawing
from ictdesigntools.draw.sheets import (
    Column,
    Legend,
    Project,
    Sheet,
    SheetSet,
    Table,
    View,
    stroke_sample,
    swatch,
)
from ictdesigntools.draw.store import Revision
from ictdesigntools.network.rail import fabric_counts, superpod
from ictdesigntools.network.topology import fiber_runs, group
from ictdesigntools.schematic import (
    UPS,
    Breaker,
    Cabinet,
    Carrier,
    Generator,
    Ground,
    Link,
    Panelboard,
    PatchPanel,
    RackPDU,
    Room,
    Schematic,
    SpliceClosure,
    Switch,
    TransferSwitch,
    Transformer,
    Utility,
)
from ictdesigntools.schematic import (
    Line as SLine,
)
from ictdesigntools.schematic.models import from_bonding, from_fiber_runs, from_topology
from ictdesigntools.spaces.bonding import Backbone, BondedRoom, Building
from ictdesigntools.spaces.capacity import modules
from ictdesigntools.spaces.clearances import clearance
from ictdesigntools.spaces.floor import (
    Floor,
    Grid,
    Keepout,
    Layout,
    Pathway,
    RackGroup,
    RackRole,
    Space,
    Structure,
    floor_plan,
    rect,
)
from ictdesigntools.spaces.hall import (
    Containment,
    ElevationMark,
    SectionLine,
    row_elevation,
    section,
    tiers,
)
from ictdesigntools.spaces.rack_views import rack_views
from ictdesigntools.spaces.racks import (
    Device,
    DeviceType,
    PortTemplate,
    Rack,
    RackType,
    check,
    device_type,
    elevation,
    roles,
)
from ictdesigntools.spaces.routes import route

# --- the project -------------------------------------------------------------------------------

PROJECT = Project(
    name="Harborview Colocation · Hall 2 · Suite 2A",
    number="EX-2026-027",
    client="Tenant: Calder Fields AI Lab (fictional)",
    address="100 Example Way, Anytown, USA (fictional)",
    firm="Example Design Group",
    firm_address="ICT design · example only",
    issue="Issued for construction",
    date="2026-12-10",
    drawn="CDG",
    checked="EL",
    approved="EL",
    division="Division 27 · Communications: one DGX H100 SU",
    notice="Example drawing set for a fictional project, generated with ictdesigntools. Not "
    "for construction.",
)
REVISIONS = [
    Revision("A", "2026-11-20", "CDG", "Issued for review"),
    Revision("B", "2026-12-03", "CDG", "Issued for coordination"),
    Revision("0", "2026-12-10", "CDG", "Issued for construction"),
]

# NVIDIA DGX SuperPOD data center design guide, DGX H100 (design guide below) and the DGX
# SuperPOD reference architecture, DGX H100 (RA below); values marked "verify" are from data
# sheets as commonly published and must be checked against the product bought.
NV = "NVIDIA DGX SuperPOD data center design guide, DGX H100"
RA = "NVIDIA DGX SuperPOD reference architecture, DGX H100"
# Corning Optical Communications, H100 Cabling Guide: NVIDIA 800G InfiniBand and Ethernet
# connectivity solutions utilizing structured cabling, AEN185, February 2026 (Corning below).
CORNING = "Corning AEN185"

R = roles()
COMPUTE = R["server"]
NETWORK = R["network"]
PATCHING = R["patching"]
POWER = R["power"]

RACK_48U = RackType(
    "Cabinet, 48U, 800 × 1200 mm", 48, outer_width_mm=800, outer_height_mm=2286,
    outer_depth_mm=1200, mounting_depth_mm=1000, weight_kg=158, max_weight_kg=1500,
    slug="cabinet-48u-800x1200",
    source=f"{NV}: White space infrastructure: EIA-310, at least 48U, 800 × 1200 mm recommended; "
    "empty cabinet about 158 kg",
)  # fmt: skip

DGX_H100 = DeviceType(
    "DGX H100", 8, airflow="front-to-rear", depth_mm=897, weight_kg=130.45, maximum_draw=10200,
    role=COMPUTE, manufacturer="NVIDIA", slug="dgx-h100",
    source=f"{NV}: Planning: 8U, 356 × 482.3 × 897.1 mm, 130.45 kg, 10.2 kW",
    front_ports=(PortTemplate("8p8c", 1, "BMC"),),
)  # fmt: skip
QM9700 = DeviceType(
    "Quantum QM9700 (NDR, 64 ports)", 1, airflow="rear-to-front", depth_mm=660, weight_kg=14.5,
    maximum_draw=1720, role=NETWORK, manufacturer="NVIDIA", part_number="920-9B210-00FN-0M0",
    slug="qm9700", source=f"{RA}: Components; 32 OSFP cages, 64 NDR ports; weight and draw "
    "with optics as commonly published, verify",
)  # fmt: skip
SN4600C = DeviceType(
    "Spectrum SN4600C (64 × 100 GbE)", 2, airflow="rear-to-front", weight_kg=14.5,
    maximum_draw=800, role=NETWORK, manufacturer="NVIDIA", slug="sn4600c",
    source=f"{RA}: Components, in-band management; weight and draw verify",
)  # fmt: skip
SN2201 = DeviceType(
    "Spectrum SN2201 (48 × 1 GbE)", 1, airflow="rear-to-front", weight_kg=7.0, maximum_draw=150,
    role=NETWORK, manufacturer="NVIDIA", slug="sn2201",
    source=f"{RA}: Components, out-of-band management; weight and draw verify",
)  # fmt: skip
UFM = DeviceType(
    "UFM appliance 3.1", 1, airflow="front-to-rear", weight_kg=16, maximum_draw=600,
    role=COMPUTE, manufacturer="NVIDIA", slug="ufm-3-1",
    source=f"{RA}: Components; weight and draw assumed, verify",
)  # fmt: skip
HEAD_NODE = DeviceType(
    "Management server, 2-socket x86", 1, airflow="front-to-rear", weight_kg=20,
    maximum_draw=900, role=COMPUTE, slug="head-node",
    source=f"{RA}: Components (24+ cores, 384 GB, 7.68 TB NVMe); size and draw assumed",
)  # fmt: skip
STORAGE = DeviceType(
    "Storage node, 2U NVMe (by tenant)", 2, airflow="front-to-rear", weight_kg=30,
    maximum_draw=1600, role=COMPUTE, slug="storage-2u",
    source="Assumed: the RA leaves storage to the design",
)  # fmt: skip
EDGE8_04U = DeviceType(
    "EDGE8 HD housing, 4U, 72 panels", 4, is_full_depth=False, role=PATCHING,
    manufacturer="Corning", part_number="EDGE8-04U", slug="edge8-04u",
    source=f"{CORNING}, Annex 1, Table 11: 4U, 72 modules or panels, 2,304 MTP fibers",
    front_ports=(PortTemplate("mpo", 160, "MTP {n}", positions=8),),
)  # fmt: skip
EDGE8_01U = DeviceType(
    "EDGE8 HD housing, 1U, 18 panels", 1, is_full_depth=False, role=PATCHING,
    manufacturer="Corning", part_number="EDGE8-01U-SP", slug="edge8-01u-sp",
    source=f"{CORNING}, Annex 1, Table 11: 1U, 18 modules or panels, 144 LC fibers",
    front_ports=(PortTemplate("lc", 12, "LC {n}"),),
)  # fmt: skip
COPPER_PANEL = device_type("patch-panel-24-1u")
CABLE_MANAGER = device_type("cable-manager-1u")
RPDU_V = DeviceType(
    "Rack PDU, 0U, 415 V 3Φ 32 A", 0, is_full_depth=False, weight_kg=9, role=POWER,
    slug="rpdu-0u-32a", source=f"{NV}: Electrical: three rPDUs, two 0U vertical at the rear",
)  # fmt: skip
RPDU_H = DeviceType(
    "Rack PDU, 1U horizontal, 415 V 3Φ 32 A", 1, is_full_depth=False, weight_kg=7, role=POWER,
    slug="rpdu-1u-32a", source=f"{NV}: Electrical: the third rPDU horizontal, near the top",
)  # fmt: skip

DGX_POSITIONS = (3, 11, 22, 30)  # from RU 3, two low, a 3U gap, two above (design guide)


def compute_rack(n: int, dgx: int = 4) -> Rack:
    devs = [Device(DGX_H100, u, name=f"DGX-{(n - 1) * 4 + i + 1:02d}")
            for i, u in enumerate(DGX_POSITIONS[:dgx])]  # fmt: skip
    devs += [
        Device(COPPER_PANEL, 44, face="rear", name=f"CP-CR{n:02d}"),
        Device(RPDU_H, 42, face="rear", name=f"rPDU-CR{n:02d}-C"),
        Device(RPDU_V, None, face="rear", name=f"rPDU-CR{n:02d}-A"),
        Device(RPDU_V, None, face="rear", name=f"rPDU-CR{n:02d}-B"),
    ]  # fmt: skip
    return Rack(RACK_48U, devs, name=f"CR-{n:02d}", power_budget_w=2 * 21800)


def network_rack(n: int) -> Rack:
    """NR-01 holds rails 1 to 4 and spines 1 and 2; NR-02 rails 5 to 8 and spines 3 and 4.
    FE-1 takes the leaf-spine trunks that cross to the other network rack (EDGE8-CP32-V3
    panels), FE-2 the OS2 backbone from the colocation MDA (LC modules)."""
    first = 1 if n == 1 else 5
    s = 1 if n == 1 else 3
    devs = [
        Device(EDGE8_04U, 45, name=f"FE-NR{n:02d}-1"),
        Device(EDGE8_01U, 44, name=f"FE-NR{n:02d}-2"),
        Device(CABLE_MANAGER, 36),
        *(Device(QM9700, 35 - i, face="rear", name=f"LEAF-{first + i}") for i in range(4)),
        Device(CABLE_MANAGER, 31),
        Device(QM9700, 30, face="rear", name=f"SPINE-{s}"),
        Device(QM9700, 29, face="rear", name=f"SPINE-{s + 1}"),
        Device(CABLE_MANAGER, 28),
        Device(QM9700, 27, face="rear", name=f"STOR-LEAF-{n}"),
        Device(SN4600C, 24, face="rear", name=f"INBAND-{n}"),
        Device(SN2201, 23, face="rear", name=f"OOB-{n}"),
        Device(COPPER_PANEL, 22, face="rear", name=f"CP-NR{n:02d}"),
        Device(RPDU_V, None, face="rear", name=f"rPDU-NR{n:02d}-A"),
        Device(RPDU_V, None, face="rear", name=f"rPDU-NR{n:02d}-B"),
    ]  # fmt: skip
    return Rack(RACK_48U, devs, name=f"NR-{n:02d}", power_budget_w=21800)


def management_rack() -> Rack:
    devs = [
        Device(COPPER_PANEL, 44, name="CP-MR01"),
        Device(SN2201, 42, face="rear", name="OOB-3"),
        Device(UFM, 38, name="UFM-1"), Device(UFM, 37, name="UFM-2"),
        *(Device(HEAD_NODE, 30 - i, name=f"HEAD-{i + 1}") for i in range(5)),
        Device(RPDU_V, None, face="rear", name="rPDU-MR01-A"),
        Device(RPDU_V, None, face="rear", name="rPDU-MR01-B"),
    ]  # fmt: skip
    return Rack(RACK_48U, devs, name="MR-01", power_budget_w=21800)


def storage_rack() -> Rack:
    devs = [
        Device(COPPER_PANEL, 44, name="CP-SR01"),
        *(Device(STORAGE, 4 + 2 * i, name=f"STOR-{i + 1:02d}") for i in range(8)),
        Device(RPDU_V, None, face="rear", name="rPDU-SR01-A"),
        Device(RPDU_V, None, face="rear", name="rPDU-SR01-B"),
    ]  # fmt: skip
    return Rack(RACK_48U, devs, name="SR-01", power_budget_w=21800)


# --- the building ------------------------------------------------------------------------------

W, H = 42000, 30000  # the building, mm
HALL = (0, 0, 24000, 18000)  # data hall 2, the white space
ROW_X = 6000  # west end of the SU's rows
ROW_A_Y = 6000  # north face of row A
CAGE = (4800, 3600, 7200, 8400)  # the tenant's cage: x, y, w, h


def floor() -> Floor:
    columns = [Keepout(f"Column {c}-{r}", rect(x - 300, y - 300, 600, 600), "column")
               for c, x in ((2, 12000), (3, 24000)) for r, y in (("B", 9000),)]  # fmt: skip
    fan_walls = [Keepout(f"FWU-{i + 1}", rect(24000, 1500 + i * 3000, 1200, 2400), "equipment")
                 for i in range(5)]  # fmt: skip
    gear = [
        Keepout("UPS-A", rect(7000, 19500, 3000, 1000), "electrical"),
        Keepout("UPS-B", rect(10800, 19500, 3000, 1000), "electrical"),
        Keepout("UPS-C", rect(14600, 19500, 3000, 1000), "electrical"),
        Keepout("MSB-2", rect(7000, 28200, 9000, 900), "electrical"),
        Keepout("Batteries A, B, C", rect(19000, 19500, 4000, 6000), "electrical"),
    ]  # fmt: skip
    return Floor(
        "Harborview Colocation, Building 1, level 1",
        rect(0, 0, W, H),
        keepouts=columns + fan_walls + gear,
        structure=Structure(
            12.0,
            source="Assumed slab-on-grade rating, 12 kN/m² (250 lb/ft²): "
            "verify with the structural engineer",
        ),  # fmt: skip
        ceiling_mm=4500,
        grids=(
            Grid("Planning grid", pitch=600),
            Grid("Columns", pitch=12000, pitch_y=9000, kind="columns"),
        ),  # fmt: skip
        code="1H2",
    )


def spaces() -> dict[str, Space]:
    mmr = Space("entrance-room", "Meet-me room (MMR-1)", rect(0, 18000, 6000, 6000),
                min_area_m2=36)  # fmt: skip
    hall = Space("computer-room", "Data hall 2", rect(*HALL))
    mda = Space("mda", "Colocation MDA", rect(0, 1200, 3600, 6000), parent=hall, served_by=mmr)
    cage = Space("eda", "Suite 2A, SU-1 cage", rect(*CAGE), parent=hall, served_by=mda)
    reserve = Space("other", "Reserved for SU-2", rect(13200, 3600, 7200, 8400), parent=hall)
    return {
        "mmr": mmr, "hall": hall, "mda": mda, "cage": cage, "reserve": reserve,
        "elec": Space("electrical-room", "Electrical room (UPS A, B, C)",
                      rect(6000, 18000, 12000, 12000)),
        "batt": Space("electrical-room", "Battery room", rect(18000, 18000, 6000, 12000)),
        "mech": Space("mechanical-room", "Mechanical gallery", rect(24000, 0, 6000, 18000)),
        "noc": Space("other", "Security and NOC", rect(30000, 0, 12000, 9000)),
        "stage": Space("other", "Staging and build room", rect(30000, 9000, 12000, 9000)),
        "tr": Space("telecommunications-room", "Building TR", rect(0, 24000, 6000, 6000),
                    served_by=mmr),
        "dock": Space("other", "Loading dock and receiving", rect(24000, 18000, 18000, 12000)),
    }  # fmt: skip


ROW_A = ("CR-01", "CR-02", "CR-03", "CR-04", "NR-01", "MR-01")
ROW_B = ("CR-05", "CR-06", "CR-07", "CR-08", "NR-02", "SR-01")
FIBER_Z, COPPER_Z, BUSWAY_Z = 2700, 3000, 3400  # undersides above the finished floor, mm


def racks() -> dict[str, Rack]:
    out = {f"CR-{n:02d}": compute_rack(n, 3 if n == 8 else 4) for n in range(1, 9)}
    out |= {"NR-01": network_rack(1), "NR-02": network_rack(2), "MR-01": management_rack(),
            "SR-01": storage_rack()}  # fmt: skip
    return out


def layout() -> Layout:
    sp = spaces()
    lay = Layout(floor(), list(sp.values()), name="Hall 2 · Suite 2A · SU-1")
    rk = racks()
    roles_ = {"CR": RackRole("compute", "Compute", "#6250d6"),
              "NR": RackRole("network", "Network", "#1baf7a"),
              "MR": RackRole("management", "Management", "#2a78d6"),
              "SR": RackRole("storage", "Storage", "#eda100")}  # fmt: skip
    hot = clearance("generic-cold-aisle")
    a_y = ROW_A_Y
    b_y = a_y + 1200 + 1200  # a 1200 mm hot aisle between the rows' rears
    for names, y, facing, slug in ((ROW_A, a_y, "north", "row-a"), (ROW_B, b_y, "south",
                                                                      "row-b")):  # fmt: skip
        x = ROW_X
        for name in names:
            grp = RackGroup(slug, f"Row {slug[-1].upper()}")
            lay.place(rk[name], x, y, facing=facing, group=grp, role=roles_[name[:2]],
                      space=sp["cage"], clearance=hot, tenant="Calder Fields")  # fmt: skip
            x += 800
    mda_rack = Rack(device_type_rack(), [], name="MDA-01")
    lay.place(
        mda_rack,
        1200,
        1800,
        facing="east",
        group=RackGroup("mda", "Colocation MDA"),
        role=RackRole("colo", "Colocation", "#898781"),
        space=sp["mda"],
        status="active",
    )
    lay.place(
        Rack(device_type_rack(), [], name="MDA-02"),
        1200,
        2600,
        facing="east",
        group=RackGroup("mda", "Colocation MDA"),
        role=RackRole("colo", "Colocation", "#898781"),
        space=sp["mda"],
        status="active",
    )
    colo = RackRole("colo", "Colocation", "#898781")
    two_post = device_type_rack("generic-2-post-45u")
    lay.row([Rack(two_post, name=f"MMR-{i:02d}") for i in range(1, 5)], (1200, 20620), "south",
             RackGroup("mmr", "MMR racks"), gap=300, role=colo, space=sp["mmr"],
             status="active", clearance=clearance("tia-569-equipment-room"))  # fmt: skip
    lay.row([Rack(two_post, name="TR-01")], (1200, 26620), "south", RackGroup("tr", "TR racks"),
            role=colo, space=sp["tr"], status="active")  # fmt: skip
    x0, x1 = ROW_X - 600, ROW_X + 6 * 800 + 600
    a_mid, b_mid = a_y + 600, b_y + 600
    lay.pathways += [
        *tiers("Row A", ((x0, a_mid), (x1, a_mid)), ("fiber", FIBER_Z, 600, 100),
               ("copper", COPPER_Z, 300, 100)),
        *tiers("Row B", ((x0, b_mid), (x1, b_mid)), ("fiber", FIBER_Z, 600, 100),
               ("copper", COPPER_Z, 300, 100)),
        Pathway("Cross-aisle runway", ((x1 + 300, a_mid), (x1 + 300, b_mid)), 600, FIBER_Z),
        Pathway("Backbone tray to MDA", ((x0 - 300, a_mid), (x0 - 300, 2200), (1800, 2200)),
                300, FIBER_Z),
        Pathway("Backbone tray to MMR", ((1800, 2200), (1800, 20800), (4400, 20800)), 300,
                FIBER_Z),
        Pathway("TR tray", ((1500, 20800), (1500, 26800)), 300, FIBER_Z),
        *(Pathway(f"Busway {f} row {r}", ((ROW_X, y), (ROW_X + 6 * 800, y)), 200, BUSWAY_Z,
                  service="power", depth_mm=150)
          for r, base in (("A", a_y), ("B", b_y)) for f, y in
          (("A", base + 1650 if r == "A" else base + 1200 - 1650 + 1200),)),
    ]  # fmt: skip
    lay.power_separation_mm = 300
    lay.containment = [Containment("row-a", "row-b", "hot", name="Hot aisle containment, HAC-1")]
    return lay


def device_type_rack(slug: str = "") -> RackType:
    from ictdesigntools.spaces.racks import rack_type

    return rack_type(slug) if slug else RACK_48U


# --- the fabric and its cabling ----------------------------------------------------------------

TOPOLOGY = superpod("dgx-h100", nodes=31)
COUNTS = fabric_counts(TOPOLOGY)
FT_PER_M = 3.28084
LEGS_PER_TRUNK = 16  # links a 144 f trunk carries: 18 legs of 8 f, 2 spare (Corning, 2.6)


def _feet(length_m: float) -> int:
    return math.ceil(length_m * FT_PER_M)


def order_m(length_m: float, kind: str) -> int:
    """The length to order: bundles come 10 to 300 m in 5 m steps (furcation to
    furcation), trunks and jumpers to the meter (Corning, Tables 2 and 3, note a)."""
    if kind.startswith("Bundle"):
        return max(10, 5 * math.ceil(length_m / 5))
    return math.ceil(length_m)


def part(kind: str, length_m: int) -> str:
    """Corning's Americas part number for an OM4 (or OS2) cable, ``xxx`` the length in feet
    (Corning, Tables 2, 3 and 7)."""
    ft = f"{_feet(length_m):03d}"
    return {
        "Bundle 32 × 8 f": f"G-BND32-E9E9Q-PN000-{ft}F",
        "Bundle 16 × 8 f": f"G-BND16-E9E9Q-PN000-{ft}F",
        "Trunk 144 f": f"GE2E2E4QPNDDU{ft}F",
        "Jumper 8 f": f"JE9E908QE8-NB{ft}F",
    }.get(kind, "By Corning, to order")


def trunks(lay: Layout) -> list[dict]:
    """Every fiber cable of the SU between racks, after Corning's H100 Cabling Guide, with its
    route length from ``spaces.routes``:

    - Level A, DGX to leaf, point-to-point (Scenario 1): from each compute rack one 32-leg
      bundled jumper to each network rack, legs 1 to 16 the four DGX H100's rails (1 to 4 to
      NR-01, 5 to 8 to NR-02), 17 to 24 storage and in-band, 25 to 32 spare. From MR-01 and
      SR-01 a 16-leg bundle to each network rack (UFM, head nodes, storage).
    - Level B, leaf to spine: links within a network rack on jumpers; the 128 that cross
      between the network racks structured (Scenario 2), on 144 f trunks of 16 links each
      between EDGE8 housings.
    - The OS2 backbone from the colocation MDA to each network rack."""
    index = {p.rack.name: i for i, p in enumerate(lay.racks)}
    out = []

    def add(a, b, n, kind, level, fibers, legs, use):
        r = route(lay, index[a], index[b], slack_m=3.0)
        length = order_m(r.length_m, kind)
        for k in range(n):
            tag = f"{'B' if kind.startswith('Bundle') else 'T'}-{a.replace('-', '')}-" + (
                b.replace("-", "") + (f"-{k + 1}" if n > 1 else "")
            )
            out.append({"id": tag,
                        "level": level, "kind": kind, "from": a, "to": b, "fibers": fibers,
                        "legs": legs, "use": use, "route_m": math.ceil(r.length_m),
                        "length_m": length, "part": part(kind, length),
                        "route": " > ".join(r.pathways)})  # fmt: skip

    for n in range(1, 9):
        for nr in ("NR-01", "NR-02"):
            add(f"CR-{n:02d}", nr, 1, "Bundle 32 × 8 f", "A", 256, 32,
                "Rails, storage, in-band")  # fmt: skip
    for r_ in ("MR-01", "SR-01"):
        for nr in ("NR-01", "NR-02"):
            add(r_, nr, 1, "Bundle 16 × 8 f", "A", 128, 16,
                "UFM, head nodes" if r_ == "MR-01" else "Storage fabric")  # fmt: skip
    crossing = COUNTS.spine_links // 2
    add("NR-01", "NR-02", crossing // LEGS_PER_TRUNK, "Trunk 144 f", "B", 144, 18,
        "Leaf to spine, crossing")  # fmt: skip
    add("MDA-01", "NR-01", 1, "Trunk OS2 24 f", "—", 24, 3, "Backbone, OS2")
    add("MDA-02", "NR-02", 1, "Trunk OS2 24 f", "—", 24, 3, "Backbone, OS2")
    return out


def jumpers() -> dict[str, int]:
    """The 8 f MTP APC jumpers within a rack, 3 m: the leaf-spine links within each network
    rack, and both ends of every crossing link, transceiver to EDGE8 panel."""
    local = COUNTS.spine_links // 2
    crossing = COUNTS.spine_links - local
    return {"local": local, "crossing": 2 * crossing}


# --- drawings ----------------------------------------------------------------------------------

SEC_A = SectionLine("A", (ROW_X + 1200, 3600), (ROW_X + 1200, 12000), sheet="T-301")
ELEV = [ElevationMark("1", "row-a", "front", "T-201"), ElevationMark("1", "row-b", "front",
                                                                       "T-202")]  # fmt: skip


def overall_plan(lay: Layout) -> Drawing:
    return floor_plan(lay, clearances=False, problems=False, labels="identifier",
                      title="Level 1 · overall plan")  # fmt: skip


def hall_plan(lay: Layout) -> Drawing:
    d = floor_plan(lay, labels="identifier", sections=[SEC_A], elevations=ELEV,
                   title="Hall 2 · Suite 2A · SU-1 enlarged plan")  # fmt: skip
    return d


def pathway_plan(lay: Layout, rts: list) -> Drawing:
    return floor_plan(lay, clearances=False, problems=False, routes=rts, drops=True,
                      title="Telecommunications pathways and cable routes")  # fmt: skip


def dims_plan(lay: Layout) -> Drawing:
    return floor_plan(lay, clearances=False, problems=False, dimensions=True,
                      title="Setting out")  # fmt: skip


def power_single_line(rk: dict[str, Rack]) -> Schematic:
    """Three UPS paths (enhanced N+1: one discrete UPS per path, after the design guide) to a
    remote power panel each, and from each a 415 V 3Φ 32 A circuit to one rack PDU in every
    compute rack."""
    d = Schematic("SU-1 power single line (for coordination)")
    d += Utility("Utility\n13.2 kV").down()
    d += Transformer().length(16).label("TX-1  2500 kVA\n13.2 kV : 415Y/240 V")
    d += Breaker().length(12).label("MB  4000 A")
    d += (ats := TransferSwitch(w_mm=22))
    d += Breaker().left().at(ats.alternate).length(14).label("4000 A")
    d += SLine().length(4)
    d += Generator("GEN-1\n2000 kW, 415 V")
    d += Breaker().down().at(ats.load).length(10).label("MSB-2")
    d += (msb := Panelboard("MSB-2  415Y/240 V  4000 A", taps=3, w_mm=300))
    for i, path in enumerate("ABC"):
        tap = getattr(msb, f"tap{i + 1}")
        d += Breaker().down().at(tap).length(12).label("1200 A")
        d += UPS(f"UPS-{path}\n500 kVA", id=f"ups-{path.lower()}", battery=True)
        d += Breaker().length(12).label("800 A")
        d += (rpp := Panelboard(f"RPP-{path}  415Y/240 V", taps=4, w_mm=92))
        for k in range(4):
            cr = f"CR-{k + 1:02d}" if k < 3 else "CR-04…08"
            tp = getattr(rpp, f"tap{k + 1}")
            d += Breaker().down().at(tp).length(12).label("32 A 3P")
            d += RackPDU(f"{cr} {path}", outlets=3)
            if path == "C":
                d += SLine().length(4)
                d += Cabinet(cr)
    d += SLine().left().at(msb.west).length(6)
    d += Ground()
    return d


def backbone_single_line() -> Schematic:
    d = Schematic("Telecommunications backbone single line")
    d += (ca := Carrier("Carrier A", id="carrier-a")).right()
    d += (cb := Carrier("Carrier B", id="carrier-b").at(ca.sw, 0, 8).anchor("nw"))
    x = ca.east[0] + 30
    d += Link("smf-os2").at(ca.east).tox(x).label("OSP 144f")
    d += (sa := SpliceClosure("SC-1"))
    d += Link("smf-os2").at(cb.east).tox(x).label("OSP 144f")
    d += (sb := SpliceClosure("SC-2"))
    mid = (sa.center[1] + sb.center[1]) / 2
    d += (
        mmr := PatchPanel("MMR-1 FP-01", ports=144, media="fiber")
        .right()
        .at((sa.east[0] + 50, mid))
    )
    d.route(sa.east, mmr.west, "smf-os2", label="OS2 144f")
    d.route(sb.east, mmr.west, "smf-os2")
    d += Link("smf-os2").right().at(mmr.east).length(30).label("OS2 24f, 32 m")
    d += (mda := PatchPanel("MDA-01 FP-01", ports=48, media="fiber"))
    d += Link("smf-os2").length(30).label("OS2 24f, 18 m")
    d += (nr1 := PatchPanel("NR-01 FE-2", ports=24, media="fiber"))
    d += Link("smf-os2").length(16).label("LC cord")
    d += Switch("INBAND-1  uplink", ports=64, uplinks=4)
    d += Link("smf-os2").down().at(mda.south).length(22)
    d += Link("smf-os2").right().length(30).label("OS2 24f, 21 m")
    d += (nr2 := PatchPanel("NR-02 FE-2", ports=24, media="fiber"))
    d += Link("smf-os2").length(16).label("LC cord")
    d += Switch("INBAND-2  uplink", ports=64, uplinks=4)
    d += (
        Room(
            "MMR-1",
            mmr.east[0] - sa.west[0] + 26,
            sb.south[1] - sa.north[1] + 22,
            kind="entrance-room",
        )
        .anchor("nw")
        .at((sa.west[0] - 8, sa.north[1] - 14))
    )
    d += (
        Room("Colocation MDA", 44, 26, kind="mda")
        .anchor("nw")
        .at((mda.west[0] - 8, mda.north[1] - 12))
    )
    d += (
        Room(
            "SU-1 cage",
            nr1.east[0] - nr1.west[0] + 60,
            nr2.south[1] - nr1.north[1] + 26,
            kind="eda",
        )
        .anchor("nw")
        .at((nr1.west[0] - 8, nr1.north[1] - 12))
    )
    d.elements.sort(key=lambda e: not isinstance(e, Room))  # rooms under what they hold
    return d


def bonding_riser() -> Schematic:
    b = Building("Building 1", service="Main switchboard MSB-2", tbc_size="3/0 AWG")
    b.rooms.append(BondedRoom("MMR-1", 1, kind="entrance-room", busbar="PBB", panel=True,
                              steel=True, racks=4, grid=False))  # fmt: skip
    b.rooms.append(BondedRoom("Hall 2", 1, panel=True, steel=True, racks=14, grid=True))
    b.backbones.append(Backbone("TBB-1", ("MMR-1", "Hall 2"), length_m=34))
    d = from_bonding(b)
    d.legend()
    return d


# --- schedules ---------------------------------------------------------------------------------


def rack_rows(lay: Layout) -> list[tuple[str, ...]]:
    rows = []
    for p in lay.racks:
        r = p.rack
        rep = check(r)
        kw = sum(d.device_type.draw_w for d in r.devices) / 1000
        mass = (r.rack_type.weight_kg or 0) + sum(d.device_type.weight_kg or 0 for d in r.devices)
        feeds = "A, B, C (N+1)" if r.name.startswith("CR") else "A, B (2N)"
        if r.name.startswith("MDA"):
            feeds, kw = "By colocation", 0
        rows.append((r.name, lay.identifier(p), p.role.name if p.role else "", r.rack_type.model,
                     f"{rep.u_used:g}U", f"{kw:.1f}", f"{mass:.0f}", feeds))  # fmt: skip
    return rows


def equipment_rows(rk: dict[str, Rack]) -> list[tuple[str, ...]]:
    count: dict[str, list] = {}
    for r in rk.values():
        for d in r.devices:
            dt = d.device_type
            e = count.setdefault(dt.model, [dt, 0, []])
            e[1] += 1
            e[2].append(r.name)
    out = []
    for i, (model, (dt, n, where)) in enumerate(sorted(count.items()), 1):
        racks_ = sorted(set(where))
        loc = ", ".join(racks_) if len(racks_) <= 3 else f"{racks_[0]} … {racks_[-1]}"
        out.append((f"E{i:02d}", model, dt.manufacturer, dt.part_number or "—", str(n), loc,
                    f"{dt.maximum_draw or 0:g}",
                    f"{dt.weight_kg:g}" if dt.weight_kg else "—"))  # fmt: skip
    return out


def materials_rows(tr: list[dict], rk: dict[str, Rack]) -> list[tuple[str, ...]]:
    """The cabling materials, with Corning's part numbers as the basis of design."""
    rows = []
    by: dict[tuple, int] = {}
    for t in tr:
        k = (t["kind"], t["length_m"], t["part"])
        by[k] = by.get(k, 0) + 1
    what = {
        "Bundle 32 × 8 f": ("27 16 19", "Bundled jumper, 32 legs of 8 f, OM4, MTP APC unpinned "
                            "both ends, 2 m legs, Type-B, plenum (Level A)"),
        "Bundle 16 × 8 f": ("27 16 19", "Bundled jumper, 16 legs of 8 f, OM4, MTP APC unpinned "
                            "both ends, 2 m legs, Type-B, plenum (Level A)"),
        "Trunk 144 f": ("27 13 23", "EDGE8 MTP trunk, 144 f, OM4, MTP APC pinned, 840 mm "
                        "legs, Type-B, pulling grip one end, plenum (Level B)"),
        "Trunk OS2 24 f": ("27 13 23", "EDGE8 MTP trunk, 24 f, OS2, MTP APC pinned, Type-B, "
                           "plenum (backbone)"),
    }  # fmt: skip
    for (kind, length, pn), n in sorted(by.items()):
        sec, desc = what[kind]
        rows.append((sec, f"{desc}, {length} m", pn, str(n), "ea"))
    j = jumpers()
    devices = [d.device_type.slug for r in rk.values() for d in r.devices]
    h4, h1 = devices.count(EDGE8_04U.slug), devices.count(EDGE8_01U.slug)
    crossing = COUNTS.spine_links // 2
    trunks_b = crossing // LEGS_PER_TRUNK
    panels = 2 * trunks_b * math.ceil(18 / 4)  # 18 legs a trunk end, 4 ports a panel
    copper = devices.count(COPPER_PANEL.slug)
    nodes = COUNTS.nodes
    rows += [
        ("27 16 19", "EDGE8 jumper, 8 f, OM4, MTP APC unpinned both ends, Type-B, plenum, 3 m",
         part("Jumper 8 f", 3), str(j["local"] + j["crossing"]), "ea"),
        ("27 11 19", "EDGE8 HD housing, 4U, 72 panels (Level B)", "EDGE8-04U", str(h4), "ea"),
        ("27 11 19", "EDGE8 HD housing, 1U, 18 panels (backbone)", "EDGE8-01U-SP", str(h1),
         "ea"),
        ("27 11 19", "EDGE8 32 f MTP adapter panel, 4 ports, OM4", "EDGE8-CP32-V3", str(panels),
         "ea"),
        ("27 11 19", "EDGE8 ULL module, LC duplex to MTP, 8 f, OS2, universal polarity",
         "ECM8-UM08-04-E8G-ULL", "6", "ea"),
        ("27 11 19", "Patch panel, Cat 6A, 24-port, 1U", "—", str(copper), "ea"),
        ("27 16 19", "LC UPC uniboot duplex jumper, OS2, 3 m (backbone)", "787802GD120010F",
         "8", "ea"),
        ("27 16 19", "Cat 6A patch cord, 3 m, OOB and PDU", "—", f"{nodes + 3 * 8 + 16}", "ea"),
        ("27 15 13", "Cat 6A cable, plenum, rack to rack (OOB)", "—", "44", "ea"),
        ("27 05 28", "Fiber runway, 600 mm, with drop-outs and waterfalls", "—", "34", "m"),
        ("27 05 28", "Ladder rack, 300 mm (copper tier)", "—", "14", "m"),
        ("27 05 28", "Cable tray, 300 mm wire basket (backbone)", "—", "30", "m"),
        ("27 05 26", "Rack bonding conductor, 6 AWG, and SBB, per TIA-607", "—", "14", "ea"),
        ("27 05 53", "Labels, TIA-606 class 3: racks, housings, ports, legs, trunks", "—", "1",
         "lot"),
        ("27 08 00", "Tier 1 test of every MTP link, loss and polarity (Type-B)", "—",
         str(COUNTS.node_links + COUNTS.spine_links), "links"),
        ("By owner", "800G-2xSR4 twin-port OSFP, flat top, DGX side", "MMA4Z00-NS-FLT",
         str(COUNTS.node_modules), "ea"),
        ("By owner", "800G-2xSR4 twin-port OSFP, finned, switch and UFM side", "MMA4Z00-NS",
         str(COUNTS.modules - COUNTS.node_modules), "ea"),
    ]  # fmt: skip
    return rows


# --- the set -----------------------------------------------------------------------------------

GENERAL_NOTES = [
    "This is an example drawing set for a fictional project, generated from a model with "
    "ictdesigntools. It shows how a Division 27 set for one DGX H100 SU comes together; it is "
    "not a design to build from.",
    "Dimensions are in millimeters and levels in millimeters above finished floor (AFF) "
    "unless noted. Do not scale from the drawings: dimensions govern.",
    "Work to CSI MasterFormat Division 27 sections 27 05 00, 27 05 26, 27 05 28, 27 05 53, "
    "27 08 00, 27 11 00, 27 13 23, 27 15 13 and 27 16 19, and the codes the authority having "
    "jurisdiction adopts.",
    "Design references: ANSI/BICSI 002 (data center design), ANSI/TIA-942 (data center "
    "infrastructure), TIA-568.3 (optical fiber cabling), TIA-569 (pathways and spaces), TIA-606 "
    "(administration, class 3) and TIA-607 (bonding and grounding).",
    "The SU follows NVIDIA's DGX SuperPOD reference architecture and data center design guide "
    "for DGX H100: 31 DGX H100 (one position given to the UFM), 8 compute leaves and 4 spines, "
    "four systems to an 800 × 1200 mm, 48U rack.",
    "Fiber cabling follows Corning's H100 Cabling Guide (AEN185): Level A, DGX to leaf, "
    "point-to-point on bundled jumpers (Scenario 1); Level B, leaf to spine, structured on "
    "144 f trunks between EDGE8 housings where it crosses between network racks (Scenario 2). "
    "See T-502. Corning part numbers are the basis of design.",
    "Multimode OM4 with 800G-2xSR4 optics: 50 m reach (Corning, Table 8); every route on "
    "T-111 is shorter. MTP APC connectors (green shells) and Type-B polarity throughout: do "
    "not mate APC with UPC.",
    "Fill fiber runways and trays to 50 % at most and support them at 1.5 m (5 ft) and within "
    "300 mm of every joint, per the design guide.",
    "Keep telecommunications pathways 300 mm from busways and power pathways.",
    "Install blanking panels in every unused rack unit and brush grommets at every cable "
    "entry. Racks are fastened to the floor.",
    "Label to TIA-606 class 3. Identifiers on these drawings are the labels.",
    "The colocation provider furnishes the MMR, the MDA and the electrical and mechanical "
    "systems shown on E- and M- coordination sheets; they are shown for coordination only.",
]

ABBREVIATIONS = [
    ("AFF", "Above finished floor"), ("BMC", "Baseboard management controller"),
    ("CR", "Compute rack"), ("DGX", "NVIDIA DGX system"), ("EDA", "Equipment distribution area"),
    ("FE", "Fiber enclosure"), ("FWU", "Fan wall unit"), ("HAC", "Hot aisle containment"),
    ("MDA", "Main distribution area"), ("MMR", "Meet-me room (entrance room)"),
    ("MPO", "Multi-fiber push-on connector"), ("MR", "Management rack"), ("NR", "Network rack"),
    ("APC", "Angled physical contact (polish)"), ("MTP", "MPO connector, US Conec's MTP brand"),
    ("OM4", "Laser-optimized multimode fiber"), ("ULL", "Ultra-low loss"),
    ("NDR", "InfiniBand 400 Gb/s"), ("OOB", "Out-of-band management"),
    ("OSFP", "Octal small form-factor pluggable"), ("PBB", "Primary bonding busbar"),
    ("rPDU", "Rack power distribution unit"), ("RPP", "Remote power panel"),
    ("SBB", "Secondary bonding busbar"), ("SR", "Storage rack"), ("SU", "Scalable unit"),
    ("TBB", "Telecommunications bonding backbone"), ("UFM", "Unified Fabric Manager"),
]  # fmt: skip


def legend() -> Legend:
    return Legend("Symbols", [
        (swatch("#6250d6"), "Compute rack, DGX H100"),
        (swatch("#1baf7a"), "Network rack"),
        (swatch("#2a78d6"), "Management rack"),
        (swatch("#eda100"), "Storage rack"),
        (swatch("#898781"), "Colocation rack (by others)"),
        (stroke_sample("#c27c00", 0.5, True), "Overhead fiber runway or tray"),
        (stroke_sample("#a61e4d", 0.5, True), "Overhead busway (by others)"),
        (swatch("#ffffff", "#1c5aa3"), "Aisle containment"),
        (stroke_sample("#b42318", 0.7), "Problem found by the checks"),
    ])  # fmt: skip


def heights(d: Drawing, top_mm: float = 4800, bottom_mm: float = 500) -> tuple:
    """A crop of an elevation or section from ``top_mm`` above the floor to ``bottom_mm``
    below it, its full width: the view without the drawing's own title and scale bar."""
    x0, _, x1, _ = d.bounds()
    return (x0, -top_mm, x1 - x0, top_mm + bottom_mm)


def V(*args, **kw) -> View:
    """A view whose text prints at 1.8 mm at least (annotative)."""
    return View(*args, min_text_mm=1.8, **kw)


def table(title: str, cols: list[tuple[str, float, str]], rows, notes=()) -> Table:
    return Table(title, [Column(h, w * 1.2, a) for h, w, a in cols], list(rows), 2.4, list(notes))


def leg_map(cr: int = 1, nr: int = 1) -> list[tuple[str, ...]]:
    """The legs of the Level A bundle from compute rack ``cr`` to network rack ``nr``: rail r
    of the rack's p-th DGX to leaf r, port 4(cr - 1) + p (Corning, 2.4.1 and Figure 13), so a
    rail's 32 node links fill its leaf's ports 1 to 32."""
    rails = range(1, 5) if nr == 1 else range(5, 9)
    rows = []
    for i, rail in enumerate(rails):
        for p in range(1, 5):
            dgx = f"DGX-{(cr - 1) * 4 + p:02d}"
            rows.append((str(i * 4 + p), dgx, f"Rail {rail} (OSFP port {rail})", f"LEAF-{rail}",
                         str(4 * (cr - 1) + p)))  # fmt: skip
    for k, use in enumerate(("STOR-LEAF", "INBAND")):
        for p in range(1, 5):
            dgx = f"DGX-{(cr - 1) * 4 + p:02d}"
            rows.append((str(17 + k * 4 + p - 1), dgx, "Storage" if k == 0 else "In-band",
                         f"{use}-{nr}", str(4 * (cr - 1) + p)))  # fmt: skip
    rows.append(("25 to 32", "—", "Spare, coiled and capped at the network rack", "—", "—"))
    return rows


def connectivity_sheet(tr: list[dict], x: float, y: float) -> Sheet:
    """T-502: how the fiber is built, after Corning's H100 Cabling Guide."""
    bundles = [t for t in tr if t["kind"].startswith("Bundle 32")]
    trunks_b = [t for t in tr if t["kind"] == "Trunk 144 f"]
    j = jumpers()
    levels = table("Cabling levels (Corning AEN185, 2.4)", [("Level", 12, "start"),
                   ("Link", 34, "start"), ("Scenario", 40, "start"), ("Cabling", 96, "start"),
                   ("Qty", 14, "end")], [
        ("A", "DGX to leaf", "1: point-to-point", "32-leg OM4 bundled jumper, one from each "
         "compute rack to each network rack", str(len(bundles))),
        ("A", "UFM, head nodes, storage", "1: point-to-point", "16-leg OM4 bundled jumper, "
         "MR-01 and SR-01 to each network rack", "4"),
        ("B", "Leaf to spine, same rack", "1: point-to-point", "EDGE8 8 f jumper, 3 m",
         str(j["local"])),
        ("B", "Leaf to spine, crossing", "2: structured", "Jumper, EDGE8-CP32-V3 panel in "
         "EDGE8-04U, 144 f trunk, panel, jumper", f"{len(trunks_b)} trunks"),
        ("C", "Spine to core", "—", "None: one SU has no core", "—"),
    ])  # fmt: skip
    optics = table("Transceivers (Corning AEN185, Table 8, use case A)", [
        ("Position", 40, "start"), ("Optic", 28, "start"), ("NVIDIA part", 34, "start"),
        ("Footprint", 30, "start"), ("Reach", 12, "end"), ("Qty", 12, "end")], [
        ("DGX H100 (Cedar-7)", "800G-2xSR4", "MMA4Z00-NS-FLT", "OSFP, 2 × MTP 8 f", "50 m",
         str(COUNTS.node_modules)),
        ("Leaf, spine, UFM", "800G-2xSR4", "MMA4Z00-NS", "OSFP, 2 × MTP 8 f", "50 m",
         str(COUNTS.modules - COUNTS.node_modules)),
    ], ["Multimode optics have tan pull tabs and aqua fiber; the green MTP shell marks APC. "
        "-FLT is the flat-top version for the DGX's internal cages."])  # fmt: skip
    legs = table("Level A leg map, typical: B-CR01-NR01", [("Leg", 14, "start"),
                 ("From", 18, "start"), ("Port", 46, "start"), ("To", 22, "start"),
                 ("Port", 10, "end")], leg_map(1, 1),
                 ["Other racks: DGX p of CR-n to port 4(n − 1) + p; to NR-02 rails 5 to 8 to "
                  "LEAF-5 to LEAF-8."])  # fmt: skip
    sheet = Sheet("T-502", "Fiber connectivity details (Corning AEN185)", notes=[
        "Leaf ports 1 to 32 face the nodes, 33 to 64 the spines (Corning, Figure 9): leaf k's "
        "ports 33 + 8(s − 1) to 40 + 8(s − 1) go to spine s, port 8(k − 1) + 1 to 8k.",
        f"Each 144 f trunk carries {LEGS_PER_TRUNK} leaf-spine links on 18 legs of 8 f; the "
        "two spare legs land on the panels for moves, adds and changes (Corning, 2.4.2).",
        "Twin-port OSFP in a switch's lower row sit upside down, so their connections read Y "
        "then X: label and map them so (Corning, Figure 10).",
        "Polarity Type-B end to end, pinned trunks to unpinned jumpers and bundles (Corning, "
        "Annex 2). Never mate an APC connector with a UPC one.",
        "Level A is point-to-point because the leaves are in the same rows as the DGX; Level B "
        "is structured where it crosses between the network racks, so SU-2 can join the "
        "spines by adding trunks (Corning, 2.4.2).",
    ], notes_title="Connectivity notes")  # fmt: skip
    sheet.tables = [
        (levels, x, y),
        (optics, x, y + levels.height() + 12),
        (legs, x + levels.width + 16, y),
    ]
    return sheet


def build() -> tuple[SheetSet, Layout, list[dict]]:
    lay = layout()
    rk = {p.rack.name: p.rack for p in lay.racks}
    tr = trunks(lay)
    index = {p.rack.name: i for i, p in enumerate(lay.racks)}
    rts = [route(lay, index[f"CR-{n:02d}"], index[nr], slack_m=3.0)
           for n in (1, 8) for nr in ("NR-01", "NR-02")]  # fmt: skip
    ss = SheetSet(PROJECT, [], "ARCH D", REVISIONS, system="metric", index_number="", order="GTEM")
    area = ss.split(notes=True)[0]
    full = ss.area
    halves = ss.split(cols=2, notes=True)
    sheets = ss.sheets

    # cover and general sheets
    sheets.append(
        Sheet(
            "T-000",
            "Cover sheet",
            notes=[
                f"{COUNTS.nodes} DGX H100 ({COUNTS.nodes * 8} H100 GPUs), "
                f"{COUNTS.leaves} compute leaves "
                f"and {COUNTS.spines} spines: {COUNTS.node_links} node and {COUNTS.spine_links} "
                "leaf-spine NDR links (design guide, Table 18).",
                f"{sum(t['kind'].startswith('Bundle') for t in tr)} bundled jumpers and "
                f"{sum(t['kind'].startswith('Trunk') for t in tr)} trunks (Corning AEN185); "
                f"{COUNTS.modules} twin-port OSFP transceivers; "
                f"{COUNTS.lit_fibers:,} fibers lit in the compute fabric.",
            ],
            notes_title="Project summary",
            views=[
                V(
                    overall_plan(lay),
                    (full[0] + 10, full[1] + 175, 560, 380),
                    "1:100",
                    "Key plan, level 1",
                    "1",
                )
            ],
        )
    )
    abbrev = table("Abbreviations", [("Abbr.", 18, "start"), ("Meaning", 80, "start")],
                   ABBREVIATIONS)  # fmt: skip
    codes = table("Division 27 specification sections", [("Section", 22, "start"),
                  ("Title", 90, "start")], [
        ("27 05 00", "Common work results for communications"),
        ("27 05 26", "Grounding and bonding for communications systems"),
        ("27 05 28", "Pathways for communications systems"),
        ("27 05 53", "Identification for communications systems"),
        ("27 08 00", "Commissioning of communications"),
        ("27 11 16", "Communications racks, frames and enclosures"),
        ("27 11 19", "Communications termination blocks and patch panels"),
        ("27 13 23", "Communications optical fiber backbone cabling"),
        ("27 15 13", "Communications copper horizontal cabling"),
        ("27 16 19", "Communications patch cords, station cords and cross-connect wire"),
    ])  # fmt: skip
    x, y, _, _ = full
    t001 = Sheet(
        "T-001",
        "General notes, design basis, symbols and abbreviations",
        notes=GENERAL_NOTES,
        notes_title="General notes",
        legend=legend(),
    )
    t001.tables = [(abbrev, x, y), (codes, x + abbrev.width + 12, y)]
    sheets.append(t001)
    nodes = COUNTS.nodes
    it_kw = sum(d.device_type.draw_w for r in rk.values() for d in r.devices) / 1000
    basis = table("Design basis", [("Item", 70, "start"), ("Value", 50, "start"),
                                   ("Source", 110, "start")], [
        ("Scalable units", "1 (SU-1); SU-2 space reserved", "Owner's program"),
        ("DGX H100 systems", f"{nodes} (32 less one for UFM)", f"{NV}, Table 18"),
        ("Compute racks", "8 at 4 systems (CR-08 at 3)", f"{NV}, Table 2"),
        ("Peak power per compute rack", "40.8 kW", f"{NV}, Table 2"),
        ("Rack size", "800 × 1200 mm, 48U", f"{NV}, white space"),
        ("Compute fabric", f"{COUNTS.leaves} leaves, {COUNTS.spines} spines, NDR 400G",
         f"{NV}, Table 18"),
        ("Node and leaf-spine links", f"{COUNTS.node_links} and {COUNTS.spine_links}",
         f"{NV}, Table 18"),
        ("Rack power, compute", "3 rPDUs, 415 V 3Φ 32 A, N+1", f"{NV}, Table 7"),
        ("IT load, SU-1 (nameplate)", f"{it_kw:.0f} kW", "This set, T-611"),
        ("Airflow", f"{it_kw * 4.445:,.0f} m³/min (157 cfm/kW)", f"{NV}, planning"),
        ("Supply air", "18 to 27 °C (ASHRAE recommended)", f"{NV}, planning"),
        ("Maximum InfiniBand channel", "50 m", f"{NV}, white space"),
        ("Fiber and optics", "OM4, 800G-2xSR4, MTP APC, Type-B", f"{CORNING}, Table 8"),
        ("Level A, DGX to leaf", "Point-to-point, bundled jumpers", f"{CORNING}, 2.4.1"),
        ("Level B, leaf to spine", "Structured, 144 f trunks", f"{CORNING}, 2.4.2"),
        ("Tray fill", "50 % at most", f"{NV}, networking"),
    ])  # fmt: skip
    t001.tables.append((basis, x + abbrev.width + 12, y + codes.height() + 12))

    # plans
    sheets.append(Sheet("T-101", "Overall plan, level 1", [
        V(overall_plan(lay), area, "1:100", "Overall plan, level 1", "1")], notes=[
        "Support spaces are laid out after BICSI 002: meet-me room, colocation MDA, electrical, "
        "battery and mechanical rooms, staging, storage and NOC, loading dock.",
        "The SU-2 area is reserved for expansion within 50 m channel reach of NR-01 and NR-02.",
        "See T-102 for the SU-1 cage enlarged.",
    ], legend=legend()))  # fmt: skip
    hp = hall_plan(lay)
    sheets.append(Sheet("T-102", "Enlarged plan, SU-1 cage", [
        V(hp, area, "1:25", "Enlarged plan, SU-1 cage", "1",
             crop=(0, 600, 13200, 11400))], notes=[
        "Racks are named by their TIA-606 identifier and grid location (1H2.AJ11).",
        "Rows face their cold aisles; the hot aisle between them is contained (HAC-1) to the "
        "rack tops, with doors at both ends.",
        "CR-08 holds three DGX H100: the fourth position goes to the UFM (in MR-01).",
        "Clearances shown are the minimum service clearances of the checks.",
    ], legend=legend()))  # fmt: skip
    sheets.append(Sheet("T-111", "Telecommunications pathways plan", [
        V(pathway_plan(lay, rts), area, "1:25", "Pathways and cable routes", "1",
             crop=(0, 600, 13200, 11400))], notes=[
        f"Fiber runway 600 × 100 mm, underside {FIBER_Z} AFF, over each row; copper ladder 300 mm "
        f"at {COPPER_Z} AFF over it.",
        f"Busways (by others) at {BUSWAY_Z} AFF over the cold aisles, 300 mm from telecom.",
        "Routes shown: CR-01 and CR-08 to NR-01 and NR-02, the longest and shortest; lengths "
        "include 3 m of slack.",
        "One SU fills about 4.6 kg/m of runway with fiber (design guide); support accordingly.",
    ]))  # fmt: skip
    sheets.append(
        Sheet(
            "T-121",
            "Setting-out plan",
            [
                V(
                    dims_plan(lay),
                    area,
                    "1:25",
                    "Setting out",
                    "1",
                    crop=(-1200, -1200, 13200, 14000),
                )
            ],
            notes=[
                "Set out racks from the hall's north and west walls.",
                "Verify the slab level under the racks within 3 mm over 3 m before setting.",
            ],
        )
    )
    sheets.append(Sheet("T-131", "Enlarged plans, typical support spaces", [
        V(overall_plan(lay), halves[0], "1:25", "Meet-me room MMR-1 and building TR", "1",
             crop=(-900, 17700, 7200, 12600)),
        V(overall_plan(lay), halves[1], "1:25", "Colocation MDA", "2",
             crop=(-900, 600, 6000, 7800)),
    ], notes=[
        "MMR-1: two diverse carrier entrances, splice closures on the wall, four 2-post racks "
        "(by the colocation provider).",
        "Colocation MDA: two cabinets with the cross-connects to each tenant cage.",
        "Sizes after BICSI 002 for a facility of this class; verify with the provider.",
    ]))  # fmt: skip

    # elevations, sections and enlarged views
    for i, (row, num) in enumerate((("row-a", "T-201"), ("row-b", "T-202"))):
        name = row[-1].upper()
        front, rear = row_elevation(lay, row, "front"), row_elevation(lay, row, "rear")
        sheets.append(Sheet(num, f"Row {name} elevations", [
            V(front, ss.split(rows=2, notes=True)[0], "1:25", f"Row {name}, front (cold aisle)",
              "1", crop=heights(front)),
            V(rear, ss.split(rows=2, notes=True)[1], "1:25", f"Row {name}, rear (hot aisle)",
              "2", crop=heights(rear)),
        ], notes=["Fiber runway, copper ladder and busways shown at their levels AFF.",
                  "Containment to the rack tops, 2286 AFF.",
                  "See T-401 for each rack type enlarged."] if i == 0 else
           ["See T-201 for notes."]))  # fmt: skip
    sheets.append(Sheet("T-301", "Section through SU-1", [
        V(section(lay, SEC_A), area, "1:25", "Section A", "1")], notes=[
        "Section looks east through CR-02 and CR-06 across the contained hot aisle.",
        "Keep 300 mm clear over the fiber runway for access (TIA-569).",
    ]))  # fmt: skip
    q = ss.split(cols=3, notes=True)
    sheets.append(Sheet("T-401", "Enlarged rack elevations, compute and network", [
        V(elevation(rk["CR-01"]), q[0], "1:10", "Compute rack CR-01 (typical CR-01 to 07)",
             "1"),
        V(elevation(rk["NR-01"]), q[1], "1:10", "Network rack NR-01 (NR-02 mirrors)", "2"),
        V(elevation(rk["MR-01"]), q[2], "1:10", "Management rack MR-01", "3"),
    ], notes=[
        "DGX H100 from RU 3: two low, a 3U gap, two above (design guide).",
        "Compute-fabric switches mount at the rear, ports to the hot aisle; power-to-connector "
        "(P2C) airflow.",
        "Two 0U rPDUs at the rear, the third 1U near the top.",
        "No fiber housing in a compute rack: Level A bundles run straight to the leaves.",
        "FE-1 (EDGE8-04U) terminates the Level B trunks; FE-2 (EDGE8-01U-SP) the backbone.",
        "Blank every unused RU.",
    ]))  # fmt: skip
    sheets.append(Sheet("T-402", "Enlarged rack plan and side views", [
        V(rack_views(rk["CR-01"], clearance("generic-cold-aisle")), area, "fit",
             "Compute rack CR-01: plan, side, front and rear", "1")], notes=[
        "Rack 800 × 1200 mm: 0U rPDUs and cable management in the 100 mm each side.",
        "Two temperature sensors on the front, right side, at RU 4 and RU 42 (design guide).",
    ]))  # fmt: skip

    # details and diagrams
    sheets.append(Sheet("T-501", "Grounding and bonding riser", [
        V(bonding_riser().drawing(), area, "NTS", "Bonding riser", "1")], notes=[
        "Bond each rack with a rack bonding conductor to the hall's SBB; bond the runways and "
        "ladder at every section to the SBB.",
        "Conductor sizes are from TIA-607 as the library models them; verify.",
    ]))  # fmt: skip
    sheets.append(connectivity_sheet(tr, x, y))
    t = group(TOPOLOGY)
    fab = from_topology(t)
    sheets.append(Sheet("T-601", "Compute fabric single line", [
        V(fab.drawing(), area, "NTS", "SU-1 compute fabric, rail optimized", "1")], notes=[
        "Each DGX H100's eight NDR ports go one to each rail's leaf: rails 1 to 4 in NR-01, "
        "5 to 8 in NR-02.",
        "Every leaf has 32 uplinks, eight to each of the four spines.",
        "Counts match the design guide, Table 18 (tests/test_rail.py checks them).",
    ]))  # fmt: skip
    runs = from_fiber_runs(fiber_runs(TOPOLOGY), "SU-1 compute fabric fiber, rack to rack")
    sheets.append(Sheet("T-602", "Fiber runs single line", [
        V(runs.drawing(), area, "NTS", "Compute fabric fiber, rack to rack", "1")], notes=[
        "Lit fibers: 8 per NDR port (SR4) on an MTP APC 8/12; see T-502 for the cables.",
    ]))  # fmt: skip
    sheets.append(Sheet("T-603", "Telecommunications backbone single line", [
        V(backbone_single_line().drawing(), area, "NTS", "Backbone single line", "1")],
        notes=["Carrier fiber enters MMR-1 by two diverse routes.",
               "OS2 backbone from the colocation MDA to each network rack."]))  # fmt: skip
    sheets.append(Sheet("T-604", "Power single line (coordination)", [
        V(power_single_line(rk).drawing(), area, "NTS", "SU-1 power single line", "1")],
        notes=[
            "For coordination: electrical design by the colocation provider's engineer.",
            "Enhanced N+1: three discrete UPS, one per power path; every compute rack takes "
            "one rPDU from each path, each sized for half the rack's peak (design guide).",
            "415 V 3Φ 32 A: 21.8 kW a circuit; two of three carry 40.8 kW.",
        ]))  # fmt: skip

    # schedules
    racks_t = table("Rack schedule", [("Rack", 18, "start"), ("Identifier", 26, "start"),
                    ("Role", 24, "start"), ("Type", 52, "start"), ("Used", 14, "end"),
                    ("Peak kW", 16, "end"), ("Mass kg", 16, "end"), ("Feeds", 28, "start")],
                    rack_rows(lay),
                    ["Peak kW is the nameplate maximum draw of the equipment; mass includes "
                     "the empty cabinet (158 kg)."])  # fmt: skip
    equip_t = table("Equipment schedule", [("Tag", 12, "start"), ("Description", 70, "start"),
                    ("Make", 20, "start"), ("Part no.", 36, "start"), ("Qty", 10, "end"),
                    ("Racks", 40, "start"), ("W each", 14, "end"), ("kg each", 14, "end")],
                    equipment_rows(rk),
                    ["Part numbers from the RA's components table; others by type. Verify every "
                     "value against the data sheet of the product bought."])  # fmt: skip
    sheets.append(
        Sheet(
            "T-611",
            "Rack and equipment schedules",
            tables=[(racks_t, x, y), (equip_t, x + racks_t.width + 12, y)],
        )
    )
    trunk_t = table("Fiber cable schedule", [("Cable", 30, "start"), ("Level", 10, "start"),
                    ("Type", 28, "start"), ("From", 14, "start"), ("To", 14, "start"),
                    ("Route m", 14, "end"), ("Order m", 14, "end"),
                    ("Part no. (Corning)", 50, "start"), ("Use", 40, "start")],
                    [(t["id"], t["level"], t["kind"], t["from"], t["to"], str(t["route_m"]),
                      str(t["length_m"]), t["part"], t["use"]) for t in tr],
                    ["Route lengths from T-111 with 3 m of slack. Bundles are ordered in 5 m "
                     "steps from 10 m, furcation to furcation, with 2 m legs; trunks to the "
                     "meter (Corning AEN185, Tables 2 and 3).",
                     "Part numbers are Corning's Americas (plenum) patterns with xxx the length "
                     "in feet: confirm with Corning before ordering."])  # fmt: skip
    parts = trunk_t.split(full[3])
    sheets.append(Sheet("T-612", "Fiber cable schedule",
                        tables=[(p_, x + i * (trunk_t.width + 10), y)
                                for i, p_ in enumerate(parts)]))  # fmt: skip
    mat_t = table("Materials schedule", [("Section", 20, "start"), ("Description", 150,
                  "start"), ("Part no.", 46, "start"), ("Qty", 14, "end"), ("Unit", 12,
                  "start")], materials_rows(tr, rk),
                  ["Quantities for SU-1. Part numbers: Corning AEN185 and NVIDIA, the basis of "
                   "design; an equal may be submitted. Transceivers are furnished by the owner "
                   "with the switches and systems and installed by the contractor."])  # fmt: skip
    sheets.append(Sheet("T-613", "Cabling materials schedule", tables=[(mat_t, x, y)]))

    # MEP coordination
    fwu_kw = 120.0
    n_fwu = modules(it_kw, fwu_kw, "N+1")
    mech_t = table("Cooling basis (for coordination)", [("Item", 48, "start"),
                   ("Value", 46, "start")], [
        ("IT heat load, SU-1", f"{it_kw:.0f} kW"),
        ("Airflow at 157 cfm/kW", f"{it_kw * 4.445:,.0f} m³/min"),
        ("Fan wall units", f"{n_fwu} × {fwu_kw:g} kW (N+1)"),
        ("Supply air", "18 to 27 °C"),
        ("Hot aisle", "contained, returned to the fan walls"),
        ("Filtration", "MERV 13 at least"),
    ], ["Mechanical design by the colocation provider's engineer."])  # fmt: skip
    elec_t = table("Power basis (for coordination)", [("Item", 48, "start"),
                   ("Value", 46, "start")], [
        ("Compute racks", "3 × 415 V 3Φ 32 A, N+1"),
        ("Network, management, storage", "2 × 415 V 3Φ 32 A, 2N"),
        ("Circuits", f"{8 * 3 + 4 * 2} × 32 A 3P"),
        ("UPS", "3 × 500 kVA, one per path"),
        ("IT load, nameplate", f"{it_kw:.0f} kW"),
    ], ["Electrical design by the colocation provider's engineer."])  # fmt: skip
    sheets.append(Sheet("M-101", "Mechanical coordination plan", [
        V(overall_plan(lay), area, "1:50", "Cooling and containment, Hall 2", "1",
          crop=(-600, -600, 31200, 19200))],
        tables=[(mech_t, ss.notes_box()[0], y)]))  # fmt: skip
    sheets.append(Sheet("E-101", "Electrical coordination plan", [
        V(overall_plan(lay), area, "1:50", "Power distribution, electrical rooms", "1",
          crop=(-600, 10200, 25200, 20400))],
        tables=[(elec_t, ss.notes_box()[0], y)]))  # fmt: skip
    return ss, lay, tr


POST_SHEETS = ("T-000", "T-102", "T-401", "T-502", "T-604", "T-613")


def drawings() -> dict[str, Drawing]:
    """The sheets the blog post shows, by file name."""
    ss, _, _ = build()
    pages = {p.title.split(" ", 1)[0]: p for p in ss.pages()}
    return {f"h100-su-{n.lower()}.svg": pages[n] for n in POST_SHEETS}


def pdf() -> bytes:
    """The whole set as one PDF. Needs ``ictdesigntools[pdf]``."""
    ss, _, _ = build()
    return ss.pdf()


# A face with Helvetica's widths, which the sheets' text is fitted to, for the PNGs.
_LIBERATION = Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf")
FONT = str(_LIBERATION) if _LIBERATION.exists() else None


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    ss, lay, tr = build()
    pages = ss.pages()
    text = ["# Layout checks"]
    text += [f"{'warning' if p.warning else 'problem'} ({p.kind}): {p.message}"
             for p in lay.check()]  # fmt: skip
    text += ["", "# Sheet checks"] + [f"{p.sheet} ({p.kind}): {p.message}"
                                      for p in ss.check(pages)]  # fmt: skip
    (out / "checks.txt").write_text("\n".join(text) + "\n")
    print("\n".join(text))
    with (out / "schedules.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(tr[0]))
        w.writeheader()
        w.writerows(tr)
    try:
        from ictdesigntools.draw.png import png_files

        for p, png in zip(pages, png_files(pages, width_px=3000, font=FONT), strict=True):
            (out / f"{p.title.split(' ', 1)[0].lower()}.png").write_bytes(png)
    except ImportError:
        pass
    with contextlib.suppress(ImportError):  # PDF output needs ictdesigntools[pdf]
        (out / "h100-su-division-27.pdf").write_bytes(ss.pdf(pages))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "h100-su"))
