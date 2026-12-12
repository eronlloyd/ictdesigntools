"""Serialization: every model reads back unchanged, its data meets its shipped JSON Schema, bad
data is refused naming the field, and NetBox payloads have NetBox's shape."""

import doctest
import importlib.util
import json
from pathlib import Path

import pytest

from ictdesigntools import serialize
from ictdesigntools.cabling.assemblies import (
    NETBOX_CABLE_PROFILES,
    Profile,
    assemblies,
    assembly,
)
from ictdesigntools.cabling.connections import Cable, Termination
from ictdesigntools.cabling.splices import FiberCable, SplicePlan, Splitter
from ictdesigntools.network.topology import Device as Switch
from ictdesigntools.network.topology import NetLink, Topology, Vlan
from ictdesigntools.planning.graphs import Graph
from ictdesigntools.serialize import SerializationError, from_dict, json_schema, to_dict
from ictdesigntools.spaces.racks import (
    Device,
    DeviceType,
    PortTemplate,
    Rack,
    Role,
    device_type,
    device_types,
    rack_type,
    rack_types,
)

ROOT = Path(__file__).resolve().parent.parent


# --- examples of each model -------------------------------------------------------------------


def a_rack() -> Rack:
    custom = DeviceType("Leaf switch", 1, airflow="rear-to-front", weight_kg=9.5,
                        maximum_draw=450, role=Role("leaf", "Leaf", "#2f6fb0"),
                        front_ports=(PortTemplate("qsfp28", 32, "Eth{n}"),))  # fmt: skip
    return Rack(rack_type("generic-cabinet-42u-600x1070"), [
        Device(device_type("fiber-enclosure-1u"), 42, name="PP-A"),
        Device(custom, 40, "rear", "LEAF-1"),
        Device(device_type("server-2u"), None),
        Device(device_type("patch-panel-24-1u"), 20.5),
    ], name="AD02", power_budget_w=8000)  # fmt: skip


def a_splice_plan() -> SplicePlan:
    feeder, drop, split = FiberCable("F1", 48), FiberCable("D1", 12, 6), Splitter("S1", 8)
    plan = SplicePlan([feeder, split], [drop, Splitter("S2", 4, 2)], tray_capacity=12,
                      name="Closure 7")  # fmt: skip
    plan.join(feeder, 1, drop, 1, count=6)
    plan.join(split, split.output(1), drop, 7, count=4, tray=3, kind="mechanical")
    return plan


def a_cable() -> Cable:
    return Cable((Termination("P1", "rear", "MPO 1"),), (Termination("P2", "rear", "MPO 1"),),
                 assembly("mpo12-trunk-om4-15m"), status="planned", label="C-0001")  # fmt: skip


def a_topology() -> Topology:
    t = Topology("Campus", vlans=[Vlan(10, "Staff", "10.0.10.0/24"), Vlan(20)], redundant=True,
                 max_ratios={"access": 10.0})  # fmt: skip
    t.devices += [Switch("CORE-1", "core"), Switch("ACC-1", "access", 48, 1, (10, 20), "IDF-1")]
    t.links += [NetLink("ACC-1", "CORE-1", 10, 2, (10,), "Po1", "smf-os2", "")]
    return t


def a_graph() -> Graph:
    g = Graph("power", directed=True)
    g.add("utility", "source", kw=2000.0)
    g.add("ups:A", "ups", modules=[1, 2])
    g.link("utility", "ups:A", path="A")
    return g


EXAMPLES = {
    "rack": a_rack,
    "rack-type": lambda: rack_type("generic-cabinet-42u-600x1070"),
    "device-type": lambda: device_type("fiber-enclosure-1u"),
    "port-template": lambda: PortTemplate("other", 4, "MMC {n}", 16, "mmc"),
    "splice-plan": a_splice_plan,
    "assembly": lambda: assembly("mpo12-trunk-om4-15m"),
    "cable": a_cable,
    "topology": a_topology,
    "graph": a_graph,
}


# --- a JSON Schema validator for the keywords the schemas use (no dependency) -----------------


