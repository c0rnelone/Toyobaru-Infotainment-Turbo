# CAN consumer dispatch (`libcanrcv`/`CANMID_UART`) — RX table, fan-out mechanism, byte-layout hints

2026-12-24 · static RE of GR86 v14 firmware binaries (read-only, no bench). Marks: **[V]** verified
· **[I]** inferred · **[GAP]** open. Confirms and extends the registration-model and mask-semantics
claims already recorded in the [CAN README](README.md) with instruction-level detail, an exact
AppID→service dispatch mechanism and byte-layout hints for the three RX ids that had no external
decode (`0x34a`, `0x6fc`, `0x651`).

Binaries: `libcanrcv.so` (72,024 B), `CANMID_UART` (217,264 B), `libVehicleInformationServicesvcontainer.so`
(553,072 B). Addresses below are ELF vaddrs inside `LOAD_0` unless noted.

Naming note: there is **no separate plain-`CANMID` binary** in GR86 basefs/early — the only CANMID
is `usr/bin/CANMID_UART` (self-names: `CANMiddle`, `HCUPF::RMCANMiddle`) [V].

## 1. RX-ID table is embedded in the binary [V]

`libcanrcv.so` **vaddr `0xaae0`**: a u32-LE table of exactly 21 CAN IDs, in this order:

```
0x40, 0x48, 0x138, 0x139, 0x241, 0x228, 0x321, 0x322, 0x323, 0x325, 0x328,
0x32b, 0x345, 0x34a, 0x390, 0x393, 0x3ac, 0x6fc, 0x39a, 0x651, 0x68d
```

Ingest validates every incoming frame against this table: `Canlib_Set_rcv_data` @ **`0x6e90`**
linear-searches it (max 0x14 iterations); an unknown CAN id returns −1. **The HU listens to
nothing else** — the RX set is closed and matches the 21-ID set already documented in the
[CAN README](README.md). `libcanrcv` is linked **only** by `CANMID_UART`; no other carved ELF
(`MeterService`, `MeterCore`, `devc-metermid`, `devc-uartmid`,
`libVehicleInformationServicesvcontainer`) links it [V — `readelf -d` NEEDED, re-verified across
the corpus].

## 2. Consumer-side AppID→service dispatch [V mechanism]

`CANMID_UART` is the QNX resource manager for `/dev/can`, bridging vehicle CAN over `/dev/uart1`
(PCI-serial bridge; see the [service bus / boot chain](../architecture/README.md)). It is the sole
`libcanrcv` client — QNX/Linux services never touch the library directly.

### 2.1 Registration

Handler @ **`0xd370`** (strings `::: AppID `, `already regist appID`, `register CAN-ID`,
`data num error! n_data = `, `size error! size = `):
- **AppID is not a payload field** — it comes from a vtable method **`+0x58`** on the service-bus
  message object (bus-client identity/uid assigned broker-side). This matches the AppID model
  already recorded in the CAN README.
- Payload wire format: `[u16 num][num × {u16 canid, u64 mask}]`; `num > 0x40` rejected; size must
  exceed `10*num+1`. Entries are stepped 10 B (`u16 canid` + `u64 mask` at `+2`).
- Calls `CANLIB_Set_rcv_bit_mask` via a thunk @ `0x7630` (tail-call to the import).

### 2.2 Subscription store

`Canlib_Set_rcv_bit_mask` @ **`0x7130`**: one record per CAN-ID, **328 B** at `0x20d3e0 + idx*328`
(`idx` = position in the `0xaae0` table): `+4` subscriber count (u32), `+8` 16×u32 AppID array,
`+72` 16×u64 mask array. **Max 16 subscribers per ID** (`count > 0xf` → error, `fd over` log).
Mask `0` is replaced with `0xffffffffffffffff` (whole frame) [V].

### 2.3 Ingest

`Canlib_Set_rcv_data(canid, frame64, …)` @ **`0x6e90`**: table-validates the CAN id → per-ID diag
(`Canlib_rcv_can_decision_failure`: rolling-counter/arrival/checksum) → `Canlib_filter_change_judgment`
@ **`0x5cd0`**.

**`0x6fc` special-case** [V]: the diagnostic counter nibble is `frame & 0xf` (byte0 low nibble) for
table index **17 (`0x6fc`)**; for every other ID it is `(frame >> 8) & 0xf` (byte1 low nibble).

### 2.4 Change detection

Per-ID **40 B filter record** at `0x20d060 + idx*40`: `+0x00` previous payload (u64), `+0x08`
previous change-mask (u64), `+0x10` first-frame flag (u8), `+0x14` descriptor count (u32), `+0x18`
descriptor-array pointer, `+0x20` periodic limit (u32), `+0x24` periodic counter (u32).

**Descriptor = 6 B**: `pos = d0*8 + d1` (bit index in the 64-bit payload), `width = d2`,
`debounce threshold = d3`, `d4` = runtime counter, `d5` = runtime last-value. Logic @ `0x5cd0`:
field value changed (or counter==0) → counter resets to 1 and the bit is marked changed; value
stable → counter increments and the bit is marked only once the counter reaches the threshold.

### 2.5 Fan-out

`sub_5a40` @ **`0x5a40`** (called inside change-judgment) iterates subscribers via
`Canlib_Get_fd_info` and builds the notify list of AppIDs (fds). Delivery condition [V]:

