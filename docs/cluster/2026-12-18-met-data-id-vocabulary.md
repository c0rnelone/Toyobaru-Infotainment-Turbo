# Cluster MET channel — complete `data_id` vocabulary RE (2026-12-18)

| Unit | Cluster instrument (MeterCore, QNX x86-64) — corpus binary `MeterCore_g86.bin` (189,736 B) |
| Firmware | GR86 v14 corpus |
| Corpus region | US v14. EU unit observations are listed separately. |
| Date | 2026-12-18 |
| Sources | `MeterCore_g86.bin` (Ghidra 11.3.2 headless RE: decompile + table dump) |
| Method | Function decompile, dispatch-table field dump (`0x327760`), string xrefs |

Closes the GAP («map the data_id 0–15 vocabulary»): the real mapping covers
**110 dispatch entries (ids 5–117)** plus 4 ids handled outside the table (1–4),
extracted from `MeterCore_g86.bin` (ELF x86-64 QNX, 189,736 B) with Ghidra headless 11.3.2.

## Dispatch mechanics [V]

- **Dispatch table @ `0x327760`**: 16 B entries `{ int data_id; pad; void* handler }`,
  **110 entries** (ids 5–117), terminated by a sentinel with `data_id == 0x7a`.
- The name lookup lives in `FUN_00111096` (if/else chain `data_id → "SEND_*"`,
  ~100 xrefs to strings) — the names are for logging only; the real dispatch is the table.
- The data store is `pdmctrl_get_data/set_data` (`FUN_00113082`/`FUN_001131ba`):
  a global single-slot record with mutex (`_DAT_00327ea0` = expected id,
  `memcpy(dst, PTR_00327eb8, size_00327eb0)`); error `pdmdata_id=%d is not found!`
  when the id does not match.

## Receive chain [V]

`/dev/MeterCom` (string xref) → read loop → dispatch by `data_id` → handler
(the table above) → `pdmctrl` store → MIDDraw render.

## Full data_id → message table

