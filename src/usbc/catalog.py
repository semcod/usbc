"""What a USB / USB-C peripheral is, and which library talks to it."""
from __future__ import annotations

from dataclasses import dataclass

#: USB-IF base class codes (bDeviceClass / bInterfaceClass).
CLASSES: dict[int, str] = {
    0x00: "per-interface", 0x01: "audio", 0x02: "cdc", 0x03: "hid", 0x05: "physical", 0x06: "image",
    0x07: "printer", 0x08: "mass-storage", 0x09: "hub", 0x0A: "cdc-data", 0x0B: "smart-card",
    0x0D: "content-security", 0x0E: "video", 0x0F: "personal-healthcare", 0x10: "audio-video",
    0x11: "billboard", 0x12: "usb-c-bridge", 0x13: "bulk-display", 0x14: "mctp", 0x3C: "i3c",
    0xDC: "diagnostic", 0xE0: "wireless", 0xEF: "miscellaneous", 0xFE: "application-specific", 0xFF: "vendor-specific",
}

#: Standard / SID SVIDs of USB-C alternate modes.
SVIDS: dict[int, str] = {
    0xFF00: "USB PD (SID)", 0xFF01: "DisplayPort", 0x8087: "Thunderbolt", 0x05AC: "Apple",
    0x04E8: "Samsung (MHL)", 0x0BDA: "Realtek", 0x1D5C: "Fresco", 0x2109: "VIA Labs", 0x17EF: "Lenovo",
    0x413C: "Dell", 0x03F0: "HP", 0x18D1: "Google",
}

#: sysfs `speed` (Mb/s) to the marketing name.
SPEEDS: dict[str, str] = {
    "1.5": "USB 1.1 Low Speed", "12": "USB 1.1 Full Speed", "480": "USB 2.0 High Speed",
    "5000": "USB 3.2 Gen 1 (5 Gb/s)", "10000": "USB 3.2 Gen 2 (10 Gb/s)", "20000": "USB 3.2 Gen 2x2 (20 Gb/s)",
    "40000": "USB4 40 Gb/s", "80000": "USB4 v2 80 Gb/s",
}


def class_name(code: int | None, sub: int | None = None, proto: int | None = None) -> str:
    if code is None:
        return "unknown"
    if code == 0xFE and sub == 0x01:
        return "dfu"
    if code == 0xEF and sub == 0x02 and proto == 0x01:
        return "iad"
    if code == 0x02 and sub == 0x02:
        return "cdc-acm"
    if code == 0x02 and sub == 0x0D:
        return "cdc-ncm"
    if code == 0x02 and sub == 0x06:
        return "cdc-ecm"
    if code == 0xE0 and sub == 0x01 and proto == 0x03:
        return "rndis"
    if code == 0x06 and sub == 0x01 and proto == 0x01:
        return "ptp"
    return CLASSES.get(code, f"0x{code:02x}")


def svid_name(svid: int) -> str:
    return SVIDS.get(svid, f"0x{svid:04x}")


@dataclass(frozen=True)
class Library:
    name: str            # import / tool name
    pip: str | None      # pip package, None for system tools
    use: str


#: The library to reach each kind of peripheral from Python (first = recommended).
LIBRARIES: dict[str, tuple[Library, ...]] = {
    "cdc-acm": (Library("serial", "pyserial", "serial ports: dev boards, modems, GPS"),
                Library("flas", "flas", "flash the firmware of the board behind the port")),
    "hid": (Library("hid", "hidapi", "raw HID reports: keyboards, macro pads, sensors"),
            Library("evdev", "evdev", "Linux input events"),
            Library("fido2", "fido2", "FIDO2 / U2F security keys")),
    "mass-storage": (Library("pyudev", "pyudev", "find the block device and its mount"),
                     Library("psutil", "psutil", "partitions and usage")),
    "audio": (Library("sounddevice", "sounddevice", "USB-C headsets / DACs / microphones (UAC 1/2/3)"),),
    "video": (Library("cv2", "opencv-python", "UVC cameras and capture cards"),
              Library("linuxpy", "linuxpy", "V4L2 controls on Linux")),
    "printer": (Library("cups", "pycups", "print queues"), Library("usb", "pyusb", "raw printer class")),
    "smart-card": (Library("smartcard", "pyscard", "CCID readers (PC/SC)"),),
    "cdc-ncm": (Library("psutil", "psutil", "USB-C Ethernet adapters appear as network interfaces"),),
    "cdc-ecm": (Library("psutil", "psutil", "USB Ethernet (ECM)"),),
    "rndis": (Library("psutil", "psutil", "RNDIS tethering"),),
    "ptp": (Library("gphoto2", "gphoto2", "cameras and phones in PTP mode"),),
    "image": (Library("gphoto2", "gphoto2", "still-image devices"),),
    "dfu": (Library("dfu-util", None, "DFU firmware update"), Library("flas", "flas", "flash any supported board")),
    "billboard": (Library("usbc", "usbc", "a Billboard device means an alternate mode was NOT entered: `usbc doctor`"),),
    "vendor-specific": (Library("usb", "pyusb", "libusb access to any interface"),
                        Library("usb1", "libusb1", "asynchronous libusb")),
    "hub": (Library("usbc", "usbc", "topology: `usbc list --tree`"),),
    "wireless": (Library("bleak", "bleak", "Bluetooth dongles (via the OS stack)"),),
    "diagnostic": (Library("usb", "pyusb", "debug class interfaces"),),
    "usb4": (Library("boltctl", None, "authorize Thunderbolt / USB4 devices (bolt)"),),
    "power-delivery": (Library("usbc", "usbc", "PD contracts and source capabilities: `usbc pd`"),),
    "android": (Library("adb_shell", "adb-shell", "Android ADB over USB"),),
}

#: Interface class/sub/proto signatures of common protocols that are not a base class.
ANDROID_ADB = (0xFF, 0x42, 0x01)


def libraries_for(kind: str) -> tuple[Library, ...]:
    return LIBRARIES.get(kind, LIBRARIES["vendor-specific"] if kind.startswith("0x") else ())
