#!/usr/bin/env bash
# Extrae del pcap los hosts que consulta la HU: nombres DNS (en claro) + SNI TLS (en claro).
# Con el host, intenta reproducir las URLs de update con curl desde el PC.
# Uso: ./analyze.sh capturas/XXXX.pcap
# Necesita tshark (Wireshark CLI): sudo apt install tshark
set -euo pipefail
PCAP="${1:?Falta el pcap}"
cd "$(dirname "$0")"
command -v tshark >/dev/null || { echo "Falta tshark: sudo apt install tshark"; exit 1; }

echo "=== Consultas DNS de la HU (nombre -> resuelto) ==="
tshark -r "$PCAP" -Y "dns.flags.response == 1" \
  -T fields -e dns.qry.name -e dns.a 2>/dev/null | sort -u | grep -v '^$' || true

echo
echo "=== SNI visto en ClientHello TLS ==="
tshark -r "$PCAP" -Y "tls.handshake.type == 1" \
  -T fields -e tls.handshake.extensions_server_name -e ip.dst 2>/dev/null | sort -u | grep -v '^$' || true

echo
echo "=== IPs de destino (TCP) ==="
tshark -r "$PCAP" -Y "tcp.flags.syn == 1 && tcp.flags.ack == 0" \
  -T fields -e ip.dst -e tcp.dstport 2>/dev/null | sort -u | grep -v '^$' || true

echo
echo "Con el host, reproduce desde el PC, p.ej.:"
echo "  curl -v -o /dev/null -w '%{http_code} %{size_download}\\n' https://<host>/   # tanteo"
echo "  y prueba rutas plausibles con la version (rb_update_2025_GR86_HU_A_14.zip y variantes)"
