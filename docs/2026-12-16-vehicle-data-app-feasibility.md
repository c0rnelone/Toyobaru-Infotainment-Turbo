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

1. ~~Mapear los CAN-IDs RX de la HU~~ **HECHO** (§10 + RE §10.3). Pendientes: mapeo AppID→servicio (config/código del bus del daemon) y captura en vivo con nivel de log adecuado (el daemon loguea `RCV_FRAME` de 9 bytes — tráfico real) para asignar señales concretas (¿qué ID lleva RPM/marcha?).
2. Sesión en marcha: verificar valores reales de `ShiftPosInfo` (especialmente en MT).
3. Captura CAN física en el conector de la HU: ¿el gateway reenvía RPM del powertrain CAN al segmento de la HU?

## 9. Metodología y fuentes

- ZIPs oficiales GR86 v11–v14 (dominio MSOC): LRFS Linux de GR86 v14 y rootfs QNX de GR86 v11 (`rfs.img` 629.145.600 B, fs qnx6 en offset 0; `basefs.ifs`/`early.ifs` descomprimidos con dumpifs/LZO).
- basefs CP1.5 Subaru (misma familia de plataforma).
- Trace DLT offline de la HU (~1,2 GB, ~5.000 ficheros; export del menú dealer).
- Ningún volcado/binario en git; los logs crudos (que llevan VIN y datos del vehículo) quedan fuera del repo.

## 10. Mapa CAN de la HU — decodificado del trace `DN_CANMID_AP` [V]

**Método:** decodificación de los records `registerReceiveID_Bitmask` del middleware CAN (app-id `CAN2AACC`, ECU1): gramática `[u16 len][mensaje]\0` + campos etiquetados `::: AppID` (u32 LE), ` CAN-ID` (u16 LE), ` Mask` (u64 LE). Corpus completo (128 ficheros `DN_CANMID_AP.*`, 177.233 records) → **136 tuplas (AppID, CAN-ID)**, 0 fallos de parseo; cross-check contra la tabla estática de libcanrcv (§10.3). La HU **no loguea frames recibidos** (`RCV_FRAME`/`ACK_FRAME` ausentes del trace; solo hay ACK de transporte `ACK[ID:0x%03x, seq_no]`) — el mapa es de **registros**, no de señales.

**RX — 21 CAN-IDs** (apps 0–17; máscara = bitmask 64 bits, semántica §10.2; formato `máscara → apps`):

- **0x040** `0x40008000` → 5, 9, 11–14.
- **0x048** `0x8000` → 5, 9, 11–14; `0x7000000` → 4, 6–8, 10–12.
- **0x138** `0xffff0000` → 0, 2 (vacía para el resto); `0x0` → 4, 6–8, 10–12.
- **0x139** `0x6000` → 1, 3; `0x1fff8000` → 5, 9, 11–14; `0x0` → 4, 6–8, 10–12.
- **0x228** `0xc000000000000000` → 4–6, 8–10, 12, 13.
- **0x241** `0x3800000000` → 4, 6–8, 10–12.
- **0x321** `0x1000000000000` → 9–11, 13–16; `0x1000007000000` → 13.
- **0x322** `0x1f00000000` → solo app 13.
- **0x323** `0xf00000` → 9–11, 13–16.
- **0x325** `0x4000` → 1, 3; `0xc70fc30000` → 4–6, 8–13.
- **0x328** `0x80000000` → 1, 3, 4, 6–8, 10–12.
- **0x32b** `0x1800000000` → 1, 3; `0x7000000` → 4, 6–8, 10–12.
- **0x345** `0x800000` → 1, 3. **0x34a** `0x30000` → 1, 3.
- **0x390** `0x10ff0001000000` → 1, 3; `0xff00780000` → 4–7, 9–11.
- **0x393** `0x3ff00000000` → 1, 3. **0x39a** `0x6000000` → 1, 3.
- **0x3ac** (el más registrado, 69k records) `0x60000`+`0x120100040000000` → 1, 3; `0x100000000` → 5, 9, 11–14; `0x10000000000000`+`0x20000000000000` → 4, 6–8, 10–12; `0x10000000000000` → 15–17.
- **0x651** `0xc004000000000` → 1, 3. **0x68d** `0x0` → 1, 3. **0x6fc** `0xff1f0000000000` → 1, 3.

