# RE del firmware Denso CP1.5/Gen6 y oracle DLT del GR86

**Fecha:** 2026-12-11 · **Unidad de referencia:** Toyota GR86 (Europa), HU Denso `TG7CMM130-680`, proyecto `CP1CCU` · **Fuentes:** paquetes públicos Subaru Denso CP1.5 y Gen6 (ver procedencia más abajo), RE estático de `soft_vup` (Ghidra), montaje del rootfs QNX, y export de diagnóstico (DLT) de la propia HU del GR86 con un stick de prueba.

Este doc recoge la investigación profunda del **motor de actualización** (`soft_vup`, mismo codebase en Subaru CP1.5/Gen6 y en la HU del GR86, donde loguea como `RPRO8ARPC`), la **disección de los paquetes de firmware públicos** de la misma familia de plataforma, y el **oracle en hardware real** (export DLT + stick de prueba). Separa lo **confirmado** (verificado por RE, logs o hardware) de lo **inferido**.

Complementa a `2026-12-10-investigacion-plataforma-denso-gr86-brz.md` (plataforma), `2026-12-10-estado-investigacion-firmware-custom.md` (fases) y `2026-12-11-instalador-usb-hu-hallazgos.md` (instalador USB). Adopta el protocolo de procedencia/SHA-256 propuesto en la PR de firmwares de referencia.

---

## Resumen

- La HU del GR86 y las Subaru CP1.5/Gen6 comparten **el mismo motor de actualización** (`soft_vup`) y el **mismo contenedor de paquete** (`ALLUPD-NAVI.pkg`, formato TIFF).
- La cadena de verificación completa queda mapeada: *media check* (manifiesto `REPRO_MNG.csv` + assy, o fallback `HASHLIST`/KWI) → *verchk* (`PGVERCHK.DAT`) → *instalación* (verificación **RSA-2048 bloqueante** con clave pública `repro`, motor `RPRC`).
- **La rootfs (QNX/Linux/VR) sólo lleva integridad CRC-32** (HASHLISTEX), **sin firma RSA**; la **boot chain** (bzImage + configs QVM) **sí lleva RSA-2048** (`.sign`).
- En **hardware real** (export DLT del GR86 + stick de prueba): el assy de plataforma `468700490*` **hace match**, la vía CSV→dominios es la activa, y con dominios sin paquete real el resultado es «no update» (`0xfffffffb`) — **nunca se alcanza la fase de instalación/sign_verify**.

---

## Lo confirmado (verificado por RE + logs + hardware real)

### Plataforma y familia
- Subaru CP1.5 (Gen 4.5) y Gen6 = **Intel Apollo Lake x86-64**, **QNX Neutrino como anfitrión + hipervisor QVM + VM guest Linux** (kernel `4.9.52-i915-gvt_qnx`, rootfs virtio). Misma familia que el `CP1CCU` del GR86 (mismo `ALLUPD-NAVI.pkg` en nuestros logs OTA, mismos KWI/HASHLIST cross-verificados).
- Lado QNX: build `CP15_SL_mid_qnx_ServicePlatform`, `ldqnx-64.so.2`. Lado Linux: build `CP15_SL_23_5CY_mid_factory_linux_repro_XM_build`.

### Contenedor de paquete (`ALLUPD-NAVI.pkg`)
- Formato **TIFF/be32** (big-endian): cabecera con `platform` (NAVI), `release`, `format_tag`, `group_count` + offsets de grupo; cada grupo con entradas (nombre counted, type, size, offset).
- **CP1.5** (4 grupos): `NAVIQRFS` (QNX_rfs.img), `NAVILRFS` (Linux_rfs.img), `NAVIHVOS` (bzImage+.sign, linux.config_1..6+.sign, hvImage_abl_emmc.img, scripts), `NAVIVR` (Linux_vr.img).
- **Gen6** (3 grupos): `NAVIQRFS`, `NAVILRFS`, `NAVIHVOS` — **sin `NAVIVR`**.
- Integridad por grupo: **`HASHLISTEX.DAT`** (cabecera 16 B `>4H`, flags `0x8000`, records 160 B = nombre 128 B + **CRC-32 big-endian**). `bzImage` lleva **CRC centinela `ffffffff`** (se verifica por firma, no por CRC).
- **Los `.sign` son RSA-2048 crudos (256 B)**, uno por fichero de boot (`bzImage.sign`, `linux.config_N.sign`). **Las rootfs NO tienen `.sign`** (sólo CRC-32 en HASHLISTEX). El pkg **no lleva firma embebida al final** (trailing = 0).

