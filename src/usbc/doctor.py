"""Common USB-C problems, found from what sysfs reports."""
from __future__ import annotations

from .pd import max_power_w


def _version(dev: dict[str, object]) -> float:
    try:
        return float(str(dev.get("version", "0")).strip())
    except ValueError:
        return 0.0


def diagnose(devices: list[dict[str, object]], ports: list[dict[str, object]], supplies: list[dict[str, object]],
             usb4: list[dict[str, object]]) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []

    def add(level: str, subject: str, message: str, hint: str) -> None:
        found.append({"level": level, "subject": subject, "message": message, "hint": hint})

    for d in devices:
        if d.get("root_hub"):
            continue
        name = f"{d['name']} {d.get('product') or d.get('id')}"
        speed = str(d.get("speed", ""))
        if _version(d) >= 3.0 and speed in ("480", "12", "1.5"):
            add("warn", name, f"a USB {d.get('version')} device runs at {d.get('speed_name')}",
                "the cable, hub or port is USB 2 only; use a USB 3 (SuperSpeed) cable and port")
        kinds = {i.get("class") for i in d.get("interfaces", [])}  # type: ignore[union-attr]
        if d.get("class") == "billboard" or "billboard" in kinds:
            add("warn", name, "Billboard device: the adapter could not enter its alternate mode (DisplayPort / Thunderbolt)",
                "use a port that supports DisplayPort Alt Mode / Thunderbolt, or a full-featured USB-C cable")
        if not any(i.get("driver") for i in d.get("interfaces", [])) and d.get("interfaces"):  # type: ignore[union-attr]
            add("info", name, "no kernel driver is bound to any interface", "reach it from user space with pyusb / hidapi (`usbc libs`)")

    for p in ports:
        partner = p.get("partner")
        if not isinstance(partner, dict):
            continue
        name = str(p["name"])
        if partner.get("supports_pd") and p.get("power_operation_mode") != "usb_power_delivery":
            add("warn", name, f"the partner speaks USB PD but the port runs in {p.get('power_operation_mode')} mode",
                "renegotiate by replugging; some UCSI firmware needs a newer kernel")
        src = (partner.get("pd") or {}).get("source_capabilities") or []  # type: ignore[union-attr]
        watts = max_power_w(src) if src else 0.0
        if p.get("power_role") == "sink" and src and watts < 45:
            add("info", name, f"the charger offers at most {watts} W", "laptops usually need 45-100 W; a weak charger charges slowly")
        cable = p.get("cable")
        if isinstance(cable, dict):
            if cable.get("vbus_current") == "3 A" and watts > 60:
                add("warn", name, f"a 3 A cable limits a {watts} W charger to 60 W", "use a 5 A (e-marked) cable")
            if cable.get("usb_speed") == "USB 2.0 only":
                add("info", name, "the cable carries USB 2.0 data only", "docks, displays and SSDs need a full-featured cable")
        for m in partner.get("alt_modes") or []:  # type: ignore[union-attr]
            if not m.get("active") and m.get("name") in ("DisplayPort", "Thunderbolt"):
                add("info", name, f"{m['name']} alternate mode is offered but not active", "the host may not route video / PCIe to this port")

    for s in supplies:
        if s.get("online") and s.get("current_max_a") == 0:
            add("info", str(s["name"]), "online, but the negotiated current limit is 0", "the PD contract may still be pending")

    for t in usb4:
        if not t.get("host_router") and t.get("authorized") == "0":
            add("warn", f"{t['name']} {t.get('device_name', '')}", "Thunderbolt / USB4 device not authorized", "boltctl enroll <uuid>")
    return found
