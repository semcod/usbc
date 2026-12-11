"""USB Power Delivery: decode raw 32-bit PDOs and read the capabilities Linux exposes in sysfs."""
from __future__ import annotations

import re
from pathlib import Path


def decode_pdo(pdo: int) -> dict[str, object]:
    """One Power Data Object (USB PD 3.1, table 6-7) as volts / amps / watts."""
    kind = pdo >> 30
    if kind == 0:
        v, a = ((pdo >> 10) & 0x3FF) * 0.05, (pdo & 0x3FF) * 0.01
        return {"type": "fixed", "voltage_v": round(v, 2), "current_a": round(a, 2), "power_w": round(v * a, 1),
                "dual_role_power": bool(pdo >> 29 & 1), "usb_comms": bool(pdo >> 26 & 1), "dual_role_data": bool(pdo >> 25 & 1)}
    if kind == 1:
        return {"type": "battery", "max_voltage_v": round(((pdo >> 20) & 0x3FF) * 0.05, 2),
                "min_voltage_v": round(((pdo >> 10) & 0x3FF) * 0.05, 2), "power_w": round((pdo & 0x3FF) * 0.25, 2)}
    if kind == 2:
        return {"type": "variable", "max_voltage_v": round(((pdo >> 20) & 0x3FF) * 0.05, 2),
                "min_voltage_v": round(((pdo >> 10) & 0x3FF) * 0.05, 2), "current_a": round((pdo & 0x3FF) * 0.01, 2)}
    apdo = (pdo >> 28) & 0x3
    if apdo == 0:
        return {"type": "pps", "max_voltage_v": round(((pdo >> 17) & 0xFF) * 0.1, 1),
                "min_voltage_v": round(((pdo >> 8) & 0xFF) * 0.1, 1), "current_a": round((pdo & 0x7F) * 0.05, 2),
                "power_limited": bool(pdo >> 27 & 1)}
    if apdo == 1:
        return {"type": "epr-avs", "max_voltage_v": round(((pdo >> 17) & 0x1FF) * 0.1, 1),
                "min_voltage_v": round(((pdo >> 8) & 0xFF) * 0.1, 1), "power_w": pdo & 0xFF}
    if apdo == 2:
        return {"type": "spr-avs", "current_15v_a": round(((pdo >> 10) & 0x3FF) * 0.01, 2),
                "current_20v_a": round((pdo & 0x3FF) * 0.01, 2)}
    return {"type": "reserved", "raw": f"0x{pdo:08x}"}


def max_power_w(pdos: list[dict[str, object]]) -> float:
    best = 0.0
    for p in pdos:
        if "power_w" in p:
            best = max(best, float(p["power_w"]))  # type: ignore[arg-type]
        elif "max_voltage_v" in p and "current_a" in p:
            best = max(best, float(p["max_voltage_v"]) * float(p["current_a"]))  # type: ignore[arg-type]
    return round(best, 1)


_NUM = re.compile(r"-?\d+")


def _milli(text: str) -> float | None:
    m = _NUM.search(text)
    return int(m.group()) / 1000 if m else None


_TYPES = {"fixed_supply": "fixed", "variable_supply": "variable", "battery": "battery", "programmable_supply": "pps"}


def read_caps(caps_dir: Path) -> list[dict[str, object]]:
    """Kernel ABI: <n>:fixed_supply/{voltage,maximum_current}, <n>:programmable_supply/{minimum_voltage,...}."""
    out = []
    if not caps_dir.is_dir():
        return out
    for d in sorted(caps_dir.iterdir(), key=lambda p: int(p.name.split(":")[0]) if p.name.split(":")[0].isdigit() else 99):
        if ":" not in d.name or not d.is_dir():
            continue
        kind = _TYPES.get(d.name.split(":", 1)[1], d.name.split(":", 1)[1])
        attrs = {f.name: f.read_text().strip() for f in d.iterdir() if f.is_file()}
        pdo: dict[str, object] = {"position": int(d.name.split(":")[0]), "type": kind}
        if "voltage" in attrs:
            pdo["voltage_v"] = _milli(attrs["voltage"])
        for key, out_key in (("maximum_voltage", "max_voltage_v"), ("minimum_voltage", "min_voltage_v"),
                             ("maximum_current", "current_a"), ("operational_current", "current_a"),
                             ("maximum_power", "power_w"), ("operational_power", "power_w")):
            if key in attrs and out_key not in pdo:
                pdo[out_key] = _milli(attrs[key])
        if kind == "fixed" and pdo.get("voltage_v") and pdo.get("current_a"):
            pdo["power_w"] = round(float(pdo["voltage_v"]) * float(pdo["current_a"]), 1)  # type: ignore[arg-type]
        for flag in ("dual_role_power", "usb_communication_capable", "dual_role_data", "unconstrained_power", "pps_power_limited"):
            if flag in attrs:
                pdo[flag] = attrs[flag] in ("1", "yes")
        out.append(pdo)
    return out


def read_pd(pd_dir: Path) -> dict[str, object]:
    return {"revision": (pd_dir / "revision").read_text().strip() if (pd_dir / "revision").exists() else None,
            "source_capabilities": read_caps(pd_dir / "source-capabilities"),
            "sink_capabilities": read_caps(pd_dir / "sink-capabilities")}