**Clusters de app** [I]: apps 1 y 3 son un **par espejo** (mismos 13 IDs/máscaras, contadores intercambiados: app 1 caliente en 0x139/0x325/0x345/0x34a/0x651/0x6fc, app 3 en 0x328/0x32b/0x390/0x393/0x39a/0x68d) — dos instancias de un mismo servicio de "información de vehículo"; el stack CarPlay (`DN_CPAA`) loguea `vehicleinformationservice_user.cc` y `CCarplayCombination.cpp`, consistente con este par. App 0 y 2 solo 0x138 `0xffff0000` (app 2 muy frecuentes: 13k); apps 4, 6–8, 10 grupo "estado" (0x048/0x138/0x139/0x241/0x328/0x32b/0x390/0x3ac, app 6 caliente en 0x390 ×13.8k); apps 5 y 9 hermanas (0x040/0x048/0x139/0x228/0x325/0x390/0x3ac); apps 11, 15–17 núcleo 0x321+0x323+0x3ac; app 12 centrada en 0x228 (×10.8k); app 13 única con 0x322; app 14 centrada en 0x3ac (×5.9k). El mapeo AppID→nombre de servicio queda **[GAP]** — ver §10.4.

**TX — 3 IDs**: 0x6B1, 0x6BA, 0x6BB, con `registerInitialData` (datos iniciales mayoritariamente ceros = estado por defecto; framing exacto [GAP]). Cada registro RX lleva además una constante 0x507 (signado desconocido).

**Transporte** [V]: `CANMID_UART` se comunica por `/dev/uart1` (`UARTMessenger`, `CAN_UART_SendMsgBuilder`, namespace `HCUPF::RMCANMiddle`); librería `libcanrcv.so` (QNX early.ifs) con API `CANLIB_Set_rcv_bit_mask`, `CANLIB_Del_rcv_bit_mask`, `CANLIB_Set_rcv_data`, `CANLIB_Reset_fixed_data`, `CANLIB_Notify_DiagMask` y callbacks `CANLIB_cb_vehicle_parameter_confirm`, `CANLIB_cb_power_status`.

### 10.1 Lo que el mapa NO dice [GAP]

El significado de cada ID (no hay DBC en el firmware ni en el trace); en concreto, **qué ID transporta RPM o marcha** requiere DBC o captura en vivo del bus. La vía de captura física pasa por el conector de la HU (§8.3) o el puerto OBD si el segmento de la HU es el del bus principal.

### 10.2 Semántica de la máscara [I]

Bits fijos por tupla (ID, app) con **granularidad de bit individual** dentro de los 8 bytes de payload de una trama CAN clásica (p. ej. 0x138+app2 = bits 16–31 = una señal de 16 bits en los bytes 2–3; 0x139+app1 = bits 13–14 = enum de 2 bits; 0x3ac = bits 17–18, 30, 32, 44, 52, 53, 56 repartidos entre apps; 0x228 = bits 62–63). Patrón de **bitmask de suscripción a señales/slots dentro del mensaje**, no de enable de bytes. Las apps 4–12 registran 0x138/0x139 con máscara vacía (¿trama entera?). Confirmación exacta pendiente del dispatch de frames del daemon.

### 10.3 RE del stack CAN (libcanrcv + CANMID_UART, GR86 v11) [V]

- **`libcanrcv.so` está enlazada SOLO por el daemon `CANMID_UART`** (verificado: ningún otro binario del basefs/early GR86 referencia CANLIB). Los servicios QNX (system_setting, MeterCore, ACN…) reciben por el bus de mensajes del daemon, no por la librería.
- **Tabla estática de 21 CAN-IDs en libcanrcv** (0xaae0): `0x40, 0x48, 0x138, 0x139, 0x241, 0x228, 0x321, 0x322, 0x323, 0x325, 0x328, 0x32b, 0x345, 0x34a, 0x390, 0x393, 0x3ac, 0x6fc, 0x39a, 0x651, 0x68d` — **cross-validación exacta con el mapa del trace §10**: el set RX de la HU es cerrado, la librería solo conoce esos 21.
- **Flujo de registro**: servicio → mensaje UART al daemon → `CANMID_UART` parsea `(AppID, num, [(canid, mask)])` y llama a `CANLIB_Set_rcv_bit_mask(appid, num, arr16, arr32out)`. El **AppID (0–17) actúa como identificador de suscriptor** ("fd" en la API); por CAN-ID caben **16 suscriptores** (error `[TRC]%d,%d fd over`). El daemon loguea cada entrada (`<T>` + AppID + CAN-ID u16 + Mask u64 — exactamente lo decodificado en §10) y valida contra la tabla de 21.
- **Almacén por CAN-ID** (registro de 328 B en libcanrcv): +4 = nº suscriptores, +8 = array 16×u32 de AppIDs, +72 = array 16×u64 de máscaras.
- **Errores de registro logueados**: `data num error! n_data = `, `size error! size = `, `already regist appID`, `CANLIB_Set_rcv_bit_mask error! ret = `.
- **Transporte**: `/dev/uart1` vía `devctl()`; clases `UARTMessenger`/`SimpleReceiver`/`SimpleSender` (`HCUPF::RMCANMiddle`); ACK de transporte `ACK[ID:0x%03x, seq_no]`. El handler de recepción loguea frames crudos de **9 bytes** (`, RCV_FRAME[` + raw) con un bit M/S (bit 7 del byte 4) — en el trace offline no apareció ningún RCV_FRAME (nivel de log), pero **una captura en vivo con el nivel adecuado daría tráfico CAN real**.
- **libcanrcv además de recepción**: monitor de diagnóstico por mensaje (timers `diagCheckCounterFail`, `diagCheckNonArrivalFail`, `diagCountCheckSum`, `Canlib_rcv_can_decision_failure`, recuperación `diagFailRecoveryTimer`), confirmación de parámetro de vehículo (`CANLIB_cb_vehicle_parameter_confirm` vía STC), estado de alimentación (EXFM/power), y API de datos fijos (`CANLIB_Set_rcv_data`, `CANLIB_Reset_fixed_data` — valores por defecto de frames TX, cf. §10 TX).
|- **Constante 0x507** en cada registro del trace: sin identificar (constante en los 177.233 records).
|- **TX**: 0x6B1/0x6BA/0x6BB con `registerInitialData` (datos ≈ ceros). La HU no escucha más allá de los 21 IDs de la tabla.

