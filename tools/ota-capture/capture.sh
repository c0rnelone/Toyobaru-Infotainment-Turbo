#!/usr/bin/env bash
# Captura TODO el trafico del AP a un pcap con marca de tiempo.
# Uso: sudo ./capture.sh <wlan-ap> [duracion-segundos]
set -euo pipefail
WLAN_AP="${1:?Falta la interfaz del AP (ej. wlan1)}"
SECS="${2:-0}"   # 0 = hasta Ctrl-C
cd "$(dirname "$0")"
mkdir -p capturas
F="capturas/ota-$(date +%Y%m%d-%H%M%S)-$WLAN_AP.pcap"
echo "Grabando a $F (Ctrl-C o $SECS s para parar)"
if [ "$SECS" -gt 0 ]; then timeout "$SECS" tcpdump -i "$WLAN_AP" -U -w "$F"; else tcpdump -i "$WLAN_AP" -U -w "$F"; fi
echo "Hecho: $F  ->  ./analyze.sh $F"
