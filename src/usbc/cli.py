"""usbc: USB / USB-C peripherals, Type-C ports, Power Delivery, alternate modes and USB4 (Linux sysfs; read-only)."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import __version__, catalog, doctor, sysfs
from .pd import decode_pdo, max_power_w


def _out(obj: object) -> None:
    print(json.dumps(obj, indent=2, default=str))


def _root(args: argparse.Namespace) -> Path:
    return Path(args.sysfs)


def _line(d: dict[str, object]) -> str:
    kinds = sorted({str(i.get("class")) for i in d.get("interfaces", [])})  # type: ignore[union-attr]
    nodes = [n for i in d.get("interfaces", []) for v in (i.get("nodes") or {}).values() for n in v]  # type: ignore[union-attr]
    label = d.get("product") or d.get("manufacturer") or ""
    extra = f"  -> {', '.join(nodes)}" if nodes else ""
    return f"{d['name']:10} {d.get('id') or '':9}  {d.get('speed_name') or '':26} {label} [{', '.join(kinds)}]{extra}"


def cmd_list(args: argparse.Namespace) -> int:
    devs = [d for d in sysfs.usb_devices(_root(args)) if args.all or not d.get("root_hub")]
    if args.json:
        _out(devs)
        return 0
    if args.tree:
        children: dict[object, list[dict[str, object]]] = {}
        for d in sysfs.usb_devices(_root(args)):
            children.setdefault(d.get("parent"), []).append(d)

        def walk(parent: object, depth: int) -> None:
            for d in children.get(parent, []):
                print("  " * depth + _line(d))
                walk(d["name"], depth + 1)
        walk(None, 0)
        return 0
    for d in devs:
        print(_line(d))
    return 0


def _find(devs: list[dict[str, object]], key: str) -> dict[str, object]:
    for d in devs:
        if key in (d["name"], d.get("id"), d.get("serial")):
            return d
    raise SystemExit(f"usbc: no device {key!r} (see `usbc list`)")


def cmd_show(args: argparse.Namespace) -> int:
    d = _find(sysfs.usb_devices(_root(args)), args.device)
    libs = {}
    for i in d.get("interfaces", []):  # type: ignore[union-attr]
        kind = str(i.get("class"))
        libs[kind] = [{"import": lib.name, "pip": lib.pip, "use": lib.use} for lib in catalog.libraries_for(kind)]
    _out({**d, "libraries": libs})
    return 0


def cmd_ports(args: argparse.Namespace) -> int:
    ports = sysfs.typec_ports(_root(args))
    if args.json:
        _out(ports)
        return 0
    if not ports:
        print("no Type-C ports in /sys/class/typec (no UCSI / TCPM driver, or not Linux)")
    devs = sysfs.usb_devices(_root(args))
    for p in ports:
        print(f"{p['name']}: {p.get('data_role')}/{p.get('power_role')}, {p.get('power_operation_mode')}, "
              f"Type-C {p.get('typec_revision')}, PD {p.get('pd_revision')}")
        partner = p.get("partner")
        if isinstance(partner, dict):
            src = (partner.get("pd") or {}).get("source_capabilities") or []  # type: ignore[union-attr]
            print(f"  partner: PD={'yes' if partner.get('supports_pd') else 'no'}"
                  + (f", charger up to {max_power_w(src)} W" if src else ""))
            for m in partner.get("alt_modes") or []:  # type: ignore[union-attr]
                print(f"  alt mode: {m['name']} ({m['svid']}) {'active' if m.get('active') else 'available'}")
        else:
            print("  nothing connected")
        if isinstance(p.get("cable"), dict):
            c = p["cable"]
            print(f"  cable: {c.get('type')} {c.get('usb_speed', '')} {c.get('vbus_current', '')}")  # type: ignore[union-attr]
        behind = [d for d in devs for prefix in p.get("usb_ports", []) if d["name"] == prefix or str(d["name"]).startswith(prefix + ".")]  # type: ignore[union-attr]
        for d in behind:
            print("  usb: " + _line(d))
    return 0


def cmd_pd(args: argparse.Namespace) -> int:
    if args.decode:
        _out([decode_pdo(int(x, 0)) for x in args.decode])
        return 0
    rows = []
    for p in sysfs.typec_ports(_root(args)):
        partner = p.get("partner") if isinstance(p.get("partner"), dict) else {}
        rows.append({"port": p["name"], "mode": p.get("power_operation_mode"), "port_pd": p.get("pd"),
                     "partner_pd": partner.get("pd") if partner else None})  # type: ignore[union-attr]
    _out({"ports": rows, "supplies": sysfs.power_supplies(_root(args))})
    return 0


def cmd_usb4(args: argparse.Namespace) -> int:
    _out(sysfs.usb4_devices(_root(args)))
    return 0


def cmd_libs(args: argparse.Namespace) -> int:
    kinds = [args.kind] if args.kind else sorted(catalog.LIBRARIES)
    for k in kinds:
        libs = catalog.libraries_for(k)
        if not libs:
            print(f"{k}: no library known (try pyusb)")
        for lib in libs:
            print(f"{k:16} {lib.name:12} {('pip install ' + lib.pip) if lib.pip else '(system tool)':28} {lib.use}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    r = _root(args)
    found = doctor.diagnose(sysfs.usb_devices(r), sysfs.typec_ports(r), sysfs.power_supplies(r), sysfs.usb4_devices(r))
    if args.json:
        _out(found)
    elif not found:
        print("no USB / USB-C problems found")
    for f in [] if args.json else found:
        print(f"[{f['level']}] {f['subject']}: {f['message']}\n        -> {f['hint']}")
    return 1 if any(f["level"] == "warn" for f in found) else 0


def snapshot(root: Path) -> dict[str, dict[str, object]]:
    return {str(d["name"]): d for d in sysfs.usb_devices(root) if not d.get("root_hub")}


def cmd_watch(args: argparse.Namespace) -> int:
    before = snapshot(_root(args))
    end = time.monotonic() + args.seconds if args.seconds else None
    try:
        while end is None or time.monotonic() < end:
            time.sleep(args.interval)
            now = snapshot(_root(args))
            for name in sorted(now.keys() - before.keys()):
                print(json.dumps({"event": "add", **now[name]}, default=str) if args.json else "+ " + _line(now[name]), flush=True)
            for name in sorted(before.keys() - now.keys()):
                print(json.dumps({"event": "remove", "name": name, "id": before[name].get("id")}) if args.json
                      else f"- {name} {before[name].get('id')} {before[name].get('product') or ''}", flush=True)
            before = now
    except KeyboardInterrupt:
        pass
    return 0


def cmd_all(args: argparse.Namespace) -> int:
    r = _root(args)
    _out({"devices": sysfs.usb_devices(r), "typec_ports": sysfs.typec_ports(r), "power_supplies": sysfs.power_supplies(r),
          "usb4": sysfs.usb4_devices(r)})
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="usbc", description=__doc__)
    p.add_argument("--version", action="version", version=f"usbc {__version__}")
    p.add_argument("--sysfs", default="/sys", help=argparse.SUPPRESS)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("list", help="USB devices: speed, class, driver, /dev nodes")
    s.add_argument("--json", action="store_true")
    s.add_argument("--tree", action="store_true")
    s.add_argument("--all", action="store_true", help="include root hubs")
    s.set_defaults(func=cmd_list)
    s = sub.add_parser("show", help="one device (name, vid:pid or serial) with the libraries for its interfaces")
    s.add_argument("device")
    s.set_defaults(func=cmd_show)
    s = sub.add_parser("ports", help="Type-C ports: roles, partner, cable, alternate modes, devices behind them")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_ports)
    s = sub.add_parser("pd", help="Power Delivery capabilities and supplies; --decode 0x... decodes raw PDOs")
    s.add_argument("--decode", nargs="+")
    s.set_defaults(func=cmd_pd)
    s = sub.add_parser("usb4", help="Thunderbolt / USB4 routers and devices")
    s.set_defaults(func=cmd_usb4)
    s = sub.add_parser("libs", help="Python libraries for each kind of peripheral")
    s.add_argument("kind", nargs="?")
    s.set_defaults(func=cmd_libs)
    s = sub.add_parser("doctor", help="find common USB-C problems (slow cable, failed alt mode, weak charger, ...)")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_doctor)
    s = sub.add_parser("watch", help="print devices as they are plugged and unplugged")
    s.add_argument("--json", action="store_true")
    s.add_argument("--interval", type=float, default=1.0)
    s.add_argument("--seconds", type=float, default=0, help=argparse.SUPPRESS)
    s.set_defaults(func=cmd_watch)
    s = sub.add_parser("all", help="everything as JSON")
    s.set_defaults(func=cmd_all)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
