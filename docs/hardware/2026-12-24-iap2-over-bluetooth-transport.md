# iAP2 over Bluetooth — transport map of the Denso CP1 HU

**Unit:** Toyota GR86 (EU owner unit `TG7CMM130-680`; analysis base US v14 `TG1CMM160-980`) · **Date:** 2026-12-24
**Method:** offline static analysis of the local firmware corpus (binutils/strings/decompiler); nothing booted, flashed, or contacted.
**Convention:** [V] verified · [I] inference · [GAP] undecidable statically · [E] external claim.
Companion living docs: [hardware](../hardware/README.md) / [wireless-aa](../wireless-aa/README.md).

# iAP2 over Bluetooth (RFCOMM) — static RE of the GR86 HU transport

Date: 2026-12-24. Method: static analysis only (binutils + strings + decompiler), no device contact, no exploit tooling. Builds compared: the A14 disassembly corpus and the v14 US rootfs tree (local corpus mounts). Complements [2026-12-19-iap2-filetransfer-heap-overflow.md](2026-12-19-iap2-filetransfer-heap-overflow.md) (USB-verified) and [wireless-aa README](../../wireless-aa/README.md).

## Verdict (short)

iAP2 **can** be carried over Bluetooth on this platform: the HU ships a complete, wired-in BT transport chain (iap2_service → unix socket → proc_tel AAAM/RfcomGw → CSR Synergy RFCOMM/SPP server stack), and the BT branch feeds the **same** transport-agnostic linklayer in `libipod-iap2-linklayer.so` that contains the FileTransfer heap overflow. The FileTransfer vulnerability is therefore transport-agnostic by construction. The open question is not the plumbing but the trigger: what makes `iap2_service` instantiate transport type 4 (BT) in the stock vehicle flow.

## 1. BUILD MAPPING — v14 ships the identical plugin set [V]

- v14 plugin set lives in `/lib64/` (not `/usr/lib64`): `libipod-iap2-linklayer.so`, `-interface.so`, `-session.so`, `-transport.so`, `-usb-gadget.so`, `-usb-role-switch.so`, `-ffs-gadget.so`, `libipod-iap2_usb_device_mode_plugin.so`, `_usb_host_mode_plugin.so`, `_over_carplay_plugin.so`, `libipod-iap2-dlt_logging.so`, `libipod-iap2_test_utility.so`, and **`libipod-iap2_bluetooth_plugin.so`** [V].
- **Byte-identical to the A14 corpus**: `libipod-iap2_bluetooth_plugin.so` md5 `3dc86daba02bf83af7e48d9527ef2bc3` matches A14 `1678-...fac3ea5f12.elf`; `libipod-iap2-linklayer.so` md5 `8c6a29184a94db2360d9544cb7d60132` matches `1706-...520b6949b8.elf`. All RE on either build applies to both [V]. (Several v14 files carry a May-2024 timestamp — an MR3_2404 refresh — but content is unchanged for these two.)
- **`libiap2datacomm.so` is a symlink to `libipod-iap2_bluetooth_plugin.so`**, and the plugin's SONAME is `libiap2datacomm.so` [V]. In this build the "datacomm" library IS the BT plugin; `Iap2datacomm_socketClient_*` symbols live inside it.
- Loader: `/lib/systemd/system/iap2_service.service` → `ExecStart=/bin/iap2_service` [V]. `/bin/iap2_service` DT_NEEDEDs the whole set **including `libipod-iap2_bluetooth_plugin.so`** directly (no dlopen; the `.so` name strings in the binary are the DT_NEEDED/`.dynstr` entries at 0x82656e etc.) [V]. `/bin/iPodPlayerCore.out` links the same set plus `libipod-bt-com.so` (legacy iAP1/iPod path) [V].
- Smoketests (`/opt/platform/ipod-iap2_service{-host,-gadget,}-smoketest.sh`, `ipod-iap2_service_smoketest.out <role>`) only exercise roles `gadget` and `host` — USB only; **no BT smoketest role exists** [V]. Absence from the smoketest is not evidence of absence from the product (see below).

## 2. SERVER vs CLIENT — the HU is the RFCOMM server; the phone connects in

