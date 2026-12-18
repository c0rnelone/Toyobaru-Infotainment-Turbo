# Vocabulario `data_id` del canal MET (cluster) — RE completo (2026-12-18)

| Unit | Cluster instrument (MeterCore, QNX x86-64) — corpus binary `MeterCore_g86.bin` (189736 B) |
| Firmware | GR86 v14 corpus |
| Region | EU |
| Date | 2026-12-18 |
| Sources | `MeterCore_g86.bin` (Ghidra 11.3.2 headless RE: decompile + table dump) |
| Method | Function decompile, dispatch-table field dump (`0x327760`), string xrefs |

Cierra el GAP del roadmap («map the data_id 0–15 vocabulary»): el mapeo real cubre
**110 entradas de dispatch (ids 5–117)** más 4 ids tratados fuera de la tabla (1–4),
extraído de `MeterCore_g86.bin` (ELF x86-64 QNX, 189 736 B) con Ghidra headless 11.3.2.

## Mecánica del dispatch [V]

- **Tabla de dispatch @ `0x327760`**: entradas de 16 B `{ int data_id; pad; void* handler }`,
  **110 entradas** (ids 5–117), terminadas por un sentinel con `data_id == 0x7a`.
- El lookup de nombres vive en `FUN_00111096` (cadena if/else `data_id → "SEND_*"`,
  ~100 xrefs a strings) — los nombres son sólo para logging; el dispatch real es la tabla.
- El almacén de datos es `pdmctrl_get_data/set_data` (`FUN_00113082`/`FUN_001131ba`):
  un registro global single-slot con mutex (`_DAT_00327ea0` = id esperado,
  `memcpy(dst, PTR_00327eb8, size_00327eb0)`); error `pdmdata_id=%d is not found!`
  si el id no coincide.

## Cadena de recepción [V]

`/dev/MeterCom` (strings xref) → read loop → dispatch por `data_id` → handler
(la tabla de arriba) → `pdmctrl` store → render MIDDraw.

## Tabla completa data_id → mensaje

