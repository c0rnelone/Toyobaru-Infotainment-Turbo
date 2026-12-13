# DLT catalog of the iPod/iAP2 stack (CP1.5) and the 0x7F test verdict — session #5

**2026-12-13 (afternoon).** CP1.5 rootfs mounted **ro** (`/mnt/cp15-linux`, `Linux_rfs.img`, already mounted).
Convention: **[V-bytes]** read in rootfs binaries with strings/objdump; **[V-conf]** read in
rootfs config; **[V-parser]** verified by decoding the corpus with the corrected parser
(this session); **[INFERRED]** reasoned.

> **Postscript (session #6, same day):** `DN_ADIT_SPI` was exported in the next DREC and the 0x7F
> verdict was confirmed with readable text: `Invalid iAP2ExternalAccesoryProtocolIdentifier:127` +
> `No application registered` → strict whitelist (only 33/34/35 have an app). See
> `docs/2026-12-13-iap2-composite-session-and-extraction-path.md`.

---

## 0. TL;DR

1. **The "NN→text catalog" does not exist as a static table** (id, format-string) in .data/.rodata of
   any binary of the stack: the broker texts are passed **inline** as `fmt` in calls to
   `iPodDltLog()` (C stack) and `dlt_user_log_write_string()` (iap2_service, C++). Extractable with
   objdump/Ghidra call-site by call-site, but **irrelevant for the corpus**: those messages **do not
   go to the DN_IPOD file** — the routing is decided by `/etc/dlt_logstorage.conf`. **[V-conf + V-bytes]**
2. **VERIFIED routing of the rootfs** (`/etc/dlt_logstorage.conf`):
   - `[FILTER56] ContextName=2IPD → File=DN_IPOD` — appid `DIPD`, ctx `2IPD` = **ipod_ps**
     (`/usr/bin/ipod_ps`, the only binary with "DIPD"/"2IPD"). It is the only iPod file of the DREC.
   - `[FILTER68/69] SESS, LINK, AUTN, TRNS, INTF, USBG… → File=DN_ADIT_SPI` — the contexts that
     `libipod-iap2-dlt_logging.so` registers ("Session Layer logging"=SESS, "Link Layer logging"=LINK,
     "Auth logging"=AUTN…). **The iAP2 stack texts go there** (Received iAP2Start…,
     Invalid…ProtocolIdentifier, Re-sending SYN…). **DN_ADIT_SPI is NOT in the export.** **[V-conf]**
   - `[FILTER77/78] 2IWC/2IWL → DN_IAPW` (also not exported).
3. **ipod_ps TEXT logging is disabled**: `/usr/etc/tel/ipod/ipod_ps.config`
   `<loglevel>0</loglevel>` ("1:output other: do not output") turns off `ipod_log_output()`
   (`_Z12ipod_log_outputiPKcS0_iS0_z`, 347 call-sites with FILE/func/line/fmt). That is why DN_IPOD
   only contains binary events. **[V-conf + V-bytes]**
4. **Format correction (refines §2 of the session report):** the payload IS the standard DLT v2.16
   **verbose**. The "9-byte appid" field is actually **APID(4)=`DIPD` + CTID(4)=`2IPD` + 1 byte
   that is the start of the payload** (`0x43` = typeinfo UINT32 little-endian). Payload =
   `[ti 0x43][pid u32le][×5 args RAWD: ti 0x00000400 + u16 len + data]` =
   `(b0=0x06, LK, ev, u16, blob)` — the EXACT sequence of `AudioLogOutBin()` (ipod_ps@0x563fb0:
   write_uint(pid), raw p+4, raw p+5, raw p+6, raw p+8(2), raw p+0x10/p+0x18). **The "NN" of the
   previous parser (`04 00 00 <NN> <LL>`) is this payload with framing shifted by 1 byte: the previous NN packs
   (LK, ev).** Validated: **41,893/41,895** IPOD records parse exactly and end at EOF. **[V-parser]**
5. **0x7F verdict: NOT readable in this corpus** — and now with verified root cause: the reaction of the
   EAP broker (`iap2_service`) is logged in contexts → `DN_ADIT_SPI`/`DN_IAPW` (not exported), not in
   DN_IPOD. In the 0x7F window (~13:25) ipod_ps only emitted 2 audio events identical to those of
   each cycle and died without any error event. **[V-parser + V-conf]**

---

## 1. Where the broker texts live (static catalog, with evidence)

Strings with file offset (`strings -a -t x`) **[V-bytes]**:

| Text | Binary | off |
|---|---|---|
| `Application(%d)(%s) registered for EAP identifier (%d) first time` / `… Added to list` | `/bin/iap2_service` | 0x28998 / 0x289e0 |
| `EAPSessionIdentifier(%u) not found for deviceId(%u)` | iap2_service | 0x28890 |
| `Device(%d) stopped EAP identifier for session(%u)` / `Device(%d) starts EAP identifier(%d) session(%u)` | iap2_service | 0x28858 / 0x28a28 |
| `sendEAPSessionMessageToApplication iap2Device:%p sessionId:%u data:%p length=%u` | iap2_service | 0x273f8 |
| `Received iAP2StartExternalAccessoryProtocolSession Message from Device, Msg ID:%X…` | `libipod-iap2-session.so` | 0x5ec30 |
| `Invalid iAP2ExternalAccesoryProtocolIdentifier:%d DevID:%p` | libipod-iap2-session.so | 0x5a478 |
| `%s:%d Received Invalid Packet (control=0x%x seq=%u …)` | `libipod-iap2-linklayer.so` | 0x102f8 |
| `kiAP2LinkEventWaitACKTimeout: Re-sending SYN Packet` | libipod-iap2-linklayer.so | 0x109d0 |

Logging routes **[V-bytes]**:
- C stack (`libipod-iap2-session/linklayer`): `iPodDltLog()` / `iPodDltConvertAndLog()`
  (`libipod-dlt_logging.so`, header `"%s:%d:%s:"` = FILE:line:func) → dlt contexts
  registered by `iAP2RegisterCtxtWithDLT()` with ids **INTF/SESS/LINK/TRNS/USBS/USBG/AUTN/…**
  (strings of `libipod-iap2-dlt_logging.so`).
- C++ broker (`iap2_service`, namespace `adit::iap2service::Core`): `dlt_context_disp` /
  `dlt_context_iap2` + `dlt_user_log_write_*` directly.

**Conclusion (a):** yes there is a catalog, but it is *routing*: those contexts go to **DN_ADIT_SPI**
(FILTER68/69, File=DN_ADIT_SPI, FileSize 262144×NOFiles 53) and **are not part of the DREC
`CP1CCU_DREC/20261213133339`** (which only brought DN_IPOD.* and DN_TEL.*). It is not a matter of decoding
better: **the broker view of the EA00 was not exported.** For the next car session, DN_ADIT_SPI + DN_IAPW must be
requested in the DREC (or captured via `dlt-passive-node-ctrl`/`OfflineLogstorage`).

## 2. What DN_IPOD IS (real catalog, empirical + static)

Record = `(pid, const 0x06, LK, ev, u16, blob)` **[V-parser, 41,893/41,895 exact]**.
- **LK** (byte) ∈ {0x01, 0x02, 0x10…0x1E} = `MMLogConfig/LK0xNN` keys of
  `/usr/etc/tel/ipod/ipod_ps.config` (all set to `1` = enabled) **[V-conf]**. The 26 static call-sites
  of `AudioLogOutBin` in ipod_ps (all `AFW::CListCache*`, LK=0xE5) are the ListCache path; the hot (LK,ev) of the corpus come from the in-process subsystems of ipod_ps
  (NEEDED: libIpodSvcsvcontainer, libipod-iap2-session/interface, libEventManager…) **[INFERRED]**.
- **ev** (byte) + **u16** + **blob** = event parameters.

Catalog of (LK, ev) observed in the corpus **[V-parser]**:

| (LK, ev) | Global counts | Semantics (by content) |
|---|---|---|
| (0x11, 0x24) | 4,608+ | Apple USB detection: blob `09 02 0000f0 "05ac\0" "12a8\0"` (VID:PID) |
| (0x11, 0x27) | — | device-info: `05ac,12a8,hw:1,0` (USB+ALSA) |
| (0x11, 0x13ce) | — | identification: blob ends in `"iPhone\0"` |
| (0x11, 0x23/0x26/0x61) | thousands | USB state events (`xx 020000f0` TLV) |
| (0x1a, 0x50/0x143) | 1,912+ | ALSA: `hw:1,0`, stream params (`07 e0 ff…`) |
| (0x16, 0x23) | hundreds | playback/iAP2 TLVs (`xx 020000f0 …`) |
| (0x12, 0xa3) | 9,961 | periodic/heartbeat (`0306400000`) |
| (0x15, 0xa2/0x61/0x26) | ~2,000 | list/DB (CListCache-adjacent) |

`H04SNIFF0000001` is not in any binary (runtime string: device serial/trace) **[V-bytes]**.

## 3. Verdict of 0x7F (b) and broker timeline (c)

HU clock, Dec 13 **[V-parser]** (pid = ipod_ps of each boot — **ipod_ps restarts in each cycle**):

```
13:08:49.63  (pid1347) (0x11,0x24)  detection 05ac:12a8            cycle 1
13:08:51.18-51.31                audio hw:1,0 + TLVs + MAC 00:c0:59:xx:xx:xx (HU)
13:08:51.77  (0x11,0x13ce)        identification "iPhone"
13:08:53-55                       state/track-info; 13:08:55.45 (0x1a,0x50) → silence
13:09:37.57  NEW ipod_ps (pid1383) — no detection (recovery boot)
13:12:35-37  (pid1383) cycle 2 same (det 13:12:35, "iPhone" 13:12:37.68)
13:13:03    NEW ipod_ps (pid1364)
13:18:45-47 (pid1364) cycle 3 same
13:19:12    NEW ipod_ps (pid1333)
13:22:10-13 (pid1333) cycle 4 same
13:23:39    NEW ipod2_service… ipod_ps (pid1940)
13:24:53-55 (pid1940) cycle 5 same (det 13:24:53.49, "iPhone" 13:24:55.64)
13:24:57.85 / 13:24:59.90  track/MAC (0x1776: 05ac… / 00:c0:59:xx:xx:xx)
13:24:59.96 / 13:25:09.19  (0x1a,0x50) blob `07 e0 ff ff ff …` (audio, same as the rest of cycles)
13:25-13:26  TOTAL SILENCE — no error/invalid/not-found event
13:26:06    NEW ipod_ps (pid1909) — already without device (our responder off)
13:33:30-33  (pid1909) list/DB events at the end of the export (13:33:39)
```

- **(b) 0x7F:** sent ~13:25; in DN_IPOD there is NO correlated
  event (neither invalid, nor registered, nor not-found) — consistent with the routing: the EAP broker reaction lives in
  iap2_service → **DN_ADIT_SPI/DN_IAPW, not exported**. The negative of the session report §4b is
  kept and now has a verified root cause. **[V-parser + V-conf]**
- **(c) broker view:** what the HU logged of the link is only device-level (detection→audio→
  identification) and **dies with the ipod_ps restart in each cycle** (different pid per cycle — new
  data vs. the previous report): consistent with the audio teardown (UAC1) already established from
  DN_DMESG. **[V-parser]** The link-level iAP2 states (SYN/ACK/auth) on the HU side go to
  DN_ADIT_SPI (LINK/SESS/AUTN) — not captured.

## 4. How to close the question in the next session

1. DREC: request **DN_ADIT_SPI** (SESS/LINK/AUTN contexts of the stack, with iPodDltLog text) and
   **DN_IAPW** — there fall `registered for EAP identifier (0x21/0x22/0x23/0x7F)` or
   `Invalid iAP2ExternalAccesoryProtocolIdentifier:127` verbatim.
2. Alternative without DREC: enable `loglevel=1` in `/data/tel/ipod/ipod_ps.config` (override of the
   ro rootfs) to see the ipod_ps text; and/or `dlt-passive-node-ctrl` live.
3. The parser: apply the framing correction (payload starts at the 0x43 byte after CTID;
   `entries()` → (LK, ev, u16, blob)) before re-using it.