### HU-side chain [V], layer by layer

1. **BT plugin = AF_UNIX client.** `iAP2DATACOMM_manager_InitBT` (0x300e6022f0, version string "16DOP_V0002 2016/04/10") installs a func table (open/close/read/write/hdlevent/getfds/ioctl/property = `iap2datacomm_manager_*` 0x300e601360–0x300e6024a0). `Iap2datacomm_socketClient_Open` (0x300e602650) calls `socket(1,1,0)` = **AF_UNIX, SOCK_STREAM**, builds `sun_path` from immediates 0x4141412f706d742f "/tmp/AAA" + "M_plugin" + "_soc" + "k" → **`/tmp/AAAM_plugin_sock`**, `connect()`, 30 s `select` fallback, `getsockopt(SOL_SOCKET, SO_ERROR)`. It has **no** `bind`/`listen`/`accept` and no Bluetooth-family socket — the plugin never touches the BT air interface itself [V].
2. **`libaaam.so` is the unix-socket server.** `RfcomGw_socketcom_init` (0x3027c10fc0): AF_UNIX socket, SO_SNDBUF/SO_RCVBUF 0x10000, O_NONBLOCK, `unlink("/tmp/AAAM_plugin_sock")` (string at 0x3027c15561), `bind`, **`listen(fd, 20)`**. libaaam imports `socket/bind/listen/accept` [V]. The "AAAM" in the socket name is the library/service name.
3. **AAAM/RfcomGw runs inside `proc_tel`.** `/usr/bin/proc_tel` (708 KB, the tel/BT daemon) DT_NEEDEDs `libaaam.so` [V]. RfcomGw bridges the unix socket to the BT stack through the WCP async-com framework: `RfcomGw_asynccom_crehandle` (0x3027c0fbe0) → `WCP_asc_creh("/BTArbit/CP161", 1, …)` [V] — a channel on the "BTArbit" service (CP1xx = per-profile channels: libsppif uses CP162/CP164, libbtam lists CP100–CP172, plus `/BTStack/BT1`) [V].
4. **The BT stack terminates RFCOMM.** `libwcm.so` (loaded by proc_tel) embeds the **CSR Synergy BT host stack 19.0.0** — build paths `.../wcm/trunk/modules/synergy/bt/19.0.0/profile_managers/{cm,spp,handsfree,dun,obex,av,...}` incl. `csr_bt_cm_rfc_arrival_handler.c`, `sdp/sdp_sds.c` [V]. It contains RFCOMM **server** state machine strings (`rfc_af_server_connected`, `rfc_af_server_msc_response`, `rfc_af_server_par_neg_rsp`, …), `CsrBtSdcGetRfcommServerChannel` (SDP-published server channel), the SPP profile manager, and libbtam has "Accept Connect" log strings [V].
5. **The Apple iAP2-over-BT service UUID is in the BT stack library.** Byte pattern `00 00 00 00 de ca fa de de ca de af de ca ca fe` = UUID **00000000-deca-fade-deca-deafdecacafe** (the well-known Apple iAP2 Bluetooth service UUID) at file offsets **0x556ba0 and 0x653a40** in `libwcm.so` (the first adjacent to `wcm_gap_*` GAP-layer strings, the second inside a .data record table with pointers) [V for presence]. Static xrefs to these data addresses were not resolved (partial reference index) — which code consumes them is [I]: consistent with SDP record registration / inquiry-EIR payload for iAP2 over BT.

### Direction conclusion

The HU side is structured as **RFCOMM server + SDP advertiser** (Synergy `rfc_af_server_*`, server-channel API, iAP2 UUID in the stack lib, "Accept Connect" in the accessory manager) and everything below `/tmp/AAAM_plugin_sock` is server machinery. The iPhone initiates the Bluetooth connection to the accessory's iAP2 RFCOMM channel — the standard iAP2-over-BT direction [I]. A phone app that can speak iAP2 and open the UUID's RFCOMM channel would land in proc_tel's RfcomGw and be piped to iap2_service. [GAP] The actual server channel number (SCN) of the iAP2 SDP record was not extracted; [GAP] whether SDP registration happens unconditionally or only when an iPod/BT source is selected.

