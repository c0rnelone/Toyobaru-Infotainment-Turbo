# tools/ota-capture

Scripts para la captura OTA de la Fase 0. Guía y expectativas en
`docs/2026-12-10-checklist-fase-0-dealer-y-ota.md`.

Orden: `sudo ./setup-ap.sh wlan1 enp3s0` → conectar la HU → `sudo ./capture.sh wlan1`
→ buscar actualización en la HU → `./analyze.sh capturas/...pcap` → `sudo ./stop-ap.sh wlan1 enp3s0`.

Los pcap no se suben a git (`.gitignore`).