### Cadena de verificación del updater (`soft_vup`)
Reversa con Ghidra (rounds 1-7). Flujo verificado:
1. **Media check** (`rpanz_make_verchk_info` / `rpanz_fileope_check_media_directory`): busca `REPRO_MNG.csv` en el media. Si existe y el **assy matchea** → flujo de **dominios del CSV** (`search_directory_mng_info`: ficheros por dominio `MSOC/`, `VCPU/`, `AUDIO/`, …). Si el assy **no** matchea o no hay CSV → **fallback** a `HASHLIST` viejo + `LOADING_*.KWI` en la raíz (scan).
2. **Manifiesto `REPRO_MNG.csv`** (CP1.5/GR86): cabecera `ASSY　品番` (SJIS `81 40 95 69 94 d4`) + columnas `MSOC,VCPU,CID,AUDIO,RADIO,DTV,SXM,MAP,GRC` (CRLF); filas `<assy>*,<subcarpeta por dominio>` con `NA` si no aplica. El **assy de la HU** vive en `TY_PARAM_INDATA_STC` (BCD); en el GR86 de referencia es el nº de pieza de plataforma **`4687004904`** (TG7CMM130, no serie de unidad) → el CSV declara el comodín **`468700490*`**.
3. **Gate de modelo**: `check_media_update_model` compara el nombre del fichero contra `mvup_common_get_model_id()` (`memcmp` 8 chars + 4 en offset 9). El model ID está hardcodeado por build (CP1.5 = `14THENJP-AC01`); el GR86 usa el suyo (persistido en data_share).
4. **verchk** → escribe `/data/swupdate/ver_check/PGVERCHK.DAT` (reader: cabecera 0x120 + records 0x1960/paquete con sub-entradas 0x110, `source_file_name`@+0x7c).
5. **Instalación** (`matrix_item_0001`/`0022`): decodifica la clave pública repro (contenedor `ad175dcf`, payload **AES-128-CBC**) → `/tmp/repro-public-key.pem`; por cada entrada de PGVERCHK llama `Rpdac_request_sign_verify{path,size,key_path}` → **verificación RSA-2048 BLOQUEANTE** (`RSA_public_decrypt` + digest `EVP_sha256`; fallo = `D_RPRC_INSTALL_FAILURE`) → `Rprc_request_install_start` (motor `RPRC` flashea).

### Núcleo criptico
- `rpdac_sign_decode`: **`enc_key == 0` → `memcpy` (fichero en claro, sin descifrar)**; `enc_key != 0` → `Decrypt_AES128_CBC`. Los paquetes públicos llevan las imágenes **en claro** (CRC OK).
- `rpdac_sign_decode_rsa`: `PEM_read_RSA_PUBKEY` → `RSA_public_decrypt(0x100)` (RSA-2048) → compara digest SHA-256. Sólo se aplica a ficheros **con** firma.
- `encryption_info{sig_type, sig_key, enc_key}` se pasa **por parámetro** (no hay asignación hardcoded en `soft_vup`); la firma viene de los datos de paquete/revocación, no del código.
- El record de software de PGVERCHK (0x110) **no tiene campo `sig_key`** → la verificación RSA cubre los ficheros que traen `.sign` (boot chain), no las rootfs.

### Paquete Gen6 nov-2023 (`FB1SBM151-380`, 22 Outback Base)
- Layout raíz USB: `ALLUPD-NAVI.pkg` (4,34 GB) + `HASHLIST.DAT` (64 B = cabecera + 3 entradas VCP/ADP/TUN, CRC BE **verificados OK**) + `LOADING_VCP.KWI` + `LOADING_ADP.KWI` + `LOADING_TUN.KWI`. **Sin `REPRO_MNG.csv`** (el manifiesto CSV es sólo CP1.5+/Gen4.5; Gen6 usa HASHLIST).
- Contenedor TIFF header `0xF8C`, **3 grupos** (sin NAVIVR). Scripts con CRC idénticos a CP1.5 (`hv_soft_vup`, `mount_qnxrootfs` A/B `hda6`/`hda7`, qnx6).
- **v12 (RC2212) ↔ v13 (RC2304): los KWI `LOADING_VCP.KWI` y `LOADING_ADP.KWI` son idénticos (md5)** — núcleos estables entre versiones; v13 añade TUN real (4,7 MB). Esto cuadra con el oracle GR86: un HASHLIST de 2 entradas (VCP+ADP) llega al gate «se ha detectado una actualización».

