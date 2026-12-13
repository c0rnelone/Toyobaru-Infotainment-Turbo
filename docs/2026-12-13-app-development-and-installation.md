# App development and installation on the Denso CP1 HU (GR86) — state of the art

**2026-12-13.** Unit: Denso CP1, GR86 2023, firmware `TG7CMM130-680`. Anatomy ground truth:
Subaru CP1.5 rootfs mounted `ro` (same family; the specific GR86 still has no base package). Sources:
morning research (granular update), iAP2 mechanism report (Opus) and AIR toolchain.

Convention: **[V]** verified today (rootfs/DLT/own tool) · **[I]** inferred · **[GAP]** no data.

---

## 1. What an «app» is on this HU (VERIFIED — the structural finding)

There is no declarative app registry. The architecture is:

- **A single AIR process** (`AIRPlayer 3.8.0.1520`, x86-64, bespoke 2021 build) launches
  `Director20FHI-app.xml` as user `ivilinux` under Weston.
- **Director** (SWF v21 of ~155 MB, robotlegs + Feathers + Starling) loads in its own process the
  **56 `VIEW_MODE_*.swf` views** (v21/v17, FWS/ZWS) via Loader/ApplicationDomain.
- The **apps menu** is compiled AS3 with hardcoded Feathers buttons (CarPlay/AndroidAuto active;
  Starlink/TravelLink disabled; **MySubaru hidden**), with XLIFF texts and ATF icons loaded at
  runtime.
- **9 unsigned ANEs** give native access (one with `CommandExecution → system()`).
- Separate layers: Linux guest services, vcontainer services in QNX (~516 files extracted from
  `basefs.ifs`/`early.ifs`), and data partitions with their own state.

**Implication**: adding an HMI app = putting a new SWF/XML into the **LRFS** image and (optionally)
touching up the compiled menu. There is no «install this loose swf» channel.

## 2. What can be flashed granularly today (VERIFIED, DLT of the real unit)

`Mvup_regist_verup_tsk` registers **13 verup_kinds** (1,2,3,4,5,7,8,11,16,17,19,20,21). The 9 with
version report in the Dec 13 export:

| kind | soft_name | pack | ver_before | interpretation |
|---|---|---|---|---|
| 1 | NAVIHVOS | NAVI | TG7CMM130-680 | QNX host OS + hypervisor + boot chain |
| 2 | NAVILRFS | NAVI | TG7CMM130-680 | Linux guest rootfs (`/dev/vda` or `/dev/vdb`) |
| 3 | NAVIQRFS | NAVI | TG7CMM130-680 | QNX rootfs (`/dev/vdk`; A/B slots) |
| 4 | (empty) | — | F41CHV081-280 | **VCPU core** (vehicle ECU; `LOADING_VCP.KWI`) |
| 8 | CLARION | CLARION | 100023 | **audio amp/processor** (AUDIO domain → `LOADING_ADP.KWI`) |
| 11 | NAVIGNSS | NAVI | TG7CMM130-680 | GNSS software |
| 16/17/21 | NAVI*LDIFF | NAVI | TG7CMM130-680 | DELTA components (RedBend, via OTA) |

The `REPRO_MNG.csv` manifest (assy `468700490*`, wildcard verified in hardware) defines **9 domains**
(CSV → file → subfolder + `HASHLIST.DAT`), **without short-circuit between domains** (VERIFIED live:
MSOC failed and AUDIO was processed anyway). Highlights: MSOC (`ALLUPD-NAVI.pkg`, the full update,
HIGH risk), VCPU (`LOADING_VCP.KWI`, ECU, medium-high), AUDIO (`LOADING_ADP.KWI`, medium), GRC
(Gracenote, **the only route that writes to an rw partition without touching the rootfs**, LOW risk).

**Verdict**: the updater is inherently granular **per domain** (KWI/GRC/MAP separately, and
independent groups inside the pkg). But **to add an HMI app there is no official granularity**:
it lives in LRFS and the minimum real write unit is the whole LRFS image (rebuilt). It is
exactly the gap RankTec sells filling.

