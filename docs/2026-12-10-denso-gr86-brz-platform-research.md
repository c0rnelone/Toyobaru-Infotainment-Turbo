# Research on the Denso platform of the Toyota GR86 and Subaru BRZ

December 10, 2026

Collaborative research on the original multimedia unit of the second-generation Toyota GR86 and Subaru BRZ. The first goal is to run a test application on a PC with simulated data.

## State of the research

This synthesis collects the analysis of the «GR86 radio research» chat. The versions correspond to materials published by Denso according to that analysis. They still need to be contrasted with the firmware of a unit identified by OEM reference, version and market. The team does not yet have a reproducible image of the system.

## 2022 and 2023 publications

The analysis counted 186 distinct file names per year, with 179 common (96.2% of each inventory). The comparison was done by name. Comparing the content by hash is still pending.

## Platform and services

| Component | Version or technology |
|--------|--------|
| Architecture | x86-64 |
| Build platform | corei7_64 |
| Build system | BitBake / OpenEmbedded |
| Multimedia platform | ADIT / GENIVI |
| Referenced Linux kernel | 4.9.52 |
| C library | glibc 2.24 |
| Service manager | systemd 230 |
| CommonAPI C++ | 3.1.10.1 |
| CommonAPI D-Bus | 3.1.10.4 |
| SOME/IP | vsomeip 2.7.0 |
| GStreamer | 1.10.2 |
| PulseAudio | 9.0 |
| Bluetooth | BlueZ 5.41 |
| Network manager | ConnMan 1.33 |
| BusyBox | 1.24.1 |
| Containers | LXC 2.0.6 |
| Package manager | OPKG 0.3.3 |
| Node Startup Controller | 1.0.2 |
| Node State Manager | 2.0.0 |
| Node Health Monitor | 1.3.5 |

The corei7_64 build tag identifies an x86-64 target. The physical CPU model is pending identification. The Makefile of linux.tar.bz2 places the published kernel at 4.9.52. In arch/x86/configs/ the configurations apl_x86_64_abl_defconfig, qnx.config and pcsim_x86_64_defconfig were located. The last one is a clue for building a PC environment. The materials also reference QNX 7.0.0. The distribution of functions between Linux and QNX in each variant remains open.

## Screen and applications

| Component | Version |
|--------|--------|
| Wayland | 1.13 |
| Weston | 2.0 |
| Wayland IVI Extension | 2.0 |
| Mesa / Wayland EGL | 13.0.6 |
| GStreamer Wayland Sink | 1.10.2 |
| Intel i915 graphics driver | Code available |
| Intel IPU4 | Code available |

The file fj_opensource.20180712.tgz contains Qt5.3.2/ directories and inspirium-browser/. The analysis identified Qt Declarative, Quick Controls, Multimedia, WebKit and WebSockets. QML is a candidate for the prototype. To know whether that prototype would be compatible with the radio, the libraries present in its file system must be identified.

## Inventory of analyzed sources

| File | Discovery |
|--------|--------|
| AudioManager.zip | GENIVI audio management and routing code |
| AudioManagerPlugins.zip | CommonAPI interfaces and FIDL definitions |
| dlt-daemon.zip | AUTOSAR diagnostics and event logging system |
| libusbg0.tar.gz | Library for managing USB Gadget devices |
| netdevmanager.tar.gz | Network interface management code, developed for Denso |
| adit-udev-adaptions.tar.gz | Device, touchscreen and framebuffer configuration |
| persistence-common-object.tar.gz | Database management and persistent storage |

## Next steps

1. Identify the year, market, OEM reference and software version of the target unit. Keep separate records for GR86 and BRZ and for Europe and North America.
2. Consult Subaru about the original update package and its documentation. The chat references are Subaru bulletin 15-297-22R (Subarunet) and Toyota T-SB-0110-24 Rev1 (Toyota TIS). Check the applicability of each bulletin to the specific unit. Record the name, provenance and SHA-256 of the files obtained.
3. Prepare a QML screen with simulated telemetry on Linux x86-64. Document the versions needed to compile and run it in Weston. It remains to be identified which signals the unit receives as standard and through which interfaces.
4. Contrast the prototype with the libraries, boot services, compositor configuration and interfaces of the target variant once its firmware is available.
