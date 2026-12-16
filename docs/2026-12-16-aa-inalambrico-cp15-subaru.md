# Android Auto inalámbrico en la HU GR86 — el stack existe en el paquete Subaru CP1.5

**Fecha:** 2026-12-16 · **Unidad:** GR86 2023, HU Denso CP1, `TG7CMM130-680`, EU.
**Pregunta (c0rnel):** *"el AA inalámbrico pasa por meter el paquete de subaru que tenemos del outback, creo"* — ¿puede la HU GR86 hacer Android Auto inalámbrico usando el paquete Subaru (Outback/CP1.5)?
**Fuentes:** rootfs Linux GR86 v14 (`/mnt/g86v14`), rootfs Linux F41/Subaru Fx1CMM (`/mnt/v14`), rootfs Linux **CP1.5** (`~/cp15-corpus/Linux_rfs.img`, montado temporalmente), QNX CP1.5 (`~/cp15-corpus/ifs-basefs`), paquetes `cp15_FM1WxM073-980.zip` (FM1W) e `intake.zip` (Fx1CMM16x). Sin flashear nada; todo offline.
**Convención:** **[V]** verificado en símbolos/strings · **[I]** inferencia · **[GAP]** sin evidencia.

## Veredicto rápido

**La hipótesis es sustancialmente correcta [V]:** el paquete **Subaru CP1.5 (plataforma FM1W)** sí contiene el **stack de Android Auto inalámbrico** que le falta a la GR86. La GR86 (y el F41/Subaru Fx1CMM) solo traen AA **por cable (USB/AOAP)**; el CP1.5 añade el **transporte TCP (WiFi)** + servicio WiFi + detección de features.

**Matiz importante [I]:** "meter el paquete" (flashear el firmware CP1.5/Outback entero en la HU GR86) **no es un drop-in seguro**: los códigos de plataforma QNX difieren (GR86 `TG7CMM`/`D8CP1M` vs CP1.5 `FM1W`/`CP15`) y son builds distintos. Lo realista es **portar los componentes de AA inalámbrico del CP1.5 a la GR86**, porque el **hardware subyacente es la misma familia** (ver §3).

---

## 1. Lo que tiene el CP1.5 (Subaru) y no tiene la GR86 [V]

Comparativa de las libs de Android Auto (lado Linux, `/usr/lib64/`):

| Componente | GR86 v14 | Subaru F41 (Fx1CMM) | **Subaru CP1.5 (FM1W)** |
|---|---|---|---|
| `libaoap.so` (AOAP/AOA USB) | ✔ | ✔ (md5 idéntico a GR86) | ✔ |
| `libaauto-aoap-transport.so` (transporte USB) | ✔ | ✔ (idéntico) | ✔ |
| **`libaauto-tcp-transport.so`** (transporte **TCP/WiFi**) | ✘ | ✘ | **✔** |
| **`libTelWifiServicesvcontainer.so`** (servicio WiFi) | ✘ | ✘ | **✔** |
| **`libfeature-discovery.so`** (detección de features) | ✘ | ✘ | **✔** |
| `libaauto-btrfcomm-msghandler.so`, `libaauto-audio-codec.so`, `libaauto-uspi-video.so` | ✘ | ✘ | ✔ |
| QNX: `WifiReconnectingStatusProperty` (servicio AA) | ✘ | ✘ | **✔** |

### 1.1 `libaauto-tcp-transport.so` — el transporte AA por TCP [V]
Símbolos: `adit::aauto::TcpTransport` con `read(char*, unsigned long)`, `write(char const*, unsigned long)`, `abortReads()`, `validateTransfer(int, int, bool)`, constructor `TcpTransport(int fd, std::shared_ptr<GalReceiver>)`. Strings: `TcpTransport::%s() write nothing to socket %d`, `read nothing from socket %d`, `Timeout ... during write/read`, `Error ... during write`. Classes `GalReceiver`, `GalReaderThread`, `GalWriterThread`, `GalReceiverTransportStatus` (**"Gal"** = codename del receptor AA). DLT context `aauto_transport`.
→ Es un **transporte de AA sobre socket TCP** (fd + read/write): el canal que lleva los datos de AA cuando se conecta **por WiFi** en vez de por USB. namespace `adit::aauto` = la plataforma ADIT.