def validate(data, schema: dict, root: dict | None = None, path: str = "") -> list[str]:
    root = root or schema
    if "$ref" in schema:
        return validate(data, root["$defs"][schema["$ref"].split("/")[-1]], root, path)
    if "anyOf" in schema:
        if any(not validate(data, s, root, path) for s in schema["anyOf"]):
            return []
        return [f"{path}: matches no option"]
    errors = []
    kinds = {"string": str, "integer": int, "number": (int, float), "boolean": bool,
             "array": list, "object": dict, "null": type(None)}  # fmt: skip
    kind = schema.get("type")
    if kind and (not isinstance(data, kinds[kind])
                 or (kind in ("integer", "number") and isinstance(data, bool))):  # fmt: skip
        return [f"{path}: not {kind}"]
    if "const" in schema and data != schema["const"]:
        errors.append(f"{path}: not {schema['const']!r}")
    if "enum" in schema and data not in schema["enum"]:
        errors.append(f"{path}: {data!r} not in enum")
    if isinstance(data, dict):
        props = schema.get("properties", {})
        errors += [f"{path}.{k}: required" for k in schema.get("required", []) if k not in data]
        for k, v in data.items():
            if k in props:
                errors += validate(v, props[k], root, f"{path}.{k}")
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}.{k}: not allowed")
            elif isinstance(schema.get("additionalProperties"), dict):
                errors += validate(v, schema["additionalProperties"], root, f"{path}.{k}")
    if isinstance(data, list):
        prefix = schema.get("prefixItems", [])
        if not schema.get("minItems", 0) <= len(data) <= schema.get("maxItems", len(data)):
            errors.append(f"{path}: wrong length")
        for i, v in enumerate(data):
            item = prefix[i] if i < len(prefix) else schema.get("items")
            if item is not None:
                errors += validate(v, item, root, f"{path}[{i}]")
    return errors


# --- round trips --------------------------------------------------------------------------------


@pytest.mark.parametrize("name", list(EXAMPLES))
def test_round_trip_through_json(name):
    model = EXAMPLES[name]()
    data = to_dict(model)
    assert data["format"] == f"ictdesigntools.{name}" and data["schema"] == 1
    assert list(data)[:2] == ["format", "schema"]
    back = from_dict(json.loads(json.dumps(data)))
    assert type(back) is type(model)
    assert back == model
    assert to_dict(back) == data
    assert type(model).from_dict(model.to_dict()) == model


@pytest.mark.parametrize("name", list(EXAMPLES))
def test_data_meets_the_shipped_schema(name):
    data = to_dict(EXAMPLES[name]())
    shipped = json.loads(serialize.schema_file(name).read_text(encoding="utf-8"))
    assert shipped == json_schema(name)
    assert validate(json.loads(json.dumps(data)), shipped) == []


@pytest.mark.parametrize("name", list(EXAMPLES))
def test_the_schema_refuses_what_from_dict_refuses(name):
    data = to_dict(EXAMPLES[name]())
    schema = json_schema(name)
    assert validate({**data, "shade": 1}, schema)
    assert validate({**data, "schema": 2}, schema)
    with pytest.raises(SerializationError):
        from_dict({**data, "shade": 1})


def test_every_catalog_rack_device_and_assembly_round_trips():
    for model in [*rack_types().values(), *device_types().values(), *assemblies().values()]:
        data = json.loads(json.dumps(model.to_dict()))
        assert type(model).from_dict(data) == model
        assert validate(data, json_schema(type(model))) == []


def test_defaults_are_left_out():
    data = to_dict(PortTemplate("lc"))
    assert data == {"format": "ictdesigntools.port-template", "schema": 1, "type": "lc"}
    rack = to_dict(a_rack())
    assert "face" not in rack["devices"][0] and rack["devices"][1]["face"] == "rear"
    assert rack["devices"][2]["position"] is None  # a field with no default is always written


def test_splice_plan_tells_cables_from_splitters_by_their_fields():
    plan = from_dict(to_dict(a_splice_plan()))
    assert [type(c).__name__ for c in plan.a] == ["FiberCable", "Splitter"]
    data = to_dict(a_splice_plan())
    data["a"][0] = {"name": "X", "fibers": 12, "outputs": 4}
    with pytest.raises(SerializationError, match=r"^a\[0\]: expected a FiberCable or Splitter"):
        from_dict(data)


def test_header_can_be_left_out_when_the_model_is_named():
    assert (
        Rack.from_dict({"rack_type": {"model": "Frame", "u_height": 45}}).rack_type.u_height == 45
    )
    with pytest.raises(SerializationError, match=r"^format: missing"):
        from_dict({"model": "Frame", "u_height": 45})


# --- errors name the field ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d["devices"][1]["device_type"].update(u_height="1U"),
         r"^devices\[1\]\.device_type\.u_height: expected a number, got '1U'\.$"),
        (lambda d: d["devices"][0].pop("position"),
         r"^devices\[0\]\.position: missing; a Device needs it\.$"),
        (lambda d: d["devices"][0].update(face="top"),
         r"^devices\[0\]\.face: expected one of 'front', 'rear', got 'top'"),
        (lambda d: d["rack_type"].update(width=20),
         r"^rack_type\.width: expected one of 10, 19, 21, 23, got 20"),
        (lambda d: d["devices"][1]["device_type"]["front_ports"][0].update(count=True),
         r"^devices\[1\]\.device_type\.front_ports\[0\]\.count: expected a whole number"),
        (lambda d: d.update(devices={"PP-A": {}}), r"^devices: expected a list, got an object"),
        (lambda d: d["devices"][0].update(shade="red"),
         r"^devices\[0\]: unknown field\(s\) shade for a Device\.$"),
    ],
)  # fmt: skip
def test_errors_name_the_field(change, message):
    data = json.loads(json.dumps(to_dict(a_rack())))
    change(data)
    with pytest.raises(SerializationError, match=message) as exc:
        from_dict(data)
    assert isinstance(exc.value, ValueError)


