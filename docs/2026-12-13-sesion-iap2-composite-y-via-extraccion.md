# Sesión de coche #7: canal iAP2 conquistado, composite confirmado y vía de extracción

**13-dic-2026.** Unidad: Denso CP1, GR86 2023, firmware `TG7CMM130-680`. Material: sesiones de coche
#5–#7 del 13-dic (build del responder iAP2 en Raspberry Pi 4), DLT del HU, rootfs CP1.5 en `ro`,
fuentes OSS Denso 2022 (Wayback) y auditorías cruzadas (Opus, agy/Gemini, Qwen).

---

## 1. El HU nos trata como iPhone real (verificado en DLT y en pantalla)

El responder iAP2 (configfs + FunctionFS, 4 configuraciones, emulando `05ac:12a8` «iPhone») logra que
la HU complete **todo el handshake iAP2 solo**, sin pantalla de iPod de por medio:

- DETECT `FF 55 02 00 EE 10` → MFi/authentication OK (`AuthenticationGetCertificate`, challenge/response)
- `1D01` device-info: la HU anuncia Control 0x0A v1, FileTransfer 0x0B v1, EAP 0x0C v1
- EA00 abre sesiones EAP para los 3 protocolos anunciados (ver §2)
- En la #5 la HU llegó a mandar **botones de reproducción (Consumer Page 0x6802)** — el enlace soportó
  ráfagas de 9 paquetes

### Build #7: la sesión ya no se corta a los ~10 s

Causa raíz de las caídas (cerrada en #5–#6, **corrige la hipótesis VBUS**): `snd-usb-audio` de la HU
falla con nuestra interfaz UAC1 (`cannot set freq 48000`, sin min/max) → la HU aparca/re-enumera.
Fix: UAC1 **solo 44100** + feature-unit con min/max.

Build #7 añade además:

- **SUSPEND del bus inmune** (el proceso ya no sale; se reanuda en RESUME)
- **Biblioteca falsa** (4C01 MediaLibraryInformation con 1 pista + 5001 NowPlaying `Playing`)
- **Keepalive de audio** (silencio por ALSA a `f_uac1` mientras hay sesión)

**Resultado en la #7** (DN_DMESG del HU): la sesión `05ac:12a8` duró **190 s** y luego **101 s**, sin
disconnect a ~10 s. Criterio de aceptación (>60 s) superado. El HU procesó la biblioteca hasta entrar
en estado `Play` (`ippiAP2Play`), con dos avisos nuestros aún no corregidos
(`USBDeviceModeAudioInformation: Unknown Parameter ID:1/ID:2`).

## 2. Track 1 cerrado: EAP no instala nada (verificado, doble evidencia)

Barrido EAP con sesiones sostenidas:

- `EA00` abre sesión para **0x21 NaviCon, 0x22 aha base, 0x23 aha prot0** (los 3 anunciados en la 1D01)
- **Cero datos por 0x0C en los 3**, incluso con escucha larga: las apps son **pasivas**; el teléfono
  conduce. Nada de tráfico espontáneo de NaviCon ni de Aha.
- **Test de whitelist**: `EA00` con id no anunciado `0x7F` → la HU responde
  `Invalid iAP2ExternalAccesoryProtocolIdentifier:127` + `No application registered`
  (`DN_ADIT_SPI`, texto legible). **Whitelist estricta** = la 1D01 de ESTA unidad/build.
- Matiz de rigor: el conjunto EAP **varía por build/mercado** (anillo DLT 2023 = EAP(3..9)), así que
  «(a) muerta» vale para esta unidad, sin sobre-generalizar.
- Ojo con el oráculo: el **ACK de enlace llega a todos los ids** (no discrimina); la aceptación real
  es app-level y solo la da el broker. El ACK no sirve de oráculo; el DLT sí.

**Veredicto: iAP2/EAP NO es canal de instalación.** Broker sin escritura + updater sin enganche iAP2 +
whitelist estricta → triple convergencia.

## 3. Track 2: composite demostrado end-to-end (hasta el gate del paquete)

En la #7, tras la sesión iPod, **el mismo gadget re-enumera como MSC** (en el kernel del HU se ve
`iPhone` → `File-Stor Gadget` en el mismo puerto 1-1.2) y **el updater lo detecta**:

- monta `/media/usb-sda1-*`, encuentra `REPRO_MNG.csv`, lee `AUDIO/TESTAUD/HASHLIST.DAT`
- **`Rpanz_analyze_package_media` aborta con `0xfffffffe` / `verchk_result 24`, `ver_after:[]` vacío
  en todos los dominios** — el gate que falla es el **análisis de paquete**, no la detección, ni el
  CSV, ni el assy. El stub TESTAUD no es un pkg válido.

