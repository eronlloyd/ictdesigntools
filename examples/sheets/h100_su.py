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
most and trays at 50 % fill. The structured cabling follows the structured (not
point-to-point) approach of Corning's AI cabling guide for DGX H100: MPO trunks from a fiber
enclosure at the top of each compute rack to enclosures in the SU's two network racks, MPO
jumpers to the twin-port OSFP transceivers. Everything else (the building, the colocation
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
FIBER_HOUSING = DeviceType(
    "Fiber enclosure, 4U, 288 f MPO", 4, is_full_depth=False, weight_kg=14,
    role=PATCHING, slug="fiber-enclosure-mpo-4u",
    source="Generic high-density MPO enclosure: 24 MPO-12 adapter panels, 6 per panel; "
    "basis of design after Corning's AI cabling guide (structured cabling)",
    front_ports=(PortTemplate("mpo", 48, "MPO {n}", positions=12),),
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
        Device(FIBER_HOUSING, 45, face="rear", name=f"FE-CR{n:02d}"),
        Device(COPPER_PANEL, 44, face="rear", name=f"CP-CR{n:02d}"),
        Device(RPDU_H, 42, face="rear", name=f"rPDU-CR{n:02d}-C"),
        Device(RPDU_V, None, face="rear", name=f"rPDU-CR{n:02d}-A"),
        Device(RPDU_V, None, face="rear", name=f"rPDU-CR{n:02d}-B"),
    ]  # fmt: skip
    return Rack(RACK_48U, devs, name=f"CR-{n:02d}", power_budget_w=2 * 21800)


def network_rack(n: int) -> Rack:
    """NR-01 holds rails 1 to 4 and spines 1 and 2; NR-02 rails 5 to 8 and spines 3 and 4."""
    first = 1 if n == 1 else 5
    s = 1 if n == 1 else 3
    devs = [
        Device(FIBER_HOUSING, 45, name=f"FE-NR{n:02d}-1"),
        Device(FIBER_HOUSING, 41, name=f"FE-NR{n:02d}-2"),
        Device(FIBER_HOUSING, 37, name=f"FE-NR{n:02d}-3"),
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
        Device(FIBER_HOUSING, 45, name="FE-MR01"),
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
        Device(FIBER_HOUSING, 45, name="FE-SR01"),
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
MPO_PER_TRUNK = 8  # 96 fibers: eight MPO-12, 8 fibers lit in each


def trunks(lay: Layout) -> list[dict]:
    """Every MPO trunk of the SU, with its route length from ``spaces.routes``: from each
    compute rack, three to each network rack (16 compute, 4 storage and 4 in-band MPO-12 to
    each, 24 in all = three 96 f trunks), and between the network racks the leaf-spine links
    that cross (128 MPO-12, eleven 144 f trunks), and from MR-01 and SR-01."""
    index = {p.rack.name: i for i, p in enumerate(lay.racks)}
    out = []

    def add(a: str, b: str, n: int, fibers: int, mpo: int, use: str):
        r = route(lay, index[a], index[b], slack_m=3.0)
        length = math.ceil(r.length_m)
        for k in range(n):
            out.append({"id": f"T-{a[-5:]}-{b[-5:]}-{k + 1}", "from": a, "to": b,
                        "fibers": fibers, "mpo": mpo, "use": use, "length_m": length,
                        "route": " > ".join(r.pathways)})  # fmt: skip

    for n in range(1, 9):
        for nr in ("NR-01", "NR-02"):
            add(f"CR-{n:02d}", nr, 3, 96, 8, "Compute, storage, in-band")
    add("NR-01", "NR-02", 11, 144, 12, "Leaf to spine (crossing)")
    for nr in ("NR-01", "NR-02"):
        add("MR-01", nr, 1, 96, 8, "UFM, head nodes")
        add("SR-01", nr, 1, 96, 8, "Storage fabric")
    add("MDA-01", "NR-01", 1, 24, 2, "Backbone, OS2")
    add("MDA-02", "NR-02", 1, 24, 2, "Backbone, OS2")
    return out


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
    d += (nr1 := PatchPanel("NR-01 FE-1", ports=24, media="fiber"))
    d += Link("smf-os2").length(16).label("LC cord")
    d += Switch("INBAND-1  uplink", ports=64, uplinks=4)
    d += Link("smf-os2").down().at(mda.south).length(22)
    d += Link("smf-os2").right().length(30).label("OS2 24f, 21 m")
    d += (nr2 := PatchPanel("NR-02 FE-1", ports=24, media="fiber"))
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
                    f"{dt.maximum_draw or 0:g}", f"{dt.weight_kg or 0:g}"))  # fmt: skip
    return out