def test_format_and_schema_are_checked():
    data = to_dict(a_cable())
    with pytest.raises(SerializationError, match=r"^format: expected ictdesigntools\.rack"):
        Rack.from_dict(data)
    with pytest.raises(SerializationError, match=r"^format: unknown model"):
        from_dict({**data, "format": "ictdesigntools.hall"})
    with pytest.raises(SerializationError, match=r"^schema: this cable is in schema 2; .* up to 1"):
        from_dict({**data, "schema": 2})
    with pytest.raises(SerializationError, match=r"^schema: expected a version number"):
        from_dict({**data, "schema": "1"})
    with pytest.raises(TypeError, match="not a serializable model"):
        to_dict(Termination("P1", "rear", "MPO 1"))


def test_older_schemas_are_migrated(monkeypatch):
    monkeypatch.setitem(serialize.MODELS, "port-template",
                        ("ictdesigntools.spaces.racks:PortTemplate", 2))  # fmt: skip

    def rename_kind(d: dict) -> dict:
        return {("type" if k == "kind" else k): v for k, v in d.items()}

    monkeypatch.setitem(serialize.MIGRATIONS, ("port-template", 1), rename_kind)
    old = {"format": "ictdesigntools.port-template", "schema": 1, "kind": "lc", "count": 2}
    assert from_dict(old) == PortTemplate("lc", 2)
    assert to_dict(PortTemplate("lc"))["schema"] == 2


def test_graph_errors_name_the_node_or_edge():
    data = to_dict(a_graph())
    data["edges"][0]["target"] = "ups:B"
    with pytest.raises(SerializationError, match=r"^edges\[0\]\.target: 'ups:B' is not a node"):
        from_dict(data)
    data = to_dict(a_graph())
    del data["nodes"][1]["kind"]
    with pytest.raises(SerializationError, match=r"^nodes\[1\]\.kind: missing"):
        Graph.from_dict(data)


def test_nan_is_refused_when_written():
    rack = Rack(rack_type("generic-cabinet-42u-600x1070"), power_budget_w=float("nan"))
    with pytest.raises(ValueError, match="JSON compliant"):
        serialize.dumps(rack)


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_numbers_are_refused_when_read(token):
    """Python's json reads NaN and Infinity, which JSON does not allow: from text they are
    refused before the model is built, and from data at the field that holds them."""
    text = serialize.dumps(a_rack()).replace('"name": "AD02"', f'"power_budget_w": {token}')
    with pytest.raises(serialize.SerializationError, match=f"^{token} is not a JSON number"):
        serialize.loads(text)
    data = {**to_dict(a_rack()), "power_budget_w": float(token)}
    with pytest.raises(serialize.SerializationError,
                       match=r"^power_budget_w: expected a finite number"):  # fmt: skip
        from_dict(data)


def test_files(tmp_path):
    path = tmp_path / "rack.json"
    serialize.save(a_rack(), path)
    text = path.read_text(encoding="utf-8")
    assert text.endswith("}\n") and text.startswith('{\n  "format": "ictdesigntools.rack"')
    assert serialize.load(path) == a_rack() == serialize.loads(text, Rack)
    assert serialize.model_name(json.loads(text)) == "rack" == serialize.model_name(Rack)


# --- schemas ------------------------------------------------------------------------------------


def test_schemas_use_enums_for_closed_sets():
    s = json_schema("cable")
    assert s["$defs"]["Termination"]["properties"]["side"]["enum"] == ["front", "rear"]
    assert "mmf-om4" in s["$defs"]["Assembly"]["properties"]["type"]["enum"]
    assert s["properties"]["status"]["enum"] == ["connected", "planned", "decommissioning"]
    lanes = json_schema("splice-plan")["properties"]["a"]["items"]["anyOf"]
    assert lanes == [{"$ref": "#/$defs/FiberCable"}, {"$ref": "#/$defs/Splitter"}]