### 1.2 `libTelWifiServicesvcontainer.so` — el servicio WiFi [V]
`TelWifiService` / `TelWifiServiceService` con operaciones: `AutoConnectToPreferredWiFiAP_SetOps` (auto-conexión a un WiFi AP preferido), `GetapConnectedDeviceStatus`/`SetapConnectedDeviceStatus` (estado de dispositivos conectados al **AP de la HU**), `GetcnctApStatus`/`SetcnctApStatus` (estado de conexión al AP), `WifiApChannelReqOps` (canal del AP), tipo `WifiAPType_t`.
→ La HU puede actuar como **punto de acceso WiFi** (el teléfono se asocia a la HU) y/o **cliente** (auto-conectar a un AP preferido, p. ej. el hotspot del teléfono). Es la capa de conexión WiFi sobre la que corre el transporte TCP de AA.

### 1.3 QNX: `WifiReconnectingStatusProperty` en el servicio Android Auto [V]
El `libAndroidAutoServicesvcontainer.so` del CP1.5 (QNX) expone, además de `EnableAOAP`/`DisableAOAP`/`PermittedAOAPDevice`/`NotifyAndroidAutoDeviceConnection` (como la GR86), una **`WifiReconnectingStatusProperty`** (lado `_s` y `_u`) + `ConnectionState`. → El servicio AA de QNX tiene estado de **reconexión WiFi** — confirmación lado QNX de que el AA inalámbrico es una función de primera clase en CP1.5.

### 1.4 `libfeature-discovery.so` — detección de soporte [V]
`adit::uspi::FeatureDiscovery` / `FeatureDiscoveryImpl` (`start()`, `IFeatureDiscoveryCb`, `mUseCount`). **USPI** = Unified Smartphone Projection Interface. → Mecanismo para **descubrir qué proyecciones (AA/CarPlay, cable/inalámbrico) soporta** la unidad/vehículo; probablemente lo que activa o no el modo inalámbrico según configuración.

## 2. Lo que la GR86 tiene (solo cable) [V]

La GR86 (v11 la unidad del usuario; v14 la última) y el Subaru F41 traen el stack AA **solo USB**: `libaoap.so` (AOA sobre libusb: `Claiming USB interface`, `No USB endpoints found`, `AOAP protocol version`), `libaoap-usb-discoverer.so` (`SPI USB Discoverer`), `libaauto-aoap-transport.so` (`Switch to accessory mode`). **No existe** `libaauto-tcp-transport.so` ni `libTelWifiServicesvcontainer.so` ni `WifiReconnectingStatus`. Búsqueda de `wireless`/`wifi`/`wfd`/`miracast`/`p2p`/`tcp` en el stack AA de GR86/F41 = 0 transporte inalámbrico. La HU **sí tiene hardware WiFi** (`libwpa_client.so`, `libWifiHotspotServicesvcontainer.so`, `libConnectionServicesvcontainer.so`) pero **no cableado a Android Auto**.

## 3. Hardware: misma familia Denso CP1 / plataforma ADIT [V]

La razón por la que portar es realista: **GR86 y CP1.5 comparten plataforma base.**

- **Linux (ambos):** `ID="mel-automotive-adit"`, `NAME="ADIT embedded Linux Platform - Genivi6 - MGC drop COS2"`, kernel `4.9.52-i915-gvt_qnx-*` (Intel **i915**/Apollo Lake, x86), QNX-integration `inte-qnx_g27.5-G3-MC0`. Difiere solo el hotfix: GR86 `'1606'` vs CP1.5 `'2403'`.
- **QNX:** GR86 = familia **CP1** (`D8CP1M`, `TG7CMM`/`T47CMM`); CP1.5 = **CP1.5** (`CP15_SL_mid_qnx_*_build`, `FM1W`, paquete `FM1WMX073-905`, `Copyright (C) DENSO CORPORATION`). Misma casa (Denso), misma familia CP1, generación siguiente (CP1.5).
- **namespace AA** `adit::aauto` / `adit::uspi` coincide con la plataforma ADIT de ambas.

