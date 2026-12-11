import json

from usbc import catalog, cli, doctor, sysfs
from usbc.pd import decode_pdo, max_power_w


def test_devices_classes_speeds_and_nodes(sysroot):
    devs = {d["name"]: d for d in sysfs.usb_devices(sysroot)}
    assert set(devs) == {"usb2", "usb3", "2-3", "2-3.1", "3-1"}
    ssd = devs["2-3"]
    assert ssd["id"] == "0bda:9210" and ssd["speed_name"] == "USB 2.0 High Speed" and ssd["parent"] == "usb2"
    assert ssd["interfaces"][0] == {"name": "2-3:1.0", "class": "mass-storage", "driver": "uas", "nodes": {"block": ["sdb"]}}
    assert devs["2-3.1"]["class"] == "billboard" and devs["2-3.1"]["parent"] == "2-3"
    assert devs["3-1"]["interfaces"][0]["class"] == "cdc-acm" and devs["3-1"]["interfaces"][0]["nodes"] == {"tty": ["ttyACM0"]}


def test_typec_port_partner_cable_and_alt_mode(sysroot):
    (port,) = sysfs.typec_ports(sysroot)
    assert port["data_role"] == "host" and port["power_role"] == "sink" and port["usb_ports"] == ["2-3", "3-1"]
    partner = port["partner"]
    assert partner["supports_pd"] and partner["identity"]["vendor_id"] == "05ac"
    assert partner["alt_modes"] == [{"svid": "ff01", "name": "DisplayPort", "mode": "1", "vdo": "0x001c0045", "active": False,
                                     "description": None}]
    caps = partner["pd"]["source_capabilities"]
    assert [c["type"] for c in caps] == ["fixed", "fixed", "pps"]
    assert caps[1]["power_w"] == 100.0 and caps[2]["max_voltage_v"] == 21.0 and max_power_w(caps) == 105.0
    assert port["cable"]["vbus_current"] == "3 A" and port["cable"]["usb_speed"] == "USB 3.2 Gen 2 / USB4 Gen 2"


def test_raw_pdo_decoding():
    assert decode_pdo(0x0A01912C)["type"] == "fixed"
    fixed = decode_pdo((1 << 26) | (400 << 10) | 500)   # 20 V 5 A, USB comms
    assert fixed == {"type": "fixed", "voltage_v": 20.0, "current_a": 5.0, "power_w": 100.0, "dual_role_power": False,
                     "usb_comms": True, "dual_role_data": False}
    pps = decode_pdo((3 << 30) | (210 << 17) | (33 << 8) | 100)   # 3.3-21 V 5 A
    assert pps["type"] == "pps" and pps["max_voltage_v"] == 21.0 and pps["min_voltage_v"] == 3.3 and pps["current_a"] == 5.0
    assert decode_pdo((1 << 30) | (420 << 20) | (100 << 10) | 400)["power_w"] == 100.0
    assert decode_pdo((3 << 30) | (1 << 28) | (480 << 17) | (150 << 8) | 140)["type"] == "epr-avs"


def test_supplies_and_usb4(sysroot):
    (s,) = sysfs.power_supplies(sysroot)
    assert s["online"] and s["usb_type"] == "PD_PPS" and s["power_w"] == 60.0 and s["current_max_a"] == 5.0
    tb = {t["name"]: t for t in sysfs.usb4_devices(sysroot)}
    assert set(tb) == {"0-0", "0-1"} and tb["0-0"]["host_router"] and tb["0-1"]["authorized"] == "0"


def test_doctor_finds_the_usual_suspects(sysroot):
    r = sysroot
    found = doctor.diagnose(sysfs.usb_devices(r), sysfs.typec_ports(r), sysfs.power_supplies(r), sysfs.usb4_devices(r))
    msgs = " | ".join(f["message"] for f in found)
    assert "runs at USB 2.0 High Speed" in msgs
    assert "Billboard device" in msgs
    assert "3 A cable limits a 105.0 W charger to 60 W" in msgs
    assert "DisplayPort alternate mode is offered but not active" in msgs
    assert "Thunderbolt / USB4 device not authorized" in msgs


def test_libraries_catalog():
    assert catalog.libraries_for("cdc-acm")[0].pip == "pyserial"
    assert catalog.libraries_for("0x42")[0].pip == "pyusb"
    assert catalog.class_name(0xFE, 0x01, 0x02) == "dfu" and catalog.svid_name(0x8087) == "Thunderbolt"


def test_cli_outputs(sysroot, capsys):
    assert cli.main(["--sysfs", str(sysroot), "list"]) == 0
    out = capsys.readouterr().out
    assert "2-3 " in out and "usb2" not in out and "-> sdb" in out
    assert cli.main(["--sysfs", str(sysroot), "list", "--tree"]) == 0
    assert "\n  2-3 " in capsys.readouterr().out
    assert cli.main(["--sysfs", str(sysroot), "ports"]) == 0
    out = capsys.readouterr().out
    assert "charger up to 105.0 W" in out and "alt mode: DisplayPort (ff01) available" in out and "usb: 2-3.1" in out
    assert cli.main(["--sysfs", str(sysroot), "show", "303a:1001"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["libraries"]["cdc-acm"][0]["pip"] == "pyserial"
    assert cli.main(["--sysfs", str(sysroot), "doctor"]) == 1
    capsys.readouterr()
    assert cli.main(["pd", "--decode", "0x0002d0c8"]) == 0     # 9 V 2 A fixed
    (pdo,) = json.loads(capsys.readouterr().out)
    assert (pdo["type"], pdo["voltage_v"], pdo["current_a"]) == ("fixed", 9.0, 2.0)


def test_watch_reports_plug_and_unplug(sysroot, capsys, monkeypatch):
    import usbc.cli as c
    snaps = iter([{"a": {"name": "a", "id": "1:1"}}, {"b": {"name": "b", "id": "2:2", "interfaces": []}}])
    monkeypatch.setattr(c, "snapshot", lambda root: next(snaps))
    monkeypatch.setattr(c.time, "sleep", lambda s: None)
    times = iter([0.0, 0.0, 10.0])
    monkeypatch.setattr(c.time, "monotonic", lambda: next(times))
    assert cli.main(["watch", "--json", "--seconds", "5"]) == 0
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [(e["event"], e["name"]) for e in events] == [("add", "b"), ("remove", "a")]
