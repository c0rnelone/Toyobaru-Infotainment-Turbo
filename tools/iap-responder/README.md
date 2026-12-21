# iAP2 device emulator (Denso CP1 head unit)

A USB gadget that makes the Denso CP1 head unit (Toyota GR86 / Subaru BRZ) treat a Raspberry Pi
as an Apple iPhone over the iPod/iAP2 interface. Built for research on the HU's iAP2/EAP behaviour
(clean-room reverse engineering for interoperability; contains no Apple keys, certificates or
proprietary code).

## Files

- `iap_responder.py` — the gadget: 4 USB configurations (PTP / audio+HID / PTP+AMD / AMD+Ethernet),
  emulating `05ac:12a8`. Handles the iAP2 handshake, EAP sessions, media library and an optional
  mass-storage LUN. Runs on the Pi via configfs + FunctionFS.
- `fake_hu.py` — a simulated head unit (peer) for testing without hardware.
- `test_framing.py` — the test suite (336 tests): framing, link layer, EAP, MSC, SUSPEND/RESUME.
  Runs against `fake_hu.py`, no hardware needed.

## Requirements

- A Linux board with USB gadget/OTG (developed on Raspberry Pi 4).
- Kernel with `configfs`, `FunctionFS`, `usb_f_uac1`, `usb_f_mass_storage` (and `libcomposite`).
- Python 3.

## Usage

```bash
# run the gadget (needs root; logs to ./logs)
sudo python3 iap_responder.py

# run the test suite (no hardware)
python3 test_framing.py
```

Plug the board into the HU's USB port; the HU completes the iAP2 handshake on its own. See the
`docs/` iAP2 interface notes for the protocol behaviour observed on the real unit.

## Notes

- The emulated device serial is a deliberate fake (`H04SNIFF0000001`) — never use a real serial.
- The simulated peer shares framing code with the responder. Loopback completion measures agreement between those implementations. Hardware authentication policy is build-specific and unverified here.
- For research / interoperability only. Do not use to infringe third-party rights.
