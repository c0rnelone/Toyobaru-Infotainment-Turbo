# Métodos de dump en radios similares — investigación externa (2026-12-12)

Contexto: HU GR86 Denso `TG7CMM130-680`, familia CP1.5 (x86 Apollo Lake, QNX Hypervisor +
Neutrino 7 + guest Linux vía qvm, almacenamiento eMMC). Objetivo: volcado completo de
firmware/eMMC desde una unidad donante en banco, **sin desoldar el chip**. Materia prima
GR86 (paquete base) sigue sin fuente pública — T3 confirmado muerto (ver §3).

## 1. Métodos de dump probados por la comunidad en radios similares (ranked para nosotros)

### A. Consola serie/UART → shell → volcado (el más prometedor)
- **Gen3 StarLink (Harman QNX)** — emtee40/subaru-starlink-jailbreak, sgayou/subaru-starlink-research:
  desmontar, inventariar chips, y "encontrar el puerto serie 9600 o 115200 baudios que todo
  sistema embebido siempre tiene" (cables DigiKey) → ejecución de código local (shell no
  privilegiado: `cd`, `echo *`) → root persistente vía imágenes de update. Requisitos: acceso
  serie+USB, claves de cifrado de los updates y un update oficial.
- **MIB2 Harman (QNX)** — r/CarHacking: "UART en el conector trasero muestra la consola de
  boot y da prompt de login"; además interfaz de debug por **USB Ethernet con vid:pid
  concreto**: enchufado desde el boot se habilita con IP estática → telnet. El hash del root
  se extrae de los firmware packs y se puede brute-forzar.
- **MIB STD2 (Technisat QNX)** — con consola serie/telnet (`root/root` en algunas unidades),
  el **MIB STD2 Toolbox** (olli991) tiene menú `dump → eMMC content` que vuelca el eMMC a
  USB/SD (~7.3 GB libres).
- **Nuestra RE ya sabe**: `devc_serpci` expone seriales PCI (`/dev/ser3`…) en el CP1.5 — la
  placa GR86 probablemente tenga test points/header UART. sparktour (plataforma CP1.5):
  "access to a shell, serial port and debugger is usually restricted" en unidades de
  producción — restringido ≠ inexistente; él exportó su propia unidad.
- Con shell: `dd` del eMMC (QNX: dispositivo de bloque; DLT GR86 muestra `[mmc1]`) o volcado
  por red (técnica hakstuff.net: raw block device por SSH).

### B. Test points del eMMC / sondas — sin desoldar el chip
- **MIB STD2 (Feserich/mibwiki-mirror)**: "the only way to read the eMMC is to connect to the
  through-hole plating on the PCB — soldering very thin wires to the holes or contact them
  with probes" → lector SD_card reader → volcado raw al host Linux (HDD Raw Copy Tool / dd).
  Variante **lectura por ISP** documentada (adjunto en hilo mhhauto).
- **Gen3 StarLink**: "dump the contents via attaching test points to nearby leads" — honestidad:
  requiere microscopio estéreo bastante caro.
- **GM gminfo (lvalen91)**: volcado offline de eMMC **BGA-153** (paquete estándar), AB0 en
  partición misc, recálculo CRC32.
- Nota: el chip queda en la placa; solo micro-soldadura de hilos a test points. La restricción
  del usuario es "no desoldar el chip" — compatible, pero decisión suya (habilidad fina).

### C. Vector bootloader/fastboot (especulativo para Denso, probado en plataformas similares)
- **GM gminfo**: ELK = **Intel Kernelflinger fastboot** (kernelflinger-07.02), alcanzable por
  canal de diagnóstico (ConnToOTA_BootELK / ConnToLifecycle_BootELK → IPC → HECI → ABL) —
  vector de fastboot flash/unlock; "USB storage is unsupported" (no hay dump por almacenamiento).
- **Toyota RAV4 2019 (HU Android QCM6125)** — armeehn/device-reveng: modo **EDL**
  (`adb reboot edl` + cable USB 4PIN) → volcado read-only de todas las particiones
  (`edl.py rl <dir> --memory=ufs --loader=… --genxml`), root TWRP-in-RAM sin persistir.
