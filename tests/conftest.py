"""A fake /sys with a USB-C dock, a charger, an e-marked cable and a Thunderbolt device."""
import os
from pathlib import Path

import pytest


def w(path: Path, files: dict[str, str]) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    for k, v in files.items():
        (path / k).parent.mkdir(parents=True, exist_ok=True)
        (path / k).write_text(v + "\n")
    return path


@pytest.fixture
def sysroot(tmp_path: Path) -> Path:
    root = tmp_path / "sys"
    pci = root / "devices" / "pci0000:00"
    usb = root / "bus" / "usb" / "devices"
    usb.mkdir(parents=True)

    def device(name: str, files: dict[str, str], parent: Path) -> Path:
        d = w(parent / name, files)
        os.symlink(d, usb / name)
        return d

    hub3 = device("usb3", {"idVendor": "1d6b", "idProduct": "0003", "bDeviceClass": "09", "speed": "10000", "version": " 3.10"}, pci)
    w(hub3 / "3-0:1.0" / "usb3-port1", {})
    hub2 = device("usb2", {"idVendor": "1d6b", "idProduct": "0002", "bDeviceClass": "09", "speed": "480", "version": " 2.00"}, pci)
    w(hub2 / "2-0:1.0" / "usb2-port3", {})
    # a USB 3 SSD stuck at USB 2 speed behind the Type-C port
    ssd = device("2-3", {"idVendor": "0bda", "idProduct": "9210", "bDeviceClass": "00", "speed": "480", "version": " 3.20",
                         "product": "NVMe SSD", "manufacturer": "Realtek", "serial": "SN1"}, hub2)
    iface = w(ssd / "2-3:1.0", {"bInterfaceClass": "08", "bInterfaceSubClass": "06", "bInterfaceProtocol": "62"})
    w(iface / "host0" / "target0:0:0" / "0:0:0:0" / "block" / "sdb", {"size": "1"})
    os.symlink(root / "bus" / "usb" / "drivers" / "uas", iface / "driver")
    # a USB-C to HDMI adapter that fell back to Billboard
    bb = device("2-3.1", {"idVendor": "2109", "idProduct": "0102", "bDeviceClass": "11", "speed": "12", "version": " 2.01",
                          "product": "USB-C to HDMI"}, ssd)
    w(bb / "2-3.1:1.0", {"bInterfaceClass": "11", "bInterfaceSubClass": "00", "bInterfaceProtocol": "00"})
    ser = device("3-1", {"idVendor": "303a", "idProduct": "1001", "bDeviceClass": "ef", "speed": "12", "version": " 2.00",
                         "product": "USB JTAG/serial debug unit"}, hub3)
    acm = w(ser / "3-1:1.0", {"bInterfaceClass": "02", "bInterfaceSubClass": "02", "bInterfaceProtocol": "00"})
    w(acm / "tty" / "ttyACM0", {"dev": "166:0"})
    os.symlink(root / "bus" / "usb" / "drivers" / "cdc_acm", acm / "driver")

    typec = root / "class" / "typec"
    port = w(typec / "port0", {"data_role": "[host] device", "power_role": "source [sink]", "power_operation_mode": "usb_power_delivery",
                               "orientation": "normal", "usb_typec_revision": "2.0", "usb_power_delivery_revision": "3.0"})
    os.symlink(hub2 / "2-0:1.0" / "usb2-port3", port / "usb2-port3")
    os.symlink(hub3 / "3-0:1.0" / "usb3-port1", port / "usb3-port1")
    pdc = root / "class" / "usb_power_delivery"
    w(pdc / "pd1", {"revision": "3.0",
                    "source-capabilities/1:fixed_supply/voltage": "5000mV",
                    "source-capabilities/1:fixed_supply/maximum_current": "3000mA",
                    "source-capabilities/2:fixed_supply/voltage": "20000mV",
                    "source-capabilities/2:fixed_supply/maximum_current": "5000mA",
                    "source-capabilities/3:programmable_supply/minimum_voltage": "3300mV",
                    "source-capabilities/3:programmable_supply/maximum_voltage": "21000mV",
                    "source-capabilities/3:programmable_supply/maximum_current": "5000mA"})
    partner = w(typec / "port0-partner", {"supports_usb_power_delivery": "yes", "usb_power_delivery_revision": "3.0",
                                          "accessory_mode": "none", "identity/id_header": "0x9c0005ac"})
    os.symlink(pdc / "pd1", partner / "usb_power_delivery")
    w(typec / "port0-partner.0", {"svid": "ff01", "mode": "1", "vdo": "0x001c0045", "active": "no"})
    w(typec / "port0-cable", {"type": "passive", "plug_type": "type-c", "identity/product_type_vdo1": "0x00082022",
                              "identity/id_header": "0x18000000"})
    w(root / "class" / "power_supply" / "ucsi-source-psy-USBC000:001", {"type": "USB", "online": "1", "usb_type": "C PD [PD_PPS]",
      "voltage_now": "20000000", "current_now": "3000000", "current_max": "5000000"})
    w(root / "class" / "power_supply" / "BAT0", {"type": "Battery"})
    tb = root / "bus" / "thunderbolt" / "devices"
    w(tb / "0-0", {"vendor_name": "Intel", "device_name": "Host", "authorized": "1"})
    w(tb / "0-1", {"vendor_name": "CalDigit", "device_name": "TS4", "authorized": "0", "generation": "4", "rx_speed": "20.0 Gb/s"})
    w(tb / "domain0", {})
    return root