### Paquete CP1.5 (`FM1WxM073-980`) + manifiestos
- Zip = layout USB real: `CID/`, `MSOC/`, `VCPU/` (con `LOADING_VCP.KWI`), `HASHLIST.DAT`, + **`REPRO_MNG.csv`** + **`ssm_repro.csv`** en la raíz.
- **`ssm_repro.csv` = manifiesto SWID (Software ID) de flasheo**: columnas `FileName,DataType,EcuMaker,DataFormat,System,TargetSWID,AutoFlag,TargetPartsNo,NewSWID,NewPartsNo,Model,Grade,...,DownloadAddress,...`; `EcuMaker=SBR`, `System=CCU` (la head unit), `Model=CH2`. Los SWID son IDs codificados. Se relaciona con `Mvup_auth_verify_key` (`u1_have_ssm`): el manifiesto SSM participa en la verificación de la clave repro.
- **KWI** (`LOADING_*.KWI`): cabecera magic `DENSO`@4 + nombre de núcleo@0x14 (`VCPU`); payload **no cifrado** (entropía ~6.7). VCP/ADP/TUN = núcleos del hypervisor/VCP.

### Lado QNX + boot chain (ABL)
- `QNX_rfs.img` = **filesystem qnx6 en offset 0** (montable con el módulo Linux `qnx6`). El árbol visible es mínimo; **los servicios QNX reales están dentro de `basefs.ifs` (40 MB) + `early.ifs` (26 MB)**, que son **IFS comprimido** (entropía ~7.6, sin ELF extraíbles; la extracción requiere `ifsdump`, herramienta del SDK QNX no disponible en Linux).
- Strings legibles dentro de los `.ifs` confirman los servicios QNX: `QNXReproService`, `qmvupservice` (`_Qmvup_nti_updstart`), `mirrorservice` (`QMvup_func_nti_emmc` = espejo eMMC A/B), `rprc` (motor de flasheo), `MSOC_BOOTOps`/`VCPU_Boot` (arranque por dominio), `FactoryDataReset` (**`verifyCRC`** + `BootFactor` + `AUTH_INITE` + HDCP), y un binario crypto (RSA/X509/VERIFY/SIGN).
- `hvImage_abl_emmc.img`: wrapper **ELF32 i386** legible + payload ~20 MB **cifrado** (entropía 7.6). Strings del ABL: `error (CRC)`, `CRCs:FBorR`, `eMMC_ERASE.` → **el ABL verifica por CRC en el arranque**.

### Oracle DLT del GR86 (export dealer + stick variante 8, hardware real)
Export del menú dealer de la HU del GR86 (`CP1CCU_DREC`, 223 MB → 4989 `.dlt`) tras inserts un stick de prueba con `REPRO_MNG.csv` (assy `468700490*`) + dominios `MSOC/TESTMSOC` + `AUDIO/TESTAUD` con placeholders + HASHLIST 2-entrada + KWI VCP/ADP:
- **Versión real `TG7CMM130-680`** (rutas `/0/1/2/HCUSoft/DENSO/MSOC/TG7CMM130-680`); paquetes **NAVI + CLARION**; componentes `F41CHV081-280` y `100023`.
- **Dominios del GR86**: NAVI, CLARION (audio), AUDIO/gracenote (`/dev/vdc` → `/usr/etc/audio/gracenote`), MSOC.
- **Parámetros del check USB**: `funckind:2, mediakind:64, slot_num:0`.
- **El media check se ejecuta igual que en el RE**: `rpanz_fileope_check_file` escaneando `REPRO_MNG.csv` en `/media/usb-sda1-1-{6,8,11}-1/`; `PGVERCHK.DAT` abierto/borrado.
- **verchk → «no update»**: `make_verchk_info→0xffffffff`, `Rpanz_analyze_package_media→0xfffffffe`, `exec_init_update_sts→verchk_res 23 (0x17)` + `0xfffffffb` (= MEDIA IS NO UPDATE PROGRAM). Con dominios placeholders no hay paquete válido.
- **`0xfffffff5` = `matrix_item_0115 "WiFi NON CONNECTION"`** (paso WiFi/OTA, no es fallo del media check USB).
- **install/sign_verify NO se alcanzó** (cero líneas de `sign_verify`/`install_start`/`INSTALL_FAILURE`): el stick nunca pasó de verchk.
- **Confirmado en hardware real**: el assy comodín `468700490*` **matchea** y la **vía CSV→dominios es la activa** (si el assy fallara, caería al fallback HASHLIST y daría «se ha detectado una actualización», no «no detecta»).