| data_id | message | handler stack reservation (bytes) | in dispatch table |
|---|---|---|---|
| 1 | `SEND_CSTM_UNIT` | - | no |
| 2 | `SEND_XMODE_SW` | - | no |
| 3 | `SEND_ISS_SW` | - | no |
| 4 | `SEND_VDC_SW` | - | no |
| 5 | `SEND_ECO_GAUGE_AREA` | 384 | yes |
| 6 | `SEND_TBT_INTERRUPT_DISP_CHANGE` | 384 | yes |
| 7 | `SEND_STATUS_AREA_SETTING` | - | yes |
| 8 | `SEND_MET_LAYOUT_STATE` | - | yes |
| 9 | `SEND_MET_MAP_DISP_STATE` | - | yes |
| 10 | `SEND_SET_LANG` | - | yes |
| 11 | `SEND_DATE_TIME` | - | yes |
| 12 | `SEND_SPEED_LIMIT` | - | yes |
| 13 | `SEND_NAVIGATION_CONDITION` | - | yes |
| 14 | `SEND_ROAD_INFO_UPDATE` | - | yes |
| 15 | `SEND_DISTANCE_TO_GUIDANCE_POINT` | - | yes |
| 16 | `SEND_NEXT_GUIDANCE_INFO_UPDATE` | - | yes |
| 17 | `SEND_ROUTE_GUIDANCE_INTERRUPT_MODE` | - | yes |
| 18 | `SEND_CURRENT_VEHICLE_POSITION` | 336 | yes |
| 19 | `SEND_AA_NAVIGATION_STATUS` | - | yes |
| 20 | `SEND_AA_NAVIGATION_INFO_UPDATA` | - | yes |
| 21 | `SEND_AA_DISTANCE_INFO` | - | yes |
| 22 | `SEND_CP_NAVIGATION_INFO_UPDATA` | - | yes |
| 23 | `SEND_CP_DISTANCE_INFO` | - | yes |
| 24 | `SEND_DRUFLAINFO` | - | yes |
| 25 | `SEND_DRUFLAWARNINFO` | - | yes |
| 26 | `SEND_DRUFDOZEINFO` | - | yes |
| 27 | `SEND_DRUFDROWSINFO` | - | yes |
| 28 | `SEND_DRUFRESTINFO` | - | yes |
| 29 | `SEND_DRUFREFREINFO` | - | yes |
| 30 | `SEND_MODEMEDIATOR_MODE` | 384 | yes |
| 31 | `SEND_BTAUDIO_TRACK_INFO` | 416 | yes |
| 32 | `SEND_BTAUDIO_CONNECT_INFO` | - | yes |
| 33 | `SEND_BTAUDIO_SUPPORT_INFO` | - | yes |
| 34 | `SEND_BTAUDIO_STREAMING_STATE` | - | yes |
| 35 | `SEND_BTAUDIO_PLAY_STATE` | - | yes |
| 36 | `SEND_IPOD_FILE_INFO` | 416 | yes |
| 37 | `SEND_IPOD_CONNECT_INFO` | 288 | yes |
| 38 | `SEND_IPOD_ERROR_STATE` | - | yes |
| 39 | `SEND_IPOD_DEVICE_INFO` | - | yes |
| 40 | `SEND_IPOD_PLAY_STATE` | - | yes |
| 41 | `REPLY_ROUTE_GUIDANCE_STATE` | - | yes |
| 42 | `REPLY_GET_CURRENT_ROAD_INFO` | - | yes |
| 43 | `REPLY_GET_NEXT_GUIDANCE_INFO` | 304 | yes |
| 44 | `REPLY_GET_AA_NEXT_GUIDANCE_INFO` | 304 | yes |
| 45 | `REPLY_GET_CP_NEXT_GUIDANCE_INFO` | 304 | yes |
| 46 | `SEND_AM_FREQUENCY` | - | yes |
| 47 | `SEND_USRADIO_SONG_TITLE` | - | yes |
| 48 | `SEND_AM_INFO` | - | yes |
| 49 | `SEND_FM_FREQUENCY` | - | yes |
| 50 | `SEND_FM_INFO` | - | yes |
| 51 | `SEND_STATION_NAME` | - | yes |
| 52 | `SEND_HD_SETTING_STATUS` | - | yes |
| 53 | `SEND_TRAFFIC_INFO_FREQUENCY` | - | yes |
| 54 | `SEND_AUDIO_FILE_INFO` | 704 | yes |
| 55 | `SEND_VIDEO_FILE_INFO` | 704 | yes |
| 56 | `SEND_PLAYING_SELECTIONS` | - | yes |
| 57 | `SEND_USB_CONNECT_INFO` | 288 | yes |
| 58 | `SEND_USB_DEVICE_STATUS` | - | yes |
| 59 | `SEND_USB_LOADING_INFO` | - | yes |
| 60 | `SEND_SDARS_CHANNEL_NAME` | - | yes |
| 61 | `SEND_SDARS_SONG_TITLE` | - | yes |
| 62 | `SEND_SDARS_INFO` | - | yes |
| 63 | `SEND_SDARS_CHANNEL_INFO` | - | yes |
| 64 | `SEND_SDARS_NOTIFY_ADV_MESSAGE` | - | yes |
| 65 | `SEND_SDARS_IDCODE` | - | yes |
| 66 | `SEND_TELEPHONESERVICE_CALL_STATUS` | - | yes |
| 67 | `SEND_TELEPHONESERVICE_CALL_INFO` | 432 | yes |
| 68 | `SEND_TELEPHONESERVICE_PHONEBOOK_BY` | - | yes |
| 69 | `SEND_STARLINK_AUDIO_META_INFO` | 416 | yes |
| 70 | `SEND_ANDROIDAUTO_AUDIO_META_STATE` | - | yes |
| 71 | `SEND_ANDROIDAUTO_AUDIO_META_INFO` | 288 | yes |
| 72 | `SEND_CARPLAY_AUDIO_META_STATE` | - | yes |
| 73 | `SEND_CARPLAY_AUDIO_META_INFO` | 416 | yes |
| 74 | `SEND_CARPLAY_CALL_STATE` | - | yes |
| 75 | `SEND_CARPLAY_CALL_INFO` | 432 | yes |
| 76 | `SOCKET_SEND_NAVI_IMAGE_UPDATE` | - | yes |
| 77 | `SEND_VR_DISPLAY` | - | yes |
| 78 | `SEND_VR_CHANGE_ICON` | - | yes |
| 79 | `SEND_DECK_TRACK_INFO` | 416 | yes |
| 80 | `SEND_DECK_FILE_INFO` | 560 | yes |
| 81 | `SEND_DECK_CONNECT_INFO` | - | yes |
| 82 | `SEND_DECK_ERROR_STATE` | - | yes |
| 83 | `SEND_DECK_DISC_STATE` | - | yes |
| 84 | `SEND_DECK_FILE_LIST_INFO` | - | yes |
| 85 | `SEND_DECK_TITLE_INFO` | - | yes |
| 86 | `SEND_DECK_CHAPTER_INFO` | - | yes |
| 87 | `SEND_VOLUME_DISPLAY` | - | yes |
| 88 | `SEND_DMS_INFO_USER_CTRL_STATUS` | - | yes |
| 89 | `SEND_DMS_INFO_CURRENT_USER` | - | yes |
| 91 | `SEND_DMS_INFO_OPR_KIND` | - | yes |
| 92 | `SEND_DMS_INFO_USER_LIST` | - | yes |
| 93 | `SEND_DMS_INFO_STATUS_UPDATE` | - | yes |
| 94 | `SEND_DSP_INFO_DMS` | - | yes |
| 95 | `SEND_DSP_INFO_DMS_RECOG_SET` | - | yes |
| 96 | `SEND_GOODBYE_FNC_STATUS` | - | yes |
| 97 | `SEND_AUX_CONNECT_INFO` | - | yes |
| 98 | `SEND_NOTIFY_APL_START_INIT` | - | yes |
| 99 | `SEND_CONNECTION_SERVICE_INFO` | - | yes |
| 100 | `SEND_LAYER_CONFIGURATION` | - | yes |
| 101 | `SEND_DAB_DABFREQUENCY` | - | yes |
| 102 | `SEND_DAB_SERVICENAME` | - | yes |
| 103 | `SEND_DAB_SERVICECOMPONENTNAME` | - | yes |
| 104 | `SEND_DAB_DABINFO` | - | yes |
| 105 | `SEND_DTV_DTVINFO` | - | yes |
| 106 | `SEND_DTV_PROGRAM_INFO` | 544 | yes |
| 107 | `SEND_DTV_CHANNEL_NUMBER` | - | yes |
| 109 | `SEND_CARLIFE_STATUS` | - | yes |
| 110 | `SEND_CARLIFE_MEDIA_DATA` | 288 | yes |
| 111 | `SEND_WELINK_STATUS` | - | yes |
| 112 | `SEND_WELINK_MEDIA_DATA` | 288 | yes |
| 114 | `SEND_BANKINFO_STATUS` | - | yes |
| 115 | `(no name in lookup)` | - | yes |
| 116 | `(no name in lookup)` | - | yes |
| 117 | `SEND_DAB_BANKINFO` | - | yes |

