# DLT log format and event catalog of the iPod/iAP2 stack (Denso CP1)

Technical reference for reading the HU's diagnostic logs (DN_* files) and the event catalog of the
iPod/iAP2 stack. Log routing and format verified against the CP1.5 rootfs config and binaries.

Convention: **[V-bytes]** read in rootfs binaries with strings/objdump; **[V-conf]** read in rootfs
config; **[V-parser]** verified by decoding the corpus; **[INFERRED]** reasoned.

---

## 1. Log routing (where each stack logs)

Verified from `/etc/dlt_logstorage.conf` of the rootfs **[V-conf]**:

- `[FILTER56] ContextName=2IPD → File=DN_IPOD` — appid `DIPD`, ctx `2IPD` = **ipod_ps**
  (`/usr/bin/ipod_ps`, the only binary with "DIPD"/"2IPD"). This is the only iPod file of the DREC.
- `[FILTER68/69] SESS, LINK, AUTN, TRNS, INTF, USBG… → File=DN_ADIT_SPI` — the contexts registered
  by `libipod-iap2-dlt_logging.so` ("Session Layer logging"=SESS, "Link Layer logging"=LINK,
  "Auth logging"=AUTN…). **The iAP2 stack texts go here** (Received iAP2Start…,
  Invalid…ProtocolIdentifier, Re-sending SYN…).
- `[FILTER77/78] 2IWC/2IWL → DN_IAPW`.

ipod_ps **text logging is disabled** by default: `/usr/etc/tel/ipod/ipod_ps.config` has
`<loglevel>0</loglevel>` ("1:output other: do not output"), which turns off `ipod_log_output()`
(347 call-sites with FILE/func/line/fmt). That is why DN_IPOD only contains binary events **[V-conf + V-bytes]**.

## 2. Where the broker texts live (static catalog)

There is **no static "NN→text" table** in .data/.rodata of any stack binary: the broker texts are
passed **inline** as `fmt` in calls to `iPodDltLog()` (C stack) and `dlt_user_log_write_string()`
(iap2_service, C++) **[V-conf + V-bytes]**. Strings with file offset (`strings -a -t x`):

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
  (`libipod-dlt_logging.so`, header `"%s:%d:%s:"` = FILE:line:func) → dlt contexts registered by
  `iAP2RegisterCtxtWithDLT()` with ids **INTF/SESS/LINK/TRNS/USBS/USBG/AUTN/…**.
- C++ broker (`iap2_service`, namespace `adit::iap2service::Core`): `dlt_context_disp` /
  `dlt_context_iap2` + `dlt_user_log_write_*` directly.

## 3. DN_IPOD record format

These are DLT protocol v1 storage records with standard verbose arguments. The apparent "9-byte appid" field is
actually **APID(4)=`DIPD` + CTID(4)=`2IPD` + 1 byte** that is the start of the payload
(`0x43` = typeinfo UINT32 little-endian). Payload =
`[ti 0x43][pid u32le][×5 args RAWD: ti 0x00000400 + u16 len + data]` =
`(b0=0x06, LK, ev, u16, blob)` — the exact sequence of `AudioLogOutBin()` (ipod_ps@0x563fb0).
The original corpus study reported 41,893 of 41,895 IPOD records with an exact argument-boundary match. That count belongs to the study decoder. The EU capture was unavailable for replay with the current repository parser. The current parser follows declared record lengths and exposes APID, CTID and the extended header message-info byte (MSIN, historically named `fmt`).

- **LK** (byte) ∈ {0x01, 0x02, 0x10…0x1E} = `MMLogConfig/LK0xNN` keys of
  `/usr/etc/tel/ipod/ipod_ps.config` (all set to `1` = enabled) **[V-conf]**.
- **ev** (byte) + **u16** + **blob** = event parameters.

### Event catalog (LK, ev) observed in the corpus [V-parser]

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

The 26 static call-sites of `AudioLogOutBin` in ipod_ps (all `AFW::CListCache*`, LK=0xE5) are the
ListCache path; the hot (LK,ev) of the corpus come from the in-process subsystems of ipod_ps
(NEEDED: libIpodSvcsvcontainer, libipod-iap2-session/interface, libEventManager…) **[INFERRED]**.
