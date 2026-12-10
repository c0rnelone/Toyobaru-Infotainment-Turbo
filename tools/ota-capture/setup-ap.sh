#!/usr/bin/env bash
# Monta el PC como punto de acceso para que la HU del GR86 se conecte y salga a Internet
# por nosotros, pudiendo capturar todo su trafico. Requiere root.
# Uso: sudo ./setup-ap.sh <wlan-ap> <red-internet> [SSID] [clave]
set -euo pipefail
WLAN_AP="${1:?Falta la interfaz WiFi en modo AP (ej. wlan1)}"
IF_NET="${2:?Falta la interfaz con Internet (ej. enp3s0)}"
SSID="${3:-toyota-ota}"
PASS="${4:-t...123}"
NET="192.168.67"
cd "$(dirname "$0")"

for bin in hostapd dnsmasq; do
  command -v "$bin" >/dev/null || { echo "Falta $bin: sudo apt install hostapd dnsmasq"; exit 1; }
done

cat > run-hostapd.conf <<EOF
interface=$WLAN_AP
driver=nl80211
ssid=$SSID
hw_mode=g
channel=6
wmm_enabled=0
auth_algs=1
wpa=2
wpa_passphrase=$PASS
rsn_pairwise=CCMP
EOF

cat > run-dnsmasq.conf <<EOF
interface=$WLAN_AP
bind-interfaces
dhcp-range=$NET.20,$NET.199,255.255.255.0,12h
dhcp-option=3,$NET.1
dhcp-option=6,$NET.1
log-dhcp
EOF

ip addr flush dev "$WLAN_AP"
ip addr add $NET.1/24 dev "$WLAN_AP"
ip link set "$WLAN_AP" up
echo 1 > /proc/sys/net/ipv4/ip_forward
iptables -t nat -A POSTROUTING -o "$IF_NET" -j MASQUERADE
iptables -A FORWARD -i "$WLAN_AP" -o "$IF_NET" -j ACCEPT
iptables -A FORWARD -i "$IF_NET" -o "$WLAN_AP" -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT

hostapd run-hostapd.conf & echo $! > run-hostapd.pid
sleep 2
dnsmasq -C run-dnsmasq.conf & echo $! > run-dnsmasq.pid

echo "AP '$SSID' listo en $NET.1 (clave: $PASS)"
echo "En la HU: Ajustes > Wi-Fi > conectar '$SSID'. Despues: sudo ./capture.sh $WLAN_AP"
