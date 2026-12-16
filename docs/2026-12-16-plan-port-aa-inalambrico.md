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
| 13 | `/usr/lib64/libValetModesvcontainer.so` | modo vallet (NEEDED de `proc_wifi`) | ✗ falta |
| 14 | `/usr/lib64/libwpa_ctrl.so` | control wpa_supplicant (NEEDED de `proc_wifi`) | ✗ falta |
| 15 | `/usr/lib64/libexfm.so` | estado de energía EXFM (NEEDED de `proc_wifi`) | ✗ falta |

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

## Qué queda por investigar (GAPs) — cierre de la primera ronda

1. ~~NEEDED completos de `proc_wifi`~~ **CERRADO [V]:** NEEDED = system libs + `libglib-2.0`, `libdlt`, `libprcm`, `libpdm`, `libstc_if`, `libservice_container`, **`libTelWifiServicesvcontainer`** (port), `libConnectionServicesvcontainer` ✔GR86, **`libNetworkManagersvcontainer` ✔GR86**, `libCarPlayServicesvcontainer` ✔, `libDiagCoreServicesvcontainer` ✔, **`libNetworkManagerBridgesvcontainer` ✔GR86**, **`libValetModesvcontainer` ✗**, **`libwpa_ctrl` ✗**, **`libexfm` ✗** → 3 ficheros nuevos añadidos a la tabla (13–15). Las system libs (`librt/libdl/libpthread/libm/libc/libgcc_s`) no aparecieron en el find del rootfs — verificar con `ldd` en banco (falsos negativos probables; el rootfs arranca).
2. **Elección TCP vs USB — PARCIAL [V]:** el receiver **NO enlaza** los transports (`NEEDED` = solo `libssl/libprotobuf/libstdc++/pthread/crypto/gcc/c`); los transports se cargan por **`dlopen` en runtime** (`dlopen success(lib=%s)`; literal `libipod-iap2-transport.so` en `proc_tel`; los `libaauto-*-transport.so` dependen del receiver — `Transport::start()` exportado — dependencia inversa). El **punto exacto de selección** (¿dlopen según config/feature?) requiere desensamblar `proc_tel`/la app AA — queda abierto.
3. **Emparejamiento wireless — PARCIAL [V]:** el receiver CP1.5 implementa protobuf **`BluetoothPairingRequest`/`BluetoothPairingResponse` + `BluetoothPairingMethod`** → el emparejamiento inalámbrico va por **Bluetooth** (patrón Google wireless AA: BT pairing → WiFi). Flujo exacto (¿qué dispara el pairing? ¿persistencia del teléfono emparejado?) queda abierto.
4. ~~Mapear offsets/particiones~~ **CERRADO [V]:** los ficheros Linux van **dentro de la imagen rootfs ext4** que hay dentro del pkg `ALLUPD-NAVI.pkg` (4,3 GB) bajo `MSOC/TG1CMM/` (y `T41CMM/`) del zip de update GR86; los QNX en las imágenes IFS del mismo pkg; desempaquetar/reempaquetar con los tools existentes (`tools/firmware/`, dump-pkg + carve). El mod = reemplazar ficheros dentro de esas imágenes y revalidar hashes (`check_pkg`).