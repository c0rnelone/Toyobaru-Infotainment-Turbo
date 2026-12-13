# Catálogo DLT del stack iPod/iAP2 (CP1.5) y veredicto del test 0x7F — sesión #5

**13-dic-2026 (tarde).** Rootfs CP1.5 montado **ro** (`/mnt/cp15-linux`, `Linux_rfs.img`, ya montado).
Convención: **[V-bytes]** leído en binarios del rootfs con strings/objdump; **[V-conf]** leído en
config del rootfs; **[V-parser]** verificado decodificando el corpus con el parser corregido
(esta sesión); **[INFERIDO]** razonado.

---

## 0. TL;DR

1. **El "catálogo NN→texto" no existe como tabla estática** (id, format-string) en .data/.rodata de
   ningún binario del stack: los textos del broker se pasan **inline** como `fmt` en llamadas a
   `iPodDltLog()` (stack C) y `dlt_user_log_write_string()` (iap2_service, C++). Extraíble con
   objdump/Ghidra call-site por call-site, pero **irrelevante para el corpus**: esos mensajes **no
   van al fichero DN_IPOD** — el routing lo decide `/etc/dlt_logstorage.conf`. **[V-conf + V-bytes]**
2. **Routing VERIFICADO del rootfs** (`/etc/dlt_logstorage.conf`):
   - `[FILTER56] ContextName=2IPD → File=DN_IPOD` — appid `DIPD`, ctx `2IPD` = **ipod_ps**
     (`/usr/bin/ipod_ps`, único binario con "DIPD"/"2IPD"). Es el único fichero iPod del DREC.
   - `[FILTER68/69] SESS, LINK, AUTN, TRNS, INTF, USBG… → File=DN_ADIT_SPI` — los contexts que
     registra `libipod-iap2-dlt_logging.so` ("Session Layer logging"=SESS, "Link Layer logging"=LINK,
     "Auth logging"=AUTN…). **Ahí van los textos del stack iAP2** (Received iAP2Start…,
     Invalid…ProtocolIdentifier, Re-sending SYN…). **DN_ADIT_SPI NO está en el export.** **[V-conf]**
   - `[FILTER77/78] 2IWC/2IWL → DN_IAPW` (tampoco exportado).
3. **El logging de TEXTO de ipod_ps está desactivado**: `/usr/etc/tel/ipod/ipod_ps.config`
   `<loglevel>0</loglevel>` ("1:output other: do not output") apaga `ipod_log_output()`
   (`_Z12ipod_log_outputiPKcS0_iS0_z`, 347 call-sites con FILE/func/línea/fmt). Por eso DN_IPOD
   solo contiene eventos binarios. **[V-conf + V-bytes]**
4. **Corrección del formato (refina §2 de `informe.md`):** el payload ES el estándar DLT v2.16
   **verboso**. El campo "appid de 9 bytes" es en realidad **APID(4)=`DIPD` + CTID(4)=`2IPD` + 1 byte
   que es el inicio del payload** (`0x43` = typeinfo UINT32 little-endian). Payload =
   `[ti 0x43][pid u32le][×5 args RAWD: ti 0x00000400 + u16 len + data]` =
   `(b0=0x06, LK, ev, u16, blob)` — la secuencia EXACTA de `AudioLogOutBin()` (ipod_ps@0x563fb0:
   write_uint(pid), raw p+4, raw p+5, raw p+6, raw p+8(2), raw p+0x10/p+0x18). **El "NN" del parser
   previo (`04 00 00 <NN> <LL>`) es este payload con framing desplazado 1 byte: NN_previo empaqueta
   (LK, ev).** Validado: **41.893/41.895** registros IPOD parsean exactos y terminan en EOF. **[V-parser]**
5. **Veredicto 0x7F: NO legible en este corpus** — y ahora con causa raíz verificada: la reacción del
   broker EAP (`iap2_service`) se loguea en contexts → `DN_ADIT_SPI`/`DN_IAPW` (no exportados), no en
   DN_IPOD. En la ventana del 0x7F (~13:25) ipod_ps solo emitió 2 eventos de audio idénticos a los de
   cada ciclo y murió sin ningún evento de error. **[V-parser + V-conf]**

---

## 1. Dónde viven los textos del broker (catálogo estático, con evidencia)