## Notes

- **Handler frame** is compiler stack allocation. Wire structure sizes remain unverified.
- Ids **5–10** (ECO gauge area, TBT interrupt, status area, MET layout state,
  MET map disp state, set lang) are the engine-app ones already known
  (`SetMetLayoutState`, `ECO_GAUGE_AREA_DISP_INFO`) — here they get their exact indices.
- Ids **41–45, 76, 99–100, 115–116** were initially flagged as 10 anonymous handlers because the
  original name search only matched `SEND_*`-prefixed strings. A 2026-12-24 re-pass against the
  full log chain (`REPLY_*`/`SOCKET_*`/`SEND_CONNECTION_SERVICE_INFO`/`SEND_LAYER_CONFIGURATION`
  prefixes) named 8 of the 10 (table updated above). Only **115–116** remain genuinely anonymous —
  no name anywhere in MeterCore; their semantic identity stays [GAP]. Full handler decompile +
  the renaming evidence: [MeterCore PPS writer + handler ids](2026-12-24-metercore-pps-writer-and-handler-ids.md).
- Matches with the real DLT trace: `SEND_SPEED_LIMIT` (×131) = id 12 ✓,
  `SEND_MET_LAYOUT_STATE` ✓, `SEND_ECO_GAUGE_AREA_DISP_INFO` ✓.
- Implication for custom features (F): any new cluster element is fed through these ids
  with its corresponding struct (the «feed structures» route), or by patching
  MIDDraw (heavy).

## Method

Ghidra headless 11.3.2 (Jython), auto-analysis + decompile: `FUN_00111096`
(name chain), table @0x327760 (110 handlers), `pdmctrl_get_data/set_data`
(FUN_00113082/FUN_001131ba). Dumped: complete `FUN_00111096`, table by fields
(`getInt`/`getLong`/`getByte` — Jython's `getBytes(addr,len)` does not coerce).