Conclusión: **RankTec = composite** (iPod/iAP2 = activación + MSC rebaseado que el updater detecta y
analiza). El cuello único es el **pkg base GR86** (la LRFS rebaseada). La tabla `verupkind` quedó
validada en vivo: TG7CMM130-680 (NAVI), CLARION 100023 (audio kind8), VCPU F41CHV081-280 (kind4).

## 4. Corrección de plataforma (del propio firmware)

`/etc/issue` del rootfs: **NO es Renesas R-Car**. Es **ADIT `gr-mrb-64` sobre Intel x86-64**
(`corei7-64`, gráficos i915, hipervisor QNX `inte-qnx_g27.5-G3-MC0`, kernel `4.9.52-i915-gvt_qnx`).
El Linux es **guest** por i915-GVT. Esto importa para el UART (§5) y explica rarezas de plataforma.

## 5. Vía de extracción del pkg base: Plan A (llave) / Plan B (UART)

### Plan B — UART autologin-root (verificado en el rootfs CP1.5)

- `serial-getty-ttySC0.service`: `agetty --autologin root -L 115200 ttySC0 vt100` → **shell root sin
  contraseña**. `tty-console.service` = segunda consola bash directa («ADIT Platform normal mode»).
  `/etc/securetty` vacío (no afecta al autologin). El secure-boot RSA solo cubre el update.
- Las UART físicas son **PCI 16550 del lado QNX** (`devc-serpci`): `ser1` = `xm_uartbridge` (puente de
  la consola del Linux guest a UART física — ahí sale el shell root), `ser3` = datos, DLT por `ttyS0`.
- ⚠️ **Nivel ~1,8 V probable (LPSS Intel), NO 3,3 V** — level-shifter obligatorio (TXS0108). Ni la Pi
  ni los ESP32 son 3,3 V-tolerantes aquí. Sin pinout público (verificado: no existe documentación de
  comunidad de los pads UART de esta placa). Identificación: TX habla al boot (banner a 115200 8N1),
  GND por continuidad con el chasis. Precedente de root por serie en Subaru: `sgayou/subaru-starlink-research`.
- Volcado de la LRFS (`/dev/vdb`, 2,7 GB) por USB montado rw o por red — nunca por la serie (~68 h a
  115200). Slots A/B: dumpear la partición activa.

### Plan A — comprar la llave RankTec y dumpearla (decisión de dirección)

Su MSC contiene el paquete base ya preparado (LRFS rebaseada). Dumpear la llave (USB de consumo, sin
riesgo) + esnifar con la Pi en gadget lo que mete a la HU (**MITM USB**) = binario base + mecanismo
real end-to-end, **sin abrir la radio**. Condición: esperar reviews y confirmar que cubre
`TG7CMM130-680`. Es la vía #3 del informe apps-granulares («RankTec Key … DEFINITIVO»).

## 6. Fuentes OSS Denso (GPL) — lo que aportó el portal

Descargado vía Wayback (`scratch/denso-oss/`, package 2022, misma rama CP1):

- **Kernel 4.9.52 con parches Denso**: `sbr-board.c` (placa Subaru/Broxton), **`f_fs.c` y `f_uac2.c`
  parcheados por Denso** (el lado host de la HU que nos da guerra), quirk USB de «Denso Cradle
  CU-321», y el `.config` exacto (Guest Linux bajo hipervisor QNX con GPU virtualizada)
- **DLT daemon con las extensiones Denso**: rama ADIT con **`dlt-get-hplog` (no existe upstream)**,
  blockmode y filter-ctrl, en versión Linux **y QNX-PF compilada nativa** — referencia para validar el
  parser DLT contra la fuente real
- El stack Apple/iPod **no está** (propietario), como se esperaba; la licencia OSS 2023 lo confirma

## 7. Herramienta nueva: parser DLT del HU

`tools/dlt/` contiene el parser y el catálogo de eventos del stack iPod/iAP2 (framing DLT v2.16
corregido: payload tras CTID con byte `0x43`, entradas `(LK, ev, u16, blob)`). Catálogo empírico de
eventos y veredicto del test 0x7F en `tools/dlt/catalogo-informe.md`.

## 8. Qué probamos y qué pasó (por normas del repo, también lo que salió mal)

- Stick v2 con KWI real → «No se pudo cargar el sw» (avance sobre «no detectado»; la HU lee el KWI)
- Responder 4-configs → «Dispositivo no disponible después conexión incorrecta» (la HU enumera pero
  nunca SET_CONFIGURATION) — resuelto con la detección correcta del DETECT
- Bench en host Linux: FAIL — EP0 del gadget colgado tras SET_CONFIGURATION (causa: `os.read` del bulk
  OUT bloqueado con FunctionFS; `select` always-ready) → fix: hilo lector bulk dedicado
- Sesión #7: **éxito** — sesión sostenida 190 s/101 s, biblioteca procesada, composite hasta el gate
- El parser DLT inicial daba falsos «0 eventos» (framing mal) — corregido y verificado contra el corpus
