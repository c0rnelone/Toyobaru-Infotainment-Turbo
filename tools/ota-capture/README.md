# tools/ota-capture

Scripts for the Phase 0 OTA capture. Guide and expectations in
`docs/2026-12-10-phase-0-dealer-checklist-and-ota.md`.

Order: `sudo ./setup-ap.sh wlan1 enp3s0` → connect the HU → `sudo ./capture.sh wlan1`
→ look for an update on the HU → `./analyze.sh capturas/...pcap` → `sudo ./stop-ap.sh wlan1 enp3s0`.

The pcap files are not uploaded to git (`.gitignore`).