Strings con offset de fichero (`strings -a -t x`) **[V-bytes]**:

| Texto | Binario | off |
|---|---|---|
| `Application(%d)(%s) registered for EAP identifier (%d) first time` / `… Added to list` | `/bin/iap2_service` | 0x28998 / 0x289e0 |
| `EAPSessionIdentifier(%u) not found for deviceId(%u)` | iap2_service | 0x28890 |
| `Device(%d) stopped EAP identifier for session(%u)` / `Device(%d) starts EAP identifier(%d) session(%u)` | iap2_service | 0x28858 / 0x28a28 |
| `sendEAPSessionMessageToApplication iap2Device:%p sessionId:%u data:%p length=%u` | iap2_service | 0x273f8 |
| `Received iAP2StartExternalAccessoryProtocolSession Message from Device, Msg ID:%X…` | `libipod-iap2-session.so` | 0x5ec30 |
| `Invalid iAP2ExternalAccesoryProtocolIdentifier:%d DevID:%p` | libipod-iap2-session.so | 0x5a478 |
| `%s:%d Received Invalid Packet (control=0x%x seq=%u …)` | `libipod-iap2-linklayer.so` | 0x102f8 |
| `kiAP2LinkEventWaitACKTimeout: Re-sending SYN Packet` | libipod-iap2-linklayer.so | 0x109d0 |

Vías de logging **[V-bytes]**:
- Stack C (`libipod-iap2-session/linklayer`): `iPodDltLog()` / `iPodDltConvertAndLog()`
  (`libipod-dlt_logging.so`, cabecera `"%s:%d:%s:"` = FILE:línea:func) → dlt contexts
  registrados por `iAP2RegisterCtxtWithDLT()` con ids **INTF/SESS/LINK/TRNS/USBS/USBG/AUTN/…**
  (strings de `libipod-iap2-dlt_logging.so`).
- Broker C++ (`iap2_service`, namespace `adit::iap2service::Core`): `dlt_context_disp` /
  `dlt_context_iap2` + `dlt_user_log_write_*` directo.

**Conclusión (a):** sí hay catálogo, pero es *routing*: esos contexts van a **DN_ADIT_SPI**
(FILTER68/69, File=DN_ADIT_SPI, FileSize 262144×NOFiles 53) y **no forman parte del DREC
`CP1CCU_DREC/20261213133339`** (que solo trajo DN_IPOD.* y DN_TEL.*). No es cuestión de decodificar
mejor: **la vista del broker sobre los EA00 no se exportó.** Para la próxima sesión de coche hay que
pedir DN_ADIT_SPI + DN_IAPW en el DREC (o capturarlos via `dlt-passive-node-ctrl`/`OfflineLogstorage`).

## 2. Qué ES el DN_IPOD (catálogo real, empírico + estático)

Registro = `(pid, const 0x06, LK, ev, u16, blob)` **[V-parser, 41.893/41.895 exactos]**.
- **LK** (byte) ∈ {0x01, 0x02, 0x10…0x1E} = claves `MMLogConfig/LK0xNN` de
  `/usr/etc/tel/ipod/ipod_ps.config` (todas a `1` = habilitadas) **[V-conf]**. Los 26 call-sites
  estáticos de `AudioLogOutBin` en ipod_ps (todos `AFW::CListCache*`, LK=0xE5) son el camino del
  ListCache; los (LK,ev) calientes del corpus salen de los subsistemas in-process de ipod_ps
  (NEEDED: libIpodSvcsvcontainer, libipod-iap2-session/interface, libEventManager…) **[INFERIDO]**.
- **ev** (byte) + **u16** + **blob** = parámetros del evento.

Catálogo (LK, ev) observado en el corpus **[V-parser]**:

| (LK, ev) | Recuentos globales | Semántica (por contenido) |
|---|---|---|
| (0x11, 0x24) | 4.608+ | detección USB Apple: blob `09 02 0000f0 "05ac\0" "12a8\0"` (VID:PID) |
| (0x11, 0x27) | — | device-info: `05ac,12a8,hw:1,0` (USB+ALSA) |
| (0x11, 0x13ce) | — | identificación: blob termina en `"iPhone\0"` |
| (0x11, 0x23/0x26/0x61) | miles | eventos de estado USB (`xx 020000f0` TLV) |
| (0x1a, 0x50/0x143) | 1.912+ | ALSA: `hw:1,0`, params de stream (`07 e0 ff…`) |
| (0x16, 0x23) | cientos | TLVs playback/iAP2 (`xx 020000f0 …`) |
| (0x12, 0xa3) | 9.961 | periódico/heartbeat (`0306400000`) |
| (0x15, 0xa2/0x61/0x26) | ~2.000 | list/DB (CListCache-adjacent) |

