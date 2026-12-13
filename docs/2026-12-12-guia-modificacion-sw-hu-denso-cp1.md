# Guía de modificación del SW de la HU — Toyota GR86 / Subaru BRZ (Denso CP1, plataforma Intel Apollo Lake)

> **Objetivo:** referencia detallada y operativa para modificar el software de la unidad de
> infoentretenimiento Denso del GR86/BRZ (2ª gen, proyecto `CP1CCU` / `CP1.5`).
> **Fecha:** 2026-12-12. **Estado:** modelo de viabilidad cerrado sobre el paquete público
> Subaru CP1.5 (`FM1WxM073-980`); falta el paquete oficial GR86 (ver §10).
> **Convención:** cada hecho se marca **[VERIF]** (comprobado con Ghidra/objdump/r2/DLT en vivo)
> o **[INF]** (inferencia razonable, sin probar). Nunca subir a git volcados/binarios
> (`.bin/.img/.pkg/.zip`), el VIN ni números de serie de la unidad (regla del repo).

---

## 0. Resumen ejecutivo (TL;DR)

- La HU es un **host QNX (hypervisor) + un guest Linux (ADIT/Genivi6)** virtualizado con `qvm`
  sobre **Intel Apollo Lake** **[VERIF]**.
- El software se distribuye en un **paquete `ALLUPD-NAVI.pkg`** (contenedor big-endian `TIFF/NAVI`)
  con 4 grupos de imágenes: rootfs QNX, rootfs Linux, componentes de host (bzImage, configs de VM,
  hvImage) y audio/registro (VR) **[VERIF]**.
- **Capa forjable:** las imágenes de **rootfs** se integran con **CRC-32** (HASHLISTEX), sin firma
  criptica → se pueden modificar y recalcular CRC **[VERIF, confianza alta]**.
- **Capa no forjable sin clave privada:** el **kernel del guest** (`bzImage`) y las **configs de VM**
  (`linux.config_N`) van firmados **RSA-2048/SHA256**; hay que conservarlos **byte-idénticos**
  **[VERIF]**. El guest los verifica contra una clave pública embebida al arrancar **[VERIF]**.
- **KEY_REVOKE** (revocación de claves) es **opcional**: su ausencia se tolera (path condicional por
  nombre, no es un gate de instalación) **[VERIF]**.
- **No hay puerta numérica de anti-rollback** en la vía de update: `compare_version` es un validador
  de **consistencia** (igualdad de cadenas), no compara "versión más nueva" **[VERIF]**.
- **Receta:** reconstruir el paquete desde una base oficial conservando los ficheros firmados
  byte-idénticos, modificando solo rootfs, recalculando CRC-32 y sin KEY_REVOKE → pasa verchk y
  sign_verify. Pipeline probado end-to-end offline sobre el prototipo CP1.5 (§4, §9).
- **Cuello real:** no existe paquete oficial GR86 público; la materia prima GR86 requiere vía
  donante o zip de dealer (§10).

---

## 1. Plataforma y arquitectura

**[VERIF]** (logs DLT de la HU real + RE del paquete/firmware CP1.5 + strings del IFS de arranque):

- **SoC:** Intel **Apollo Lake** (x86-64). IDs PCI `0x5AB2/B4/B6/B8` (I2C APL); el driver de Denso
  usa el naming legacy "baytrail". La placa del BSP QNX es `intel-abl/APL` — **"abl" es el nombre de
  la placa (Apollo Lake), NO Android Boot Loader** (esto rebaja la vía fastboot/ELK).