| data_id | mensaje | frame del handler (proxy de struct) | en tabla de dispatch |
|---|---|---|---|
| 1 | `SEND_CSTM_UNIT` | - | no |
| 2 | `SEND_XMODE_SW` | - | no |
| 3 | `SEND_ISS_SW` | - | no |
| 4 | `SEND_VDC_SW` | - | no |
| 5 | `SEND_ECO_GAUGE_AREA` | 384 | sí |
| 6 | `SEND_TBT_INTERRUPT_DISP_CHANGE` | 384 | sí |
| 7 | `SEND_STATUS_AREA_SETTING` | - | sí |
| 8 | `SEND_MET_LAYOUT_STATE` | - | sí |
| 9 | `SEND_MET_MAP_DISP_STATE` | - | sí |
| 10 | `SEND_SET_LANG` | - | sí |
| 11 | `SEND_DATE_TIME` | - | sí |
| 12 | `SEND_SPEED_LIMIT` | - | sí |
| 13 | `SEND_NAVIGATION_CONDITION` | - | sí |
| 14 | `SEND_ROAD_INFO_UPDATE` | - | sí |
| 15 | `SEND_DISTANCE_TO_GUIDANCE_POINT` | - | sí |
| 16 | `SEND_NEXT_GUIDANCE_INFO_UPDATE` | - | sí |
| 17 | `SEND_ROUTE_GUIDANCE_INTERRUPT_MODE` | - | sí |
| 18 | `SEND_CURRENT_VEHICLE_POSITION` | 336 | sí |
| 19 | `SEND_AA_NAVIGATION_STATUS` | - | sí |
| 20 | `SEND_AA_NAVIGATION_INFO_UPDATA` | - | sí |
| 21 | `SEND_AA_DISTANCE_INFO` | - | sí |
| 22 | `SEND_CP_NAVIGATION_INFO_UPDATA` | - | sí |
| 23 | `SEND_CP_DISTANCE_INFO` | - | sí |
| 24 | `SEND_DRUFLAINFO` | - | sí |
| 25 | `SEND_DRUFLAWARNINFO` | - | sí |
| 26 | `SEND_DRUFDOZEINFO` | - | sí |
| 27 | `SEND_DRUFDROWSINFO` | - | sí |
| 28 | `SEND_DRUFRESTINFO` | - | sí |
| 29 | `SEND_DRUFREFREINFO` | - | sí |
| 30 | `SEND_MODEMEDIATOR_MODE` | 384 | sí |
| 31 | `SEND_BTAUDIO_TRACK_INFO` | 416 | sí |
| 32 | `SEND_BTAUDIO_CONNECT_INFO` | - | sí |
| 33 | `SEND_BTAUDIO_SUPPORT_INFO` | - | sí |
| 34 | `SEND_BTAUDIO_STREAMING_STATE` | - | sí |
| 35 | `SEND_BTAUDIO_PLAY_STATE` | - | sí |
| 36 | `SEND_IPOD_FILE_INFO` | 416 | sí |
| 37 | `SEND_IPOD_CONNECT_INFO` | 288 | sí |
| 38 | `SEND_IPOD_ERROR_STATE` | - | sí |
| 39 | `SEND_IPOD_DEVICE_INFO` | - | sí |
| 40 | `SEND_IPOD_PLAY_STATE` | - | sí |
| 41 | `(sin nombre en lookup)` | - | sí |
| 42 | `(sin nombre en lookup)` | - | sí |
| 43 | `(sin nombre en lookup)` | 304 | sí |
| 44 | `(sin nombre en lookup)` | 304 | sí |
| 45 | `(sin nombre en lookup)` | 304 | sí |
| 46 | `SEND_AM_FREQUENCY` | - | sí |
| 47 | `SEND_USRADIO_SONG_TITLE` | - | sí |
| 48 | `SEND_AM_INFO` | - | sí |
| 49 | `SEND_FM_FREQUENCY` | - | sí |
| 50 | `SEND_FM_INFO` | - | sí |
| 51 | `SEND_STATION_NAME` | - | sí |
| 52 | `SEND_HD_SETTING_STATUS` | - | sí |
| 53 | `SEND_TRAFFIC_INFO_FREQUENCY` | - | sí |
| 54 | `SEND_AUDIO_FILE_INFO` | 704 | sí |
| 55 | `SEND_VIDEO_FILE_INFO` | 704 | sí |
| 56 | `SEND_PLAYING_SELECTIONS` | - | sí |
| 57 | `SEND_USB_CONNECT_INFO` | 288 | sí |
| 58 | `SEND_USB_DEVICE_STATUS` | - | sí |
| 59 | `SEND_USB_LOADING_INFO` | - | sí |
| 60 | `SEND_SDARS_CHANNEL_NAME` | - | sí |
| 61 | `SEND_SDARS_SONG_TITLE` | - | sí |
| 62 | `SEND_SDARS_INFO` | - | sí |
| 63 | `SEND_SDARS_CHANNEL_INFO` | - | sí |
| 64 | `SEND_SDARS_NOTIFY_ADV_MESSAGE` | - | sí |
| 65 | `SEND_SDARS_IDCODE` | - | sí |
| 66 | `SEND_TELEPHONESERVICE_CALL_STATUS` | - | sí |
| 67 | `SEND_TELEPHONESERVICE_CALL_INFO` | 432 | sí |
| 68 | `SEND_TELEPHONESERVICE_PHONEBOOK_BY` | - | sí |
| 69 | `SEND_STARLINK_AUDIO_META_INFO` | 416 | sí |
| 70 | `SEND_ANDROIDAUTO_AUDIO_META_STATE` | - | sí |
| 71 | `SEND_ANDROIDAUTO_AUDIO_META_INFO` | 288 | sí |
| 72 | `SEND_CARPLAY_AUDIO_META_STATE` | - | sí |
| 73 | `SEND_CARPLAY_AUDIO_META_INFO` | 416 | sí |
| 74 | `SEND_CARPLAY_CALL_STATE` | - | sí |
| 75 | `SEND_CARPLAY_CALL_INFO` | 432 | sí |
| 76 | `(sin nombre en lookup)` | - | sí |
| 77 | `SEND_VR_DISPLAY` | - | sí |
| 78 | `SEND_VR_CHANGE_ICON` | - | sí |
| 79 | `SEND_DECK_TRACK_INFO` | 416 | sí |
| 80 | `SEND_DECK_FILE_INFO` | 560 | sí |
| 81 | `SEND_DECK_CONNECT_INFO` | - | sí |
| 82 | `SEND_DECK_ERROR_STATE` | - | sí |
| 83 | `SEND_DECK_DISC_STATE` | - | sí |
| 84 | `SEND_DECK_FILE_LIST_INFO` | - | sí |
| 85 | `SEND_DECK_TITLE_INFO` | - | sí |
| 86 | `SEND_DECK_CHAPTER_INFO` | - | sí |
| 87 | `SEND_VOLUME_DISPLAY` | - | sí |
| 88 | `SEND_DMS_INFO_USER_CTRL_STATUS` | - | sí |
| 89 | `SEND_DMS_INFO_CURRENT_USER` | - | sí |
| 91 | `SEND_DMS_INFO_OPR_KIND` | - | sí |
| 92 | `SEND_DMS_INFO_USER_LIST` | - | sí |
| 93 | `SEND_DMS_INFO_STATUS_UPDATE` | - | sí |
| 94 | `SEND_DSP_INFO_DMS` | - | sí |
| 95 | `SEND_DSP_INFO_DMS_RECOG_SET` | - | sí |
| 96 | `SEND_GOODBYE_FNC_STATUS` | - | sí |
| 97 | `SEND_AUX_CONNECT_INFO` | - | sí |
| 98 | `SEND_NOTIFY_APL_START_INIT` | - | sí |
| 99 | `(sin nombre en lookup)` | - | sí |
| 100 | `(sin nombre en lookup)` | - | sí |
| 101 | `SEND_DAB_DABFREQUENCY` | - | sí |
| 102 | `SEND_DAB_SERVICENAME` | - | sí |
| 103 | `SEND_DAB_SERVICECOMPONENTNAME` | - | sí |
| 104 | `SEND_DAB_DABINFO` | - | sí |
| 105 | `SEND_DTV_DTVINFO` | - | sí |
| 106 | `SEND_DTV_PROGRAM_INFO` | 544 | sí |
| 107 | `SEND_DTV_CHANNEL_NUMBER` | - | sí |
| 109 | `SEND_CARLIFE_STATUS` | - | sí |
| 110 | `SEND_CARLIFE_MEDIA_DATA` | 288 | sí |
| 111 | `SEND_WELINK_STATUS` | - | sí |
| 112 | `SEND_WELINK_MEDIA_DATA` | 288 | sí |
| 114 | `SEND_BANKINFO_STATUS` | - | sí |
| 115 | `(sin nombre en lookup)` | - | sí |
| 116 | `(sin nombre en lookup)` | - | sí |
| 117 | `SEND_DAB_BANKINFO` | - | sí |