Second, independent consumer: the legacy iAP1/iPod player path. `libipod-bt-com.so` exports `RFCOM_manager_InitBT` (0x302f8023d0) / `Rfcom_socketClient_Open` (0x302f8026a0) and is a unix-socket client of **`/tmp/AAAH`**; imported by `libipod-trans.so` (`iPodBTComInit`) and `iPodPlayerCore.out` [V]. Server for `/tmp/AAAH` was not identified (only client-side copy of the string exists in the rootfs; the server likely builds the name dynamically) [GAP]. This is the audio-player iAP1-over-BT counterpart, separate from the iAP2 service chain.

## 3. SAME LINKLAYER → overflow is transport-agnostic [V]

Dispatch in `libipod-iap2-transport.so` (A14 base 0x300fa00000): `iAP2TransportInit` (0x300fa01660) jump table at 0x300fa02bec, indexed by transport type 0–5 (`cmp $0x5; ja default; jmp *%rdx` at 0x300fa016ef):

| type | target | init call |
|---|---|---|
| 1 | 0x300fa019f8 | `iPodiAP2USBHostComInit` (0x300fa019fc) |
| 2 | 0x300fa019d8 | `iPodiAP2USBDeviceComInit` (0x300fa019dc) |
| **4** | 0x300fa019b8 | **`iPodiAP2BTComInit`** (0x300fa019bc) |

[V] — transport type **4 = Bluetooth**. The BT plugin is `iPodiAP2BTComInit` → `iAP2DATACOMM_manager_InitBT` (same plugin, verified above).

Convergence [V]: the caller is `iAP2InitDeviceStructurePrivate` (sub_300f6050a0, `src/iap2_init.c`) in `libipod-iap2-interface.so`, at 0x300f605396; **after** `iAP2TransportInit` the code continues identically for all transports — auth-config selection (`iAP2SetAccessoryAuthConfig`), session setup, link attachment. The transport-specific object is only the datacomm func table (open/read/write/getfds/hdlevent); `libipod-iap2-linklayer.so` (iAP2Link*, incl. `iAP2LinkActionHandleData` 0x389d808d10 and the FileTransfer reassembly with the heap overflow documented 2026-12-19) is linked below the session for USB and BT alike, and bytes arrive via the same `iAP2GetPollFDs`/`iAP2HandleEvent` epoll loop in iap2_service [V structural; byte-flow equality I]. No transport-specific branch exists downstream of `iAP2TransportInit` in the traced path. Therefore the FileTransfer reassembly overflow is **reachable over BT** whenever an iAP2 session is carried over the BT transport — buffer sizing from first chunk, clamping only against the wire-declared total, and the realloc branch not resetting the received counter are transport-independent (see the 2026-12-19 doc for the mechanism).

Remaining gap [GAP]: what actually passes transport type 4 in the stock flow. `iap2_service` builds the device params through C++ (`adit::iap2service::DeviceConfig::initializeDevice`, vtable methods around 0x41b000–0x41e300) and imports `iAP2InitDeviceStructureService`/`iAP2InitDeviceConnection` (call site 0x40b87c/0x40b890); the constant selecting type 4 was not pinned down statically in the time budget. `recvBluetoothTransport` (0x300f60af70, interface lib) is the iAP2 *message* serializer for BluetoothTransport parameters (component IDs 0x13/3/0x14), i.e. the protocol-level support for telling the device "use BT", also imported by iap2_service. BT transport being wired in both the daemon and the message layer argues it is a live path (likely region/grade-gated or source-select driven), but "type 4 is reachable in production" stays undecidable from this pass.

## 4. UNDERLYING BT STACK AND GATES

