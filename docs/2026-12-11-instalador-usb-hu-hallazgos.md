# Instalador USB de la HU Denso — hallazgos verificados (2026-12-11)

Sonda: Raspberry Pi 4 como gadget USB (configfs `g_mass_storage`, imagen NTFS 8 GB con
MBR expuesta como LUN) conectada al puerto USB del coche. Radio: `TG7CMM130-680` v11
(dealer mode accesible). Todo lo marcado "verificado" se observó en vivo sobre la HU.

## Verificado en la HU del GR86

1. **Requisitos del stick confirmados empíricamente**: NTFS ≥8 GB con MBR (tipo de
   partición 0x07). Con FAT32 (16 MB y 2 GB) la HU **nunca llega a abrir el volumen**;
   con NTFS 8 GB abre la tabla de particiones y monta el volumen sin queja. Coincide
   con T-SB-0110-24 (NTFS, 8.0 GB+, USB 2.0+, no renombrar ficheros).
2. **La detección es por evento de inserción**: con la pantalla "Introduzca el soporte
   de la actualización" abierta, la HU solo escanea en el momento de la conexión física.
   No existe re-escaneo (ni botón en v11). Reproducido desde software con
   `unbind`/`bind` del UDC del gadget (el "replug" virtual funciona igual que un
   enchufado real — dirección USB nueva en cada ciclo).
3. **Máquina de estados del instalador (observada)**:
   - Stick NTFS vacío → *«el software no se ha detectado»*.
   - Raíz con nombres dummy imitando la Figura 4 del TSB (`AUDIO/`, `MSOC/`,
     `REPRO_MNG.csv` vacío) → sigue *«no se ha detectado»* (el nombre no basta;
     la HU lee directorio raíz ~650 accesos pero no avanza).
   - Raíz con `HASHLIST.DAT` + `LOADING_VCP.KWI` + `LOADING_ADP.KWI` +
     `LOADING_TUN.KWI` (ficheros reales de un update público de Subaru Denso, v12,
     más un `LOADING_TUN.KWI` dummy con CRC correcto en el manifiesto) →
     **«No se pudo cargar el software. Desconecte el USB, revise el software e
     inténtelo de nuevo.»** — segundo gate superado sin poseer firmware del GR86:
     la HU parseó el manifiesto, abrió y validó ficheros (≈1350 accesos de lectura).
4. **Salud del puerto**: tras los rechazos del instalador, la fuente multimedia
   normal ve y reproduce música del mismo stick. Los rechazos son lógicos del
   instalador, no del hardware/stack USB. La fuente multimedia ignora sticks sin
   audio (mensaje «no se ha encontrado ningún dispositivo» normal en ese caso).
5. Regla operativa del T-SB: tras un intento fallido, **no reintentar en 30 min**.

## Formato del paquete de actualización (inferido de artefacto público de Subaru, misma plataforma Denso)

Fuente: update público de Subaru Outback Gen6 (v12, marzo 2023) — zip
`Version12(RC2212)_FB1SBM141-280(Base).zip` (~1 GB; enlazado desde hilo público de
reddit.com/r/Subaru_Outback, comentario 11sgwk8). Extraído y analizado en local:

- **`HASHLIST.DAT`** (64 B): cabecera `00 10 00 03 | 00 10 0C 00 | 8×00`, luego una
  entrada por fichero: nombre DOS 8.3 de 12 bytes (`"LOADING_VCP."`) + **CRC-32
  estándar (poli 0xEDB88320, el de zlib) almacenado big-endian**. Verificado contra
  el `.KWI` real: `zlib.crc32(LOADING_ADP.KWI) = 0x7460c9ec` = bytes del manifiesto.
- **`.KWI`**: contenedor con magic ASCII **`DENSO`** a offset 0x04 y nombre de núcleo
  (`VCPU` en el VCP) a offset 0x10. Los tres `LOADING_*` son pantallas de progreso de
  distintos cores (VCP/ADP/TUN).
- **`ALLUPD-NAVI.pkg`** (~4.3 GB): payload de firmware. **No aparece en
  `HASHLIST.DAT`** → debe de haber otro manifiesto/índice que lo referencia (en el
  layout Subaru v12 los 4 ficheros van en raíz; en el layout Toyota del TSB fig.4 hay
  `AUDIO/` + `MSOC/` + `REPRO_MNG.csv`, donde `MSOC/` probablemente contenga el
  pkg + manifiestos y el CSV sea el descriptor maestro — **sin verificar**).

## Instrumentación que funcionó

- Sin ftrace ni dyndbg en RPiOS: monitor de lecturas con **inotify IN_ACCESS sobre la
  imagen del LUN** (`inotify_watch.py`). Nº de accesos ≈ nº de sectores/ficheros
  abiertos por la HU (660 KB leídos del set dummy ≈ 1350 eventos).
