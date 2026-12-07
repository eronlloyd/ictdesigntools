"""A layout as NetBox objects, and back.

``to_netbox(layout, site)`` returns plain data, ready for JSON, in the shape of NetBox's REST
API. Objects refer to each other by slug or name, as a bulk import does. The lists are, in
the order they are created:

* ``locations``: the floor, and each space nested in it (or in its parent space), with its
  outline and kind in custom fields ``outline_mm`` and ``space_kind``;
* ``rack_roles`` and ``rack_groups``;
* ``rack_types``: each rack type used, with its NetBox fields;
* ``racks``: name, site, location, group, role, status, tenant, facility ID, tags and rack
  type. Their place on the plan is kept in custom fields ``plan_x_mm``, ``plan_y_mm``,
  ``facing`` and ``grid_location``;
* ``devices``: each device in a rack, with its device type, role, position and face.

``from_netbox(data, floor)`` rebuilds a ``Layout`` on ``floor`` from that data, finding rack
and device types by slug in the library's data (or in ``rack_types`` and ``device_types``
passed in). A round trip keeps every rack where it was.

This module only shapes data; it does not talk to a NetBox server. Send the lists with
pynetbox or the REST API, in order.

>>> from ictdesigntools.spaces.floor import Floor, Grid, Layout, RackGroup, rect
>>> from ictdesigntools.spaces.racks import Rack, rack_type
>>> lay = Layout(Floor("Data hall 1", rect(0, 0, 6000, 6000), grids=(Grid(),), code="1DC"))
>>> _ = lay.row([Rack(rack_type("generic-cabinet-42u-600x1070"))], (1200, 1330), "south",
...             RackGroup("row-a", "Row A"))
>>> data = to_netbox(lay, "hq")
>>> rack = data["racks"][0]
>>> rack["name"], rack["group"], rack["custom_fields"]["grid_location"]
('1DC.AC04', 'row-a', 'AC04')
>>> back = from_netbox(data, lay.floor)
>>> (back.racks[0].x, back.racks[0].y, back.racks[0].facing)
(1200.0, 1330.0, 'south')
"""

from typing import Any

from .floor import Floor, Layout, PlacedRack, RackGroup, RackRole, Space
from .racks import Device, DeviceType, Rack, RackType, device_types, rack_types


def slugify(text: str) -> str:
    """A NetBox slug: lower case letters, digits and hyphens."""
    out = "".join(c if c.isalnum() else "-" for c in text.lower())
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-") or "x"


def _rack_type(rt: RackType) -> dict[str, Any]:
    out = {"model": rt.model, "slug": rt.slug or slugify(rt.model),
           "manufacturer": "generic", "form_factor": rt.form_factor, "width": rt.width,
           "u_height": rt.u_height, "starting_unit": rt.starting_unit,
           "desc_units": rt.desc_units}  # fmt: skip
    fields = {"outer_width": rt.outer_width_mm, "outer_height": rt.outer_height_mm,
              "outer_depth": rt.outer_depth_mm, "mounting_depth": rt.mounting_depth_mm,
              "weight": rt.weight_kg, "max_weight": rt.max_weight_kg}  # fmt: skip
    out.update({k: v for k, v in fields.items() if v is not None})
    if any(k.startswith("outer") for k in out):
        out["outer_unit"] = "mm"
    if "weight" in out or "max_weight" in out:
        out["weight_unit"] = "kg"
    return out


def to_netbox(layout: Layout, site: str, status: str | None = None) -> dict[str, list]:
    """The layout as NetBox objects for ``site`` (a slug). ``status`` overrides every rack's
    status (``planned`` for a design not yet built)."""
    fl = layout.floor
    floor_slug = slugify(fl.name)
    locations = [{"name": fl.name, "slug": floor_slug, "site": site,
                  "description": f"{fl.area_m2:g} m²"}]  # fmt: skip

    def location_of(sp: Space) -> str:
        return slugify(f"{fl.name} {sp.name}")

    for sp in layout.spaces:
        parent = location_of(sp.parent) if sp.parent else floor_slug
        cf: dict[str, Any] = {"outline_mm": [list(pt) for pt in sp.outline],
                              "space_kind": sp.kind}  # fmt: skip
        if sp.served_by is not None:
            cf["served_by"] = location_of(sp.served_by)
        locations.append({"name": sp.name, "slug": location_of(sp), "site": site,
                          "parent": parent,
                          "description": f"{sp.abbreviation}, {sp.area_m2:g} m²",
                          "custom_fields": cf})  # fmt: skip
    roles: dict[str, dict] = {}
    groups: dict[str, dict] = {}
    types: dict[str, dict] = {}
    racks, devices = [], []
    for p in layout.racks:
        rt = p.rack.rack_type
        t = _rack_type(rt)
        types.setdefault(t["slug"], t)
        if p.role:
            roles.setdefault(p.role.slug, {"name": p.role.name, "slug": p.role.slug,
                                           "color": p.role.color.lstrip("#")})  # fmt: skip
        if p.group:
            groups.setdefault(p.group.slug, {"name": p.group.name, "slug": p.group.slug,
                                             "site": site,
                                             "description": p.group.color})  # fmt: skip
        name = p.rack.name or layout.identifier(p) or layout.label(p)
        racks.append({
            "name": name, "site": site,
            "location": location_of(p.space) if p.space else floor_slug,
            "group": p.group.slug if p.group else None,
            "role": p.role.slug if p.role else None,
            "status": status or p.status, "tenant": p.tenant or None,
            "facility_id": p.facility_id or None, "tags": list(p.tags),
            "rack_type": t["slug"], "u_height": rt.u_height, "width": rt.width,
            "form_factor": rt.form_factor,
            "custom_fields": {"plan_x_mm": p.x, "plan_y_mm": p.y, "facing": p.facing,
                              "grid_location": layout.location(p)},
        })  # fmt: skip
        for dev in p.rack.devices:
            dt = dev.device_type
            devices.append({
                "name": dev.name or None, "site": site, "rack": name,
                "device_type": dt.slug or slugify(dt.model),
                "role": dt.role.slug if dt.role else "unknown",
                "position": dev.position, "face": dev.face,
                "status": status or p.status,
            })  # fmt: skip
    return {"locations": locations, "rack_roles": list(roles.values()),
            "rack_groups": list(groups.values()), "rack_types": list(types.values()),
            "racks": racks, "devices": devices}  # fmt: skip


