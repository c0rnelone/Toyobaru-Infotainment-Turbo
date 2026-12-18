# Service bus protocol (QNX ivs ↔ Linux ive) — RE and fake-bus recipe

**Date:** 2026-12-17 · QEMU VM of the v14 Linux side (kernel `4.9.52-i915-gvt_qnx-gbee1507`, rootfs from the stock `MSOC/TG1CMM` package). Reverse-engineered from the unit's own binaries; verified live in the VM. Companion tool: `fake_bus.py` (private workspace) implements this recipe. Spanish original kept below.

## Resultado
- `bus_proxy` (que en la VM moría con exit 55) **levanta y se conecta** contra el
  fake bus del host: descubrimiento UDP + conexión TCP persistente al buscom.
- `soft_vup` con `service_bus.ko` cargado + bus_proxy conectado **arranca y se
  queda vivo como daemon completo** (23 hilos, mqueues /MVUP_event /RPRC_event
  etc. abiertas, sockets de service framework y DLT abiertos, PDM abierto).
  Antes (sin service_bus.ko) solo imprimía "XM-libusc init:21: init" y morir/
  quedarse sin buses.
- La traza de gates del paquete NO se disparó todavía: soft_vup espera el
  trigger RPC (del HMI vía qmvupservice, lado QNX) que llega por el bus con un
  formato de llamada de servicio que queda por REar (ver abajo).

## Arquitectura descubierta (verificada en vivo)
- `bus_proxy.service` (rootfs): cliente del bus de servicios del lado QNX.
  Args default documentados en el propio unit:
  `--buscomport=65432 --dscvrtxport=54321 --dscvrrxport=54321`.
  QNX real = 172.16.21.2 (arg `--dscvrtxaddr`); Linux guest = "ive", QNX host = "ivs".
- **No es websocket**: websocketpp está enlazado pero el canal buscom es
  **TCP puro con framing propio** (un server ws de python ve EOF inmediato).
  `SocketReceiver::ReceiveHeaderMessage`: header = **4 bytes BE u32 = len**,
  luego body de len bytes (vector resize len+1).
- **Discovery UDP 54321** (broadcast desde la VM):
  - ive envía: `{"MsgType":"discover","DeviceName":"ive"}` + NUL
  - ivs responde (desde el MISMO puerto 54321):
    `{"MsgType":"response","DeviceName":"ivs","SequenceId":0,"Address":{"IP":"<host-ip>","Port":65432}}`
    - `SequenceId` DEBE valer 0 (reqid del discover; si difiere: "diff sequenceid resid=N reqid=0")
    - `Address` DEBE ser un **objeto** con `IP` (string) y `Port` (u16); si va plano
      → "parse error" (rapidjson cmpw $0x3 = kObjectType).
  - Con `--ip=` dado sigue haciendo discovery; la respuesta es lo que dispara
    `SocketSender::StartConnect` → TCP a IP:Port.
- **Mensaje de lista de servicios** (WebSocketAdapter::UpdateServiceList):
  `{"device":"<name>","services":["S1",...],"reg_cnt":[n,...],"unreg_cnt":[n,...]}`
  enviado con el mismo framing [len BE]. Otras claves wire: `"from"`, `"to"`.
  Enviado por el fake bus al conectar; bus_proxy lo recibe sin error visible
  (no hay log del dispatch sin DLT; verbose del arg line no cambió nada).
- Pitfall slirp: la respuesta UDP al broadcast NO vuelve al guest (slirp no
  devuelve el mapping de broadcast). Solución: **hostfwd udp** — lanzar QEMU con
  `-netdev user,id=n0,hostfwd=udp::54322-:54321` y enviar el announce a
  127.0.0.1:54322. También vale `hostfwd` para otros puertos si se quiere
  inyectar más.
- La VM no tiene NIC por defecto y el kernel **paniquea en boot** si se añade
  `virtio-net-pci` (KVM, kernel HU). Solución: hotplug por monitor:
  `device_add usb-net,id=net0,netdev=n0` → cdc_ether → usb0 (guest), host=10.0.2.2.

## Receta (completa, reproducible)
Host:
1. `python3 fake_bus.py` (escucha TCP 65432 + UDP 54321; responde discovery y
   empuja svlist fake; logs en vmbus_logs/).