def materials_rows(tr: list[dict], rk: dict[str, Rack]) -> list[tuple[str, ...]]:
    by: dict[tuple, int] = {}
    for t in tr:
        k = (t["fibers"], t["mpo"], t["use"].startswith("Backbone"))
        by[k] = by.get(k, 0) + 1
    rows = []
    for (fibers, mpo, osp), n in sorted(by.items()):
        if osp:
            rows.append(("27 13 23", f"Trunk, OS2 {fibers} f, MPO-12 APC both ends, plenum",
                         str(n), "ea"))  # fmt: skip
        else:
            rows.append(("27 13 23", f"Trunk, OM4 {fibers} f ({mpo} × MPO-12 APC), pinned to "
                         "unpinned, Method B, plenum", str(n), "ea"))  # fmt: skip
    nodes, links = COUNTS.nodes, COUNTS.node_links + COUNTS.spine_links
    mpo_ports = links * 2  # a jumper at each end of every link
    devices = [d.device_type.slug for r in rk.values() for d in r.devices]
    enclosures, panels = devices.count(FIBER_HOUSING.slug), devices.count(COPPER_PANEL.slug)
    rows += [
        ("27 11 19", "Fiber enclosure, 4U, 288 f, MPO-12 adapter panels", str(enclosures), "ea"),
        ("27 11 19", "Patch panel, Cat 6A, 24-port, 1U", str(panels), "ea"),
        ("27 16 19", "MPO-12 APC jumper, OM4, 3 m, transceiver to enclosure (two a link)",
         f"{mpo_ports}",
         "ea"),
        ("27 16 19", "Cat 6A patch cord, 3 m, OOB and PDU", f"{nodes + 3 * 8 + 16}", "ea"),
        ("27 15 13", "Cat 6A cable, plenum, rack to rack (OOB)", "44", "ea"),
        ("27 05 28", "Fiber runway, 600 mm, with drop-outs and waterfalls", "34", "m"),
        ("27 05 28", "Ladder rack, 300 mm (copper tier)", "14", "m"),
        ("27 05 28", "Cable tray, 300 mm wire basket (backbone)", "30", "m"),
        ("27 05 26", "Rack bonding conductor, 6 AWG, and SBB, per TIA-607", "14", "ea"),
        ("27 05 53", "Labels, TIA-606 class 3: racks, enclosures, ports, trunks", "1", "lot"),
        ("27 08 00", "Tier 1 testing of every MPO channel, loss and polarity", f"{len(tr)}",
         "trunks"),
        ("By owner", f"OSFP 2 × 400G NDR SR4 transceivers, switch side ({COUNTS.modules - 124})",
         f"{COUNTS.modules - 124}", "ea"),
        ("By owner", "OSFP 2 × 400G NDR SR4 transceivers, DGX side (flat top)", "124", "ea"),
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
    "Structured cabling: MPO trunks from each rack's enclosure to the network racks, as "
    "Corning's AI cabling guide for DGX H100 describes, in place of point-to-point cables.",
    "InfiniBand channels are 50 m at most end to end; every route on T-121 is shorter.",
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
                f"{len(tr)} MPO trunks; {COUNTS.modules} twin-port OSFP transceivers; "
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
        "Lit fibers: 8 per NDR port (SR4); strands: 12 per MPO-12.",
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
    trunk_t = table("Fiber trunk schedule", [("Trunk", 34, "start"), ("From", 16, "start"),
                    ("To", 16, "start"), ("Fibers", 14, "end"), ("MPO", 10, "end"),
                    ("Length m", 16, "end"), ("Use", 44, "start")],
                    [(t["id"], t["from"], t["to"], str(t["fibers"]), str(t["mpo"]),
                      str(t["length_m"]), t["use"]) for t in tr],
                    ["Lengths from the routes of T-111 with 3 m of slack, rounded up to the "
                     "meter; order to the next stock length."])  # fmt: skip
    parts = trunk_t.split(full[3])
    sheets.append(Sheet("T-612", "Fiber trunk schedule",
                        tables=[(p_, x + i * (trunk_t.width + 10), y)
                                for i, p_ in enumerate(parts)]))  # fmt: skip
    mat_t = table("Materials schedule", [("Section", 20, "start"), ("Description", 120,
                  "start"), ("Qty", 16, "end"), ("Unit", 14, "start")], materials_rows(tr, rk),
                  ["Quantities for SU-1. Transceivers are furnished by the owner with the "
                   "switches and systems and installed by the contractor."])  # fmt: skip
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


POST_SHEETS = ("T-000", "T-102", "T-111", "T-401", "T-604", "T-612")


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
        from ictdesigntools.draw.png import png_file

        for p in pages:
            name = p.title.split(" ", 1)[0].lower()
            (out / f"{name}.png").write_bytes(png_file(p, width_px=3000, font=FONT))
    except ImportError:
        pass
    with contextlib.suppress(ImportError):  # PDF output needs ictdesigntools[pdf]
        (out / "h100-su-division-27.pdf").write_bytes(ss.pdf(pages))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "h100-su"))