---

## Lo inferido / NO confirmado

- **Viabilidad de rootfs custom (INFERENCIA, no probada):** dado que la rootfs de los paquetes públicos es sólo CRC-32 (sin `.sign`), que los updates oficiales funcionan con el mismo `soft_vup`, y que el arranque QNX/ABL verifica por CRC (`verifyCRC`, `CRCs:FBorR`), **se infiere que modificar la rootfs y recalcular el CRC-32 del HASHLISTEX + reempaquetar (CSV con assy matcheante + dominios + nombre con model ID) debería pasar la verificación.** La boot chain RSA-2048 no se toca. **No observado directamente**: no se llegó a instalar un paquete real, por lo que el comportamiento de `sign_verify` sobre la rootfs en hardware real sigue sin probarse.
- **Verificación en el arranque QNX (INFERENCIA):** los strings apuntan a CRC (`verifyCRC`), pero **no se pudo desensamblar** `rprc`/`verifyCRC`/`factorydatareset` (IFS comprimido, falta `ifsdump`) → no hay certeza absoluta de que el arranque no verifique algo más (p. ej. hashes de rootfs con clave distinta).
- **El build GR86 puede diferir de CP1.5** (valores `mediakind`/`funckind` distintos; no existe el `soft_vup` específico del GR86). Las conclusiones de RE se basan en el CP1.5/Gen6 público, corroboradas en el GR86 sólo a nivel de flujo de logs.
- **La lista de revocación** (`key_revo_info`) podría bloquear ficheros por clave firmante — sin explorar a fondo.

---

## Metodología y procedencia de los paquetes

Protocolo de trazabilidad (modelo, año, mercado, familia, boletín, paquete, procedencia, SHA-256), siguiendo el criterio de las referencias Subaru:

| Paquete | Modelo/año de referencia | Familia | Boletín | Procedencia | SHA-256 (zip) |
|---|---|---|---|---|---|
| `FM1WxM073-980.zip` (3,76 GB) | Outback CP1.5 (Mid) 2023-25 | CP1.5 / Gen 4.5 | 15-305-22R | gen6firmware.com → Drive "June 2024" | `11186791da794ba34e23f505b071839c93b5c2949cf09697787cffdf57b78d59` |
| `FB1SBM151-380.zip` (0,98 GB) | Outback 22 Base (Gen6) | Gen6 / CP1 | — | gen6firmware.com → Drive "Nov 2023" (Version13 RC2304) | `5bfe25563ef03ad92b898c780ff7f1503734fe2889ebad0f16748e36aeb1de0a` |

- Herramientas open-source reutilizadas: `github.com/sparkcyf/subaru-denso-tools` (`unpack_pkg.py`, `verify_hashlistex.py`); RE propio con Ghidra 11.3.2 headless (Jython) sobre `soft_vup`.
- **No se sube al repo ningún volcado/binario de firmware** (`.img`, `.bin`, `.pkg`, `.zip`) ni datos personales (VIN, serie de la unidad): se comparten fuera de git. Sólo análisis y texto.

---

## Próximos pasos

1. **Conseguir un paquete GR86 real** (`rb_update_..._GR86_HU_A_13/14.zip`, vía T3/concesionario o comunidad USA) → permitiría (a) confirmar si el GR86 firma la rootfs, (b) montar un stick que pase verchk y llegue a instalación para **observar `sign_verify` en hardware real**, (c) extraer el model ID y el layout `AUDIO/`+`MSOC/` exactos.
2. **Conseguir `ifsdump`** (SDK QNX o descompresor IFS open-source) → desensamblar `rprc`/`verifyCRC`/`factorydatareset` del lado QNX y zanjar la verificación de arranque.
3. Comparar el inventario de ficheros e IDs de módulo del paquete GR86 real contra las muestras Gen6/CP1.5 (protocolo SHA-256 de arriba).

---

## Referencias cruzadas

- `docs/2026-12-11-instalador-usb-hu-hallazgos.md` — hallazgos del instalador USB (gadget Pi, oráculo de mensajes).
- `docs/2026-12-10-investigacion-plataforma-denso-gr86-brz.md` — plataforma Denso + firmwares Subaru de referencia.
- `docs/2026-12-10-estado-investigacion-firmware-custom.md` — estado y fases (este doc empuja Fase 1 y Fase 2).
- `docs/2026-12-11-captura-ota-redbend.md` — captura OTA RedBend.