2. QEMU: ver comando en el historial de sesión — clave: kernel NAVIHVOS_09_bzImage,
   root vmtest_rfs.img, 2 sticks VVFAT (stick_test_vvfat=/dev/sda1 update,
   dest_test_vvfat=/dev/sdb1), `-netdev user,id=n0,hostfwd=udp::54322-:54321`,
   `-monitor tcp:127.0.0.1:4445`, `-serial tcp:127.0.0.1:4444`,
   append `root=/dev/vda rw console=ttyS0 init=/bin/sh panic=-1`.
   Tras boot: `device_add usb-net,id=net0,netdev=n0` en el monitor.
Guest (shell serie):
```
export PATH=/sbin:/usr/sbin:/bin:/usr/bin
mount -t proc proc /proc; mount -t sysfs sys /sys
mkdir -p /var/volatile/tmp /var/volatile/run
for m in xhci_pci ehci_pci uhci_hcd usb_storage sd_mod vfat nls_cp437 nls_ascii cdc_ether usbnet; do modprobe $m; done
modprobe service_bus dmesg=N                      # /dev/service_bus
ifconfig usb0 10.0.2.15 netmask 255.255.255.0 up; route add default gw 10.0.2.2
mkdir -p /media/usb /media/dest
mount -t vfat /dev/sda1 /media/usb; mount -t vfat /dev/sdb1 /media/dest
LD_LIBRARY_PATH=/usr/lib64:/usr/lib nohup /usr/bin/bus_proxy --timeout=-2 \
  --nic=usb0 --ip=10.0.2.2 --buscomport=65432 --dscvrtxport=54321 \
  --dscvrrxport=54321 --debugout=stdout > /tmp/bus_proxy.log 2>&1 &
# esperar "SocketSender Connected" en el log
LD_LIBRARY_PATH=/usr/lib64:/usr/lib HOME=/home/ivilinux nohup /usr/bin/soft_vup > /tmp/soft_vup.log 2>&1 &
```
Notas: `/tmp` es symlink a /var/volatile/tmp (hay que crearlo en init=/bin/sh).
En systemd completo esto lo hacen los units: `service_bus_load.service`
(modprobe service_bus dlt=Y) → `bus_proxy.service` → SoftVup.service.

## Estado de soft_vup en la VM
- Vivo, daemon completo: /proc/<pid>/task = 23 hilos; wchan mix de
  hrtimer_nanosleep, poll, wait_notify_wait, wq_sleep (mqueues), futex.
- fds: /dev/service_bus (sockets), DLT, /tmp/data/pdm/RPRO/0_tables.pers
  (PDM), y mqueues POSIX de eventos: /MVUP_event /MVUP_mirror_event
  /RPALUP_event /RPDAC_event /RPDFUP* /RPGNUP_event /RPHVUP_event /RPMC_event
  /RPPOST_event /RPRC_event /RPRC_to_SWMC /SWMC_to_RPRC /RPRMUP_event
  /RPSXUP_event /RPDSN_event /rpgrup_event.
- stdout solo "XM-libusc init:21: init" (normal: daemon callado sin DLT/HMI).
- El stick de update está montado en /media/usb (REPRO_MNG.csv + MSOC/TG7CMM +
  hmvup_v8.sh). soft_vup NO escanea el medio por sí solo: el escaneo
  (rpanz_fileope_check_file → CSV → ASSY → version → HASHLIST) se dispara con
  la petición del HMI que llega como **llamada de servicio** al
  qmvupservice/mvup (en la HU real entra por el bus desde QNX, ver strings
  `Mvup_request_…`, `Cid_verup_media_nti`, `cheak_hard_trig_port(5)`).

## Qué falta (siguiente RE)
1. **Formato de la llamada de servicio en el wire** (la pieza que falta para
   disparar el check de medio): claves `"from"`/`"to"` ya localizadas
   (strings d16cb/d171f) + el enrutado de `svc_bus_send` local (libusc) —
   hay que trazar `BusReceiver` → `DeviceAgent` → dispatch para ver el
   envelope (probable {"from":"ivs","to":"<service>","data"/…}) y con qué
   nombre exacto se llama el servicio de soft_vup (¿`qmvupservice_user`?
   los namespaces dinámicos son nativesc::qmvupservice / mirrorservice).
   El probe {"from":"ivs","to":"qmvupservice_user@ive","data":"PROBE"} no
   produjo error visible ni reacción (dispatch silencioso sin DLT).
2. Ver el dispatch con DLT funcionando: crear /tmp/shared/dlt/dlt (fifo/socket
   del dlt-daemon) o arrancar el dlt-daemon del rootfs para ver los logs
   `ServiceBus*Log:` de bus_proxy, que traza cada registro/mensaje.
