# Datos del vehículo en la HU GR86 — factibilidad de una app de revoluciones y marcha

**Fecha:** 2026-12-16 · **Unidad:** GR86 2023, HU Denso CP1, firmware `TG7CMM130-680`, región EU · **Estado:** análisis offline (firmware oficial + trace de logs de la unidad); no se ha flasheado nada.

Convención: **[V]** verificado contra firmware/logs de la unidad · **[I]** inferencia · **[GAP]** sin evidencia.

---

## 1. Pregunta y veredicto

¿Se puede crear una app que lea las revoluciones del motor y la marcha (posición de palanca) desde la radio?

- **Marcha: SÍ.** El dato ya llega a la HU por una ruta verificada en firmware, y la consumen hoy Android Auto y CarPlay.
- **Revoluciones: NO.** No existe en la HU ninguna fuente de RPM en tiempo real por ruta verificada. Lo único parecido (`DspInfo_RevRpm`) es un ítem de **configuración**, no una medición (§4).

## 2. Arquitectura de datos del vehículo [V]

Plataforma: anfitrión QNX (servicios) + invitado Linux (HMI), puente mediante los módulos kernel `hydra_core`/`hydra_proxy` + `service_bus`.

**Lado QNX** (basefs.ifs CP1.5 + rootfs QNX GR86 v11 extraída del pkg oficial):

- `libVehicleInformationServicesvcontainer.so` — señales en tiempo real: `ShiftPosInfo` (+`ValidStatus`), `VehicleSpeedProperty` (s16/u16), `UnitDistance`, `GsHvInfo`, `HandlePos`. **Ninguna señal de RPM de motor.**
- `libVehicleCustomizationsvcontainer.so` / `libVehicleParametersvcontainer.so` — configuración vehículo↔HU (puertas, luces, limpiaparabrisas, ISS, TPMS, CPRMKey…).
- Middleware CAN (`CANMID_UART`, `RMCANMiddle`): la HU abre el CAN del coche (`CANMID open OK`, `[CAN][Ret] DISPLIB_Can_Init canlib_ret=0`, cola de envío CAN, `registerReceiveID_Bitmask` ×59.375). CAN-IDs de TX de la HU: **0x6B1, 0x6BA, 0x6BB** [V, del trace de la unidad].

**Lado invitado Linux** (LRFS GR86 v14 oficial):

- `androidauto_ps`: registra `SENSOR_GEAR` en `SensorSource` → `reportGearData/i4Gear` (entero); también `SENSOR_SPEED`, `SENSOR_PARKING_BRAKE`, `SENSOR_DRIVING_STATUS_DATA`, localización/GPS/giroscopio/noche.
- `carplay_ps`: se suscribe a `VehicleInformation::ShiftPosInfo`; reenvía la velocidad del vehículo a CarPlay como NMEA PASCD (`VehicleSpeedData`), acelerómetro PAACD, giróscopo PAGCD y rumbo GPHDT.
- `system_setting_service`: consume `UnitDistance`.

## 3. Qué se verifica en el trace DLT de la unidad [V]

Del trace offline de la HU (contextos `DN_DISP`, `DN_MET_APP`, `DN_CANMID_AP`; records ECU1, appid formato `STACK2CTX`):

- `_DspInfo_ShiftPos(d=1,c=0/1,f=0)` ×169 — handshake de posición de marcha (lado customization).
- `[SVC][PRO]DspInfo_RevRpm(dsp=70|20,conn=0|1,failure=0,min=20,max=74,confirm=0)` ×169.
- `ECOgaugeAreaDispInfoFunc` ×267 — gauge de consumo (ECO).
- HU↔clúster (MET): `DISPLIB_Met_Send OK` ×1137, `[PII][SEQ]CCU to MET SEND` ×580, `MET to CCU RECV` ×157, `MeterEcuSoftwareVersion` ×134, `MIDDraw` ×181, `SEND_SPEED_LIMIT` ×131.

## 4. `DspInfo_RevRpm` es configuración, no medición [V]

RE de `system_setting` (rootfs QNX GR86 v11, extraída del `MSOC/TG1CMM/ALLUPD-NAVI.pkg` oficial):