- **Nuestra plataforma**: Apollo Lake x86 + `hvImage_abl_emmc.img` (naming ABL; por fuera
  ext2 que contiene el IFS del host QNX, según sparktour). Si el ABL de Denso expone un
  modo tipo ELK/fastboot disparable por diagnóstico/USB/strap UART → volcado sin abrir la
  unidad. **Pista de investigación, no plan.**

### D. Chip-off (EXCLUIDO — restricción del usuario; documentado por completitud)
- Bucle completo en hilo XDA (MIB2 Technisat): desoldar eMMC → volcar vía lector SD →
  `qemu-img convert raw→vmdk` → modificar en QNX VM (p.ej. añadir shell serie al
  `/fs/hd1-qnx6/tsd/bin/system/startup`: `echo ser1 "/bin/login -f root" qansi-m on > /tmp/ttys`
  + `/sbin/tinit -f /tmp/ttys &`) → `vmdk→raw` → reescribir → resoldar.

## 2. Flujo offline posterior a cualquier volcado (estándar comunidad)
- raw → `qemu-img convert -f raw X.bin -O vmdk X.vmdk` → VM Neutrino 6.5 (MIB) o **lab
  QEMU/KVM CP1.5 de sparktour** → montar QNX6/ext4 → extraer/modificar → reescribir.
- **sparktour** (blog.sparktour.me, 2026-10-19, orig. chino; "From bzImage to Nested VMs"):
  receta completa de nuestra plataforma exacta — `hvImage_abl_emmc.img` = ext2 →
  `/hvImage_abl_emmc` (IFS) → `ifsdump` (qnx_dumpers) → `hv-original.elf`; guest Linux =
  "ADIT embedded Linux Platform / Genivi6" 4.9.52 vía qvm; `devb-sdmmc` bind a
  `sdhci-pci` → `/dev/hda`; stub del chip de autenticación MFi (gotcha ABI: campo de
  longitud 16 bits zero-extendido a 64); edición de IFS (entradas/offsets/tamaños/checksums);
  overlays qcow2. Exportó de SU unidad real: kernel, archivo de ficheros e imagen de bloque
  raw (método no publicado). Refs citadas: Jetset research, MetaEmu.
- Potencial para el proyecto: **ensayo offline del comportamiento de paquetes custom**
  (cadena de boot, servicios) antes de tocar el coche.

## 3. Panorama de fuentes de firmware (materia prima)
- **Comunidad compartida = solo Subaru** (cero Toyota/GR86/BRZ; `site:gen6firmware.com
  toyota|GR86|BRZ` → vacío):
  - Hub: **gen6firmware.com** (Blogger "chvvkumar's 2020 Subaru Outback") + subaruoutback.org
    (gigathread 517684; "Denso CP 1.5 Software Thread 2023-2024 MYs" 549346).
  - **Junio 2024 CP1.5**: Drive `1934DeFCbt_HCfl5JaINI8qkyyYCvcT8G` = **FM1WxM073-980.zip
    (3.76 GB) — idéntico al nuestro (procedencia verificada)** + TSB 15-305-22R_061124.pdf.
  - **Febrero 2024 CP1.5**: Drive `1fUUBE-P6ta4V9xKuhocmjCFN8lLDeSXs` = F91WxM053-880.zip
    (3.76 GB) + TSB 15-305-22R_020124.pdf.
  - **Nov 2023**: Version13(RC2304) — F51XH/F51XM (Wilderness), FB1SH/FB1SM/FB1SB M151-380
    (Outback; **FB1SBM151-380 = nuestra referencia Gen6**), F31B… M151-680 (21MY), F11G…
    M153-080 (20MY). Drive `1kOG5pkW4XSJgorEbcjlq_vh2hNxMCIII`.
  - Marzo 2023 (Drive `1jnbLvJW-wP08LYdSCUwFdhj3n_m65k5f`), Octubre 2022 (Drive
    `1j2RVZks6YJ7N9gN8wlz8N4cQdvEPfUeq`), Abril/Enero 2022, Octubre 2021, Diciembre 2020,
    '504 (mega.nz). Comunidad viva: cuota Drive 24h ("too many people downloaded").