- **Hipervisor:** QNX Neutrino como **host** + **QNX Virtual Machine monitor (`qvm`)** (hypervisor
  type-1). El **guest Linux** es ADIT/**Genivi6**, kernel `4.9.52-i915-gvt_qnx`, rootfs virtio
  (`/dev/vdb`), con **GVT-g** (GPU virtualizada Intel, `drm_intel_gp12_gvtg`).
- **Red interna:** host QNX `172.16.21.2` (vp0, intranet p2p con el guest) y `172.16.22.2` (vp1,
  extranet "for logging"); gateway `172.16.22.3`. El guest Linux es `172.16.21.3`. MACs dummy
  hardcodeadas. El host corre `sshd` + `inetd` + `ntpd` + `tcpdump`.
- **Almacenamiento (eMMC):** lo controla el host QNX vía `devb-sdmmc` (`naming="a0#"`,
  `vid=0x8086,did=0x5acc`) → el guest Linux lo ve como virtio `vdb/vdd/vde`. En el host:
  - `/dev/hda4` = rootfs QNX6 → montado en `/mnt` (contiene `vm/linux/bzImage`, `linux.config`).
  - `/mnt2` = partición con `early.ifs`, `basefs.ifs` (IFS de apps QNX), `linux.pat` (hibernación)
    y los hooks de debug.
  - El eMMC completo se ve como `/dev/a0b*p0` (naming QNX de `devb-sdmmc`).
- **Componentes de proyecto:** códigos `CP1CCU` (GR86) / `CP1.5` (Subaru Outback/Forester Gen 4.5);
  app de log DLT `RPRO8ARPC`; daemon de update `soft_vup` (MVUP).

---

## 2. Cadena de arranque y Secure Boot (las dos capas de firma)

**[VERIF]** (IFS de `hvImage_abl_emmc.img` extraído con `dumpifs`, 282 ficheros):

### 2.1 Cadena de arranque del host
1. El host QNX boota (procnto + IFS de `hvImage_abl_emmc.img`).
2. `startup` → `guestos-setup.sh` + `qnxapp-start.sh`:
   - `qnxapp-start.sh`: monta disco → `mount_qnxrootfs.sh` (`/mnt` = `/dev/hda4`, QNX6) →
     `mount_ifs /mnt2/early.ifs` y `/mnt2/basefs.ifs` en `/usr/local/base` → **hooks de debug**
     (`/mnt2/qnx_debug_early.sh` y `/mnt2/qnx_debug_base.sh` se ejecutan si existen) → apps QNX.
   - `guestos-setup.sh`: hibernación (`dd /mnt2/linux.pat → /dev/ramex0`, RAM disk 64 MB) → config
     PCI (`pci-tool`) → audio/network → **verifica la firma del kernel del guest** → si OK,
     `setpgrp /sbin/qvm @/mnt/vm/linux/linux.config` arranca el guest Linux → lanza `hv_soft_vup`.
3. `network-setup.sh`: `io-pkt-v6-hc` con NICs p2p host↔guest; `inetd`; `ntpd`.

### 2.2 Secure Boot del guest Linux (capa 2 de firma)
- El kernel del guest (`/mnt/vm/linux/bzImage`) y la config de VM (`/mnt/vm/linux/linux.config`)
  van **firmados RSA-2048/SHA256**, verificados contra **`/etc/system/key/public-key.pem`** (RSA-2048,
  exp 65537, presente en el IFS de arranque).
- **Firma parcial del bzImage:** solo se verifican 3 chunks de 100 KB (offsets 0, 2 MB y 4 MB del
  bzImage concatenados); `linux.config` se verifica completo.
- Auth fallida → `guestos_auth_failed`, el guest **no arranca**. OK → `qvm` boota el guest.
- **Implicación para customizar:** un kernel/config de guest custom exigiría la **clave privada**
  (ausente en el firmware) o sustituir `public-key.pem` en el IFS (re-empaquetar y re-firmar el
  hvImage, sorteando su propia verificación). **La vía práctica NO toca el kernel del guest**: se
  modifica la rootfs de las apps (capa 1, CRC-32), no el kernel.

### 2.3 Capa 1 de firma (paquete de update)
- La integridad del paquete se verifica por **CRC-32** (HASHLISTEX) para las imágenes de rootfs, y
  por **firma RSA-2048** (`.sign`) solo para `bzImage` y `linux.config_N`. Ver §3 y §4.

---

## 3. Formato del paquete de update (`ALLUPD-NAVI.pkg`)

**[VERIF]** (parseo del paquete CP1.5 real de 4,67 GB + `unpack_pkg.py` del repo
`subaru-denso-tools` + Ghidra sobre `soft_vup.bin`). Contenedor **big-endian**, tag `TIFF`,
plataforma `NAVI`.

### 3.1 Cabecera del paquete
| Campo | Offset | Tamaño | Notas |
|---|---|---|---|
| `header_size` | `0x00` | be32 | CP1.5 = `0x1074` (4212); Gen6 = `0xF8C` |
| `platform` | `0x08` | 32 B counted | p.ej. `NAVI` |
| `release` | `0x2C`/`0x30` | counted | p.ej. `2000-01-01-01` |
| `format_tag` | `0x54` | 4 B | `TIFF` |
| `group_count` | `0x58` | be32 | CP1.5 = 4 |
| offsets de grupo | `0x5C + 4i` | be32 | i = índice de grupo |

### 3.2 Estructura de grupo
- `name`/`version`: counted 32 B en `@+0`/`@+4` y `@+0x24`/`@+0x28`.
- `entry_count`: be32 `@+0x48`.
- **Entradas de 152 B** desde `+0x4C`: `name` counted 128 B `@+0`/`@+4`, `type` be32 `@+0x84`,
  `size` be64 `@+0x88`, `offset` be64 `@+0x90`.

### 3.3 Grupos del paquete CP1.5 (4 grupos, 25 entradas)
| Grupo | Contenido | Tamaño aprox. |
|---|---|---|
| `NAVIQRFS` | `QNX_rfs.img` (IFS QNX, MBR+qnx6) | 450 MB |
| `NAVILRFS` | `Linux_rfs.img` (ext4, rootfs del guest) | 2,7 GB |
| `NAVIHVOS` | `bzImage`(+`.sign`), `linux.config_1..6`(+`.sign`), `hvImage_abl_emmc.img`, `hmvup.sh`, `mount_qnxrootfs*.sh` | ~30 MB |
| `NAVIVR` | `Linux_vr.img` (audio/registro, `natp.exe`=StarRec PAL) | 1,47 GB |

- Los datos van **contiguos en orden de tabla** desde `header_size`.
- **`bzImage`: CRC real = `0xffffffff`** (sentinel — el kernel se verifica por firma, no por CRC).
- **`.sign`** = entradas propias de 256 B (RSA-2048 crudos), distintas por fichero.
- `hvImage_abl_emmc.img` = CRC real, **no firmado** por la firma de paquete (pero `hv_soft_vup` le
  verifica `.hash` — ver §6.3).

### 3.4 HASHLISTEX.DAT (integridad CRC-32)
- **Cabecera real de 16 B** = `>4H` [`size=16`, `count`, `record_size=160`, `flags=0x8000`] **+ 8 B
  de padding ceros** (sin el padding, el rebuild falla el assert de tamaño — pitfall confirmado).
- **Records de 160 B** = `name` 128 B NUL + `CRC-32` be32 `@+128` + 28 B padding.
- CRC-32 de integridad (**forjable**); no es autenticación.

### 3.5 Variantes regionales del nombre esperado
**[VERIF]** (strings de `soft_vup`): `%s/SOFTPKG/%s/ALLUPD-NAVI.pkg` (EU) +
**`ALLUPD-NAVIG_JP.pkg`** (Japón) + **`ALLUPD-NAVIG_LA.pkg`** (Latinoamérica). Búsqueda:
`SOFTPKG/COMMON/` y luego `SOFTPKG/<model-id>/`. **No existe variante `ALLUPD-AUDIO`** → el dominio
AUDIO probablemente espera el mismo `ALLUPD-NAVI.pkg` **[INF, a confirmar en sesión de coche]**.

---

## 4. Pipeline de reconstrucción del paquete

**[VERIF]** — herramientas operativas y ensayadas (en el scratch de la VM de trabajo, **no en git**
por ser scripts grandes; la lógica queda documentada aquí):

- **`analyze_pkg.py`**: parsea el paquete + aplica los gates de la HU + mapa `.sign` + CRC real leído
  del paquete vs HASHLISTEX por grupo → genera `pkg_analysis.json`.
- **`rebuild_pkg.py`**: conserva la cabecera y **re-empaqueta solo `size` (be64 `@+0x88`) y `offset`
  (be64 `@+0x90`) por record de 152 B**; datos contiguos en orden de tabla desde `header_size`;
  acepta **mods por entrada** (sustituir fichero); **regenera HASHLISTEX por grupo** (cabecera 16 B
  real); **sin KEY_REVOKE**.
- **`verify_pkg.py`**: gates + estructura + CRC + diff vs original (`--orig-analisis`).
- **`neg_test_gates.py`**: replica los 3 rechazos de la HU sobre `header_size` (ver §6.2).

### Ensayo real (paquete CP1.5, 4.667.449.176 B)
- `rebuild_pkg.py` → **8,8 s**, salida 4.667.449.207 B (original + 31 B por `hmvup.sh` 34→65 B).
- `verify_pkg.py` → **PASS**: 19/20 entradas con registro CRC intactas + 1 modificada a propósito
  (`hmvup.sh`, CRC `65798c36`→`5bf82198`).
- `neg_test_gates.py` → los 3 rechazos de la HU reproducidos (§6.2) + control válido aceptado.

### Receta de reconstrucción (lo que hay que conservar vs. modificar)
1. **Conservar byte-idénticos:** `bzImage`, `bzImage.sign`, `linux.config_N`, `linux.config_N.sign`
   (firmados RSA — no se pueden re-firmar sin la clave privada).
2. **Modificar:** imágenes de rootfs (`Linux_rfs.img`, `QNX_rfs.img`, `Linux_vr.img`) — montarlas
   (ext4 / qnx6), cambiar lo necesario.
3. **Recalcular:** CRC-32 de HASHLISTEX de cada grupo modificado.
4. **Omitir KEY_REVOKE** (ausente = plano, tolerado — §5).
5. **Conservar** los campos de cabecera TIFF originales (`header_size`, `platform`, `release`,
   `format_tag`, offsets de grupo) y el orden de tabla.

---

## 5. KEY_REVOKE (revocación de claves) — opcional, ausencia tolerada

**[VERIF]** (Ghidra/objdump sobre `soft_vup.bin`, functions `mvup_fileope_check_key_revocation_file`
@`0x4ebd70`, `mvup_download_chk_file_key_revocation` @`0x4b5b30`,
`mvup_download_install_file_key_revocation` @`0x4b6030`):

- **Detección** (`check_key_revocation_file`): es un **matcher de nombre de fichero** (no de
  contenido). Devuelve 1 si el nombre (a) no empieza por `.` (0x2e), (b) tiene **longitud 22**,
  (c) prefijo de 10 chars == **`KEY_REVOKE`**, (d) chars 18-21 == **`.DAT`** → patrón
  **`KEY_REVOKE********.DAT`** (KEY_REVOKE + 8 chars libres + `.DAT`).
- `chk_file_key_revocation` itera los *ficheros de software* del paquete; si alguno casa, registra el
  paquete (entry 0x98 B + nombre + offset) y devuelve 1.
- **Instalación** (`install_file_key_revocation`): el caller la **gatea** — `call chk; cmp $1,%al;
  jne skip` (@`0x4b6ae7`/`0x4b6af2`): solo se llama si la detección devolvió 1. Abre el fichero
  (`Rpfaw_posix_open`), lee 0x998 bytes y procesa la revocación.
- **Conclusión: la ausencia de KEY_REVOKE se tolera.** Un paquete sin ese fichero → detección no lo
  marca → la instalación de revocación se salta → el paquete se instala normal. **Esto valida el
  pipeline de reconstrucción sin KEY_REVOKE.** La revocación es un path condicional por nombre, no
  un gate de instalación.
- **[INF]** El paquete oficial CP1.5 **no incluye** KEY_REVOKE ni se logueó en ninguna sesión DLT →
  ausencia = plano (CRC-32). La política criptica global del paquete viene de ahí
  (`encryption_info{sig_type,sig_key,enc_key}`); sin KEY_REVOKE, `sig_key=0` → ficheros sin firma.

---

## 6. Flujo de update y gates (vía USB)

### 6.1 Detección en el USB (lados rpanz_*/mvup_*, guest Linux)
**[VERIF]** (DLT de la HU real, sesiones 11 y 12-dic):
- La HU escanea el USB **en el evento de inserción con la pantalla de actualizar abierta** (también
  se dispara al entrar en la pantalla con el stick ya conectado).
