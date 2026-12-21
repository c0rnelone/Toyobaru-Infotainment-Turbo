# Wireless Android Auto on Supra iDrive 6 and lessons for Denso CP1

Static review, 2026-12-16. The reference vehicle here is a European GR86 with
`TG7CMM130-680`. The external implementation targets the Toyota GR Supra J29
and BMW vehicles with NBT Evo ID6. All upstream paths below refer to
[Sq00ky/NBT-AAD at e9da216](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/tree/e9da2164dae20ac0306600ee33f622084f96ceaf).
The [implementation notes](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/blob/e9da216/milestone-7/readme.md)
distinguish car-tested configurations from experimental features. We did not
build the software, inspect firmware packages or test either vehicle.

## Where the platforms differ

NBT-AAD runs a resident receiver on ARMv7 little-endian QNX. Its iDrive app
provides a menu entry and settings. This separation lets the user leave the
projection view without necessarily tearing down the phone connection.

On Denso, the [AIR interface](../apps/2026-12-13-app-development-and-installation.md)
runs on x86-64. The [architecture study](https://github.com/c0rnelone/Toyobaru-Infotainment-Turbo/blob/42cff73/docs/2026-12-16-mapa-arquitectura-hu-gr86.md)
places the interface and vehicle services on the QNX host and the projection
receiver in a Linux guest, with Hydra and service_bus bridging the two. The
study combines observations from different releases. Confirm both sides on
one build before relying on those boundaries. Recompiling for Intel would
still leave the BMW display, audio and vehicle services unresolved.

The [Wi-Fi correction in 5f96e6d](https://github.com/c0rnelone/Toyobaru-Infotainment-Turbo/blob/5f96e6d/docs/2026-12-16-aa-inalambrico-cp15-subaru.md)
supersedes the earlier identical-chip claim. It reports CSR symbols and an
SDIO driver in the GR86 startup path, while the related Subaru CP1.5 study
points to mwifiex. A shared configuration file cannot identify the active
radio. Hardware identity and sustained access-point operation with Bluetooth
still need independent confirmation.

## From pairing to a visible frame

Paths in this section are relative to [milestone-7/src](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/tree/e9da216/milestone-7/src).

1. **Discovery.** `bluetooth_manager.cpp` and `dsi_client.cpp` register a
   Bluetooth serial service through BMW middleware. `wireless_setup.cpp`
   handles initial negotiation. Other BMW services share the serial devices.
   The receiver distinguishes unrelated traffic and backs off on silent
   links. Short reads can discard the rest of a device message.
2. **Wi-Fi.** The phone joins the vehicle access point and connects to TCP
   port 5277. The access point may restart while the head unit stays awake
   during a short stop. Tracking network availability independently of the
   receiver process lets a stale connection expire.
3. **Session.** `tcp_server.cpp` accepts the connection. The head unit then
   acts as the TLS client. `aa_session.cpp`, `aa_cryptor.cpp` and
   `sdr_builder.cpp` handle session state, protected traffic and service
   discovery. `session_owner.hpp` arbitrates between USB and wireless.
4. **Presentation.** `video_manager.cpp` uses QNX Screen and MM-Renderer
   with hardware H.264 decoding. One upstream configuration reserves the
   bottom 240 rows of a 1280 × 720 canvas for a 1280 × 480 panel. Decoder
   ownership must be coordinated with CarPlay. Accepted frames alone do
   not prove the user can see the image.

## Audio, controls and focus

The Bluetooth mode selects the factory A2DP source for music and guidance.
An alternative routes projected audio through the car's browser audio path.
Upstream marked the v1.9.42 audio settings change as unverified in a car.
The audio code buffers and resamples PCM samples. Voice input depends on
BMW's Nuance service and the processed CarPlay microphone route.

`touch_probe.cpp` observes UDP touch events. The MOST multimedia network
client and `car/ccs_decoder.hpp` translate rotary controller input. A setup
wizard learns button layouts. The [favourite key overlays](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/blob/e9da216/milestone-7/FAVOURITE-KEYS.md)
illustrate how OEM controls remain available during projection. The iDrive
app monitors receiver state to restore the screen after an unexpected exit.
For Denso, test coordinate mapping after cropping and verify that leaving
projection cannot deliver a second copy of a button press to the OEM menu.

## Instrument cluster

BMW's KOMBI cluster uses profile-specific services including SOME/IP over
TCP. Temperature data comes from MOST. Factory navigation and other active
display owners take priority over optional content.

The [independent video backend](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/blob/e9da216/milestone-7/src/cluster/video/README.md)
uses channel 2 and display 2 for the cluster while the centre screen retains
channel 6. `bridge.cpp` bounds the queue and acknowledges frames.
`player.cpp` isolates the second decoder in a separate process. Upstream
documents cluster pictures and head-up display rendering separately in
`milestone-7/docs/`. No equivalent arbitrary video input has been demonstrated
for Denso MIDDraw. The ownership and fallback rules can be tested independently.

## Development and verification

The root README mentions Momentics. The milestone build uses a QNX SDP 6.5
development VM with qcc and GCC 4.4.2. The Makefile builds the daemon,
display and controller tools, plugin and iDrive app. The tree also includes
CMakeLists.txt and qnx-armv7le.toolchain.cmake. Build parity was not checked.

Host tests use Linux g++ or WSL. The development VM does not simulate the
complete radio. The following cases can inform independent Denso tests.

| Upstream test | Behaviour to reproduce with simulated inputs |
|---|---|
| test_wpp | Handle fragmented Bluetooth setup messages |
| test_session_owner | Keep one owner when USB arrives during Wi-Fi negotiation |
| test_session_sensors | Exercise sensor events with sockets and a test double |
| test_audio_acks | Bound pending acknowledgements and clear them on disconnect |
| test_session_lifecycle | Repeat connect and disconnect while events are being posted |

A useful combined test is to interrupt Wi-Fi during guidance and terminate
the receiver with frames pending. Check for bounded queues, released audio,
an accessible factory menu and no stale events after reconnection.

## Compatibility, installation and recovery

[requirements.md](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/blob/e9da216/requirements.md)
records combinations of car and navigation build, including NBTevo_R19144I
and NBTevo_Y24073J on a 2017 F20. Record the receiver and plugin versions,
panel, controller, antenna and result per feature alongside the OEM build.
A working screen does not establish microphone or cluster compatibility.

[install.md](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/blob/e9da216/install.md),
`updating.md` and `milestone-7/update.md` cover deployment and upgrades.
The G30 example stages replacements and preserves the daemon, player,
plugin and environment for restoration. Uninstalling added files, restoring
an earlier version and recovering a unit that cannot boot are distinct
operations. Automatic recovery after power loss was not established.

[tools/nbtpkg](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/blob/e9da216/tools/nbtpkg/README.md)
packages prebuilt release files. [NBTApps](https://github.com/tom-pryor/nbtapps)
separates the Android client, vehicle agent and manifest schema.
The [community catalogue](https://github.com/tom-pryor/nbtapps-packages)
reviews source and archives, then publishes a manifest signature. Per-file
SHA-256 hashes tie downloads to the reviewed contents. This review process
is useful independently of the BMW agent.

## Reuse and licensing

The [upstream licence](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/blob/e9da216/LICENSE.md)
is PolyForm Noncommercial 1.0.0 with a required notice. An informal offer
in a forum leaves the scope of any alternative grant unclear. Seek explicit
terms before copying material. This study incorporates no upstream code.

[SpeexDSP](https://github.com/Sq00ky/Supra-iDrive6-Android-Auto/blob/e9da216/milestone-7/third_party/speexdsp/COPYING)
has three-clause BSD terms. The names of libssl.so, libcrypto.so,
libscreen.so and liba2i_client.so under milestone-7/lib do not establish
their versions or redistribution rights. Those binaries, the SDK and other
third-party assets require separate provenance and licence checks.
