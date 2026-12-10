#!/usr/bin/env bash
# Para el AP y quita las reglas de reenvio/nat de setup-ap.sh.
# Uso: sudo ./stop-ap.sh <wlan-ap> <red-internet>
set -uo pipefail
WLAN_AP="${1:?Falta la interfaz del AP}"
IF_NET="${2:?Falta la interfaz con Internet}"
cd "$(dirname "$0")"
[ -f run-hostapd.pid ] && kill "$(cat run-hostapd.pid)" 2>/dev/null && rm run-hostapd.pid
[ -f run-dnsmasq.pid ] && kill "$(cat run-dnsmasq.pid)" 2>/dev/null && rm run-dnsmasq.pid
iptables -t nat -D POSTROUTING -o "$IF_NET" -j MASQUERADE 2>/dev/null
iptables -D FORWARD -i "$WLAN_AP" -o "$IF_NET" -j ACCEPT 2>/dev/null
iptables -D FORWARD -i "$IF_NET" -o "$WLAN_AP" -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT 2>/dev/null
ip link set "$WLAN_AP" down 2>/dev/null
rm -f run-hostapd.conf run-dnsmasq.conf
echo "AP parado y reglas limpiadas."

# Si paramos el servicio dnsmasq del sistema, devolverle el puerto 53.
systemctl is-enabled --quiet dnsmasq 2>/dev/null && systemctl start dnsmasq