```
(first-frame flag == 0)
  OR (periodic counter ≥ limit → reset, hit)
  OR (subscriber_mask & (payload_delta | change_delta)) != 0
```

Delivery always carries the **full 8-byte payload** — the mask is a change-notification trigger,
not a field selector. This confirms the mask-semantics finding already recorded in the CAN README
(resolved 2026-12-17) on the GR86 v14 corpus specifically.

### 2.6 AppID→service resolution is broker-side, not in these libs [V]

`libcanrcv`/`CANMID_UART` only ever handle numeric AppIDs; neither binary contains service-name
strings. The uid→"user@host/service" table lives in the `service_bus` broker (`svc_bus_register_ex`,
devctl `0x80100102`; dump via `bus_manager_get_service_status`). The live AppID→service table
stays a **bench item** — one devctl on a real unit closes it; this cannot be faked offline. This
matches the open item already tracked in the CAN README.

## 3. Decode hints for `0x34a` / `0x6fc` / `0x651` [V byte-layout, GAP signal identity]

`libcanrcv`/`CANMID_UART` are pure pass-through for payload content [V]: no signal-name strings, no
scale/offset/unit constants anywhere in either binary (rodata float-scan and string-scan both
negative). The only decode hints embedded are **byte-layout**: the static filter-descriptor table
and the subscriber masks.

### Static filter-descriptor table (GR86, extracted from the per-ID filter records + descriptor
arrays) [V]

| CAN-ID | tracked bits (pos:width, threshold) | periodic limit |
|---|---|---|
| 0x040 | 15:w1, 30:w1 (thr 3) | 65 |
| 0x048 | 15:w1 | 15 |
| 0x138 | none | 45 |
| 0x139 | 15:w1 | 15 |
| 0x325 | 14:w1 | 20 |
| **0x34a** | **16-17:w2** (thr 3) | **20** |
| 0x3ac | 17-18:w2 | 4 |
| **0x6fc** | **none** | **20** |
| **0x651** | **38-39:w2, 50:w1** (thr 3) | **5** |
| 0x68d | none | 5 |
| all others | none | 20 |

Exact match with the previously-dumped (US v14) table in the CAN README → the same table ships on
GR86 v14. Minor addition: `0x68d` periodic limit = 5 on GR86 (the prior note implied 20 for
unlisted IDs).

### Subscriber masks (GR86 v14 registration dump; all three IDs subscribed only by the
VehicleInformation mirror-pair apps) [V]

| ID | mask | bit positions | byte layout |
|---|---|---|---|
| **0x34a** | `0x30000` | 16, 17 | byte2 bits0-1 → a **2-bit enum** the HU change-tracks (debounce 3) + refresh every 20 frames |
| **0x6fc** | `0xff1f0000000000` | 40-44, 48-55 | byte5 bits0-4 (**5-bit field**) + byte6 **full 8 bits**; no change-tracking → delivered on first frame + every 20 frames only |
| **0x651** | `0xc004000000000` | 38, 50, 51 | byte4 bit6 (+ tracked bit 39 = byte4 bit7), byte6 bits2-3; **fast** refresh (5 frames) |

### Signal identity / scale / names [GAP]

Consuming service = `libVehicleInformationServicesvcontainer.so` (the two subscriber apps). Named
properties present there [V]: `VehicleSpeed`, `Odometer`, `ShiftPos`, `SteeringAngle`, `BrakeHold`,
`DrivingStatus`, `LowFuelWarning` (+ `Rev` as a bool, per the CAN README). **None maps obviously to
`0x34a`/`0x6fc`/`0x651`**; the ID occurrences found inside that library are at unaligned offsets
(likely coincidental byte matches) plus an unresolved pattern block. No DBC/signal-definition
files exist anywhere in the firmware (Linux rootfs or QNX corpus) [V negative].

[I] speculation only (**not** verified identities): `0x651`'s fast 5-frame refresh with tracked
bits in byte4/byte6 suggests a dynamic status signal; `0x6fc`'s full-byte6 subscription without
change-tracking suggests a mostly-static multi-field message; `0x34a`'s 2-bit byte2 field suggests
a small enum/status. Scale/offset/unit constants, if any, live in the app-side consumers of the
VehicleInformation properties, not in the CAN libraries themselves.

Closure path (unchanged from the CAN README): a live `RCV_FRAME` capture at daemon log level
correlated with actuation, or a bench devctl dump. **Bench item.**

## Cross-validation summary

Re-verified against the GR86 v14 binaries and found to hold: the 21-ID RX table at `0xaae0`,
mask-0-means-whole-frame, the 16-subscriber cap, the 328-B subscriber record layout
(`+4`/`+8`/`+72`), the 40-B filter record, the 3-frame debounce, the periodic limits, AppID =
vtable `+0x58`, and `libcanrcv` being linked only by `CANMID_UART`. New in this pass: the exact
descriptor encoding (`pos = d0*8 + d1`, width, threshold), the filter-record field map (`+0x10`
first-frame, `+0x20` limit, `+0x24` counter), the fan-out delivery boolean, the registration size
check (`10*num+1 < size`), the `0x6fc` counter-nibble special-case, `0x68d` periodic = 5, and the
byte-layout hints for the three previously-undecoded IDs.

## Cross-references

- [CAN & vehicle data README](README.md) — the registration model, mask semantics and open items
  this note confirms and extends.