`H04SNIFF0000001` no está en ningún binario (string runtime: serial/trace del dispositivo) **[V-bytes]**.

## 3. Veredicto del 0x7F (b) y línea temporal del broker (c)

Reloj HU, 13-dic **[V-parser]** (pid = ipod_ps de cada arranque — **ipod_ps reinicia en cada ciclo**):

```
13:08:49.63  (pid1347) (0x11,0x24)  detección 05ac:12a8            ciclo 1
13:08:51.18-51.31                audio hw:1,0 + TLVs + MAC 00:c0:59:56:af:d3 (HU)
13:08:51.77  (0x11,0x13ce)        identificación "iPhone"
13:08:53-55                       estado/track-info; 13:08:55.45 (0x1a,0x50) → silencio
13:09:37.57  NUEVO ipod_ps (pid1383) — sin detección (boot de reposición)
13:12:35-37  (pid1383) ciclo 2 ídem (det 13:12:35, "iPhone" 13:12:37.68)
13:13:03    NUEVO ipod_ps (pid1364)
13:18:45-47 (pid1364) ciclo 3 ídem
13:19:12    NUEVO ipod_ps (pid1333)
13:22:10-13 (pid1333) ciclo 4 ídem
13:23:39    NUEVO ipod2_service… ipod_ps (pid1940)
13:24:53-55 (pid1940) ciclo 5 ídem (det 13:24:53.49, "iPhone" 13:24:55.64)
13:24:57.85 / 13:24:59.90  track/MAC (0x1776: 05ac… / 00:c0:59:56:af:d3)
13:24:59.96 / 13:25:09.19  (0x1a,0x50) blob `07 e0 ff ff ff …` (audio, mismo del resto de ciclos)
13:25-13:26  SILENCIO TOTAL — ningún evento de error/invalid/not-found
13:26:06    NUEVO ipod_ps (pid1909) — ya sin dispositivo (nuestro responder apagado)
13:33:30-33  (pid1909) eventos de lista/DB al final del export (13:33:39)
```

- **(b) 0x7F:** enviado ~13:25; en DN_IPOD **no hay NINGÚN** evento correlato (ni invalid, ni
  registered, ni not-found) — coherente con el routing: la reacción del broker EAP vive en
  iap2_service → **DN_ADIT_SPI/DN_IAPW, no exportados**. El negativo de `informe.md` §4b se
  mantiene y ahora tiene causa raíz verificada. **[V-parser + V-conf]**
- **(c) vista del broker:** lo que la HU logueó del link es solo device-level (detección→audio→
  identificación) y **muere con reinicio de ipod_ps en cada ciclo** (pid distinto por ciclo — nuevo
  dato vs. informe previo): consistente con el teardown por audio (UAC1) ya establecido desde
  DN_DMESG. **[V-parser]** Los estados iAP2 de nivel link (SYN/ACK/auth) del lado HU van a
  DN_ADIT_SPI (LINK/SESS/AUTN) — no capturados.

## 4. Cómo cerrar la pregunta en la próxima sesión

1. DREC: pedir **DN_ADIT_SPI** (contexts SESS/LINK/AUTN del stack, con iPodDltLog texto) y
   **DN_IAPW** — ahí caen `registered for EAP identifier (0x21/0x22/0x23/0x7F)` o
   `Invalid iAP2ExternalAccesoryProtocolIdentifier:127` textuales.
2. Alternativa sin DREC: activar `loglevel=1` en `/data/tel/ipod/ipod_ps.config` (override del
   rootfs ro) para ver el texto de ipod_ps; y/o `dlt-passive-node-ctrl` en vivo.
3. El parser: aplicar la corrección de framing (payload empieza en el byte 0x43 tras CTID;
   `entries()` → (LK, ev, u16, blob)) antes de re-usarlo.