"""Linux sysfs readers. Every function takes `root` (default /sys) so tests run against a fake tree.

Reading only: nothing here writes to sysfs or opens a device.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from . import catalog
from .pd import read_pd

SYS = Path("/sys")
NODE_DIRS = {"tty": "tty", "hidraw": "hidraw", "net": "net", "video4linux": "video", "sound": "sound", "block": "block",
             "input": "input", "usbmisc": "usbmisc"}
DEVICE_NAME = re.compile(r"^\d+-\d+(\.\d+)*$|^usb\d+$")


def _read(p: Path) -> str | None:
    try:
        return p.read_text().strip()
    except (OSError, UnicodeDecodeError):
        return None


def _hex(p: Path) -> int | None:
    v = _read(p)
    try:
        return int(v, 16) if v else None
    except ValueError:
        return None


def active_choice(text: str | None) -> str | None:
    """'[host] device' -> 'host'; plain values pass through."""
    if not text:
        return None
    m = re.search(r"\[([^\]]+)\]", text)
    return m.group(1) if m else text


def _nodes(iface: Path, depth: int = 6) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    base = len(iface.parts)
    for dirpath, dirnames, _ in os.walk(iface, followlinks=False):
        here = Path(dirpath)
        if len(here.parts) - base > depth:
            dirnames[:] = []
            continue
        if here.name in NODE_DIRS and here != iface:
            kind = NODE_DIRS[here.name]
            for child in sorted(dirnames):
                if kind == "input" and not child.startswith("event"):
                    continue
                found.setdefault(kind, []).append(child)
            dirnames[:] = [d for d in dirnames if kind in ("block", "input", "sound")]
        dirnames[:] = [d for d in dirnames if not d.startswith(("power", "subsystem", "driver"))]
    return found


def usb_devices(root: Path = SYS) -> list[dict[str, object]]:
    base = root / "bus" / "usb" / "devices"
    out = []
    if not base.is_dir():
        return out
    for d in sorted(base.iterdir(), key=lambda p: [int(x) if x.isdigit() else 0 for x in re.split(r"[-.]", p.name.replace("usb", "0-"))]):
        if not DEVICE_NAME.match(d.name):
            continue
        dev: dict[str, object] = {"name": d.name, "root_hub": d.name.startswith("usb")}
        vid, pid = _hex(d / "idVendor"), _hex(d / "idProduct")
        dev["id"] = f"{vid:04x}:{pid:04x}" if vid is not None and pid is not None else None
        for key in ("manufacturer", "product", "serial", "busnum", "devnum", "version", "speed", "bMaxPower",
                    "removable", "rx_lanes", "tx_lanes"):
            val = _read(d / key)
            if val is not None:
                dev[key] = val
        dev["speed_name"] = catalog.SPEEDS.get(str(dev.get("speed")), dev.get("speed"))
        cls = _hex(d / "bDeviceClass")
        dev["class"] = catalog.class_name(cls, _hex(d / "bDeviceSubClass"), _hex(d / "bDeviceProtocol"))
        ifaces = []
        for i in sorted(d.glob(f"{d.name}:*")):
            c, s, p = _hex(i / "bInterfaceClass"), _hex(i / "bInterfaceSubClass"), _hex(i / "bInterfaceProtocol")
            kind = "android" if (c, s, p) == catalog.ANDROID_ADB else catalog.class_name(c, s, p)
            drv = i / "driver"
            iface = {"name": i.name, "class": kind, "driver": os.path.basename(os.readlink(drv)) if drv.is_symlink() else None}
            nodes = _nodes(i)
            if nodes:
                iface["nodes"] = nodes
            ifaces.append(iface)
        dev["interfaces"] = ifaces
        dev["parent"] = d.name.rsplit(".", 1)[0] if "." in d.name else (None if dev["root_hub"] else f"usb{d.name.split('-')[0]}")
        out.append(dev)
    return out


def _alt_modes(owner: Path) -> list[dict[str, object]]:
    modes = []
    for m in sorted(owner.parent.glob(owner.name + ".*")):
        svid = _hex(m / "svid")
        if svid is None:
            continue
        modes.append({"svid": f"{svid:04x}", "name": catalog.svid_name(svid), "mode": _read(m / "mode"),
                      "vdo": _read(m / "vdo"), "active": _read(m / "active") == "yes", "description": _read(m / "description")})
    return modes


def decode_cable_vdo(vdo: int) -> dict[str, object]:
    """Passive/active cable VDO (PD 3.x): USB speed bits 2:0, VBUS current bits 6:5."""
    speed = {0: "USB 2.0 only", 1: "USB 3.2 Gen 1", 2: "USB 3.2 Gen 2 / USB4 Gen 2", 3: "USB4 Gen 3 (40 Gb/s)",
             4: "USB4 Gen 4 (80 Gb/s)"}.get(vdo & 0x7, "reserved")
    current = {0: "reserved", 1: "3 A", 2: "5 A"}.get((vdo >> 5) & 0x3, "reserved")
    watts = {"3 A": 60, "5 A": 100}.get(current)   # at 20 V (SPR); EPR 5 A cables allow up to 240 W
    return {"usb_speed": speed, "vbus_current": current, "max_power_w": watts}


def _identity(d: Path) -> dict[str, object] | None:
    ident = d / "identity"
    if not ident.is_dir():
        return None
    out: dict[str, object] = {}
    for f in ("id_header", "cert_stat", "product", "product_type_vdo1", "product_type_vdo2", "product_type_vdo3"):
        v = _read(ident / f)
        if v and v not in ("0x00000000", "0"):
            out[f] = v
    hdr = _hex(ident / "id_header")
    if hdr:
        out["vendor_id"] = f"{hdr & 0xFFFF:04x}"
    return out or None


def _uplinks(port: Path) -> list[str]:
    """The USB root-hub ports behind this connector, as `bus-port` device-name prefixes."""
    out = []
    for link in sorted(port.glob("usb*-port*")):
        target = os.path.realpath(link)
        m = re.search(r"/usb(\d+)/\d+-0:1\.0/usb\d+-port(\d+)$", target)
        if m:
            out.append(f"{m.group(1)}-{m.group(2)}")
    return out


def typec_ports(root: Path = SYS) -> list[dict[str, object]]:
    base = root / "class" / "typec"
    if not base.is_dir():
        return []
    ports = []
    for p in sorted(base.glob("port[0-9]*")):
        if not re.fullmatch(r"port\d+", p.name):
            continue
        port: dict[str, object] = {
            "name": p.name,
            "data_role": active_choice(_read(p / "data_role")),
            "power_role": active_choice(_read(p / "power_role")),
            "power_operation_mode": _read(p / "power_operation_mode"),
            "orientation": _read(p / "orientation"),
            "typec_revision": _read(p / "usb_typec_revision"),
            "pd_revision": _read(p / "usb_power_delivery_revision"),
            "vconn_source": _read(p / "vconn_source") == "yes",
            "usb_ports": _uplinks(p),
        }
        pd_link = p / "usb_power_delivery"
        if pd_link.exists():
            port["pd"] = read_pd(pd_link.resolve())
        partner = base / f"{p.name}-partner"
        if partner.is_dir():
            part: dict[str, object] = {
                "accessory_mode": _read(partner / "accessory_mode"),
                "supports_pd": _read(partner / "supports_usb_power_delivery") == "yes",
                "pd_revision": _read(partner / "usb_power_delivery_revision"),
                "type": _read(partner / "type"),
                "identity": _identity(partner),
                "alt_modes": _alt_modes(partner),
            }
            if (partner / "usb_power_delivery").exists():
                part["pd"] = read_pd((partner / "usb_power_delivery").resolve())
            port["partner"] = part
        cable = base / f"{p.name}-cable"
        if cable.is_dir():
            cab: dict[str, object] = {"type": _read(cable / "type"), "plug_type": _read(cable / "plug_type"),
                                      "identity": _identity(cable)}
            vdo = _hex(cable / "identity" / "product_type_vdo1")
            if vdo:
                cab.update(decode_cable_vdo(vdo))
            port["cable"] = cab
        ports.append(port)
    return ports


def power_supplies(root: Path = SYS) -> list[dict[str, object]]:
    base = root / "class" / "power_supply"
    out = []
    if not base.is_dir():
        return out
    for s in sorted(base.iterdir()):
        if _read(s / "type") != "USB":
            continue
        row: dict[str, object] = {"name": s.name, "online": _read(s / "online") == "1",
                                  "usb_type": active_choice(_read(s / "usb_type"))}
        for key, scale, unit in (("voltage_now", 1e6, "voltage_v"), ("current_now", 1e6, "current_a"),
                                 ("current_max", 1e6, "current_max_a"), ("voltage_max", 1e6, "voltage_max_v")):
            v = _read(s / key)
            if v and v.lstrip("-").isdigit():
                row[unit] = round(int(v) / scale, 3)
        if row.get("voltage_v") and row.get("current_a"):
            row["power_w"] = round(float(row["voltage_v"]) * float(row["current_a"]), 1)  # type: ignore[arg-type]
        out.append(row)
    return out


def usb4_devices(root: Path = SYS) -> list[dict[str, object]]:
    base = root / "bus" / "thunderbolt" / "devices"
    out = []
    if not base.is_dir():
        return out
    for d in sorted(base.iterdir()):
        if not re.fullmatch(r"\d+-[0-9a-f]+", d.name):
            continue
        row = {"name": d.name, "host_router": d.name.endswith("-0")}
        for key in ("vendor_name", "device_name", "authorized", "generation", "rx_speed", "rx_lanes", "tx_speed", "tx_lanes", "unique_id"):
            v = _read(d / key)
            if v is not None:
                row[key] = v
        out.append(row)
    return out
