# Ethernet interfaces in US TG1CMM v14

The Linux root filesystem from Toyota package `TG1CMM160-980` names three Ethernet interfaces. The ordinary system services, USB adapter rules and debug configuration use different names. The evidence below comes from the shipped files in `NAVILRFS/Linux_rfs.img`. The image CRC32 is `3caa39db`.

| Interface | What the image establishes | Source inside the Linux image |
|---|---|---|
| `eth_inter` | Stock bus and time services reference this interface in normal system configuration. Those references establish an internal network role. | `lib/systemd/system/bus_proxy.service`, `lib/systemd/system/ntp.service` |
| `eth_exter` | A setup script selects an interface by a fixed MAC and assigns this name. Its association with a virtual inter-guest link is inferred. The name alone does not identify a physical jack. | `usr/bin/ifup_debug.sh` |
| `eth_debug` | A udev rule matches a newly added USB-backed Ethernet netdevice and assigns this name. Address configuration is conditional and occurs separately. | `etc/udev/rules.d/60-persistent-net-kp.rules`, `usr/bin/ifup_debug.sh` |

**USB roles.** In the adapter case, Linux acts as USB host and a driver must first create a matching netdevice. CarPlay gadget interfaces have their own `cplay%n` naming rule in `etc/udev/rules.d/98-cplay.rules`. The US image ships `asix.ko`, `ax88179_178a.ko`, `r8152.ko`, `cdc_ether.ko` and `cdc_ncm.ko` under its 4.9.52 kernel module tree. The boot target references `asix_load.service`. Module presence establishes driver availability in this build. A specific adapter and USB port still need physical verification.

**Reported link cycling.** The USB monitor unit calls `usr/bin/ifup_debug_monitor.sh`. That script specifies a 20-second wait, a 5-second delay during recovery and a maximum recovery count of three. This is consistent with the separately reported repeated adapter link cycling. The timing alone cannot identify which branch ran on the observed unit.

**Open evidence.** A lit link LED, USB enumeration, a named network interface and an assigned IP address are four different observations. No capture reviewed here demonstrates a usable stock USB network connection, identifies the physical peer of `eth_exter`, or verifies the same configuration on EU `TG7CMM130-680`.
