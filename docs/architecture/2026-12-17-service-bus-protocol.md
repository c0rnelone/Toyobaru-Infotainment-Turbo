# Service bus protocol (QNX ivs ↔ Linux ive) — RE and fake-bus recipe

**Date:** 2026-12-17 · QEMU VM of the v14 Linux side (kernel `4.9.52-i915-gvt_qnx-gbee1507`, rootfs from the stock `MSOC/TG1CMM` package). Reverse-engineered from the unit's own binaries; verified live in the VM. Companion tool: `fake_bus.py` (private workspace) implements this recipe. Spanish original kept below.

## Result
- `bus_proxy` (which in the VM used to die with exit 55) **comes up and connects** against the
  host fake bus: UDP discovery + persistent TCP connection to buscom.
- `soft_vup` with `service_bus.ko` loaded + bus_proxy connected **starts and stays
  alive as a full daemon** (23 threads, mqueues /MVUP_event /RPRC_event
  etc. open, service framework and DLT sockets open, PDM open).
  Before (without service_bus.ko) it only printed "XM-libusc init:21: init" and died/
  ended up without buses.
- The package gate trace has NOT fired yet: soft_vup waits for the
  RPC trigger (from the HMI via qmvupservice, QNX side) arriving over the bus with a
  service-call format still to be RE'd (see below).

## Discovered architecture (verified live)
- `bus_proxy.service` (rootfs): client of the QNX-side service bus.
  Default args documented in the unit itself:
  `--buscomport=65432 --dscvrtxport=54321 --dscvrrxport=54321`.
  QNX real = 172.16.21.2 (arg `--dscvrtxaddr`); Linux guest = "ive", QNX host = "ivs".
- **Not websocket**: websocketpp is linked but the buscom channel is
  **pure TCP with its own framing** (a python ws server sees immediate EOF).
  `SocketReceiver::ReceiveHeaderMessage`: header = **4 bytes BE u32 = len**,
  then body of len bytes (vector resize len+1).
