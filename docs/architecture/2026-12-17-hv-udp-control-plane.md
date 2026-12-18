# Hypervisor UDP control plane (hvCtrlServerStarter :50001 / hvCtrlServerClock :50002)

**Unit:** Toyota GR86 2023 US head unit (Denso CP1) · **Firmware:** US v14 package `TG1CMM160-980`; hypervisor build `TG1CMH160-802` (`MR3_2404_mid_qnx_hypervisor_QNXBSP_XM_build`, QNX SDP 7.0) · **Region:** US
**Date:** 2026-12-17
**Sources:** full disassembly (capstone, PLT/GOT/string-annotated) of `hvCtrlServerStarter` (45,128 B) and `hvCtrlServerClock` (32,840 B) — x86-64 PIE ELF, no section headers (QNX IFS style), extracted from the hv IFS inside `hvImage_abl_emmc.img` of the official US v14 update package.
**Method:** offline static analysis only. Capability + defect documentation, not an exploit guide.
**Convention:** **[V]** verified in disassembly · **[I]** inference · **[GAP]** no evidence / needs runtime confirmation.

New subsystem for the architecture map: the mod guide maps the TCP 52001 guest↔host protocol; this **root-capable UDP control plane** (hv inetd services `hvctrlstr` UDP 50001 and `hvctrlclk` UDP 50002: guest lifecycle, hv shutdown, clock set, log copy) is documented nowhere else in the repo.

## 1. Execution model [V]

Both servers run as root on the QNX-hypervisor host and execute assembled command text through a hand-rolled popen: `pipe()` + `spawn("/bin/sh", {"sh","-c",cmd})` + `fdopen`/`fgets` output capture (starter exec helper at 0x6970; clock at 0x45a0). Any request text reaching a `%s` **would** run as root shell text — so every verb's argument provenance was audited (§3).

## 2. Request gate [V]

Every received datagram is filtered before any handler runs:

- **Single hardcoded source-IP allowlist.** Starter 0x199e / clock 0x18be: `inet_addr("172.16.21.2")` compared against the recvfrom sender; mismatch logged (`"Access from an unknown IP address. (%s)"`) and dropped. No cookie, HMAC, or payload authentication.
- **Additive 16-bit checksum** over the request, with the trailing word negated to cancel itself: integrity-only, trivially recomputed — authenticates nothing.
- Fixed datagram lengths per verb (8 B starter verbs, 0x24 B clock verb) with bounds-checked selector bytes.

## 3. Per-verb audit — not injectable as shipped [V]

hvCtrlServerStarter (dispatcher 0x63d0 switches on the request command word):

| Verb (cmd) | Command line built | Provenance of each `%s` | Verdict |
|---|---|---|---|
| `guest_start` (1) | `qvm @%s > /dev/null &` | path from constant `"/mnt/vm"` + `{qnx,linux}` table indexed by request byte 2 (**bounds-checked ≤1**); instance byte used only as `%d` decimal; resulting config path must `stat()`-exist | not injectable |
| `guest_shutdown` (2) | `slay -s %s %s` | signal = constants `SIGTERM`/`SIGKILL`; name parsed from server-side `pidin` output of the server's own config path (index ≤1 checked) | not injectable |
| `guest_status` (3) | `pidin a \| grep qvm \| grep @%s` | same constant-table path builder (index ≤1 checked); the command *output* is parsed with bounded `strncpy`, not the request | not injectable |
| `hv_slog2_fcopy` (7) | `cp -f /dev/shmem/slogger2/* %s` | destination built from constants (`/log/slogger2/`); request byte 2 only selects between two constant templates; mount arguments also constant | not injectable |
| `hv_shutdown`, `privilege_os_restart` | `slay -s SIGKILL -Q qvm`, then `shutdown` | all bytes constant | not injectable |
| anything else | `unknown_command_data_check` | — | rejected |

hvCtrlServerClock: only command 0x600 (`hv_clock_update`) accepted. Its data check requires exact length 0x24, checksum, byte 2 ≤ 1, and a non-empty datetime field; a validator then scans the datetime string and **rejects any byte that is not `0–9` or `.`** before `sprintf(buf,"date -S0 -u %s", …)` reaches the shell. No shell metacharacter can pass: not injectable.

**Correction (supersedes the contributor's earlier access-pathways report):** there are **no UDP mount/umount/mkdir verbs**. Those strings are log tags of internal syscall wrappers (`mount(2)`, `umount(2)`, `mkdir(2)`, `mount | grep /log`) called only from the fcopy flow with constant arguments.

## 4. Latent defect: dead-code request-controlled builder (starter 0x2fd0) [V]

One function does exactly what the audit feared: it mounts a **request-supplied device** at a **request-supplied directory** (`%s/%s/` sprintf, no character validation anywhere on the path), mkdirs it, and runs `cp -f /dev/shmem/slogger2/* <dir>/<name>/` through the shell. It has **zero callers and zero data references** anywhere in the binary (verified by qword/dword pattern search; no `call`/`lea` reaches it) — dead shared code carried into the build. **Unreachable, not exploitable as shipped.** If any future build wires it to a command ID it becomes a pre-auth root shell injection: documented here as a latent defect.

## 5. Residual exposure [V mechanism / GAP reachability]

- The only access control on a root-capable UDP control plane is one hardcoded source-IP equality check; UDP source addresses are spoofable by any host that can place frames on that segment. The verbs behind the gate: start/shutdown/status guests, **power off or restart the hypervisor host**, set the RTC, and exfiltrate slogger2 logs to `/log` — a denial-of-service and log-disclosure surface, not an arbitrary-execution surface, as shipped.
- Whether the Linux guest (`172.16.21.3` on the vp0 intranet per the hv network setup) can emit frames with source `.2` onto the hv control segment is unverified [GAP] — one bench probe with a spoofed-source `guest_status` datagram settles reachability; no injection experiment is needed, the static answer is definitive.
- Minor robustness note [I]: the clock validator walks `strlen()` bytes of a field inside a fixed 36-byte datagram; an unterminated field scans past the datagram into adjacent receive-buffer memory. Bytes there would still have to be digits/dots to pass, so this is an info/robustness quirk, not a command-injection path.

Cross-references: `2026-12-16-hu-architecture-map.md` (QNX host side, §1), `2026-12-12-hu-software-modification-guide-denso-cp1.md` (TCP 52001 protocol — this UDP plane complements it), `2026-12-17-fhi-sd-engineering-image.md` (same hv IFS source tree).
