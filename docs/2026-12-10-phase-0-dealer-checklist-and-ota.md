# Phase 0: dealer mode checklist and OTA capture

December 10, 2026

Operational guide for Phase 0 (zero risk) of `2026-12-10-custom-firmware-research-status.md`.
None of this writes to the unit: it only observes.

## A. OTA capture (goal: the update host and, if lucky, the zip)

### Materials

- A PC with Linux and wired Internet access.
- USB WiFi adapter with AP mode (hostapd, nl80211 driver; e.g. RTL8812AU or ath9k, ~€20).
- Nothing in the car: the car only needs to be in signal range.

### Realistic expectation (important)

The HU does not allow installing a custom CA, so **its TLS cannot be decrypted** with
mitmproxy. The value of this capture is:

1. **DNS lookups** from the HU (in the clear): they reveal the hostnames it queries.
2. **SNI** of each TLS ClientHello (also in the clear): the exact host of each connection.
3. With the host, **try to reproduce the URLs from the PC** with `curl`: if the server does
   not authenticate (common for update CDNs), the package falls without more ado.

### Steps

```bash
cd tools/ota-capture
sudo ./setup-ap.sh wlan1 none            # ISOLATED AP "toyota-ota" (recommended first: no Internet access, the HU cannot download anything)
sudo ./setup-ap.sh wlan1 enp3s0          # alternative: AP with Internet (only needed to capture the real download on the sacrificial unit)
sudo ./capture.sh wlan1                   # tcpdump to .pcap with timestamp
# On the HU: Settings > Wi-Fi > connect "toyota-ota" > software menu > look for update
./analyze.sh capturas/XXXX.pcap           # DNS hosts + SNI
```

In isolated mode (`none`) all DNS resolves to our IP: besides the names, the pcap
reveals the **port** used by the update client and whether the HU rejects our
self-signed certificate (it tells us if it validates a system CA or does pinning). The mode with
Internet should only be used when we deliberately want the download, ideally with the sacrificial unit.

If the HU firmware is already the latest, it will do the check but not download: you will only see
the queries (they still reveal the host). The real download is triggered with a sacrificial unit
running old firmware.

### What to record afterwards

- Host(s) and path(s) seen, with timestamp and firmware version of the HU.
- Result of the reproduction `curl`s (HTTP code, size, SHA-256 of what it downloads).
- Note in `docs/` with the result (do not upload the pcap or the zip to git: CONTRIBUTING §3).

## B. Dealer mode mapping

Known entry: `TUNE` 6 times + press both sides of `SEEK` at the same time.

1. Enter with the car stopped. Note **screens, menu names and values** (photos).
2. **Vehicle Signal**: go through all visible signals with the engine at
   idle; note which ones change live.
3. **Diagnostics Recorder**: see how logs are exported (to USB?), what they contain,
   how long they are retained. **Review before sharing any log: it may carry VIN/serials.**
4. Test whether there are more hidden menus with other combinations (volume, HOME…). Do NOT change
   things in dealer mode without noting the previous value: document before touching.

## C. OBD (preparation, for when the time comes)

- Passive OBD interface first (OBDLink LX / Vgate + app) to confirm live
  data reading before considering TechStream or configuration writes.
- Rule: any write requires the original value to be documented.

## Risks

None of the steps A–C writes to the HU. Even so: car battery for the dealer mode session
(radio on for 20+ min) — with charger connected if the session runs long.