### 10.4 AppID = orden de conexión al bus [V] + vía de mapeo a servicios

El corpus incluye el contexto DLT **`DN_CANMID_LIB`** (appid `CAN2LIBC` = la propia libcanrcv dentro del daemon), que loguea `[CANLIB][End]Canlib_Set_rcv_bit_mask fd=N,num=M,ret=0`:

- **`fd` == AppID** confirmado: los valores logueados (1, 2, 3, 4, 6, 8, 9, 11, 12, 14…) coinciden con los AppID del registro del daemon. El AppID se obtiene en el handler del daemon de un método vtable (+0x58) sobre el objeto de mensaje del bus → **identidad de cliente del framework de bus** (`service_bus`/`bus_proxy` en `slm-config-animation.xml`), no un campo del mensaje.
- **Orden de registro estable entre boots**: la secuencia `1:7 2:1 3:8 4:0 6:1 8:7 9:4 11:2 12:2 14:1` se repite idéntica en los 34 ficheros LIB (ago–dic), con variaciones menores: **instances de la misma clase de servicio intercambian AppID entre sí** (1↔3: `1:8 3:7`; 6↔7↔8: `6:7 7:1`, `6:1 7:7`; esporádicos 0:1, 15:1). El AppID se asigna por **orden de conexión** (determinista por orden de arranque, salvo instancia equivalente).
- **`num` del registro inicial = set de IDs "calientes" de cada app** (verificación cruzada exacta: fd=1 num=7 = 0x139/0x325/0x345/0x34a/0x651/0x6fc/0x3ac; fd=2 num=1 = 0x138; fd=3 num=8; fd=6 num=1 = 0x390; fd=8 num=7; fd=9 num=4 = 0x40/0x48/0x139/0x3ac; fd=11 num=2 = 0x321+0x323; fd=12 num=2 = 0x228+0x325; fd=14 num=1 = 0x3ac). Los registros repetidos (0x3ac ×57k en app 1) = re-registro por cambio de página/estado de display.
- **Re-registro no es solo de arranque**: las rondas se repiten varias veces por fichero (cada ciclo de ignición/despertar re-registra).
- Libcanrcv loguea además `[CANLIB][OUT]can_id=X,fail=Y,fd_num=Z` (estado diag por ID), `[CANLIB]can_id=X, option_ecu_exist=1` (existencia de ECU por mensaje: observado en 0x32b y 0x651), `[CANLIB][IG][Param]IG [0]->[0]` (estado ignición).
- **Mapeo AppID→nombre de servicio: [GAP]** — ningún contexto DLT distinto de CANMID loguea su registro CAN (grep `AppID`/`registerReceive`/`canmid` en todo el corpus: 0 hits fuera de `DN_CANMID_*`). Vías para cerrarlo: (a) captura en vivo con actividad controlada (lanzar CarPlay/AA y observar qué AppID recibe datos), (b) RE del broker `service_bus` (asignación de id en conexión), (c) correlación por timestamp del arranque con los logs de init de cada servicio (reloj HU poco fiable entre boots).
- **Boot CAN** (`slm-config-uart.xml`): `devc-serpci` (PCI 8086:5aee → /dev/ser2 @921600 8N) → `devc-uartmid` (multiplexor) → `/dev/uart1` → `CANMID_UART` → `can-started` → `stc`, `vsi`. El bridge físico CAN↔UART va por ese puerto serie PCI.