- **Zips GR86/BRZ: solo red de dealer**:
  - Toyota T3: `t3.tms.toyota.com/t3Portal/calibration/rb_update_2024_GR86_HU_A_13`
    (embebido en el PDF de T-SB-0110-24 / MC-11012728). **Confirmado muerto 12-dic**:
    DNS resuelve (206.114.112.60) pero el TLS se corta desde fuera ("unexpected eof") =
    servicio restringido a red Toyota/dealer.
  - BRZ: Subarunet (dealer). TSB 15-297-22 (BRZ 22-25MY, Gen4 Denso **CP1**), carpeta ejemplo
    "Version11(RC2208)_Fx1CMM13x-x8x".
- **Pista BRZ**: los paquetes BRZ CP1 (`Fx1CMM13x-x8x`) son el pariente documentado más
  cercano de la HU GR86 (serie CMM13x: TG7CMM130/TG1CMM130 vs Fx1CMM13x). No instalables en
  GR86 (gate de assy distinto) pero valiosos para **comparación estructural** (header,
  grupos, formato de entrada). Si aparece un BRZ zip compartiendo en comunidad → cogerlo.
- **Escalera de versiones GR86** (T-SB-0110-24, dic 2024): 2022MY v9 (<T41CMM101-880) →
  OTA v10 (T41CMM121-870) → v11 zip `rb_update_2022_GR86_HU_A_11.zip` (2022MY:
  T47CMM132-180; 2023MY: TG1CMM130-680) → v12 (T41CMM141-870, T41CMM122-080, T41CMM142-070,
  T47CMM121-870, T47CMM141-870, T47CMM122-080, T47CMM142-070) → v13 zip
  `rb_update_2024_GR86_HU_A_13.zip` (2022-2024MY). **Nuestra HU = TG7CMM130-680 = serie TG7
  posterior** a la TG1CMM130-680 de 2023MY → puede existir TSB más nuevo (2025/26) con zip
  más reciente — buscar en otra ocasión.

## 4. Recomendaciones
1. **Ruta donante sin cambios** (Weber US: receptor CC660 ~$115 / CC650+pantalla ~$350; o
   unidad BRZ) **+ plan de banco concreto**: abrir → buscar UART (método A primero: test
   points devc-serpci) → fallback test points eMMC (método B, decisión de micro-soldadura).
2. **Investigación de teardown previa**: buscar fotos de desmontaje de HU GR86/BRZ para
   pre-identificar test points UART y ubicación del eMMC (¿BGA-153?) antes de que llegue
   el donante.
3. **BRZ zip comunitario** si aparece → comparación estructural (pariente más cercano).
4. **Post de comunidad (en pausa)**: existen comunidades activas de sharing (subaruoutback.org
   y paralelas); un aviso GR86/BRZ en ft86club/gr86forums o hilos paralelos podría dar
   resultado — decisión del usuario.
5. **Adaptar el lab QEMU/KVM de sparktour** para ensayo offline de paquetes custom.

---

## 5. RE residual — sesión autónoma (2026-12-12, tarde)

### 5.1 CSV real CP1.5 descifrado (SJIS→UTF8) — semántica de dominios
`REPRO_MNG.csv` (Subaru): cabecera `ASSY　品番,MSOC,VCPU,CID,AUDIO,RADIO,DTV,SXM,MAP,GRC`
→ **9 columnas de dominio** tras el assy. Filas: wildcard de assy + **columna MSOC =
subcarpeta de model-id** (`468700421*,FM1WMM,…` → `MSOC/FM1WMM/ALLUPD-NAVI.pkg`, coincide
con el zip). CSV GR86 = misma estructura (test: `468700490*,TESTMSOC,NA,NA,TESTAUD,…` →
`MSOC/TESTMSOC/`). `ssm_repro.csv` = formato aparte (EcuData/EcuMaker=SBR/System=CCU/
TargetSWID/TargetPartsNo/Model CH2/Grade High) — lista de updates SBR para flujo FOTA/diag.