- `rpanz_fileope_check_file` busca **`REPRO_MNG.csv`** en raíz + subdirectorios de
  `/media/usb-sda1-1-<idx>-1/`. Sin CSV con assy válido → recurre al HASHLIST viejo
  (`HASHLIST_OLD_NAME`).
- **El CSV SÍ desciende a subcarpetas** **[VERIF, 12-dic]**: valor CSV del dominio → subcarpeta →
  nombre esperado `ALLUPD-NAVI.pkg` (hardcodeado por dominio). p.ej. fila MSOC=`TESTMSOC` →
  `/media/usb-sda1-*/MSOC/TESTMSOC/ALLUPD-NAVI.pkg`.
- **Corte anticipado por dominios:** el fallo de un dominio aborta la cadena antes de los siguientes
  (AUDIO nunca se tocó si MSOC falló primero) **[VERIF, DLT 12-dic]**.

### 6.2 Gates de parseo del paquete (`rpanz_fileope_read_updatepackage`)
**[VERIF]** (Ghidra + DLT): `header_size` debe cumplir **(1) ≠ 0, (2) ≥ 116, (3) < package_file_size**.
El dummy de prueba murió exactamente en el gate (1)/(2) → `Rpanz_analyze_package_media` devuelve
`0xfffffffe` → «No se pudo cargar el software». Escalera de mensajes de la HU **[VERIF]**:
1. «no detecta el software» = candidato ausente (se omite en silencio).
2. «No se pudo cargar el software. Desconecta el dispositivo USB…» = candidato encontrado + parseo
   fallido.