## 3. Ranking of routes to add/modify ONE app without a full update

| # | Route | Risk | Effort | Status |
|---|---|---|---|---|
| 1 | AUDIO domain: single KWI (kind 8) | LOW-MEDIUM | Low — format mapped, gate 3 passed on this HU | Only detection tested; requires a real GR86 KWI |
| 2 | GRC domain: Gracenote DB | LOW (data partition) | Low-medium — the exact name on GR86 is missing | Untested (cheap oracle) |
| 3 | **RankTec Key + USB/WiFi capture** | low (commercial product) | Low (purchase + sniffer) | DEFINITIVE empirical shortcut |
| 4 | MSOC single-group NAVILRFS (rebuild of the Linux image, rest byte-identical) | HIGH (no official zip = no way back; A/B only on QRFS) | Medium — offline pipeline VERIFIED | GR86 base pkg missing |
| 5 | iAP2 responder → EAP/FileTransfer + fuzz | Medium | High (weeks) | Responder built; code sink does not exist |
| 6 | KEY_REVOKE/hashlist for loose LRFS files | — | — | **DISCARDED** (no loose-file target) |

## 4. Why iAP2 does not install (summary — detail in the session #7 doc)

Verified triple convergence: **broker without writing** (FileTransfer only transfers typed blobs,
the Media Library persists a DB but does not install) + **updater without iAP2 hook** (strongly contradicted)
+ **strict EAP protocol whitelist** (0x7F test: `Invalid iAP2ExternalAccesoryProtocolIdentifier`).
The EAP apps (NaviCon/Aha) are passive. The best-supported hypothesis of the RankTec mechanism is **(f):
composite** (iPod for activation + MSC that the updater detects), confirmed in session #7.

## 5. Toolchain to build AIR apps (VERIFIED — hello world compiled and run in the VM)

- **State of the art 2026**: AIR passed from Adobe → Harman (2019) → **Wipro** (commercial SDK with fee). The
  **free, official and verified** route is the **Adobe AIR 32 archive** (`airdownload.adobe.com`
  still serves it): `AIRSDK_Compiler.zip` (mxmlc/amxmlc/compc + XSD, Unix scripts) + JDK ≥11.
- **Exact compilation target**: AIR 3.8 ↔ Flash Player 11.8 ↔ **SWF v21** →
  `amxmlc -swf-version=21` produces SWF v21 format-identical to the HU's in <1 s. The app.xml namespace
  stays at 3.8. **No certificates needed** (this runtime accepts unsigned ANE/SWF).
- **Editing the menu**: **FFDec 26.6.0** decompiles the real SWFs and exports a re-compilable VS Code
  project; the safe route is surgical script patching (`-importScript`) reusing the already-compiled buttons
  (MySubaru hidden, CarLife/WeLink/RoadAstc icons already in the atlases).
- **Free alternatives** (Apache Flex 4.16.1, Royale, Haxe/OpenFL) exist and compile SWF v21, but
  change the stack; they are not needed.
- **Faithful test without HU**: `/dev/kvm` exists in the VM → QEMU-KVM lab with the real CP1.5 Linux guest
  (conf from the sparkcyf/subaru-denso-tools repo + bzImage recoverable from the trial pkg) running the
  authentic AIRPlayer 3.8.
- **Where it fits**: the toolchain solves the «factory» half; the «installation» half is still the
  LRFS rebuild via the updater (offline pipeline operational; bottleneck = GR86 base package, extraction
  route defined in the session #7 doc: Plan A key / Plan B UART).

## 6. Previous data correction

The previous report said «112 VIEW_MODE_*.swf apps». **Real count [V]**: `/usr/etc/hmi_contents/`
has 117 entries = 56 SWF + 56 XML + Director20FHI + 3 dirs (resource/, design/, extdir/). The
«112 apps» were 56 SWF + 56 XML counted as entries.
