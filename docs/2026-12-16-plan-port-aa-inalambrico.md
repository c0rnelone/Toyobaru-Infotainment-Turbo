# Plan de port — Android Auto inalámbrico (CP1.5 → GR86)

**Fecha:** 2026-12-16 · **Base:** hallazgos de `docs/2026-12-16-aa-inalambrico-cp15-subaru.md` (el stack wireless existe en el paquete Subaru CP1.5; la GR86 es variante USB-only de la **misma base firmware**: sus configs PRCM ya referencian `telwifi`).
**Objetivo:** habilitar Android Auto inalámbrico en la HU GR86 portando las piezas que le faltan. **Sin flashear nada todavía** — esto es el plan.

## Ficheros a portar (CP1.5 → GR86)

**Lado Linux (rootfs):**

| # | Fichero CP1.5 | Rol | En GR86 |
|---|---|---|---|
| 1 | `/usr/bin/proc_wifi` | daemon del servicio TelWifi (AP/scan/WPS PBC) | ✗ falta |
| 2 | `/usr/bin/start_telwifi_service.sh` + `stop_telwifi_service.sh` | lanzader del daemon | ✗ falta |
| 3 | `/usr/lib64/libTelWifiServicesvcontainer.so` | servicio TelWifi (svcontainer, solo deps de sistema) | ✗ falta |
| 4 | `/usr/lib64/libaauto-tcp-transport.so` | transporte AA por TCP (`adit::aauto::TcpTransport`) | ✗ falta |
| 5 | `/usr/lib64/libaauto-receiver.so` | receiver AA (CP1.5: +216 KB, `CarConnectedDevices` + selección TCP) | ✔ viejo → actualizar |
| 6 | `/usr/lib64/libfeature-discovery.so` + `libdevice-detector.so` | detección de teléfono/features | ✔ viejas → actualizar |
| 7 | `/usr/etc/telwifi/dhcpd-telwifi.conf` | DHCP de las subredes CP(192.168.50.x)/AA(192.168.60.x) | ✗ falta |
| 8 | `/usr/etc/component_manifests/telwifi.xml` | manifest IAS del componente | ✗ falta |
| 9 | `/usr/etc/platform/poweroff/telwifi.sh` | apagado del componente | ✗ falta |
| 10 | `/etc/hostapd/aauto-hostapd.conf` | AP `AAUTO-WiFi` (WPA2 `aauto1234`) | ✗ falta (cplay-* ya está) |

**Lado QNX (basefs):**

| 11 | `usr/lib/libAndroidAutoServicesvcontainer.so` | servicio AA QNX — añadir `WifiReconnectingStatusProperty` | ✔ sin wireless → parchear/portar |
| 12 | configs PRCM `component_launcher_static_startup_*.xml` | lanzar `telwifi` en arranque | ✔ **ya está en GR86** — el launcher ya lo espera |

## Pasos

1. **Preparar banco + dump original de respaldo** (CONTRIBUTING §5). Nada se flashea sin esto.
2. **Copiar ficheros 1–10** al rootfs de prueba (partición correspondiente; empaquetar con `tools/firmware/dump-pkg*` del repo).
3. **Verificar arranque:** el PRCM launcher debe levantar `telwifi` (ya está cableado en los configs de la GR86 → no hay que tocar arranque). Mirar en `ps` que `proc_wifi` corre y en DLT que `TelWifiService` inicializa.
4. **Verificar AP:** `hostapd` levanta `AAUTO-WiFi` (chip **CSR/unifi_sdio** de la GR86 vía `nl80211` — punto de riesgo, ver abajo). Verificar con `iwconfig`/scan desde el teléfono.
5. **Verificar DHCP:** `dnsmasq` sirve IPs en `192.168.60.0/24` (subred AA) al asociar el teléfono.
6. **Verificar transporte TCP:** receiver actualizado (fichero 5) debe aceptar conexión del teléfono → sesión AA. Si el receiver CP1.5 no enlaza contra el stack de la GR86, parar y evaluar (ABI).
7. **Lado QNX:** comprobar que el servicio AA QNX conoce `WifiReconnectingStatus` (fichero 11); si la GR86 no lo necesita para el flujo básico, dejarlo para la fase 2.
8. **Prueba completa en coche-parado:** AA inalámbrico con teléfono emparejado, verificar audio/vídeo/táctil, y que el AA por cable sigue funcionando.

## Riesgos y puntos calientes

- **ABI del receiver (5):** el CP1.5 es otro build (`hotfix 2403` vs `1606`); puede requerir otras libs del CP1.5. Verificar `NEEDED` y probar carga en banco antes de nada más.
- **Chip WiFi distinto:** GR86 = **CSR** (`unifi_sdio.ko` + `csr_wifi_application`, driver `CsrWifiHip`); CP1.5 = otro (wifi-setup declara `mwifiex_pcie`). Ambos soportan hostapd en teoría (la GR86 ya trae `cplay-hostapd.conf` + WifiHotspot), pero **el AP del CSR hay que probarlo en banco** — es el mayor riesgo físico.
- **QNX (11):** parchear el svcontainer QNX puede implicar reconstrucción; evaluar si es imprescindible en fase 1.
- **Empaquetado:** los cambios van en las particiones del rfs Linux + basefs QNX; usar los tools de dump/build ya documentados y mantener el paquete verificable (`check_pkg`/hashes).
- **Regla dura:** el paquete GR86 oficial verificado (nada experimental sobre la HU sin validación de hash + dump de respaldo).

## Qué queda por investigar (GAPs abiertos)

1. **NEEDED completos de `proc_wifi`** (además de libTelWifi) — cerrar el grafo de dependencias antes de copiar.
2. **Cómo decide el receiver CP1.5 usar TCP vs USB** (¿config? ¿FeatureDiscovery? ¿intenta ambos?) — RE del punto de elección.
3. **Emparejamiento AA wireless:** flujo exacto (¿el teléfono se asocia al `AAUTO-WiFi` tras un primer USB, estilo pairing wireless AA de Google, o vale con conectarse al AP?).
4. **Atf/flash:** dónde viven estos ficheros en las particiones del update (mapear offsets del rfs/basefs) para poder construir el paquete modificado.