### 5.2 Variantes regionales del nombre esperado (soft_vup)
`%s/SOFTPKG/%s/ALLUPD-NAVI.pkg` + **`ALLUPD-NAVIG_JP.pkg`** + **`ALLUPD-NAVIG_LA.pkg`** —
el nombre depende de la región (EU=NAVI confirmado DLT; JP=NAVIG_JP; LA=NAVIG_LA). Búsqueda:
`SOFTPKG/COMMON/` luego `SOFTPKG/<model-id>/`. **No existe variante ALLUPD-AUDIO** → el
dominio AUDIO probablemente espera el mismo `ALLUPD-NAVI.pkg` (lo confirmará la sesión coche).

### 5.3 CLARION confirmado en HU real (DLT 11-dic)
`mvup_if.c|Mvup_nti_verup_func_result|1943/1944: res_soft_getver.pack_name:[CLARION]` y
`soft_name:[CLARION]` (×10 en DN_REPRO.158). Identidad audio GR86 = **CLARION** (vs memcmp
"YAMAHA" de CP1.5). `TG7CMM130-680` ×6001 en el corpus. Versión **130-680 compartida entre
líneas de modelo** (BRZ 23-24 instaladas; FG1CMM130-680; F41CMM132-180) — misma linaje,
prefijos de modelo distintos (TG7/TG1/T41/T47/Fx1/FG1/F41…CMM13x).

### 5.4 hvImage_abl_emmc.img (host QNX hypervisor)
ext2 → `/hvImage_abl_emmc` (20.9 MB) = contenedor **"ipk."** + **139 ELF** + IFS comprimido
LZO (20.7→48.2 MB; dumpifs-c lo procesa). Build BSP QNX:
`CP15_SL_mid_qnx_hypervisor_QNXBSP_XM_build/.../hardware/startup/boards/intel-abl/APL/`
→ **"intel-abl/APL" = placa Apollo Lake; "abl" = nombre de placa, NO Android Boot Loader**
(el método C fastboot/ELK baja de probabilidad en esta plataforma). Contiene varios scripts
`#!/bin/sh`, LAPIC/APIC/ACPI/IMPS-IOAPIC, **watchdog hardware TCO** (`hw_wdg_tco.c` — cuidado
en banco), restos PXE. **Extracción pendiente** (requiere aprobación de terminal).

### 5.5 Árboles de build y arquitectura (strings)
Lado Linux: `CP15_SL_23_5CY_mid_factory_linux_repro_XM_build/linux/MVUP/src/mvup_{info_manager,
fileope,data_access,verchk,if}.c` (user `ivilinux`/jkfs). Lado QNX: `CP15_SL_mid_qnx_hypervisor_
QNXBSP_XM_build` (user `hcuuser`/jkfs). App DLT = `RPRO8ARPC`. Arquitectura: el guest Linux
(ADIT/Genivi6, kernel 4.9.52) corre el gestor de updates MVUP; el host QNX/hypervisor maneja
boot y flash.

### 5.6 PGVERCHK.DAT + lógica verchk (decomp5 + disasm @004f7620)
- Fichero = cabecera **0x118** (u32 pack_num @0; bytes media/slot +4..+7) + por paquete:
  bloque **0x1958** + soft_num×**0x110** records. soft_num u32 @bloque+0x1034; puntero lista
  de software @bloque+0x1958 (en memoria).
- Record de software **0x110**: +0x00 soft_name[36]; +0x30 ver_before[32]; +0x54
  after_verup_ver[32] (**versiones ≤13 chars**: TG7CMM130-680); +0x78 verup_kind u8;
  +0x108 verup_status u32; +0x10c u32 (size/dl).
- Record db verchk_result: +0 list_no; +1 verupkind; +2 verup_status; +3 ver_before[0x20];
  +0x23 ver_after[0x20]; +0x63 name[0x20].
- `compare_version` = **validador de consistencia** PGVERCHK↔db (kind, name 32B, versiones
  por igualdad exacta, status, + conteo vía check_verupsts_num). **NO es puerta numérica de
  anti-rollback**: el resume exige igualdad de cadenas, no "más nueva". Global hardcoded
  32B @0x635bd0 = sentinel de rechazo si after_verup_ver coincide (identidad pendiente de
  leer .rodata).