3. «Se ha detectado una actualización de software. Pulse OK» = carga válida.
- **Regla de seguridad:** NO pulsar OK con KWIs/paquete de otra marca (riesgo de brick). Cooldown
  **30 min** tras intento fallido (T-SB).

### 6.3 Verificación de versión (verchk / PGVERCHK.DAT) y firma (sign_verify)
**[VERIF]** (Ghidra rondas 2-9 sobre `soft_vup.bin`):
- La cadena USB→install: comprobación del medio → `make_verchk_info` → **`PGVERCHK.DAT`** en
  `/data/swupdate/ver_check/` → `matrix_item_0001` puebla sign_verify → `Rpdac_request_sign_verify`
  (**RSA-2048 bloqueante**: `PEM_read_RSA_PUBKEY`/`RSA_public_decrypt`/`EVP_sha256`) →
  `Rprc_request_install_start` (RPRC flashea).
- **Formato PGVERCHK.DAT:** cabecera `0x118` + bloque de paquete `0x1958` + record de software
  `0x110` (`name[36]@0`, `ver_before[32]@0x30`, `after_verup_ver[32]@0x54` ≤13 chars, `kind` u8
  `@0x78`, `status` u32 `@0x108`).
- **`compare_version` = validador de consistencia, NO puerta numérica de anti-rollback**: el resume
  exige **igualdad de cadenas** (kind, nombre 32 B, versiones, status), no "versión más nueva".
  Jump table por `verup_kind` (hasta 0x15 = 22 kinds). Sentinel `.rodata` @`0x635bd0` =
  `"ZZZ…Z"` (32×0x5a) = "versión sin setear" (rechaza si `after_verup_ver` son 32 Z).