3. Alternativa barata a 1: escribir directamente a las mqueues POSIX de
   soft_vup desde el shell guest (están en el service framework; montar
   /dev/mqueue si existe) — requiere el formato del struct del evento.

## Artefactos (este directorio)
- fake_bus.py — servidor fake ivs (discovery + framing + svlist + probe)
- vmbus_logs/*.log, vmbus_stdout.log — capturas del host
- vm_bus_proxy.log, vm_soft_vup.log — logs del guest (sacados por serie)
- vm_serial.log — transcripción serie completa de la sesión


---

## ROUND 2 CORRECTIONS (2026-12-17, same day — verified live, trumps parts of the above)

1. **The round-1 architecture was half inverted.** `bus_proxy` does NOT read the fake svlist pushed over the outbound TCP 65432 — that channel is **outbound-only** (raw `[u32 BE len][body]` framing, e.g. `Clear` → `[00 00 00 05]"Clear"`). The **inbound** channel is a **WebSocket server (`websocketpp`) on guest TCP 7681/7682** — the QNX side connects *into* the Linux guest. In QEMU: add `hostfwd tcp::17681-:7681, tcp::17682-:7682` (plus round-1's `udp::54322-:54321`) and the fake ivs speaks real ws to 7681. Without the handshake the proxy drops with `OnFail: The opening handshake timed out`.
2. **ws command format**: text frames `<Cmd>:<device>:<payload>`. Accepted commands (rodata): `SendMessage`, `Clear`, `Start/StopMonitoring`, `Established/ClosedWebSocket`, `Start/StopServiceHelper`, `Start/Stop:ServiceHistoryList`, `Start/Stop:ServiceBusLog`, `Start/Stop:ServiceBusInfo`, `Start/Stop:BusProxyLog`, `Start/Stop:BusProxyInfo`, `Start/Stop:PlatformInfo`, `GetSoftwareVersion`, `GetServiceList`.
3. **Service call envelope (verified delivered, ret=0)**:
   `SendMessage:ive:{"msg":{"route":{"type":"Request","from":"<SVC@dev/EP>","to":"<SVC@dev/EP>","id":"<n>"},"api":{"name":"<Op>Ops","type":"Call","ver":1,"minor_ver":1,"param":{...}}}}`
   `route.type` ∈ {Request, Response, Status, OverWriteStatus, Get, OverWriteRequest}; `to` must be the **full** `SVC@device/ENDPOINT` name (a truncated name → kernel ret `0x80000005`). `GetServiceList` makes bus_proxy reply with the **local** service list verbatim — the v14 Linux side exposes: `MVUPService@ive/MVUPService` (**soft_vup's update service**), `rpadup@ive/RoutingAdapterAmp`, `cidlinux@ive/QMVUPService`, `RPVCUP@ive/QMVUPService`, `REPRO@ive/{SystemInformation,VehicleInformationService,ModeMediatorService,NetworkManager,ConnectionService,DiagService,PopupService,EXCLService,SystemInformationLinux}`, `RPRO_GRC@ive/GracenoteSvc`, `RPRO_MI@ive/MirrorService`.
4. **The update trigger op** (wire names from `libMVUPServicesvcontainer.so`): `Mvup_req_soft_ver_chkOps` with `param.req_chk` — it dispatches `CID_rp_update_exec(D_MVUP_REQ_KIND_SOFT_VERUP_MEDIA)` = the **media scan** (REPRO_MNG.csv). Candidate fields sent and delivered (not yet reacted-to by soft_vup's core): `req_chk:{funckind:1, verupkind_all:0, verupkind_num:1, verupkind_list:[1], media:"/media/usb", auto_update:false, auto_install:false}`. Also `soft_vup` connects as a client to `172.16.21.2:60001` (QNX peer; satisfied in the VM with a host loopback alias + a capture stub — it stays silent until spoken to).
5. **Open for round 3**: (a) reload `service_bus.ko` with `dmesg=Y` to see kernel delivery; (b) RE `decode_S_MVUP_REQ_SOFT_VER_CHK` in `libMVUPServicesvcontainer.so` for the exact `req_chk` struct; (c) whether `SubscribeOps` of the calling FROM is required before the Request; (d) if delivered but silent: capture `ioctl(8,...)` bytes of soft_vup via strace; (e) then the **gate trace** (media→REPRO_MNG.csv→ASSY→version→HASHLISTEX) via soft_vup's instrumented fd 4 — channel already set up. Plan B (autorepro) / plan C (mqueues `/MVUP_event`) untouched.
