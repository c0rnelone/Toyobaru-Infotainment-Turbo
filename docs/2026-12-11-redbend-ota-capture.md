# Live OTA capture: the radio talks to RedBend

December 11, 2026

First real OTA capture from our radio (see the version log in
`2026-12-10-custom-firmware-research-status.md`). Setup: Pi 4 as an isolated AP
with a DNS sink (`tools/ota-capture`, service `ota-ap`), radio connected to it.
Photos and pcap are NOT uploaded to git (they carry MAC and unit identifiers).

## Verified with the capture

- **OTA backend**: `prod2nd2018.m45asterope.redbend.com`. The domain still exists:
  it is served behind Cloudflare (172.64.145.194 / 104.18.42.62) with a valid certificate
  `CN=*.m45asterope.redbend.com` (Starfield). The root answers **404**.
- **The radio resolves the name and goes straight to 443** (4 TCP retries if there is
  no response). In DHCP it identifies itself with hostname `TOYOTA`; its MAC is in the
  `00:C0:59` range (OUI **DENSO**, another confirmation of the manufacturer).
- **Old TLS stack** (consistent with 2018): max TLS 1.2 (no 1.3), OpenSSL 1.0.x-style
  suites with fallback SCSV, sends **SNI in the clear**.
- **It validates the server certificate**: it accepts our full handshake with a
  self-signed one up to Finished, and aborts right after with an encrypted
  alert (application-level check). It is not a client that swallows any certificate.
- **The radio reaches the real backend from Europe and the full exchange works**: with the
  AP in Internet mode (European IP), TLS handshake with the real certificate OK and an
  exchange of ~10 kB sent (probable device manifest) and ~3.2 kB
  received. The screen then showed «No hay ninguna actualizacion de software nueva
  disponible» (No new software update available). IMPORTANT CORRECTION: the previous
  «error en la descarga» (download error) message was the
  generic network/TLS failure against our sink, NOT evidence of a pending update.
  The OTA channel is alive at the protocol level in the EU; the backend answers «nothing for you».
- Forum context (gr-zoo, not verified by us): **EU/UK users receive
  "no update available"** — the RedBend backend answers 404 to their checks,
  while in the USA the units did receive the OTAs. The service could be
  dead or only active for North America.

## Official packages (Phase 1)

- Bulletin T-SB-0110-24 Rev1 (NHTSA MC-11012728 / MC-11028710) documents the
  v11→v14 chain and the files: `rb_update_2022_GR86_HU_A_11.zip` … `rb_update_2025_GR86_HU_A_14.zip`
  (zip with 3 files; NTFS USB → update menu).
- The bulletin link points to the dealer portal:
  `https://t3.tms.toyota.com/t3Portal/calibration/rb_update_2025_GR86_HU_A_14` —
  requires T3 login (USA) and **is not reachable from a European IP** (timeout from
  residential and from datacenter; not tested from a US IP).
- The public website `toyota.com/firmware-updates/download` (SDP platform of
  telematicsct.com) also does not answer from Europe — and it seems to cover the
  T-MAX units, not the Denso one from the GR86.

## Test with a US IP (12-11-2026, second session)

Setup: NordVPN OpenVPN on the Pi (server `us14278`, exit `186.247.175.206`, AS147049
PacketHub — hosted in Brazil, egress USA), AP `toyota-ota` with Internet and NAT towards the
`tun0` tunnel, real DNS. Capture `ota-usa-084617-wlan0.pcap` (on the Pi; not in git).

- **First time the radio completes a TLS exchange against the real backend**: full
  handshake, application exchange (~1.9 kB sent by the HU, ~2.4 kB received —
  the rest of the 9.7 kB TCP was the certificate), and orderly close with the server's
  close_notify.
- **The on-screen result changed compared to the EU**: in the EU (European IP, same
  setup) the screen said «No new update available»; from a US IP, with
  the same radio and the same AP, the result was **«Error en la descarga»** (download error). The
  backend response **differs according to the origin geolocation**.
- **Anomalous origin latency**: the backend response arrived **20.0 s** after
  the request; a `GET /` of our own from the same exit took 20.16 s and returned
  an nginx 404 (typical of a dead origin behind Cloudflare). Possibly the
  download/signature step fails due to a client time limit or because the backend only
  answers half-way.
- Consequence: the hypothesis «US IP reactivates the OTA» is **neither confirmed nor
  refuted** — the US IP changes the response, but the backend shows signs of being
  half dead. Next steps: repeat the test (see if it is stable), try with
  a Nord server physically hosted in the USA (fewer hops), and keep with the
  T3 route for the zip.

## Note on Nord credentials (for future geo-tests)

- The username/password pair returned by `api.nordvpn.com/v1/users/services/credentials`
  was **rejected** by server `us10446` (`AUTH_FAILED, Authentication Rejected`)
  but **accepted** by `us14278` — Nord's legacy backend validates unevenly
  depending on the server. On AUTH_FAILED, try another server before touching
  credentials.
- The `.ovpn` from the dashboard («Manual setup instructions», `_2.6` variant) works as-is
  with those credentials on OpenVPN 2.6 from Debian Trixie.
- Nord «usNNNN» servers can be hosted in any country (PacketHub
  Brazil in this case); filter by `locations[].country.code == "US"` if you want
  real low latency.

## Pending to test (next capture session)

0. **Without client certificate**: tested with server `-Verify 2` — the radio answers
   «peer did not return a certificate» in the 4 attempts. There is no mutual TLS authentication:
   any RedBend API authentication (if it exists) goes at the application level.
1. ~~Client certificate~~ ✅ done (see point 0).
2. **Hostname check**: with a valid chain (LE) but CN of another domain,
   distinguish whether it validates only the chain or also the hostname.
3. **Sink OFF + real Internet** from the AP: see what the RedBend backend really
   answers to a European user's radio ("no update available" vs download).
4. Get the zip via T3 with dealer access in the USA (or a forum mirror) —
   it is still the bottleneck for Phase 1.
