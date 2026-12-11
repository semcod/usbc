# usbc


## AI Cost Tracking

![PyPI](https://img.shields.io/badge/pypi-costs-blue) ![Version](https://img.shields.io/badge/version-0.1.1-blue) ![Python](https://img.shields.io/badge/python-3.9+-blue) ![License](https://img.shields.io/badge/license-Apache--2.0-green)
![AI Cost](https://img.shields.io/badge/AI%20Cost-$0.04-orange) ![Human Time](https://img.shields.io/badge/Human%20Time-1.0h-blue) ![Model](https://img.shields.io/badge/Model-openrouter%2Fqwen%2Fqwen3--coder--next-lightgrey)

- 🤖 **LLM usage:** $0.0435 (1 commits)
- 👤 **Human dev:** ~$100 (1.0h @ $100/h, 30min dedup)

Generated on 2026-12-11 using [openrouter/qwen/qwen3-coder-next](https://openrouter.ai/qwen/qwen3-coder-next)

---



See what is plugged into your USB and USB-C ports, why it is slow or does not work, and which Python library talks to it.

```bash
pip install usbc
usbc list --tree       # devices: speed (USB 2 ... USB4), class, kernel driver, /dev nodes (ttyACM0, hidraw3, sda, video0, card1)
usbc ports             # Type-C ports: data/power role, PD contract, charger watts, cable, DisplayPort / Thunderbolt alt modes
usbc pd                # Power Delivery source/sink capabilities (fixed, PPS, AVS) and the UCSI power supplies
usbc pd --decode 0x0002d0c8 0xc8dc213c   # decode raw 32-bit PDOs
usbc usb4              # Thunderbolt / USB4 routers, speed, authorization
usbc doctor            # common USB-C problems, with the fix
usbc show 303a:1001    # one device and the library for each of its interfaces
usbc libs hid          # Python libraries per kind of peripheral
usbc watch             # plug / unplug events (--json for scripts)
usbc all               # everything as JSON
```

## What `usbc doctor` finds

| finding | typical cause |
|---|---|
| a USB 3 device runs at USB 2.0 High Speed | USB 2 cable, hub or port |
| Billboard device | a USB-C to HDMI/DP adapter or dock could not enter DisplayPort / Thunderbolt alt mode |
| DisplayPort / Thunderbolt alt mode offered but not active | the port does not route video or PCIe |
| the partner speaks PD but the port runs in default mode | no PD contract (replug, firmware, kernel) |
| a 3 A cable limits a 100 W charger to 60 W | use a 5 A e-marked cable |
| the cable carries USB 2.0 data only | charge-only / USB 2 cable on a dock or SSD |
| the charger offers at most N W | weak charger for a laptop |
| Thunderbolt / USB4 device not authorized | `boltctl enroll` |

`usbc doctor` exits with 1 when it has a warning, so it can gate scripts.

## Libraries per peripheral

| peripheral | library |
|---|---|
| serial / dev boards (CDC-ACM) | `pyserial`; flash the board with [`flas`](https://github.com/semcod/flas) |
| keyboards, macro pads, sensors (HID) | `hidapi`, `evdev`; FIDO2 keys: `fido2` |
| USB-C headsets, DACs, microphones (UAC) | `sounddevice` |
| cameras, capture cards (UVC) | `opencv-python`, `linuxpy` |
| USB-C Ethernet (NCM / ECM / RNDIS) | the OS network interface (`psutil`) |
| storage (MSC / UAS) | `pyudev`, `psutil` |
| smart-card readers (CCID) | `pyscard` |
| phones and cameras (PTP), Android (ADB) | `gphoto2`, `adb-shell` |
| vendor-specific interfaces | `pyusb`, `libusb1` |
| DFU firmware update | `dfu-util`, `flas` |
| Thunderbolt / USB4 | `boltctl` |

`usbc libs` prints the full table, and `usbc show <device>` gives the table for that device's interfaces.

## Platform

`usbc` reads Linux sysfs (`/sys/bus/usb`, `/sys/class/typec`, `/sys/class/usb_power_delivery`, `/sys/class/power_supply`, `/sys/bus/thunderbolt`). Type-C data needs a UCSI or TCPM driver, which most laptops since 2018 have. It only reads: nothing is written to sysfs and no device is opened. It has no runtime dependencies.

## License

Licensed under Apache-2.0.