- **Conclusión anti-rollback [VERIF]:** no hay compuerta monotónica numérica en esta vía; la
  restricción de "no bajar de versión" (si existe) vendría del contenido del paquete/estado, no de
  `compare_version`. **[INF]** El anti-rollback real (si hay) iría contra estado monotónico en
  hardware (OTP/RPMB) — no observado en la vía USB/update.
- **Firma por fichero:** `encryption_info{sig_type,sig_key,enc_key}` se pasa por parámetro; las
  rootfs públicas van **claras + solo CRC-32 (sin `.sign`)** → **modificar rootfs + recalcular
  HASHLISTEX CRC debería pasar** sign_verify/verchk **[VERIF, confianza alta]**. La boot chain
  RSA-2048 (bzImage/configs) **no se toca**.
- **Dato clave CP1.5:** los updates oficiales funcionan con el mismo `soft_vup` → sign_verify NO
  cubre RSA las rootfs.

### 6.4 Protocolo guest↔host para el flash (TCP 52001)
**[VERIF]** (r2 sobre `hv_soft_vup`, 71 KB, ELF x86-64 QNX del host):
- El host levanta un **servidor TCP en puerto 52001** (INADDR_ANY) que **solo acepta conexiones
  desde `172.16.21.3`** (el guest Linux); otras IP → se cierra la conexión.
- El guest (MVUP, `soft_vup.bin` 3,4 MB ELF Linux) se conecta y manda **comandos de 4 bytes (u32)**;
  un dispatcher de **7 comandos (0-6)**. Estructura de cada cmd:
  `read` → `transform` (CRC/hash autocontenido) → `memcmp` 32 B vs magic → operación → `write` 208 B.
- Semántica mapeada: **cmd0/1** = no-op; **cmd2** = gestión del fichero de update QNX (`/mnt/vm/`,
  `repro_qnx_update_file`); **cmd3** = repro del hvImage (`/repro/hvimg/`); **cmd4** = escritura de
  blob hvImage de longitud variable (campo `size`→malloc→open/lseek/fsync a `/repro/hvimg/`);
  **cmd5/6** = seteo trivial de flag/estado (cf. `repro_enable_linux_1st..6th` /
  `repro_enable_qnx_1st/2nd`).