## Notas

- **frame del handler** = `sub rsp, N` del handler (proxy del tamaño de estructura que
  procesa; [I] — no verificado contra el wire format real).
- Los ids **5–10** (ECO gauge area, TBT interrupt, status area, MET layout state,
  MET map disp state, set lang) son los ya conocidos del engine app
  (`SetMetLayoutState`, `ECO_GAUGE_AREA_DISP_INFO`) — aquí queda su índice exacto.
- Ids **41–45, 76, 99–100, 115–116** existen en la tabla pero sin nombre en la cadena
  de logging (16 handlers anónimos) [GAP: identificar por decompile individual].
- Coincidencias con la traza DLT real: `SEND_SPEED_LIMIT` (×131) = id 12 ✓,
  `SEND_MET_LAYOUT_STATE` ✓, `SEND_ECO_GAUGE_AREA_DISP_INFO` ✓.
- Implicación para features custom (F): cualquier elemento nuevo del clúster se
  alimenta por estos ids con su struct correspondiente (ruta «feed structures» del
  roadmap), o parcheando MIDDraw (pesada).

## Método

Ghidra headless 11.3.2 (Jython), auto-análisis + decompile: `FUN_00111096`
(cadena de nombres), tabla @0x327760 (110 handlers), `pdmctrl_get_data/set_data`
(FUN_00113082/FUN_001131ba). Volcados: `FUN_00111096` completo, tabla por campos
(`getInt`/`getLong`/`getByte` — el `getBytes(addr,len)` de Jython no coercea).