- Gadget idempotente: el symlink configfs function→config se borra con `unlink`
  (rmdir da ENOTDIR); un `losetup` colgado sobre la imagen hace que f_mass_storage
  muestre `LUN: (no medium)`.

## Siguientes experimentos propuestos

1. **CSV maestro**: obtener un `REPRO_MNG.csv` real (updates Subaru antiguos con
   layout MSOC/+csv, o un GR86 v11/v12 conseguido por la vía USA) y reproducir el
   layout Toyota completo → ver si el mensaje vuelve a cambiar.
2. **Híbrido MSOC/**: colocar `HASHLIST.DAT`+KWI dentro de `MSOC/` con `REPRO_MNG.csv`
   y `AUDIO/` en raíz (layout del TSB) para ver qué rama sigue el escáner del GR86.
3. **Tráfico SCSI**: el gadget MSC no da LBAs por inotify; si hace falta, LUN
   intermedio con `target_core_user`/FIBRDADI o `fsg` parcheado para logar CDBs.
4. Seguir buscando el zip `rb_update_2024_GR86_HU_A_13.zip` por vías públicas
   (portal USA pide VIN; T3 pide credenciales de dealer; comunidad USA tiene
   espejos de Subaru pero aún no de GR86).

## Qué NO sabemos todavía

- Campos/validación de `REPRO_MNG.csv` (el probado era una línea dummy → no avanzó).
- Dónde ancla la verificación de **modelo/versión** (CSV, cabecera del pkg, o firma).
- Si existe verificación de firma digital además del CRC-32.

---

## Anexo 2026-12-11 (tarde): export de diagnóstico del modo dealer — VERIFICADO en vivo

El menú dealer incluye **«Registro de diagnóstico → Empezar a grabar → Exportar datos a
USB»**: genera ~220 MB de logs DLT (COVESA Diagnostic Log and Trace) en
`CP1CCU_DREC/<timestamp>/{linux,qnx,capture}/`, un `.tar.gz` por módulo (90 módulos).
Creado un parser DLT mínimo (`tools/diag-export/dlt_parse.py` en este repo) para texto
limpio; sobre 5.000 ficheros DLT se extrajeron ~4,3 M de líneas.

### Arquitectura de la HU (verificado con sus propios logs)
- **SoC confirmado: Intel Apollo Lake** — IDs PCI en vivo `0x8086:0x5AB2/0x5AB4/0x5AB6/0x5AB8`
  = controladores I2C de Apollo Lake (pci.ids); las cadenas `i2c_baytrail`/`baytrail -d0x5ab8`
  son *naming legacy* del driver de Denso (intel-lpss reutiliza las structs `bxt_*` para APL).
  TSC 1593,6 MHz (clase Atom). La hipótesis `apl_x86_64_abl_defconfig` del paquete OSS queda
  confirmada por hardware.
- **QNX es el anfitrión + hipervisor QVM**; encima corre una **VM Linux** (kernel
  `4.9.52-i915-gvt_qnx`, SMP PREEMPT, gcc 6.2, build Denso Japón abr-2022): rootfs
  virtio `ext4` en `/dev/vdb`, GVT-g (`drm_intel_gp12_gvtg`) con passthrough PCI de la GPU.
- **Almacenamiento real: eMMC gestionada por el host QNX** vía `devb_sdmmc`
  (driver `devb-sdmmc-rl 1.00A` dic-2021, `vid=0x8086 did=0x5ACC`, naming `a0#`);
  hay varias instancias devb_sdmmc (eMMC + SDIO). Línea literal en SLOG:
  **"eMMC Erase Execute"** (operación de borrado del host, ventana no determinable —
  relojes del host sin sincronizar). Linux solo ve discos virtio:
  `vdb`=rootfs, `vdd`="Application Specific Data", `vde`="BackUp Data".
- **Vías serie del host QNX** (candidatas a consola de debug): `/dev/ser2`, `/dev/ser3`,
  `/dev/ser4`, `/dev/slm_uart`, `xm_uartbridge`, config `/usr/local/base/etc/slm-config-uart.xml`;
  `devc_serpci` genera errores de overrun constantes en ser3 (ruido, no necesariamente fallo).
- Red interna Linux↔QNX: Linux `172.16.21.3`, host QNX `172.16.21.2` (`eth_inter`).
- Códigos de proyecto: **CP1CCU** (nombre del export), `HCU` (head unit), servicios
  `starlinkservice` (naming interno), `vr_ddfw`, `dn_ivepf` (framework Ethernet/IP).
- Display: Weston/Wayland en el guest; cámara (`cam`, backup) con errores de buffer.
- Puertos USB frontales: módulos `[USB1]`/`[USB2]` + `DU_Cort_USB_CheckStatus` en el
  módulo DU (chequeo USB del "Cort" = puente de diagnóstico).
- **Implicación para el dump**: la eMMC la controla QNX → un shell del host QNX
  (consola serie o vulnerabilidad de arranque) permitiría `dd` bruto de la eMMC;
  alternativa hardware: lectura directa del chip eMMC con programador. Los TRC_KEY/PWR
  son trazas binarias propias (sin cabecera textual aparente).

### Daemon de actualización (verificado: app `RPRO8ARPC`, código `mvup_*`)
- Servicio **«Soft_Vup»** con tareas `mvup_if.c::Mvup_regist_verup_tsk`,
  `Mvup_req_soft_ver_chk` (funckind 1/2/3, `mediakind:64 slot_num:0` y
  `mediakind:2 slot_num:1` = los dos medios del chequeo de versión).
- **El punto de entrada USB es `REPRO_MNG.csv`**: `rpanz_fileope.c::
  rpanz_fileope_check_file` lo busca en `/media/usb-sda1-1-6-1` y construye rutas con
  `mvup_common_make_path()`. (Un CSV dummy de 14 B NO superó la detección → el formato
  importa, no solo el nombre.)
- **Secuencia de detección completa (reconstruida de los logs de las pruebas)**:
  - `rpanz_fileope_check_file` escanea **raíz + subdirectorios** del USB montado
    (`/media/usb-sda1-1-6-1/` … `-17-1/`, ~9 índices de directorio) buscando
    `REPRO_MNG.csv`.
  - `rpanz_copy_hashlist_in_memory_kwi` (l.1548: `D_MVUP_FILE_HASHLIST_OLD_NAME:
    [HASHLIST.DAT]`) busca `HASHLIST.DAT` en esos mismos directorios, **lo carga en
    memoria y valida los KWI** (CRC-32 BE + cabecera DENSO).
  - La prueba con HASHLIST+KWI reales (VCP/ADP) + TUN dummy produjo «no se pudo
    cargar» → el fallo está en el **parseo del KWI dummy**, no en el manifiesto:
    los KWI reales pasaron CRC y cabecera.
  - **Experimento siguiente propuesto**: HASHLIST con solo las 2 entradas reales
    (sin TUN) → ver si la HU avanza a la siguiente fase (búsqueda del pkg/manifest)
    y qué mensaje nuevo da.
- Rutas OTA internas (se borraron en la sesión del dealer, visibles en
  `mvup_fileope_delete_file`): `/data/swupdate/remote_data/ALLUPD-NAVI.pkg`,
  `/data/swupdate/remote_data/download_started`, `/data/swupdate/remote_data/__SCOMO_RB_DP`,
  `/data/swupdate/remote_data/ua_rb_result`, `/data/swupdate/ver_check/PGVERCHK.DAT`,
  `/data/swupdate/downloader_work/INVENTORY.DAT`. **`SCOMO_RB`/`ua_rb_result` = backend
  RedBend** confirmado en el filesystem de la propia HU.
- WiFi OTA intentada y fallida en la sesión: `WiFi NON CONNECTION [result:-11]`
  (`mvup_control.c` matrix item 0115); resultados de verificación observados:
  `0x0`, `0xfffffff5` (-11), `0xfffffffb` (-5).
- Persistencia en PDM (QNX): `IMMEDIATE_mvup_00..02`, `IMMEDIATE_hist_00`,
  `IMMEDIATE_user_01` (historial de updates).
- Firmware paths registrados por el módulo DU: `/1/HCUSoft/DENSO/CID/F41CHC060-580`,
  `/2/HCUSoft/DENSO/TP_FIRM/…`, `/2/HCUSoft/DENSO/TP_CON…` (layout de flash parcial).

### SOS / DCM (verificado; diagnóstico de antena en curso)
- El DCM (módulo de telecomunicaciones/eCall) existe y la HU lo puentea:
  `DcmBridge_Init`, `dcmbridge_ipc_server_mainThread (accept ok)`,
  `CIM_setDcmCallback SUCCESS`, `nb_dcmb_DcmBridge_NetworkStatusHandler`,
  `dcmmute_ServerStart port=61001` (mute de audio durante llamadas/SOS).
- Diagnóstico CAN desde la HU: `Du_Cort_DiagCodeCollect`, `[CANLIB][DIAG] 0x321
  Reset Standby`, lista de dispositivos `[GPS][MIC][CAM][DCM][FAMP][LAMP][SXM][DAB]`.
- En la ventana de logs NO hay eventos de fallo DCM (`CIM_notDcmFaultStatus` solo
  como constante) → el DTC de antena del vehículo vive en la ECU del DCM, no en la HU.
  Pendiente: código DTC exacto del dealer (síntoma: luz SOS roja + "antena no conecta").

### Notas de privacidad
Los logs contienen **VIN y datos del vehículo del propietario** (p. ej.
`Mvup_get_model_info`). Regla del repo: NUNCA citar VIN/series en docs ni código;
los dumps crudos viven fuera de git (`~/drec` en la Pi de Ian).

---

## Anexo 2026-12-11 (sesión coche 2): experimentos A/B y SOS con motor en marcha

### Experimento A — gadget CDC-ACM (vía "RankTec-like"): NEGATIVO
Gadget serie configfs (`functions/acm.gs0`, VID:PID `0403:6001` estilo FTDI-232R):
la HU lo **enumera** (`new device is high-speed`, nueva dirección) pero **no hay
tráfico** en `/dev/ttyGS0` (25 s de captura vacíos) y **no responde** a probes
(`AT\r`, sync `0x55`). Conclusión: no existe daemon de diagnóstico serie genérico
en el puerto USB frontal; la Key RankTec intercambiaría por MSC o con VID/PID y
protocolo propios. Repetir el experimento con la key física si se adquiere.

### Experimento B — instalador con HASHLIST de 2 entradas: TERCER GATE SUPERADO
Payload `dummy_set2`: `HASHLIST.DAT` de **2 entradas** (solo `LOADING_VCP.KWI` y
`LOADING_ADP.KWI` reales de un update público Subaru, CRC-32 BE correctos; **sin**
la entrada TUN dummy de la sesión del 11). Resultado en la HU:
**«Se ha detectado una actualización de software. Pulse OK para comenzar la
actualización del software. No desconecte el dispositivo USB ni apague el motor.»**
— sin número de versión visible. Comparativa con el 11-dic: el HASHLIST de 3
entradas (con TUN dummy de CRC válido) daba «no se pudo cargar el software» ⇒
**el bloqueador era el TUN dummy**; con manifiesto totalmente válido el stick se
acepta como medio de actualización.
- **No se pulsó OK**: los KWI son firmware de pantallas de carga de Subaru (cores
  VCP/ADP); instalarlos en una HU GR86 arriesga brick irrecuperable (no hay
  firmware GR86 de restauración). Riesgo asimétrico: el mejor caso solo da un
  mensaje de error.
- **Matiz sobre la detección**: hoy la HU detectó el stick **sin re-inserción
  física** — entrar en la pantalla de actualizar con el stick ya conectado disparó
  el escaneo (eventos READ en el monitor inotify). El "solo por evento de
  inserción" del 11-dic era consecuencia del manifiesto inválido, no del timing.

### SOS / DCM — export 2 con motor en marcha: lado HU sano, fallo interno del DCM
Export `CP1CCU_DREC/20261211180152` (223 MB, 82 módulos) con motor al ralentí,
botón "i" pulsado 5 s y llamada BT de 30 s. Hallazgos:
- Configuración del vehículo: `DEST_PART_EUROPE_STC`, `GRADE_MIDDLE_STC` →
  unidad configurada para **Europa** (aunque el part number `TG7CMM…` coincide con
  la nomenclatura USA del TSB: hardware Denso compartido).
- `mysbr_ChkVehicleParamMet: DCM enabled. function=0x1` → DCM habilitado.
- `dcmmute_PortDetect: /sys/class/gpio/gpio448/value changed.(1)` → detección
  hardware del DCM por GPIO448.
- `DcmBridge_Init/Start`, `SeqDcmBrgApiIniCb result=0` → bridge operativo.
- Llamada BT registrada: `MuteStatus 0→1→0`, `CallStatus(5)`, `TalkingTime`,
  `ActiveCallID` → telefónica HU funcionando. **Ojo**: la llamada va por el BT de
  la HU (METS/AMSC), **no** por el celular del DCM — no prueba la antena del DCM.
- Hilos del servicio MySubaru: `TRTLM_MSBRDCM` (DCM) y `TRTLM_MSBREMG` (emergencia);
  handlers `emrgncy_*` registrados.
- **Conclusión**: todo lo que la HU ve del DCM está sano; el DTC de antena se
  genera **dentro de la ECU del DCM** y no aparece en los logs de la HU ni con
  motor en marcha. Vías restantes: consulta UDS al DCM por CAN (ESP32-S3; bus CAN1
  = pins 30/31 del conector de 38 pines de la radio) o scan tool del dealer
  (exigir el código DTC exacto antes de comprar pieza).
- Topología de antenas GR86 (fuentes de comunidad + manual DCM Toyota): **dos
  antenas de telemetría** — aletín (techo, junto a la luna trasera) y array dentro
  del dash junto a la unidad GPS; el DCM va atornillado al chasis de la radio.