- `verchk_result_integ_check`: jump table por verup_kind (hasta 0x15 = 22 kinds), comparación
  de prefijos de versión por kind (strncmp 13/14).
- Banners "VERCHK - [ RESUME!!! ] / [ NO RESUME ] / [ RESUME ]". Resultados verchk → códigos
  de diagnóstico: set_diag_code(2,0) para resultado 3/6; (3,0) para 4; (5,0) para 9.
- **`/data/swupdate/ver_check/DCMBRIDGE_FOTA_CAMPAIGN_INFO.DAT`** — info de campaña FOTA del
  **DCM bridge (SOS/eCall)** en el flujo ver_check → relevante para el proyecto SOS (pendiente
  Ian: diagnóstico módulo SOS/DTC antena).
- Flujo remote/OTA (`make_verchk_result_file_remote`): plantilla 1 paquete × 3 softwares;
  nombres embebidos "NAVIHVOS" + 2 tags (decod LE "NAVLIDIF"/"NAVIQDIF" + bytes 0x46 adyacentes
  — hipótesis: DIF = nombres OTA **differential** para NAVILRFS/NAVIQRFS; verificar); versiones
  vía `Rpvcmn_get_integrated_version`; name→kind vía
  `mvup_download_remote_convert_soft_name_to_verup_kind`.

### 5.7 Japón y BRZ (cacería de fuentes)
- **gr86.org**: GR86 JDM se vende **sin HU de serie**; la navi Toyota de 7" es opcional de
  instalación en dealer; sin cambio de idioma y la navi no funciona fuera de Japón; los
  propietarios la cambian por aftermarket. **Cero sharing de firmware** → Japón = vía dealer
  (baja probabilidad de fuente comunitaria).
- **BRZ**: zips aún solo Subarunet/dealer (`Version11(RC2208)_ Fx1CMM13x-x8x`); sin hosting
  comunitario encontrado. Build hermana confirmada (familia CMM13x, versión 130-680 compartida).

### 5.8 linux.pat — RESUELTO (imagen de hibernación RAM)
32 MiB exactos. `ram_hibernation.sh` del host QNX hace `dd if=/mnt2/linux.pat of=/dev/ramex0`
(RAM disk de 64 MB) en el arranque → **linux.pat = imagen de hibernación/state de RAM** (resume
rápido), NO un kernel de arranque. Contiene datos LZ4 de `air_hibernation` (@~0x126000) + strings
de kernel Linux (restos del estado volcado). Vive en la partición `/mnt2`.

### 5.9 Estado de pendientes de terminal
1. ✅ Extracción IFS del hvImage — HECHO (282 ficheros en `hvwork/ifs2/`).
2. ✅ Ronda 10 (KEY_REVOKE) — HECHO vía disassembly (el decompilador de Ghidra falla en
   `install_file_key_revocation` @004b6030 en 3 rondas: función demasiado compleja; la
   disassembly + el gating del caller dan la respuesta). Sentinel .rodata leído. Ver §5.10.
3. ✅ Magics linux.pat — HECHO (ver §5.8: hibernación, no ext/ELF limpio).

### 5.10 KEY_REVOKE + ronda 10 (resuelto vía disassembly)
- **`mvup_fileope_check_key_revocation_file` @4ebd70** = matcher de **nombre** de fichero
  (no de contenido): devuelve 1 si el nombre (a) no empieza por `.` (0x2e), (b) tiene
  **longitud 22**, (c) prefijo 10 chars == **`KEY_REVOKE`**, (d) chars 18-21 == **`.DAT`**.
  → patrón del fichero de revocación: **`KEY_REVOKE********.DAT`** (KEY_REVOKE + 8 chars
  libres + .DAT = 22).
- **Detección** (`chk_file_key_revocation` @4b5b30, mvup_download.c): itera los software-files
  del paquete; a cada uno llama check_key_revocation_file; si alguno casa (==1) registra el
  paquete (entry 0x98 B + nombre + offset) y devuelve 1.