→ Mismo SoC x86 Intel, mismo stack Linux (ADIT Genivi6), misma familia QNX Denso CP1. El WiFi de la HU existe en ambas (chip concreto [GAP]: no encontré directorio de driver WiFi suelto; pudo ser built-in del kernel o estar en otro sitio — **verificar**).

## 4. Evaluación: ¿"meter el paquete del Outback"? [I]

- **(a) Portar los componentes de AA inalámbrico del CP1.5 a la GR86 — vía realista.** Añadir al firmware GR86: `libaauto-tcp-transport.so`, `libTelWifiServicesvcontainer.so`, `libfeature-discovery.so` (+ dependencias `libaauto-btrfcomm-msghandler`, `libaauto-audio-codec`, `libaauto-uspi-video`), el cambio del servicio AA QNX (`WifiReconnectingStatus`), y la configuración WiFi AP. Es un **mod de firmware** (sustituir/añadir libs + reconfigurar), factible porque el hardware es la misma familia ADIT/CP1. Riesgo: dependencias de versión (las libs del CP1.5 son de otro build; podrían requerir otras libs del CP1.5 para arrancar).
- **(b) Flashear el firmware CP1.5/Outback entero en la HU GR86 — arriesgado.** Los códigos de plataforma QNX difieren (`TG7CMM` vs `FM1W`) y la config de vehículo (CAN, clúster, features, región) es distinta. Podría arrancar si la board ADIT es idéntica, pero hay alto riesgo de dejar la HU inutilizable (pantalla, CAN del GR86, cluster). **No recomendado sin verified hardware identity.**
- **(c) Desarrollar el stack desde cero — descartado.** No hace falta: el CP1.5 ya lo trae.

## 4bis. Viabilidad concreta del port (dependencias, chip WiFi, receiver) [V]

Investigación a posteriori para hacer el port accionable:

**Chip WiFi — IDÉNTICO en ambas [V]:** `etc/kmodule_loader_cfg/wifi-setup.conf` es el mismo en GR86 y CP1.5: módulo kernel **`mwifiex_pcie`** (Marvell 802.11EX por PCIe, `mlan*`), atributos `wireless root,root,755 /sys/class/net`. ambas tienen `cfg80211.ko`+`mac80211.ko`. → **El hardware WiFi de la GR86 es el mismo chip que el del CP1.5**: el AP WiFi / transporte TCP del AA inalámbrico tiene soporte físico en la GR86.