- **Discovery UDP 54321** (broadcast from the VM):
  - ive sends: `{"MsgType":"discover","DeviceName":"ive"}` + NUL
  - ivs responds (from the SAME port 54321):
    `{"MsgType":"response","DeviceName":"ivs","SequenceId":0,"Address":{"IP":"<host-ip>","Port":65432}}`
    - `SequenceId` MUST be 0 (discover's reqid; if it differs: "diff sequenceid resid=N reqid=0")
    - `Address` MUST be an **object** with `IP` (string) and `Port` (u16); if it goes flat
      → "parse error" (rapidjson cmpw $0x3 = kObjectType).
  - With `--ip=` given it still does discovery; the response is what triggers
    `SocketSender::StartConnect` → TCP to IP:Port.
- **Service list message** (WebSocketAdapter::UpdateServiceList):
  `{"device":"<name>","services":["S1",...],"reg_cnt":[n,...],"unreg_cnt":[n,...]}`
  sent with the same [len BE] framing. Other wire keys: `"from"`, `"to"`.
  Sent by the fake bus on connect; bus_proxy receives it with no visible error
  (no dispatch log without DLT; the arg-line verbose changed nothing).
- Slirp pitfall: the UDP response to the broadcast does NOT come back to the guest (slirp does
  not return the broadcast mapping). Fix: **hostfwd udp** — launch QEMU with
  `-netdev user,id=n0,hostfwd=udp::54322-:54321` and send the announce to
  127.0.0.1:54322. `hostfwd` also works for other ports if you want to
  inject more.
- The VM has no NIC by default and the kernel **panics at boot** if you add
  `virtio-net-pci` (KVM, HU kernel). Fix: hotplug via monitor:
  `device_add usb-net,id=net0,netdev=n0` → cdc_ether → usb0 (guest), host=10.0.2.2.

## Recipe (complete, reproducible)
Host:
1. `python3 fake_bus.py` (listens on TCP 65432 + UDP 54321; answers discovery and
   pushes fake svlist; logs in vmbus_logs/).
2. QEMU: see the command in the session history — key: kernel NAVIHVOS_09_bzImage,
   root vmtest_rfs.img, 2 sticks VVFAT (stick_test_vvfat=/dev/sda1 update,
   dest_test_vvfat=/dev/sdb1), `-netdev user,id=n0,hostfwd=udp::54322-:54321`,
   `-monitor tcp:127.0.0.1:4445`, `-serial tcp:127.0.0.1:4444`,
   append `root=/dev/vda rw console=ttyS0 init=/bin/sh panic=-1`.
   After boot: `device_add usb-net,id=net0,netdev=n0` in the monitor.
Guest (serial shell):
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
# wait for "SocketSender Connected" in the log
LD_LIBRARY_PATH=/usr/lib64:/usr/lib HOME=/home/ivilinux nohup /usr/bin/soft_vup > /tmp/soft_vup.log 2>&1 &
```
Notes: `/tmp` is a symlink to /var/volatile/tmp (must be created under init=/bin/sh).
Under full systemd the units do this: `service_bus_load.service`
(modprobe service_bus dlt=Y) → `bus_proxy.service` → SoftVup.service.

## soft_vup state in the VM
- Alive, full daemon: /proc/<pid>/task = 23 threads; wchan mix of
  hrtimer_nanosleep, poll, wait_notify_wait, wq_sleep (mqueues), futex.
- fds: /dev/service_bus (sockets), DLT, /tmp/data/pdm/RPRO/0_tables.pers
  (PDM), and POSIX event mqueues: /MVUP_event /MVUP_mirror_event
  /RPALUP_event /RPDAC_event /RPDFUP* /RPGNUP_event /RPHVUP_event /RPMC_event
  /RPPOST_event /RPRC_event /RPRC_to_SWMC /SWMC_to_RPRC /RPRMUP_event
  /RPSXUP_event /RPDSN_event /rpgrup_event.
- stdout only "XM-libusc init:21: init" (normal: quiet daemon without DLT/HMI).
- The update stick is mounted at /media/usb (REPRO_MNG.csv + MSOC/TG7CMM +
  hmvup_v8.sh). soft_vup does NOT scan the media on its own: the scan
  (rpanz_fileope_check_file → CSV → ASSY → version → HASHLIST) is triggered by
  the HMI request arriving as a **service call** to
  qmvupservice/mvup (on the real HU it comes over the bus from QNX, see strings
  `Mvup_request_…`, `Cid_verup_media_nti`, `cheak_hard_trig_port(5)`).

## What is missing (next RE)
1. **Wire format of the service call** (the missing piece to
   trigger the media check): `"from"`/`"to"` keys already located
   (strings d16cb/d171f) + the local `svc_bus_send` routing (libusc) —
   need to trace `BusReceiver` → `DeviceAgent` → dispatch to see the
   envelope (likely {"from":"ivs","to":"<service>","data"/…}) and with which
   exact name the soft_vup service is called (is it `qmvupservice_user`?
   the dynamic namespaces are nativesc::qmvupservice / mirrorservice).
   The probe {"from":"ivs","to":"qmvupservice_user@ive","data":"PROBE"} produced
   no visible error nor reaction (silent dispatch without DLT).
2. Watch the dispatch with DLT working: create /tmp/shared/dlt/dlt (fifo/socket
   of the dlt-daemon) or start the rootfs dlt-daemon to see bus_proxy's
   `ServiceBus*Log:` logs, which trace every registration/message.
3. Cheap alternative to 1: write directly to soft_vup's POSIX mqueues
   from the guest shell (they are in the service framework; mount
   /dev/mqueue if it exists) — requires the event struct format.

## Artifacts (this directory)
- fake_bus.py — fake ivs server (discovery + framing + svlist + probe)
- vmbus_logs/*.log, vmbus_stdout.log — host captures
- vm_bus_proxy.log, vm_soft_vup.log — guest logs (pulled over serial)
- vm_serial.log — full serial transcript of the session


---

## ROUND 2 CORRECTIONS (2026-12-17, same day — verified live, trumps parts of the above)

1. **The round-1 architecture was half inverted.** `bus_proxy` does NOT read the fake svlist pushed over the outbound TCP 65432 — that channel is **outbound-only** (raw `[u32 BE len][body]` framing, e.g. `Clear` → `[00 00 00 05]"Clear"`). The **inbound** channel is a **WebSocket server (`websocketpp`) on guest TCP 7681/7682** — the QNX side connects *into* the Linux guest. In QEMU: add `hostfwd tcp::17681-:7681, tcp::17682-:7682` (plus round-1's `udp::54322-:54321`) and the fake ivs speaks real ws to 7681. Without the handshake the proxy drops with `OnFail: The opening handshake timed out`.
2. **ws command format**: text frames `<Cmd>:<device>:<payload>`. Accepted commands (rodata): `SendMessage`, `Clear`, `Start/StopMonitoring`, `Established/ClosedWebSocket`, `Start/StopServiceHelper`, `Start/Stop:ServiceHistoryList`, `Start/Stop:ServiceBusLog`, `Start/Stop:ServiceBusInfo`, `Start/Stop:BusProxyLog`, `Start/Stop:BusProxyInfo`, `Start/Stop:PlatformInfo`, `GetSoftwareVersion`, `GetServiceList`.
3. **Service call envelope (verified delivered, ret=0)**:
   `SendMessage:ive:{"msg":{"route":{"type":"Request","from":"<SVC@dev/EP>","to":"<SVC@dev/EP>","id":"<n>"},"api":{"name":"<Op>Ops","type":"Call","ver":1,"minor_ver":1,"param":{...}}}}`
   `route.type` ∈ {Request, Response, Status, OverWriteStatus, Get, OverWriteRequest}; `to` must be the **full** `SVC@device/ENDPOINT` name (a truncated name → kernel ret `0x80000005`). `GetServiceList` makes bus_proxy reply with the **local** service list verbatim — the v14 Linux side exposes: `MVUPService@ive/MVUPService` (**soft_vup's update service**), `rpadup@ive/RoutingAdapterAmp`, `cidlinux@ive/QMVUPService`, `RPVCUP@ive/QMVUPService`, `REPRO@ive/{SystemInformation,VehicleInformationService,ModeMediatorService,NetworkManager,ConnectionService,DiagService,PopupService,EXCLService,SystemInformationLinux}`, `RPRO_GRC@ive/GracenoteSvc`, `RPRO_MI@ive/MirrorService`.
4. **The update trigger op** (wire names from `libMVUPServicesvcontainer.so`): `Mvup_req_soft_ver_chkOps` with `param.req_chk` — it dispatches `CID_rp_update_exec(D_MVUP_REQ_KIND_SOFT_VERUP_MEDIA)` = the **media scan** (REPRO_MNG.csv). Candidate fields sent and delivered (not yet reacted-to by soft_vup's core): `req_chk:{funckind:1, verupkind_all:0, verupkind_num:1, verupkind_list:[1], media:"/media/usb", auto_update:false, auto_install:false}`. Also `soft_vup` connects as a client to `172.16.21.2:60001` (QNX peer; satisfied in the VM with a host loopback alias + a capture stub — it stays silent until spoken to).
5. **Open for round 3**: (a) reload `service_bus.ko` with `dmesg=Y` to see kernel delivery; (b) RE `decode_S_MVUP_REQ_SOFT_VER_CHK` in `libMVUPServicesvcontainer.so` for the exact `req_chk` struct; (c) whether `SubscribeOps` of the calling FROM is required before the Request; (d) if delivered but silent: capture `ioctl(8,...)` bytes of soft_vup via strace; (e) then the **gate trace** (media→REPRO_MNG.csv→ASSY→version→HASHLISTEX) via soft_vup's instrumented fd 4 — channel already set up. Plan B (autorepro) / plan C (mqueues `/MVUP_event`) untouched.