- **Instalación** (`install_file_key_revocation` @004b6030): **el caller la gated** —
  `call chk; cmp $1,%al; jne skip` (@4b6ae7/4b6af2): solo se llama si la detección devolvió 1.
  Abre el fichero KEY_REVOKE (`Rpfaw_posix_open`), lo lee (0x998 bytes) y procesa la
  revocación; open/read fallan → paths de error (4b6818/4b6858).
- **Conclusión: la ausencia de KEY_REVOKE se tolera.** Un paquete sin fichero
  `KEY_REVOKE********.DAT` → detección no lo marca → la instalación de revocación se salta →
  el paquete se instala normal. **Valida el pipeline de rebuild (sin KEY_REVOKE).** La
  revocación es un path condicional por nombre, no un gate de instalación.
- **Sentinel .rodata @0x635bd0** = `"ZZZZ…Z"` (32×0x5a) = placeholder de "versión no
  establecida". `compare_version` rechaza (NO RESUME) si el after_verup_ver de un registro son
  32 Z's (no es un sentinel de magic version).
- **soft_vup.bin = ELF 64-bit x86-64 Linux** (executable) → el gestor MVUP RE'd (3.4 MB) corre
  en el **guest Linux**; el `hv_soft_vup` del IFS QNX (71 KB) es el entry point del host.
- **Nota Ghidra**: proyecto `svup8` corrupto (`.gpr` de 0 B + `.rep` huérfano) → futuras rondas
  requieren proyecto nuevo + `-import` (re-análisis completo). El decompilador no logra esta
  función (demasiado compleja); la disassembly es la vía fiable.

---

## 6. Cadena de arranque del host QNX (hvImage) + Secure Boot + plataforma

IFS de `hvImage_abl_emmc.img` extraído (282 ficheros: bin/, sbin/, scripts/, etc/, usr/) =
**rootfs de arranque del host QNX/hypervisor** (Intel Apollo Lake).

### 6.1 Cadena de arranque
1. QNX host boota (procnto + IFS). `startup` → `guestos-setup.sh` + `qnxapp-start.sh`.
2. `qnxapp-start.sh`: monta disco → `mount_qnxrootfs.sh` (/mnt = **/dev/hda4**, QNX6) →
   `mount_ifs /mnt2/early.ifs` y `/mnt2/basefs.ifs` en `/usr/local/base` → **hooks de debug**
   (`/mnt2/qnx_debug_early.sh`, `/mnt2/qnx_debug_base.sh` se ejecutan si existen) → apps QNX
   (`qnx_early_setup.sh`, luego `qnx_setup.sh` tras netsvc/audio/ocpbridge_i2c).
3. `guestos-setup.sh`: hibernación (`linux.pat`→ramex0) → config PCI (`pci-tool` en 0:30:0,
   0:25:0, 0:24:1, 0:22:0-2, 0:21:0-1, 0:15:0) → audio/network → **verifica firma del kernel
   guest** → `setpgrp /sbin/qvm @/mnt/vm/linux/linux.config` arranca el guest Linux → lanza
   `hv_soft_vup` (71 KB) → restore WLAN → logging DLT (`dlt-adaptor-stdin` SLC/SLOG).
4. `network-setup.sh`: `io-pkt-v6-hc` con NICs p2p virtuales host↔guest; `inetd`; `ntpd -x -g`.

### 6.2 Secure Boot del guest Linux (segunda capa de firma)
- Kernel guest = `/mnt/vm/linux/bzImage`; config VM = `/mnt/vm/linux/linux.config`.
- **Firmados RSA-2048/SHA256**, verificados contra `/etc/system/key/public-key.pem` (en el IFS;
  RSA-2048, exp 65537). Firma **parcial** del bzImage: solo 3 chunks de 100 KB (offsets 0, 2 MB,
  4 MB) concatenados; linux.config verificado completo.