def from_netbox(data: dict[str, list], floor: Floor,
                rack_types_: dict[str, RackType] | None = None,
                device_types_: dict[str, DeviceType] | None = None) -> Layout:  # fmt: skip
    """A layout on ``floor`` from ``to_netbox`` data (or the same lists read from NetBox):
    its spaces from the locations under the floor, and its racks placed by their custom
    fields. Racks without them are left out, as they have no place on the plan."""
    rts = {**rack_types(), **(rack_types_ or {})}
    dts = {**device_types(), **(device_types_ or {})}
    floor_slug = slugify(floor.name)
    from .floor import SPACE_KINDS, rect

    abbr = {v[0]: k for k, v in SPACE_KINDS.items()}
    spaces: dict[str, Space] = {}
    locs = [loc for loc in data.get("locations", []) if loc["slug"] != floor_slug]
    by_slug = {loc["slug"]: loc for loc in locs}

    def space(slug: str) -> Space:  # parents and sources first
        if slug not in spaces:
            loc = by_slug[slug]
            cf = loc.get("custom_fields") or {}
            code = (loc.get("description") or "").split(",")[0].strip()
            outline = tuple(tuple(pt) for pt in cf.get("outline_mm") or ()) or rect(0, 0, 0, 0)
            parent = loc.get("parent")
            src = cf.get("served_by")
            # the kind itself, as ER is both an entrance room and an equipment room
            kind = cf.get("space_kind") if cf.get("space_kind") in SPACE_KINDS else None
            spaces[slug] = Space(kind or abbr.get(code, "eda"), loc["name"], outline,
                                 parent=space(parent) if parent in by_slug else None,
                                 served_by=space(src) if src in by_slug else None)  # fmt: skip
        return spaces[slug]

    for loc in locs:
        space(loc["slug"])
    roles = {r["slug"]: RackRole(r["slug"], r["name"], "#" + r.get("color", "898781"))
             for r in data.get("rack_roles", [])}  # fmt: skip
    groups = {g["slug"]: RackGroup(g["slug"], g["name"], g.get("description") or "#898781")
              for g in data.get("rack_groups", [])}  # fmt: skip
    by_rack: dict[str, list[Device]] = {}
    for d in data.get("devices", []):
        if d["device_type"] in dts:
            by_rack.setdefault(d["rack"], []).append(
                Device(dts[d["device_type"]], d["position"], d.get("face") or "front",
                       d.get("name") or ""))  # fmt: skip
    lay = Layout(floor, list(spaces.values()))
    for r in data.get("racks", []):
        cf = r.get("custom_fields") or {}
        if cf.get("plan_x_mm") is None or r["rack_type"] not in rts:
            continue
        rack = Rack(rts[r["rack_type"]], by_rack.get(r["name"], []), name="")
        placed = PlacedRack(
            rack, float(cf["plan_x_mm"]), float(cf["plan_y_mm"]), cf.get("facing", "south"),
            group=groups.get(r.get("group")), role=roles.get(r.get("role")),
            status=r.get("status") or "planned", tenant=r.get("tenant") or "",
            tags=tuple(r.get("tags") or ()), facility_id=r.get("facility_id") or "",
            space=spaces.get(r.get("location")),
        )  # fmt: skip
        # a name of its own, not the one its place gives it, stays with the rack
        if r["name"] not in (lay.identifier(placed), lay.location(placed)):
            placed.rack = Rack(rack.rack_type, rack.devices, name=r["name"])
        lay.racks.append(placed)
    return lay


__all__ = ["from_netbox", "slugify", "to_netbox"]
