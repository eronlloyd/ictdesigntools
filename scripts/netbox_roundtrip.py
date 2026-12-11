"""Load GPU cluster builds into a live NetBox and read them back.

    NETBOX_URL=http://localhost:8000 NETBOX_TOKEN=... \\
        python scripts/netbox_roundtrip.py [slug ...] [--sus N]

For each generation of ``data/superpods.toml`` (all of them by default), builds it with
``network.netbox.superpod_build``, creates every object through NetBox's REST API on a site of
its own (device types and the rest are shared, and made only once), then reads the site back
and compares devices by type, interfaces, transceiver modules by type, cables by fabric and
type, and every cable's two ends with ``network.netbox.counts``. Exits 1 on any difference.
Uses the standard library only.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import Counter

from ictdesigntools.network.netbox import counts, superpod_build, to_netbox
from ictdesigntools.network.rail import superpods

URL = os.environ.get("NETBOX_URL", "http://localhost:8000").rstrip("/")
TOKEN = os.environ.get("NETBOX_TOKEN", "")


def call(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    scheme = "Bearer" if TOKEN.startswith("nbt_") else "Token"
    req = urllib.request.Request(f"{URL}/api/{path}", data=data, method=method, headers={
        "Authorization": f"{scheme} {TOKEN}", "Content-Type": "application/json",
        "Accept": "application/json"})  # fmt: skip
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            text = r.read()
            return json.loads(text) if text else None
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{method} {path}: {e.code} {e.read()[:2000]!r}") from None


def every(path: str) -> list[dict]:
    out, offset = [], 0
    sep = "&" if "?" in path else "?"
    while True:
        page = call("GET", f"{path}{sep}limit=1000&offset={offset}")
        out += page["results"]
        offset += 1000
        if offset >= page["count"]:
            return out


def create(path: str, rows: list[dict], chunk: int = 500) -> list[dict]:
    made = []
    for i in range(0, len(rows), chunk):
        made += call("POST", path, rows[i : i + chunk])
    return made


def missing(path: str, rows: list[dict], key: str, query=lambda r: "") -> list[dict]:
    """The rows not yet in NetBox, found by ``key``."""
    have = {r[key] for r in every(path + query(rows))}
    return [r for r in rows if r[key] not in have]


def load(data: dict) -> None:
    makers = missing("dcim/manufacturers/", data["manufacturers"], "slug")
    create("dcim/manufacturers/", makers)
    create("dcim/device-roles/", missing("dcim/device-roles/", data["device_roles"], "slug"))
    new_types = missing("dcim/device-types/", data["device_types"], "slug")
    create("dcim/device-types/", [{**t, "manufacturer": {"slug": t["manufacturer"]}}
                                  for t in new_types])  # fmt: skip
    fresh = {t["slug"] for t in new_types}
    create("dcim/interface-templates/", [{**r, "device_type": {"slug": r["device_type"]}}
                                         for r in data["interface_templates"]
                                         if r["device_type"] in fresh])  # fmt: skip
    create("dcim/module-bay-templates/", [{**r, "device_type": {"slug": r["device_type"]}}
                                          for r in data["module_bay_templates"]
                                          if r["device_type"] in fresh])  # fmt: skip
    have = {m["model"] for m in every("dcim/module-types/")}
    new = [r["model"] for r in data["module_types"] if r["model"] not in have]
    create("dcim/module-types/", [{"manufacturer": {"slug": "generic"}, "model": m} for m in new])
    site = create("dcim/sites/", data["sites"])[0]
    racks = {r["name"]: r["id"] for r in create(
        "dcim/racks/", [{**r, "site": site["id"]} for r in data["racks"]])}  # fmt: skip
    types = {t["slug"]: t["id"] for t in every("dcim/device-types/")}
    roles = {r["slug"]: r["id"] for r in every("dcim/device-roles/")}
    devices = {d["name"]: d["id"] for d in create("dcim/devices/", [
        {"name": d["name"], "device_type": types[d["device_type"]], "role": roles[d["role"]],
         "site": site["id"], **({"rack": racks[d["rack"]]} if "rack" in d else {})}
        for d in data["devices"]])}  # fmt: skip
    bays = {(b["device"]["name"], b["name"]): b["id"]
            for b in every(f"dcim/module-bays/?site_id={site['id']}")}  # fmt: skip
    modtypes = {m["model"]: m["id"] for m in every("dcim/module-types/")}
    create("dcim/modules/", [{"device": devices[m["device"]],
                              "module_bay": bays[(m["device"], m["module_bay"])],
                              "module_type": modtypes[m["module_type"]]}
                             for m in data["modules"]])  # fmt: skip
    ifaces = {(i["device"]["name"], i["name"]): i["id"]
              for i in every(f"dcim/interfaces/?site_id={site['id']}")}  # fmt: skip

    def ends(terms):
        return [{"object_type": t["object_type"], "object_id": ifaces[(t["device"], t["name"])]}
                for t in terms]  # fmt: skip

    create("dcim/cables/", [{**c, "a_terminations": ends(c["a_terminations"]),
                             "b_terminations": ends(c["b_terminations"])}
                            for c in data["cables"]], chunk=250)  # fmt: skip


def read(site: str) -> dict:
    s = call("GET", f"dcim/sites/?slug={site}")["results"][0]["id"]
    devices = every(f"dcim/devices/?site_id={s}")
    modules = every(f"dcim/modules/?site_id={s}")
    cables = every(f"dcim/cables/?site_id={s}")
    n_ifaces = call("GET", f"dcim/interfaces/?site_id={s}&limit=1")["count"]

    def end(terms):
        t = terms[0]["object"]
        return f"{t['device']['name']}:{t['name']}"

    return {
        "devices": dict(Counter(d["device_type"]["slug"] for d in devices)),
        "interfaces": n_ifaces,
        "modules": dict(Counter(m["module_type"]["model"] for m in modules)),
        "cables": dict(Counter(c["label"].split("-")[0] for c in cables)),
        "cable_types": dict(Counter(c.get("type") or "" for c in cables)),
        "ends": {c["label"]: (end(c["a_terminations"]), end(c["b_terminations"]))
                 for c in cables},
    }  # fmt: skip


def main(argv: list[str]) -> int:
    sus = 1
    if "--sus" in argv:
        i = argv.index("--sus")
        sus = int(argv[i + 1])
        argv = argv[:i] + argv[i + 2 :]
    slugs = argv or list(superpods())
    failed = 0
    for slug in slugs:
        t0 = time.time()
        data = to_netbox(superpod_build(slug, sus), site=f"{slug} {sus} SU")
        site = data["sites"][0]["slug"]
        if call("GET", f"dcim/sites/?slug={site}")["count"]:
            print(f"{slug}: site {site} exists; skipped", flush=True)
            continue
        load(data)
        want, got = counts(data), read(site)
        diff = [k for k in want if want[k] != got[k]]
        c = want
        print(
            f"{slug}: {sum(c['devices'].values())} devices, {c['interfaces']} interfaces, "
            f"{sum(c['modules'].values())} modules, {len(c['ends'])} cables in "
            f"{time.time() - t0:.0f} s: {'differs in ' + ', '.join(diff) if diff else 'same'}",
            flush=True,
        )
        for k in diff:
            if k == "ends":
                bad = [x for x in want[k] if want[k][x] != got[k].get(x)][:5]
                print("  ends:", [(x, want[k][x], got[k].get(x)) for x in bad])
            else:
                print(f"  {k}: want {want[k]}, got {got[k]}")
        failed += bool(diff)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
