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
| 16 | `/usr/bin/androidauto_ps` | **app AA** — el orquestador: enlaza AMBOS transports (aoap+tcp) y lleva `CAndroidautoWirelessControl`/`CAndroidautoUsbControl` | ✔ solo-USB (falta rama wireless) → **actualizar** |
| 17 | `/usr/lib64/libaauto-btrfcomm-msghandler.so` | handler BT RFCOMM del pairing wireless (ausente en GR86) | ✗ falta |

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
2. ~~Elección TCP vs USB~~ **CERRADO [V]:** la selección vive en **`androidauto_ps`** (la app AA). El binario CP15 enlaza **ambos** transports por `DT_NEEDED` (`libaauto-aoap-transport.so` + `libaauto-tcp-transport.so`; el de la GR86 solo el USB) y lleva **dos clases de control**: `CAndroidautoUsbControl` (AOAP) y **`CAndroidautoWirelessControl`** — máquina de estados wireless: `WifiModeChange(RetryTO/TimeoutHandler)` → `WifiConnectStatusTimeout` → `WifiWateGALDiscoveryTimeout` (**GAL discovery** = encuentra el receptor AA en la red WiFi) → `WifiVideoSinksetupCallbackTimeout` → **`StartAASession_Wireless`** + `PingCheckRetry`/`noPingResponseCount` (keepalive). Se apoya en el servicio TelWifi (`GetWifiAPInformation`, `GetWifiApIpAddrandIfNameInformation`, `NotifyWifiModeChange`) y consulta **`GetSTCParam: dest_part_no`** (parámetros de vehículo vía STC — *posible gate por variante/grade*: si el part number de la GR86 deshabilita wireless, habrá que parchear ese check). → fichero 16 añadido al plan.
3. ~~Emparejamiento wireless~~ **CERRADO [V]:** el flujo vive en **`adit::aauto::BtRfCommMsgHandler`** (`libaauto-btrfcomm-msghandler.so`, CP15-only → fichero 17): el teléfono emparejado por BT abre el canal **RFCOMM** del perfil AA → pide WiFi (`handleWiFiInfoRequest`) → la HU contesta **`sendWifiInfoResponse(SSID, passphrase, IP, puerto)` por Bluetooth** (las credenciales del AP `AAUTO-WiFi`) → `sendWifiStartRequest/Response` arranca el AP (TelWifi/hostapd) → el teléfono se asocia al AP, dnsmasq le da IP (`192.168.60.x`) → sesión AA por TCP (`TcpTransport` + `GAL discovery` + video sink + pings). El receiver de la GR86 ya trae los protos (`BluetoothPairing*`, `WifiDiscovery`: 88 vs 91 hits — casi idénticos), luego el pairing no exige parchear protobufs del receiver; faltan la app (fichero 16) y el handler BT (17). Ver en banco: si el teléfono inicia el RFCOMM por sí solo (BLE/pairing previo) o si hace falta un primer USB (`NotifySetUSBSerialNumWithUSB` sugiere sincronizar IDs por USB también).
4. ~~Mapear offsets/particiones~~ **CERRADO [V]:** los ficheros Linux van **dentro de la imagen rootfs ext4** que hay dentro del pkg `ALLUPD-NAVI.pkg` (4,3 GB) bajo `MSOC/TG1CMM/` (y `T41CMM/`) del zip de update GR86; los QNX en las imágenes IFS del mismo pkg; desempaquetar/reempaquetar con los tools existentes (`tools/firmware/`, dump-pkg + carve). El mod = reemplazar ficheros dentro de esas imágenes y revalidar hashes (`check_pkg`).