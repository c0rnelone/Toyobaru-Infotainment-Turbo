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