- **Rol del host:** orquestador de update + **portero del Secure Boot** (verifica `.hash`/`.sign` de
  bzImage/linux.config) + gestiona **repro/rollback** (backups en `/repro/back/linux/`,
  `/repro/hvimg/`; se actualiza a sí mismo: `hvImage_abl_emmc.img`+`.hash`).
- **[INF]** Es un canal **interno e IP-gateado** (no expuesto a USB/WiFi). En banco donante, con
  shell en el guest se puede hablar con el host por 52001.

---

## 7. Manifiesto CSV (`REPRO_MNG.csv`)

**[VERIF]** (descifrado del CSV real CP1.5, SJIS→UTF8 + RE de `soft_vup` + DLT GR86):

- **Cabecera:** `ASSY　品番,MSOC,VCPU,CID,AUDIO,RADIO,DTV,SXM,MAP,GRC` (el `品番` va en SJIS
  `81 40 95 69 94 d4`; separador CRLF). → **9 columnas de dominio** tras el assy.
- **Filas:** `<assy>*,<subcarpeta por dominio>` con `NA` en los dominios sin update.
  - El **assy** se matchea con **wildcard `*`** (confirmado en código: cmp carácter a carácter,
    `0x2a`=comodín, len 10). Assy de plataforma GR86 = **`468700490*`** (nº de pieza de plataforma
    `TG7CMM130`, **no** serie de la unidad; vive en `TY_PARAM_INDATA_STC` en **BCD**:
    `46 87 00 49 04` → "468700490*").
  - El **valor de la columna MSOC = subcarpeta de model-id**: p.ej. `468700421*,FM1WMM,…` →
    `MSOC/FM1WMM/ALLUPD-NAVI.pkg` (coincide con el layout del zip).
- **Dominios GR86** (DLT 11-dic): `NAVI`, `CLARION` (audio), `AUDIO`/gracenote, `MSOC`.
  **Vendor de audio GR86 = CLARION** **[VERIF]** (`res_soft_getver.pack_name/soft_name:[CLARION]`
  ×10 en DLT) — frente al `memcmp "YAMAHA"` de CP1.5 para el dominio ADP. **[INF]** El tag vendor
  que chequea el ADP KWI en GR86 podría ser CLARION (confirmar con paquete real).
- **Model ID hardcoded por build [VERIF CP1.5]:** `14THENJP-AC01`; el filename debe matchear
  (`memcmp(filename,model_id,8)` + `memcmp(filename+9,model_id+9,4)`). **[INF]** El GR86 tendrá su
  propio model-id (no sale en los DLT; hace falta el paquete real).
- **`ssm_repro.csv`** (CP1.5) = formato aparte: `EcuData/EcuMaker=SBR/System=CCU/TargetSWID/
  TargetPartsNo/Model CH2/Grade High` — lista de updates SBR para flujo FOTA/diag, relacionado con
  `Mvup_auth_verify_key` (`u1_have_ssm`).

---

## 8. Versiones y nomenclatura

**[VERIF]** (DLT GR86 + T-SB-0110-24 + tables de versión Subaru):
- **Versión de la HU GR86 (EU):** `TG7CMM130-680` (leída del menú "Información del sistema" y
  confirmada en DLT: ruta `/0/1/2/HCUSoft/DENSO/MSOC/TG7CMM130-680`).
- **Formato de versión:** `<PARTE><NNN>-<NNN>` (p.ej. `TG7CMM130-680`).
- **Familia CMM13x compartida entre líneas de modelo:** `TG7CMM130`/`TG1CMM130` (GR86),
  `Fx1CMM13x` (BRZ), `T41/T47CMM…`, `FG1CMM130-680`, `F41CMM132-180` — **misma linaje de software,
  prefijos de modelo distintos**. La versión **`130-680` aparece compartida** entre varias líneas.
- **Escalera GR86 pública (T-SB-0110-24 Rev1):** v9 `<T41CMM101-880` → v10 `T41CMM121-870` →
  v11 `rb_update_2022_GR86_HU_A_11.zip` → v12 → v13 `rb_update_2024_GR86_HU_A_13.zip` →
  v14 `rb_update_2025_GR86_HU_A_14.zip`.