- **Stack: CSR (Cambridge Silicon Radio) proprietary Synergy userspace stack 19.0.0**, compiled into `libwcm.so` inside `proc_tel` [V]. Transport to the CSR Synergy combo chip: **BCSP over UART** — `PSKEY_UART_CONFIG_BCSP`, `PSKEY_HOST_INTERFACE (BCSP)`, "BCSP 2000000 baud" strings in libwcm [V]; consistent with the wireless-aa finding of the BT UART `/dev/ttyS1` (loaded at 921600 by the kenpro path, stock BCSP baud 2000000). libaaam also references `/dev/BT` (0x3027c1480a, in `Aaam_ipod_iPodPlayerDeviceDetection` 0x3027c0f700) [V].
- **Not BlueZ.** BlueZ userspace exists on the rootfs (`/usr/libexec/bluetooth/bluetoothd`, `bluetoothctl`, `obexd`, pulse/gstreamer bluez5 modules, `/etc/bluetooth/{input,network}.conf`) but there is **no bluetoothd service unit** (only `btaudio.service` → `btaudio_ps`, a CSR-stack A2DP sink client, and a dbus-activated `obex.service`) [V]. None of proc_tel's BT libs (`libbtam/libbtmm/libbtms/libsppif/libbtavm`) link `libbluetooth.so` or import SDP symbols [V]; no `org.bluez`/`ProfileManager1` strings outside BlueZ's own components [V]. BlueZ here is vestigial/optional; the RFCOMM/SPP/iAP2 path is entirely the CSR stack.
- **Gates/config**: `pfcfg` `IPOD_AUTH.cfg` (I2C auth coprocessor) and `IPOD_CTRL.cfg` (USB HID + token/accinfo constants) contain **no BT transport entries** [V]; `ipod_ps.config` is logging-only [V]; `component_manifests/ipod.xml` is IPC wiring only [V]. iap2_service links `libconfig.so.9` and `libpfcfg.so`, but no config-file path survived as a plain string (stack-built strings) — a hidden config file that could select the transport is [GAP]. Practical preconditions for the BT path to carry traffic: proc_tel up with RfcomGw listening on `/tmp/AAAM_plugin_sock`, the Synergy stack up on the BCSP UART, and a phone connected on the iAP2 RFCOMM channel; if the unix-socket `connect()` fails, the BT plugin init fails and the transport is unavailable [I from socketClient_Open error paths].

## Cross-reference notes

- The `iAP2BluetoothTransportComponent` also exists in the Apple iAP2 framework used by the CarPlay stack: `libcarplay-test-iap2-session.so` imports `iAP2FreeiAP2BluetoothTransportComponent` and embeds the same decacafe UUID — wireless CarPlay bootstraps its Wi-Fi exchange over iAP2-over-BT [V], matching the wireless-aa pairing-flow finding. That is a second, independent iAP2-over-BT consumer inside the same Synergy stack.
- Owner's USB gadget (ESP32+TinyUSB) remains the verified install/analysis channel for the overflow; a BT delivery would additionally require passing the MFi auth/session handshake over RFCOMM and winning the BTArbit arbitration for the channel — feasibility untested here [GAP].

## Evidence summary

| claim | type | where |
|---|---|---|
| v14 = A14 binaries (md5) | [V] | md5sum, this pass |
| BT plugin = libiap2datacomm.so | [V] | readelf SONAME + symlink |
| AF_UNIX client → /tmp/AAAM_plugin_sock | [V] | 0x300e602650 (immediates decoded) |
| libaaam binds+listens /tmp/AAAM_plugin_sock | [V] | RfcomGw_socketcom_init 0x3027c10fc0 |
| proc_tel loads libaaam | [V] | DT_NEEDED |
| RfcomGw → WCP_asc /BTArbit/CP161 | [V] | 0x3027c0fbe0 |
| CSR Synergy 19.0.0 stack, BCSP UART, RFCOMM server, iAP2 UUID | [V] | libwcm.so strings/bytes (UUID 0x556ba0, 0x653a40) |
| transport type 4 = BT in iAP2TransportInit | [V] | jump table 0x300fa02bec |
| common path after transport init (auth/session/linklayer) | [V] | sub_300f6050a0 @ 0x300f605396 |
| HU = RFCOMM server, phone connects in | [I] | server state machines + UUID + Apple iAP2-BT model |
| SDP-register call site for the UUID; SCN | [GAP] | data xrefs unresolved |
| stock-flow trigger for transport type 4 | [GAP] | DeviceConfig vtable RE incomplete |
| /tmp/AAAH server (iAP1 path) | [GAP] | not found in rootfs |