- Auth fallida → `guestos_auth_failed`, el guest NO arranca. OK → `qvm` boota el guest.
- **Implicación customización**: kernel guest custom requiere la clave privada (ausente en el
  firmware) o sustituir `public-key.pem` en el IFS (re-empaquetar + re-firmar hvImage, sortear
  su propia verificación). Segunda capa por encima de la firma de paquete (KEY_REVOKE).

### 6.3 Almacenamiento (eMMC) y layout
- `emmc-setup.sh`: `devb-sdmmc ... naming="a0#" ... vid=0x8086,did=0x5acc` (Intel/Apollo Lake
  SDIO) → eMMC como **/dev/a0b*p0** (naming QNX).
- `mount-setup.sh`: **/dev/hda4** = rootfs QNX6 → /mnt (vm/linux/, mount_qnxrootfs.sh).
- **/mnt2** = partición con `early.ifs`, `basefs.ifs`, `linux.pat`, `qnx_debug_early.sh`,
  `qnx_debug_base.sh`.
- **Objetivo de dump (banco)**: eMMC completo (dd de /dev/a0b* o todas las particiones hda*).

### 6.4 Red del host QNX (acceso en banco)
- vp0 = **172.16.21.2/24** (intranet, p2p con guest), vp1 = **172.16.22.2/24** (extranet
  "for logging", bridge0). Default route 172.16.22.3 (gateway vía vp1). MACs dummy hardcodeadas.
- El host corre **sshd + inetd + ntpd + tcpdump** → posible shell por red si se alcanza
  172.16.21.x / 172.16.22.x.
- `tcpdump-SLC.sh`: captura **172.16.21.2 port 54534** ("SlaveController") → protocolo de
  control proprietary host↔algo (pista para el plan de banco).

### 6.5 Superficie de acceso / debug (donor bench)
- **UART**: `devc-serpci` (driver serie PCI) en el IFS → consola serie posible.
- **Hooks de debug**: `/mnt2/qnx_debug_early.sh` + `qnx_debug_base.sh` auto-ejecutan al arrancar
  si existen → **ejecución de código/root en el host QNX** si se puede escribir en /mnt2 (vía
  UART shell o montando el eMMC). Vector de acceso persistente.
- **hv_soft_vup del IFS = 71 KB** (entry point de update lanzado por guestos-setup.sh y por
  hmvup.sh del paquete) ≠ `soft_vup.bin` RE'd = **3.4 MB** (gestor full MVUP+rpanz+verchk; md5
  distinto; NO está en el IFS de arranque — vive en basefs.ifs/early.ifs o en el guest). El RE
  de PGVERCHK/verchk (§5.6) aplica a la lógica del gestor de 3.4 MB.

### 6.6 Plataforma (confirmado)
- **Intel Apollo Lake**: `apl_ssdt.aml` (ACPI), `drm_intel_gp12_gvtg` (GVT-g, GPU virtualizada
  para el guest), board `intel-abl/APL` en paths de build del BSP QNX.
- Guest Linux: ADIT/Genivi6, kernel 4.9.52 (strings), lanzado por `qvm` (QNX Virtual Machine
  monitor = hypervisor type-1). Host QNX: procnto + IFS, fs QNX6, CAM storage (devb-sdmmc),
  red io-pkt-v6-hc.

