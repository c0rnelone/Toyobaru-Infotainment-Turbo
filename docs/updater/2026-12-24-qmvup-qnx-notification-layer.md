# QMVUP (`qnx_soft_vup`) — QNX-side update notification layer

2026-12-24 · static RE of `qnx_soft_vup` (241,888 B, QNX x86-64 ELF, stripped, interpreter
`ldqnx-64`) · narrows the "does the QNX-side update service accept modified QNX content"
question left open by the [service-bus protocol RE](../architecture/2026-12-17-service-bus-protocol.md)
and the [QNX boot verification](2026-12-17-qnx-boot-verification.md) notes.

## What `qnx_soft_vup` is [V]

The QNX-side update service launched by SLM (see [architecture README](../architecture/README.md)
boot chain). Namespace `nativesc::QNXReproService::QMVUPServiceService` (ties it to the repro/rollback
service). It is an update-flow **notification / coordinator layer**, not a file-integrity verifier.

## NTI message handlers [V]

(message name @ string address → handler address)

| Message | String | Handler |
|---|---|---|
| `qmvup_nti_versionget` | `0x2c120` | `0x13190` |
| `qmvup_nti_updstart` | `0x2c100` | `0x132f0` |
| `qmvup_nti_softupd` | `0x2c0e0` | `0x13440` |
| `qmvup_nti_softverify` | `0x2c0c0` | `0x13590` |
| `qmvup_nti_updfinish` | `0x2c0a0` | `0x136f0` |
| `qmvup_nti_mirupdate` | `0x29c50` | `0x7f30` |
| `qmvup_nti_emmc_refresh` | `0x29c30` | `0x8050` |
| `Qmvup_update_mirrorHandler` | `0x29cb0` | `0x7d10` |

## Handler structure [V]

The `softupd` (`0x13440`) and `softverify` (`0x13590`) handlers are boost::signals2 slots with the
same shape:
1. trace/log the event — `sub_1edc0(level, module 0x2b988, <message-string-addr>, <line>, 0)`;
2. on a null info pointer → error log;
3. otherwise copy a few bytes of the info struct and run a small state check (`sub_64f0` for
   `softupd`; `sub_67b0` for `softverify`, which tail-calls into
   `nativesc::QNXReproService::QMVUPServiceService::_Qmvup_nti_versionget`);
4. log OK/error. Stack-canary check at the end.

Related demangled types: `nativesc::qmvupservice::_S_qmvup_softverify_info`,
`::_S_qmvup_verup_result`.

## Conclusion [V]/[I]

- The QNX-side `softverify` handler is a **notification + state-check step**, not the accept/reject
  gate for update files. It does not hash or sign the incoming QNX content.
- The hard integrity gate for update/QNX content is the **host side**: `hv_soft_vup` (TCP 52001,
  IP-gated to the guest at `172.16.21.3`; RSA-2048 signature verification of the guest boot chain +
  `HASHLISTEX.DAT` hash lists) and the repro service (backup/rollback). This matches the
  already-RE'd host-side gates documented in [update & install path](README.md).
- So the question resolves to: the QNX QMVUP layer relays update-flow notifications between the
  repro/rollback service and the rest of the update pipeline; acceptance or rejection of the content
  itself is decided by the host-side verify + hash lists, **not** by the QNX-side `softverify`
  handler.

## Open [GAP]

- Whether `HASHLISTEX.DAT` / the QNX IFS region is **signed or merely hashed** decides whether
  regenerating the hash list suffices to accept modified QNX content, versus needing a valid
  signature. Not settled by this pass.
- The exact semantics of each NTI handler's state check (what `sub_64f0` / `sub_67b0` validate
  beyond the version-get tail-call) is not fully traced.

## Cross-references

- [Service bus protocol](../architecture/2026-12-17-service-bus-protocol.md) — the RPC/service-call
  layer QMVUP rides on (`MVUPService@ive/MVUPService`, `cidlinux@ive/QMVUPService`,
  `Mvup_req_soft_ver_chkOps`).
- [Update & install path README](README.md) — the host-side gates that actually decide
  acceptance/rejection of a package.