def test_shipped_schemas_are_up_to_date():
    spec = importlib.util.spec_from_file_location("schemas", ROOT / "scripts/schemas.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main(["--check"]) == 0


def test_module_examples():
    results = doctest.testmod(serialize, optionflags=doctest.ELLIPSIS)
    assert results.failed == 0 and results.attempted


# --- NetBox payloads ----------------------------------------------------------------------------


def test_device_type_payload():
    data = device_type("fiber-enclosure-1u").to_netbox()
    assert list(data) == ["manufacturers", "device_types", "rear_port_templates",
                          "front_port_templates"]  # fmt: skip
    dt = data["device_types"][0]
    assert dt["manufacturer"] == data["manufacturers"][0]["slug"]
    assert {"model", "slug", "u_height", "is_full_depth"} <= set(dt)
    rears, fronts = data["rear_port_templates"], data["front_port_templates"]
    assert [r["name"] for r in rears] == ["MPO 1", "MPO 2", "MPO 3", "MPO 4"]
    assert all(r["positions"] == 12 and r["device_type"] == dt["slug"] for r in rears)
    assert len(fronts) == 48 and all(len(f["rear_ports"]) == 1 for f in fronts)
    assert fronts[47]["rear_ports"] == [{"position": 1, "rear_port": "MPO 4",
                                         "rear_port_position": 12}]  # fmt: skip


def test_device_type_payload_without_rear_ports():
    dt = DeviceType("Switch 48", 1, airflow="front-to-rear", weight_kg=7.2,
                    manufacturer="Acme Networks", part_number="SW-48",
                    front_ports=(PortTemplate("8p8c", 2),))  # fmt: skip
    data = dt.to_netbox()
    assert data["manufacturers"] == [{"name": "Acme Networks", "slug": "acme-networks"}]
    assert data["device_types"][0]["weight_unit"] == "kg"
    assert data["device_types"][0]["airflow"] == "front-to-rear"
    assert data["rear_port_templates"] == []
    assert "rear_ports" not in data["front_port_templates"][0]


def test_port_template_payload_names_its_connector():
    rows = PortTemplate("other", 2, "MMC {n}", 16, "mmc").to_netbox("panel")
    assert rows[1] == {"device_type": "panel", "name": "MMC 2", "type": "other",
                       "positions": 16, "description": "connector: mmc"}  # fmt: skip


def test_cable_payload():
    data = a_cable().to_netbox()
    assert data["a_terminations"] == [{"object_type": "dcim.rearport", "device": "P1",
                                       "name": "MPO 1"}]  # fmt: skip
    assert data["status"] == "planned" and data["label"] == "C-0001"
    assert data["profile"] == "single-1c12p" and data["type"] == "mmf-om4"
    plain = Cable((Termination("A", "front", "1"),), (Termination("B", "front", "1"),),
                  type="cat6a", color="#FF0000", length=3, length_unit="ft")  # fmt: skip
    data = plain.to_netbox()
    assert data["color"] == "ff0000" and (data["length"], data["length_unit"]) == (3, "ft")
    assert "profile" not in data


def test_profiles_netbox_does_not_have_are_not_sent():
    assert Profile.parse("breakout-1c12p-12c1p").netbox is None
    assert Profile.parse("single-1c24p").netbox is None
    assert Profile.parse("breakout-1c8p-8c1p").netbox == "breakout-1c8p-8c1p"
    unknown = [a for a in assemblies().values() if a.profile.netbox is None]
    for a in unknown:
        cable = Cable((Termination("A", "rear", "1"),), (Termination("B", "rear", "1"),), a)
        assert "profile" not in cable.to_netbox()
    # every slug in the list is one the library can parse, or a shuffle it does not model
    for slug in NETBOX_CABLE_PROFILES:
        if "shuffle" not in slug:
            assert Profile.parse(slug).slug == slug


def test_literal_fields_take_only_their_values():
    """A field typed with a Literal takes one of its values, of the same type: 19 but not 19.0
    or True for a rail width, and its schema lists them as an enum."""
    from ictdesigntools.serialize import json_schema
    from ictdesigntools.spaces.racks import FACES, RackType

    data = to_dict(a_rack())
    for bad in (19.0, True, "19"):
        with pytest.raises(SerializationError, match=r"^rack_type\.width: expected one of"):
            from_dict({**data, "rack_type": {**data["rack_type"], "width": bad}})
    assert from_dict(data).rack_type.width == 19
    assert FACES == ("front", "rear") and isinstance(a_rack().rack_type, RackType)
    face = json_schema("rack")["$defs"]["Device"]["properties"]["face"]
    assert face == {"type": "string", "enum": ["front", "rear"]}
    splice = json_schema("splice-plan")["$defs"]["Splice"]["properties"]["kind"]
    assert splice == {"type": "string", "enum": ["fusion", "mechanical"]}