- **[INF]** Un GR86 japonés esperaría `ALLUPD-NAVIG_JP.pkg`; el JDM se vende **sin HU de serie**
  (navi 7" opcional de dealer, solo funciona en Japón) — cero sharing comunitario.

---

## 9. Procedimiento de modificación paso a paso (la receta operativa)

> Premisa: se dispone de una **base oficial** (paquete GR86 real o volcado de donante) y de una
> **unidad sacrificial + volcado completo del original** (regla de seguridad del repo, §10).

1. **Preparar la base:** obtener `ALLUPD-NAVI.pkg` oficial (o extraerlo del volcado de donante).
2. **Extraer:** `unpack_pkg.py` (del repo `subaru-denso-tools`) → grupos + entradas + HASHLISTEX.
3. **Analizar:** `analyze_pkg.py` sobre el paquete → `pkg_analysis.json` (gates HU + mapa `.sign` +
   CRC reales vs HASHLISTEX).
4. **Modificar rootfs:** montar `Linux_rfs.img` (ext4) / `QNX_rfs.img` (qnx6) / `Linux_vr.img` y
   aplicar los cambios deseados (apps, audio, UI, configs de no-arranque).
5. **Reconstruir:** `rebuild_pkg.py <base.pkg> <custom.pkg>` con los mods — **conservando
   `bzImage`/`linux.config_N`/`.sign` byte-idénticos**, recalculando CRC-32 de los grupos tocados,
   **sin KEY_REVOKE**, conservando cabecera TIFF y orden de tabla.
6. **Verificar offline:** `verify_pkg.py <custom.pkg> --orig-analisis pkg_analysis.json` → debe dar
   **PASS** (gates + estructura + CRC + diff esperado). Opcional: `neg_test_gates.py`.
7. **Flashear (en la sacrificial, con volcado previo):** montar el USB con el layout de la HU
   (`REPRO_MNG.csv` en raíz + carpetas por dominio + `HASHLIST`/KWIs si el flujo viejo lo
   requiere), conectar con la pantalla de actualizar abierta, y seguir el updater propio de la HU.
   **NO pulsar OK** hasta confirmar que el paquete es el custom correcto y la unidad es sacrificial.
8. **Diagnóstico:** exportar DLT (menú dealer → "Registro de diagnóstico → Exportar a USB") para
   ver los logs `rpanz_*`/`mvup_*` y confirmar qué esperó la HU (rutas, verchk, sign_verify).

---

## 10. Restricciones, riesgos y qué falta

- **[VERIF] Cuello principal: no existe paquete oficial GR86 público.** Vías investigadas y su
  estado:
  - `t3.tms.toyota.com` (dealer): resuelve DNS pero el TLS se corta desde fuera = **solo red de
    concesionario**. El link `rb_update_<año>_GR86_HU_A_<nn>` va embebido (anotaciones `/URI`) en el
    PDF de T-SB-0110-24.
  - Portal público `toyota.com/firmware-updates`: el JSON de descargas da **403 S3 AccessDenied**
    (componente muerto); la página declara "no updates available" para GR86.
  - OTA (RedBend `prod2nd2018.m45asterope.redbend.com`): backend **medio muerto**; las unidades EU
    no reciben oferta ("no hay actualización"); la IP USA no lo reactiva.
  - Comunidad de sharing: **solo Subaru** (gen6firmware.com, subaruoutback.org → Drive/mega);
    **cero Toyota/GR86/BRZ**. BRZ zips = Subarunet (dealer). Japón = dealer (JDM sin HU de serie).
  - **Vía donante** (comprar unidad GR86/BRZ usada + volcado en banco) = la más directa.
- **[VERIF] Riesgo de brick:** no flashear la unidad del coche diario sin **unidad sacrificial** ni
  **volcado completo previo** del original. La boot chain RSA del guest **no se toca** (sigue
  verifies), pero un rootfs corrupto puede dejar la HU sin arrancar → el volcado permite restaurar.
- **Secure Boot:** modificar el **kernel del guest** no es viable sin la clave privada (§2.2). La
  customización realista es a nivel de **rootfs de apps** (CRC-32, §4/§6.3).
- **Anti-rollback:** no hay compuerta numérica en la vía update (§6.3); **[INF]** si existe
  restricción de downgrade sería contra estado monotónico en hardware (no observado).
- **Reglas del repo (CONTRIBUTING.md):** nunca a `main` directo (rama + PR, squash-merge lo aprueba
  otra persona); **prohibido** subir volcados/binarios (`.bin/.img/.pkg/.zip`), claves, VIN ni
  números de serie de la radio; antes de flashear, volcado completo del original.
- **Cooldown 30 min** tras intento de update fallido (T-SB). No pulsar OK con paquete ajeno.

---

## 11. Verificado vs. inferido (resumen)

**[VERIF]** (Ghidra/objdump/r2 sobre `soft_vup.bin` + `hv_soft_vup` + IFS de `hvImage`; DLT en vivo
de la HU GR86 11-12 dic; paquete público CP1.5 disecado):
- Arquitectura (QNX host + guest Linux vía qvm, Apollo Lake), cadena de arranque, Secure Boot del
  guest (RSA-2048/SHA256 + public-key.pem, firma parcial del bzImage).
- Formato del paquete TIFF/NAVI (cabecera, grupos, entradas 152 B, HASHLISTEX 16 B+records 160 B,
  `.sign` RSA-2048), bzImage CRC=0xffffffff.
- Pipeline de reconstrucción ensayado (rebuild 8,8 s + verify PASS sobre CP1.5).
- KEY_REVOKE opcional y ausencia tolerada; gates de parseo (≠0, ≥116, <filesize).
- verchk/PGVERCHK (formato + `compare_version`=consistencia, no rollback numérico); sign_verify
  RSA bloqueante solo para ficheros firmados; rootfs = CRC-32 forjable.
- CSV (9 dominios, assy wildcard, MSOC=subcarpeta model-id), descenso a subcarpetas, short-circuit
  por dominios, CLARION como vendor de audio GR86.
- Protocolo guest↔host TCP 52001 (mapa de comandos 0-6), rol orquestador/portero de `hv_soft_vup`.
- Versión HU `TG7CMM130-680`, familia CMM13x compartida.

**[INF]** (razonable, sin probar en hardware GR86):
- El dominio AUDIO espera el mismo `ALLUPD-NAVI.pkg` (no hay variante ALLUPD-AUDIO).
- El tag vendor del ADP KWI en GR86 sería CLARION (en CP1.5 es YAMAHA).
- El model-id hardcoded del GR86 (no sale en DLT; se needs el paquete real).
- El anti-rollback real (si existe) iría contra hardware (OTP/RPMB), no observado en la vía USB.
- Que modificar rootfs + recalcular CRC pase sign_verify/verchk en GR86 (alta confianza por CP1.5,
  pero **nunca se probó una instalación real** — falta paquete GR86 + unidad sacrificial).

---

## 12. Herramientas y artefactos (ubicaciones — los binarios NO van a git)

- **Repo `subaru-denso-tools`** (clonado en el scratch de la VM): `unpack_pkg.py`,
  `verify_hashlistex.py`, `prepare_qnx_host.py`, `examples/linux-qvm.conf`, `serial_cmd.py`,
  `probe_rtsp.py`.
- **Pipeline de reconstrucción** (scratch de la VM, `pkg-pipeline/`): `analyze_pkg.py`,
  `rebuild_pkg.py`, `verify_pkg.py`, `neg_test_gates.py` + `pkg_analysis.json`.
- **RE de `soft_vup.bin`** (scratch): `soft_vup.bin` (3,4 MB, ELF x86-64 Linux del guest) +
  `/tmp/svup_dis.txt` (disassembly) + salidas Ghidra `/tmp/ghidra_decomp*.txt`.
- **IFS de arranque del host** (scratch): `hvwork/ifs2/` (282 ficheros extraídos de
  `hvImage_abl_emmc.img`: scripts de setup, `public-key.pem`, configs).
- **Corpus DLT de la HU real** (en la ota-pi, fuera del repo — llevan VIN): `~/drec*`.
- **Herramientas:** Ghidra 11.3.2 + Jython (`ghidra113_dir/`), radare2 (`r2`, con `scr.color=0`),
  `dumpifs` (askac/dumpifs, C, deps `liblzo2-dev`+`libucl-dev`), `objdump`/`readelf`.

---

*Documento generado por el agente (hermes) a partir del RE de las sesiones 2026-12-11/12. Los
hallazgos marcados [VERIF] están comprobados con herramientas sobre el firmware público CP1.5 y los
logs DLT de la HU real; los [INF] son inferencias pendientes de confirmar con el paquete oficial
GR86 y una unidad sacrificial.*