### 6.7 hv_soft_vup (71 KB) — orquestador de update del host + portero Secure Boot
Entry point de update del host QNX (lanzado por `guestos-setup.sh` con `on -p8r` y por `hmvup.sh`
del paquete). ELF x86-64 **shared object QNX** (interp `ldqnx-64.so.2`), **stripped** (sin
secciones ni símbolos estáticos). Las strings revelan que es el **gestor completo de update/repro
+ verificador de la cadena de boot del guest**:
- **Servidor de red (RE con r2, fcn.0000ca60, noreturn, llamado desde main)**: servidor
  **TCP en puerto 52001** (socket AF_INET/SOCK_STREAM, bind INADDR_ANY, backlog 5) que
  **acepta SOLO conexiones desde `172.16.21.3`** (el guest Linux): `inet_ntoa` del peer +
  `repe cmpsb` (11 chars) vs la string `"172.16.21.3"` @0xd460; cualquier otra IP → close y
  loop. Conexión permitida → `setsockopt` (level 0xffff, optname 0x1006) + **handler
  fcn.0000c980** (169 B): lee **4 bytes = código de comando u32** y hace switch de **7 comandos
  (0-6)** con jump table @0xd340 → cmd 5/6 → fcn.0000c830(esi=5/6), cmd 4 → fcn.0000c660,
  cmd 3 → fcn.0000c570, cmd 2 → fcn.0000c470 (cmd 0/1 → otros handlers). **Canal de control de
  update = guest MVUP (172.16.21.3) → host hv_soft_vup por TCP 52001**, gateado por IP interna
  (no expuesto a USB/WiFi). Semántica de comandos (RE sub-handlers, r2 con `scr.color=0`): cada cmd = [read request `bed0`]
  → [transform `c040` (autocontenido, 0 libc = CRC/hash de integridad)] → [memcmp 32 B vs magic
  `s1`] → [operación propia] → [write respuesta 208 B `bfb0`]:
  - **cmd 0/1** → no-op (return inmediato, jump a epílogo).
  - **cmd 2** (`c470`→`4df0`): gestión del **fichero de update QNX** — stat/open/remove/fsync
    sobre `/mnt/vm/` (`repro_qnx_update_file`). Req 40 B → resp 208 B.
  - **cmd 3** (`c570`→`5980`): operación **repro del hvImage** — referencia `/repro/hvimg/`.
    Req 36 B → resp 208 B.
  - **cmd 4** (`c660`→`5af0`): **escritura de blob hvImage de longitud variable** — lee campo
    `size` → malloc(size+0xb0) → open/lseek/fsync escribiendo en `/repro/hvimg/` (transferencia
    bulk del backup del hvImage).
  - **cmd 5/6** (`c830`→`5eb0`, esi=5/6): operación **trivial** (`5eb0` sin libc/strings —
    probable seteo de flag/estado, cf. `repro_enable_linux_1st..6th` / `repro_enable_qnx_1st/2nd`).
  → Confirma el rol repro del host: backup del hvImage en `/repro/hvimg/`, fichero de update QNX
  en `/mnt/vm/`, estados enable por config. En el banco donante, con shell en el guest
  (172.16.21.3) se puede hablar con el host por TCP 52001 (cmds u32) — interno, IP-gateado.
- **Artefactos de boot del guest** (cada uno con `.hash` + `.sign` + `.sign.hash`): `bzImage`,
  `linux.config` + **`linux.config_1..6`** (6 variantes), `hv_setup.sh`, `guest_setup.sh`,
  `mount_qnxrootfs{,_1,_2}.sh`. Los verifica (hash+firma) y selecciona cuál boota el guest.
- **Su propio boot image**: `hvImage_abl_emmc.img` + `.hash` → puede actualizar/reemplazar el
  hvImage (estados `repro_hv_backup` / `repro_hv_replacing` / `repro_hv_replaced`).
- **repro / rollback**: backups en `/repro/back/`, `/repro/back/linux/`, `/repro/hvimg/`;
  máquina de estados `repro_enable_linux_1st..6th` (↔ linux.config_1..6), `repro_enable_qnx_1st/
  2nd`, `repro_internal_status_replaced/replacing_m/n`, `repro_qnx_update_file`.
- **Particiones eMMC**: `/dev/hda0, hda1, hda4, hda5, hda19`; fs `qnx6`; `mount`/`umount` +
  `mount_qnxrootfs*.sh`.
- **Implicación customización**: la cadena de boot del guest (bzImage + linux.config_N) está
  hash+firma-verificada por hv_soft_vup → un kernel/config custom exige regenerar `.hash`+`.sign`
  (clave privada) o parchear la verificación de hv_soft_vup. El hvImage también es actualizable
  (`.hash`). El servidor de red (172.16.21.3) = posible vector de trigger de update.
- **Nota**: `hv_setup.sh`/`guest_setup.sh` NO están en el IFS (en eMMC /mnt o /repro, o los
  genera el update). `scripts/qnx/` del IFS solo contiene `qnx-disk-mount.sh`.