- Clase `nativesc::vehicle_customization::VehicleCustomizationService::_DspInfo_RevRpm` con campos `Getdisplay()`, **`Getrev_rpm_min()`, `Getrev_rpm_max()`**, `Getconnect()`, `Getfailure()`, **`Getconfirm()`** (tipo `EN_Confirm`).
- `cus_convert_rcv_data_to_disp_rev_rpm` convierte datos de configuración **recibidos** para display; claves de servicio `VCSVC_dsp_info_rev_rpm` / `VCSVC_set_rev_rpm`; los cambios de property se loguean (`rev_rpm.confirm changed`, `rev_rpm_max changed`…).
- En el trace de la unidad min/max son constantes (20/74) — patrón de ítem de configuración, no de señal viva.

## 5. El clúster (MET) recibe, no envía revoluciones [V]

- `MeterCore` (QNX) es un hub de render HU→MID: ~80 mensajes `SEND_*` (audio/radio/nav/teléfono/AA/CP/ECO gauge/límite de velocidad/monitoraje conductor…). Tiene campos `tachorev_val`, `tt_revredzone_sts`, `odo_val`/`odo_fail`/`odo_lock`, pero en el trace de la unidad **no hay tráfico en vivo de ninguno de ellos**; lo único vehícular que cruza es `SEND_SPEED_LIMIT` (asistente de señales) y el gauge ECO.
- El clúster hace handshake de versión (`MeterEcuSoftwareVersion` ×134) pero solo **recibe** datos de display desde la HU (`devc-metermid` comparte una UART con las apps del MID).

## 6. Matices

- **[GAP] Cambio manual (MT):** no existe sensor físico de posición de marcha (selección mecánica); `ShiftPosInfo` podría llegar solo en AT o ser un valor derivado. Hace falta una sesión en marcha para verificarlo (conducir + export DLT y mirar si los valores cambian con la marcha).
- **[GAP]** El corpus analizado corresponde a una captura sin datos de conducción (cero líneas `speedData=`/`reportGearData`); las rutas se verificaron en firmware, no en tráfico en vivo.
- **[GAP]** Los SWF de `hmi_contents/` (`VIEW_MODE_VEHICLE_INFO`, `VIEW_MODE_MINI_CAR_INFO`, `VIEW_MODE_VEHICLESETTING`) son ZWS con LZMA (property byte 0x5d + dict 2 MB) pero una variante Denso que resiste la descompresión estándar — pendiente, no bloqueante para esta pregunta.

## 7. Rutas para la app

- **App dentro de la HU** (firmware custom): marcha + velocidad + ECO/consumo + freno de parking son viables hoy (suscripción vía hydra bridge/service_bus, igual que hacen AA/CP). Revoluciones: sin fuente.
- **App externa (móvil) leyendo vía la radio:** cerrado — iAP2 sin sink a nivel de app y cero puertos TCP abiertos (verificado previamente en el proyecto).
- **Revoluciones fuera de la radio:** CAN de powertrain (ESP32 + transceptor MCP25625) u OBD-II estándar (PID 0x0C = RPM). La marcha no es un PID OBD estándar.

## 8. Siguientes pasos

1. Mapear los CAN-IDs RX de la HU: decodificar los `registerReceiveID_Bitmask` de `DN_CANMID_AP` (en curso).
2. Sesión en marcha: verificar valores reales de `ShiftPosInfo` (especialmente en MT).
3. Captura CAN física en el conector de la HU: ¿el gateway reenvía RPM del powertrain CAN al segmento de la HU?

## 9. Metodología y fuentes

- ZIPs oficiales GR86 v11–v14 (dominio MSOC): LRFS Linux de GR86 v14 y rootfs QNX de GR86 v11 (`rfs.img` 629.145.600 B, fs qnx6 en offset 0; `basefs.ifs`/`early.ifs` descomprimidos con dumpifs/LZO).
- basefs CP1.5 Subaru (misma familia de plataforma).
- Trace DLT offline de la HU (~1,2 GB, ~5.000 ficheros; export del menú dealer).
- Ningún volcado/binario en git; los logs crudos (que llevan VIN y datos del vehículo) quedan fuera del repo.