**Dependencias de las libs wireless (¿port aislado?) [V]:**
- `libaauto-tcp-transport.so` → NEEDED: `libaauto-receiver.so`, `libaauto-common.so`, `libdlt.so.2`, pthread/stdc++/gcc/c. **`libaauto-receiver.so` y `libaauto-common.so YA existen en la GR86.** Port casi aislado (1 fichero nuevo).
- `libTelWifiServicesvcontainer.so` → NEEDED: solo `libstdc++`/`libm`/`libgcc_s`/`libc`. **Port aislado** (1 fichero; el framework svcontainer ya está en la GR86 vía `libservice_container.so`).
- `libfeature-discovery.so` → NEEDED: `libdlt`, `libusb-1.0`, `libdevice-detector.so`, sistema. **La GR86 ya la tiene** (versión más vieja: 52.888 B vs 53.560 B CP1.5).

**PERO el receiver difiere y manda [V]:** `libaauto-receiver.so` GR86 = **1.903.592 B** vs CP1.5 = **2.119.664 B** (**+216 KB**). Símbolos extra del CP1.5: protobuf **`CarConnectedDevices`** (`google::protobuf::MessageLite`: `CopyFrom`, `SerializeWithCachedSizes`, `MergePartialFromCodedStream`…) = **gestión de dispositivos conectados por wireless** que el receiver GR86 no tiene. Ambos tienen la base `Transport` (`start`, `notifyStatus(GalReceiverTransportStatus)`, `readOrFail`, `writeOrFail`) y `TcpTransport` es subclase — pero **el receiver GR86 probablemente solo instancia el transporte USB (AOAP)**; para usar el TCP hay que reemplazar/actualizar el receiver al del CP1.5.

**Lista concreta de lo que hay que portar/mover a la GR86:**
1. `libaauto-tcp-transport.so` (nuevo, aislado).
2. `libTelWifiServicesvcontainer.so` (nuevo, aislado).
3. `libaauto-receiver.so` → **actualizar al del CP1.5** (añade `CarConnectedDevices` + selección de transporte TCP). *Riesgo: compatibilidad de versión/ABI con `libaauto-common` y el resto del stack AA de la GR86.*
4. `libfeature-discovery.so` + `libdevice-detector.so` → actualizar (la GR86 los tiene más viejos).
5. Lado QNX: `WifiReconnectingStatusProperty` en `libAndroidAutoServicesvcontainer.so` (servicio AA QNX del CP1.5).
6. Config WiFi AP (TelWifi) — `wifi-setup.conf` ya coincide; falta el config de habilitado.

**Riesgos [I]:** (a) el receiver del CP1.5 puede requerir otras libs del CP1.5 (verificar `CarConnectedDevices`/protobuf contra `libaauto-common` GR86); (b) el cambio QNX (WifiReconnectingStatus) implica reconstruir/parchar el servicio AA QNX; (c) **no sé cómo se habilita el modo inalámbrico** (config/manifest/VIN que lee `FeatureDiscovery` para elegir wireless vs USB) — [GAP]; (d) es un mod de firmware → riesgo de brick (dump original de respaldo, CONTRIBUTING §5).

## 4ter. Mecanismo concreto del AA inalámbrico (hostapd AP + telwifi + TCP) [V]

Flujo inalámbrico completo, identificado:

- **La HU como AP WiFi vía `hostapd`**, con configs dedicadas: `/etc/hostapd/aauto-hostapd.conf` (AA inalámbrico) + `/etc/hostapd/cplay-hostapd.conf` (**CarPlay** inalámbrico — el CP1.5 también trae wireless CarPlay).
- **DHCP vía `dnsmasq`**: `/usr/etc/telwifi/dhcpd-telwifi.conf` (asigna IP a la red del AA).
- **Componente `telwifi`** (IAS): `start_telwifi_service.sh` / `stop_telwifi_service.sh`, `libTelWifiServicesvcontainer.so` (svcontainer, mensajes json), manifest `component_manifests/telwifi.xml`, `platform/poweroff/telwifi.sh`. Helpers: `kns_wifi_setup.sh`/`kns_wifi_teardown.sh`, `proc_wifi`, `wpa_passphrase`.
- **Teléfono → AP WiFi de la HU → AA por TCP** (`libaauto-tcp-transport.so`).
- **FeatureDiscovery** (`adit::uspi`): usa **transporte USB** (libusb: `UsbTransport`, `libusb_get_device_list`, `connect`/`disconnect`, `DeviceInfo`) para **descubrir el teléfono/dispositivo conectado** → determina soporte de proyección. Event-driven (epoll + `IFeatureDiscoveryCb`).
- HMI: `VIEW_MODE_WIFI_SETTING.swf` (pantalla de ajuste WiFi).

**La GR86 ya tiene la infraestructura base [V]:**
- **Mismo chip WiFi** (`mwifiex_pcie` Marvell PCIe) + **`hostapd`/`dnsmasq`/`wpa_supplicant`/`hostapd_cli` presentes** → capacidad AP existe.
- Pero la GR86 los usa para un **WifiHotspot genérico** (`libWifiHotspotServicesvcontainer.so`, `ConnectedDevicesInfo_Query`), **no** para AA/CarPlay inalámbrico: **no tiene** `aauto-hostapd.conf`/`cplay-hostapd.conf`, ni componente `telwifi`, ni `libaauto-tcp-transport.so`.

**Lista de port refinada (GR86 ← CP1.5):**
1. Componente **telwifi**: `start/stop_telwifi_service.sh`, `libTelWifiServicesvcontainer.so`, `/usr/etc/telwifi/dhcpd-telwifi.conf`, `component_manifests/telwifi.xml`, `platform/poweroff/telwifi.sh`.
2. Configs **hostapd**: `/etc/hostapd/aauto-hostapd.conf` (+ `cplay-hostapd.conf` para CarPlay inalámbrico).
3. `libaauto-tcp-transport.so` (nuevo) + `libaauto-receiver.so` (actualizar: transporte TCP + `CarConnectedDevices`).
4. `libfeature-discovery.so` + `libdevice-detector.so` (actualizar).
5. Lado QNX: `WifiReconnectingStatusProperty` (servicio AA).
6. *La GR86 ya trae:* hostapd/dnsmasq/wpa_supplicant, mismo chip WiFi, framework svcontainer, `libaauto-receiver`/`common` base.

**Hueco de habilitado restante [GAP]:** cómo decide la HU arrancar el AP inalámbrico del AA (`aauto-hostapd`) vs el hotspot genérico — probablemente FeatureDiscovery detecta un teléfono con soporte wireless → lanza `telwifi`; o hay un ajuste/config. Falta RE del flujo de arranque (`start_telwifi_service.sh`, quién lo invoca, trigger FeatureDiscovery→telwifi).

## 5. Huecos y siguientes pasos [GAP]

1. **¿El CP1.5 (FM1W) es exactamente el Outback?** El `REPRO_MNG.csv` no lista nombre de modelo (solo MSOC `FM1WHM/FM1WMM/FM1WBM/FM7WHM`, part numbers `468700420-446`, grades Base/Mid/High). Hay que confirmar qué modelo lleva este paquete (Outback / Legacy / Ascent). El usuario lo asocia al Outback.
2. ~~**Chip WiFi de la GR86 vs CP1.5**~~ **RESUELTO [V]:** idéntico — `mwifiex_pcie` (Marvell PCIe), mismo `wifi-setup.conf`, ambos con `cfg80211/mac80211` + `hostapd/dnsmasq/wpa_supplicant`. El AP/TCP tiene soporte físico en la GR86.
3. **Trigger de habilitado del AP inalámbrico:** el mecanismo ya está identificado (§4ter: hostapd `aauto-hostapd.conf` + `telwifi` + dnsmasq + TCP). Queda RE de **quién/qué arranca `start_telwifi_service.sh`** y cómo se decide wireless vs hotspot genérico (¿FeatureDiscovery detecta teléfono wireless → lanza telwifi? ¿ajuste de usuario? ¿option coding?). RE de `start_telwifi_service.sh` + el connection manager + `libfeature-discovery`.
4. ~~**Dependencias de las libs TCP/WiFi**~~ **CASI RESUELTO [V]:** `libaauto-tcp-transport.so` → solo `libaauto-receiver`+`libaauto-common` (la GR86 los tiene) + sistema; `libTelWifiServicesvcontainer.so` → solo libs de sistema. **Port aislado**, PERO el `libaauto-receiver` del CP1.5 (+216 KB, `CarConnectedDevices`) debe actualizarse → verificar ABI del receiver CP1.5 contra el stack AA de la GR86 (queda como riesgo, §4bis).
5. **Identity de hardware QNX:** ¿la board QNX de la GR86 (TG7CMM/D8CP1M) es la misma que la del CP1.5 (FM1W)? Mirar device tree / particiones / SoC. Condiciona la vía (b).
6. **Prueba en banco:** montar el CP1.5 (o portar las libs) y verificar si la AA inalámbrico arranca + empareja. **Con dump original de respaldo (CONTRIBUTING §5).**

## 6. Implementación concreta del AA inalámbrico (CP1.5) [V]

Desglose de cómo funciona de verdad, leído de scripts/configs/binarios:

**AP WiFi (hostapd):**
- `start_telwifi_service.sh`: crea `/data/telwifi` + `/tmp/telwifi` (owner `ivilinux`) y lanza **`/usr/bin/proc_wifi`**. `stop_telwifi_service.sh`: mata `proc_wifi`.
- **`proc_wifi`** = el **daemon del servicio TelWifi** (svcontainer: enlaza `libTelWifiServicesvcontainer.so`, `sc::ServiceFacade::Start`, `dlt_register_app`). Implementa `TelWifiServiceService` con: `_WifiScanResultReq` (scan), `_WifiCnctApReq`/`_WifiCnctApWithPbcReq` (conectar a AP, **con WPS PBC** = Push Button Connect), `_WifiCnctApStatus`, `_WifiCnctInfo`, `WifiFactoryTest`, `WifiMode_t`/`_WifModeConfig`, `WifiAPType_t`, `_WifiApChannel_t`, `AutoConnect…`. → Modo AP (hostapd) + modo cliente (conectar a AP/teléfono) + test de fábrica + antenas.
- **`/etc/hostapd/aauto-hostapd.conf`** (AP de Android Auto): `interface=wlan0`, `driver=nl80211`, **`ssid=AAUTO-WiFi`**, `hw_mode=g` (2.4GHz), `ieee80211n=1`, `channel=6`, `country_code=DE`, **`wpa_key_mgmt=WPA-PSK`, `wpa_passphrase=aauto1234`, `wpa=2`** (WPA2-PSK, contraseña `aauto1234`), `wpa_pairwise=TKIP`, `rsn_pairwise=CCMP`.
- **`/etc/hostapd/cplay-hostapd.conf`** (AP de CarPlay): `ssid=CarPlay-WiFi`, mismo canal/modo, + **`vendor_elements=dd4b…`** que contiene el ASCII **"ADIT-CarPlay-Model"**/"ADIT" = *vendor information elements* de CarPlay (así el beacon anuncia soporte CarPlay wireless), `interworking=1`, `venue_group=10` (Vehicular), `venue_type=1` (Automobile), `ctrl_interface=/var/run/hostapd`.
- **DHCP (dnsmasq), `/usr/etc/telwifi/dhcpd-telwifi.conf`:** dos subredes — **CarPlay `192.168.50.0/24`** (rango .2–.102, router .1) y **AndroidAuto `192.168.60.0/24`** (rango .2–.102, router .1, `option vendor-encapsulated-options "ANDROID_METERED"` = red metered para Android).

**Flujo:** la HU levanta el AP `AAUTO-WiFi` (hostapd, WPA2 `aauto1234`) + DHCP dnsmasq (192.168.60.x) → el teléfono se asocia a ese WiFi → Android Auto corre **por TCP** (`libaauto-tcp-transport.so`) sobre esa red. CarPlay Wireless igual con `CarPlay-WiFi` + 192.168.50.x. `proc_wifi` (TelWifi) orquesta AP/cliente/scan/WPS.

**Scripts de plataforma (`kns_wifi_*`, también en GR86):** `kns_wifi_setup.sh`/`kns_wifi_teardown.sh` cargan/descargan el módulo WiFi **`wlan.ko`** (`/home/root/wlan.ko`, rmmod/insmod con reintentos). `kns_wifi_recv.sh` = test de recepción WiFi de fábrica (RSSI, antenas 1/2, freq 2412).

**GR86 vs CP1.5 — qué tiene cada una [V]:**
- La GR86 **ya trae** `cplay-hostapd.conf` + `cplay-dhcpd.conf` **idénticos** al CP1.5 (AP `CarPlay-WiFi`, mismos vendor-elements) + `dhcpd-hostapd.conf` (subred `10.0.0.0/24`, router `10.0.0.1`, WPAD) + scripts `kns_wifi*` + `hostapd`/`dnsmasq`/`wpa_supplicant`.
- La GR86 **NO trae**: `aauto-hostapd.conf`, componente `telwifi`/`proc_wifi`, `libaauto-tcp-transport.so`, ni `libTelWifiServicesvcontainer.so`. Tampoco lib de transporte CarPlay-wireless visible (`libcarplay-*` = ail/uspi-touch/composite, sin tcp/wifi).
- → La infraestructura AP WiFi de la GR86 existe (hostapd + config CarPlay), pero **le faltan las piezas del AA inalámbrico** (config AA + TelWifi/proc_wifi + transporte TCP + receiver actualizado).

**Discrepancia de chip WiFi — verificar [GAP]:** `wifi-setup.conf` (kmodule_loader_cfg) dice `mwifiex_pcie` (Marvell PCIe) en **ambas**, pero la GR86 trae `unifi_sdio.ko` + `csr_wifi_application` + `kns_wifi.sh` (que hace `modprobe unifi_sdio` vía bridge hydra `/dev/ttyS1` + `csr_wifi_application --wifi-on --wifi-address 00:02:5b:77:88:99`), y el **CP1.5 no tiene** csr/unifi. No encontré `mwifiex_pcie.ko` en los módulos de la GR86. → **Confirmar el chip/driver WiFi real de la GR86** (¿Marvell mwifiex_pcie o CSR/unifi_sdio?) — condiciona que hostapd AP funcione igual. La presencia de `cplay-hostapd.conf` en la GR86 sugiere que su WiFi sí soporta AP.

## 6bis. Trigger de arranque + base de firmware compartida + corrección chip WiFi [V]

**Trigger de arranque del AP inalámbrico — RESUELTO:** `telwifi` lo lanza el **PRCM component launcher** vía `usr/etc/prcm/component_launcher_static_startup_*.xml` (variantes kenpro/accon/emergency/canwakeup). Bloque del componente: `<name>telwifi</name>`, `groupOperation=eComponentGroupDefault`, `startupPhase=StartupPhase2nd`, `priority=100`, `requestPowerEvents=271` (+ bloque de shutdown `PrepareComponentShutdown1st`). No es "FeatureDiscovery decide": el launcher arranca telwifi estáticamente en la fase de startup; FeatureDiscovery (match USB vendor/product/serial → "Switch to start AOAP") es la detección de teléfono **por cable**, aparte.

**La GR86 YA cablea telwifi en el arranque pero le faltan los ficheros [V — clave]:** los `component_launcher_static_startup_*.xml` de la **GR86 contienen el bloque `telwifi` idéntico** al CP1.5, **pero `find` de `*telwifi*`/`proc_wifi` en la GR86 = vacío** (no hay binario ni librería). → **El firmware GR86 es una variante "USB-only" de la misma base que el CP1.5**: el *wiring* de arranque del componente inalámbrico está, se les quitaron los ficheros del componente (proc_wifi, libTelWifiServicesvcontainer, aauto-hostapd.conf, libaauto-tcp-transport). **Habilitar AA inalámbrico en la GR86 = re-añadir esos ficheros** (el launcher ya los espera); no hay que tocar el arranque.

**Base de firmware compartida GR86 ↔ CP1.5 [V]:** los configs PRCM de arranque listan prácticamente los mismos componentes en ambas: `beep, key, system_setting_service, stc, voiceout, audioapp, du, modemediator, `**`adobeair`**`, ViewManager, dsrcservice, naviservice, drl, tilt, ShortcutService, tel, carplay_ps, connectmanager, def_checker, vr_ddfw, vr, vrh, `**`telwifi`**`, starlinkservice, TravelLinkService, tcf_network_manager…`. Diff: CP1.5 añade `appsutilityservice`, `valetmode`; GR86 añade `tcf_smartphone_networkmanager`, `tcf_dcmbridge`. Misma casa/denso/ADIT, misma arquitectura de componentes IAS+PRCM.

**CORRECCIÓN del chip WiFi [V]:** antes dije "mismo chip WiFi (mwifiex_pcie)". **Falso — corrección:**
- **GR86 = CSR (Cambridge Silicon Radio) vía SDIO:** el binario `kns_wifi` de la GR86 está lleno de símbolos **`CsrWifiHip*`/`CsrSched*`/`WCM`** (driver WiFi CSR), trae **`unifi_sdio.ko`** + **`csr_wifi_application`**, y `kns_wifi.sh` hace `modprobe unifi_sdio` (vía bridge hydra `/dev/ttyS1`) + `csr_wifi_application --wifi-on --wifi-address 00:02:5b:77:88:99`.
- **CP1.5 = otro WiFi (no CSR):** su `kns_wifi` **no** tiene símbolos CSR, **no** trae `csr_wifi_application` ni `unifi_sdio.ko`; `wifi-setup.conf` dice `mwifiex_pcie` (Marvell, quizá built-in del kernel).
- `wifi-setup.conf` (`mwifiex_pcie`) es idéntico en ambas pero **no refleja el chip real de la GR86** (CSR) — es template/config de otro variant o no se usa en la ruta real (la GR86 inicializa con `kns_wifi.sh`/CSR).
- **Ambas soportan hostapd AP** (`cplay-hostapd.conf` idéntico + `WifiHotspot` + hostapd/dnsmasq presentes + cfg80211/mac80211) → el port del AA inalámbrico sigue siendo viable, pero **verificar en banco el comportamiento AP del chip CSR de la GR86** (no es el mismo driver que el del CP1.5).

**Motor de los `.swf` = Adobe AIR [V]:** el componente **`adobeair`** está en el arranque de ambas; `usr/etc/adobeair/etc/air_hibernation.dat.lz4` existe; y el XML embebido de los `VIEW_MODE_*.swf` lleva metadata **`asc:compiler`** (compiler Adobe) + **`rdf:RDF`/`dc:format`** (XMP). → Las vistas HMI/fondos son **apps Adobe Flash/AIR**; los fondos son assets Flash dentro del `.swf`. Cambiar fondo = editar el `.swf` (tooling Flash/AIR o editor SWF) y sustituir el asset.

## 7. Formato de los fondos/vistas HMI (.swf) [V]

Los `VIEW_MODE_*.swf` de `usr/etc/hmi_contents/` son **Flash SWF sin comprimir**: cabecera **`FWS`** (`46 57 53`) + byte versión (`0x15`=21) + longitud u32 LE; el payload lleva metadata XMP **`asc:compiler`** (compiler Adobe) + `rdf:RDF`/`dc:format`. Companion `VIEW_MODE_*-app.xml` = descriptor de app. **Motor de render confirmado [V]: Adobe AIR** (componente `adobeair` en el arranque + `usr/etc/adobeair/etc/air_hibernation.dat.lz4`). → Los fondos/pantallas son **apps Adobe Flash/AIR**; los fondos son assets Flash (bitmaps/imágenes, refs `background`/`image`/`Asset` en el contenido) dentro del `.swf`. Personalizar fondos = **editar el `.swf`** (tooling Flash/AIR o editor SWF) y sustituir el asset, o sustituir por un `.swf` propio. Renderizado en pantalla por AnimationManager/windowrouter vía QNX screen+EGL/GLES.

## 8. Archivos/paquetes implicados

- `~/fw-intake/cp15_FM1WxM073-980.zip` — paquete **CP1.5/FM1W** (Subaru): `MSOC/FM1WBM|FM1WHM|FM1WMM/ALLUPD-NAVI.pkg` + `CID/F61GBC|F61GHC`. **Contiene el stack de AA inalámbrico.**
- `~/fw-intake/intake.zip` — paquete **Subaru Fx1CMM16x** (Version14 RC2404): `MSOC/F41CMM|FG1CMM|FJ1CMM` (+ variantes T = Toyota). AA **solo USB** (igual que GR86).
- `~/fw-intake/gr86_rb_update_*_GR86_HU_A_11..14.zip` — paquetes GR86 (AA solo USB en v11–v14).
- `~/cp15-corpus/Linux_rfs.img` — rootfs Linux CP1.5 (con `libaauto-tcp-transport.so`, `libTelWifiServicesvcontainer.so`, `libfeature-discovery.so`).
- `~/cp15-corpus/ifs-basefs/usr/lib/libAndroidAutoServicesvcontainer.so` — QNX CP1.5 (con `WifiReconnectingStatusProperty`).
