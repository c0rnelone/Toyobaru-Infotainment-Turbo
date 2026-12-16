# Mapa de arquitectura de la HU Denso CP1 (GR86) — cómo funciona la radio

**Fecha:** 2026-12-16 · **Unidad:** GR86 2023, HU Denso CP1, firmware `TG7CMM130-680`, región EU.
**Fuentes:** QNX `basefs` + `early.ifs` del GR86 v11 (`gr86_rb_update_2022_GR86_HU_A_11.zip`, tallados y montados con `qnx6`+`dumpifs`) y rootfs Linux v14 (`gr86/v14_Linux_rfs.img`). Sin flashear nada; todo offline.
**Companion:** `docs/mapa-funciones-hu-gr86.json` = catálogo machine-readable de **todas** las funciones exportadas/importadas de los 200 binarios y libs (134.020 exports). Regenerable con `tools/firmware/symextract.py` + `tools/firmware/catgen.py` a partir del firmware (no versionado por política del repo).
**Convención:** **[V]** verificado directamente (symbols/RE/trace) · **[I]** inferencia · **[GAP]** sin evidencia todavía.

El firmware **no** incluye secciones (ELF stripped); los símbolos dinámicos se leen vía `objdump -T` (PT_DYNAMIC). Los nombres C++ se descartenan con `c++filt`.

---

## 1. Vista global — doble SO + bridge [V]

La HU son **dos sistemas operativos** que conviven:

- **QNX (host)** — `basefs` (466 entradas) + `early.ifs` (40). Corre el HMI, el stack CAN, los datos del vehículo, los servicios de sistema y el logging DLT. Es el "cerezo" de la radio.
- **Linux (guest)** — rootfs v14 (ext4). Corre la proyección al smartphone (Android Auto / CarPlay), el audio de aplicación, la telemática y los servicios de usuario.
- **Bridge QNX↔Linux:** módulos kernel `hydra_core.ko`, `hydra_proxy.ko`, `hydra_sdio.ko` (+ `service_bus.ko`, `heartbeat.ko`, `uart.ko`, `cdc_dcm.ko`, `sdio*`, `oska`, `net_adp`, `slot_shc/ushc`, `thfsplus`, `tntfs`, `unifi_sdio`) en `/lib/modules/denso/`, arrancados por unidades systemd `hydra_core_load`, `hydra_proxy_load`, `hydra_sdio_load`, `service_bus_load`, `heartbeat_load`. El transporte es SDIO.
- **Hardware de red CAN:** puerto serie PCI (`devc-serpci`, vid=0x8086 did=0x5aee) → `/dev/ser2` @ **921600 baud** → multiplexor `devc-uartmid` → `/dev/uart1`. El bridge físico CAN↔UART cuelga de ese puerto serie.

## 2. Cadena de arranque (SLM) [V]

QNX usa **SLM** (System Launch Manager) con ficheros `etc/slm-config*.xml`:

- `slm-config-uart.xml` (cadena CAN): `uart-3` (devc-serpci) → `devc-uartmid` → `uart1` → **`CANMID_UART`** → `can-started` (touch `/dev/shmem/platform/can_started`) → `stc`, `vsi`. También `WDP` (watchdog `on -p255r wdp`), `exfm`/`exfm-started`.
- `slm-config-all.xml` (32 componentes): `dlt-dir`, `pps`, `xm_uartbridge`, `mTouch`, `ButtonDispatcher`, `ButtonPublisherForFHI`, `TimeManager` (tmm), `sinf`, `psm`, `PRCM`, `PBM`, `dlt_rmt_server`, `dlt-daemon`, `pfs_backup` (LPDM), `slog2_dlt-adaptor-stdin`, `resource_monitor`, `slm_complete`, `meterready` (SlaveController), `druf`, `LocSNS`, `RoutingAdapterAMP`, `ivi.app_srv_diag.du` (diag_service), `acn`, `system_setting`, `beep`, `drl` (DiagRecorder), `qnx_soft_vup`, `cidlog`, `nfctouch`, `mdp`.
- `slm-config-animation.xml`: `ServiceBus` (service_bus), `ServiceManager` (service_manager), `BusProxy` (bus_proxy), `can_started`→`AnimationManager`, `meterready`→`windowrouter`.
- `slm-config-cam.xml`: `i2c-6` (ipu4), `DeviceService`.
- `slm/slm-config-hmi.xml`: `hmi` (`/opt/routercontroller/routercontroller`).
- **Linux:** systemd con **179 unidades**; objetivos `multi-user`/`late-services`/`basic`; `hydra_*_load`, `service_bus_load`, `heartbeat_load`, `SoftVup`, `MySubaruService`, `TravelLinkService`, `ViewManager`, `ShortcutService`, `DcmMuteService`, `a2dpplayer`, `androidauto`, `audioapp`, `audiomanager`, etc.

## 3. Stack CAN [V — RE profundo]

Detalle completo del RE en `docs/2026-12-16-vehicle-data-app-feasibility.md` §10. Resumen:

- **`CANMID_UART`** (daemon, 217 KB): único enlazador de `libcanrcv.so`. Clases `UARTMessenger`/`SimpleReceiver`/`SimpleSender` (namespace `HCUPF::RMCANMiddle`); acceso a `/dev/uart1` vía `devctl()`; ACK de transporte `ACK[ID:0x%03x, seq_no]`; loguea frames crudos de 9 bytes (`, RCV_FRAME[`) con bit M/S (bit 7 del byte 4). Imports notables: `DU_ClearDiagCode`, `iofunc_close_ocb_default`, `dispatch_unblock`, `timer_create`.
- **`libcanrcv.so`** (early, 72 KB, 73 exports): API `CANLIB_Set_rcv_bit_mask`, `CANLIB_Del_rcv_bit_mask`, `CANLIB_Set_rcv_data`, `CANLIB_Reset_fixed_data`, `CANLIB_Notify_DiagMask`, callbacks `CANLIB_cb_vehicle_parameter_confirm`, `CANLIB_cb_power_status`. **Tabla estática de 21 CAN-IDs** @0xaae0 (set RX cerrado, cross-validado con el trace). Almacén por CAN-ID (registro 328 B: +4 nº suscriptores, +8 array 16×u32 AppIDs, +72 array 16×u64 máscaras; máx 16 suscriptores/ID, error `fd over`). Diagnóstico por mensaje (timers `diagCheckCounterFail`, `diagCheckNonArrivalFail`, `diagCountCheckSum`, `Canlib_rcv_can_decision_failure`, `diagFailRecoveryTimer`).
- **Modelo de registro:** servicio → mensaje UART al daemon → daemon parsea `(AppID, num, [(canid u16, mask u64)])` → `CANLIB_Set_rcv_bit_mask(appid, …)`. **AppID (0–17) = identidad de cliente del bus** (= "fd" en la API), asignada por orden de conexión. Máscara = bitmask de suscripción a señales (granularidad de bit dentro de los 8 bytes de payload CAN).
- **21 IDs RX:** 0x040, 0x048, 0x138, 0x139, 0x228, 0x241, 0x321, 0x322, 0x323, 0x325, 0x328, 0x32b, 0x345, 0x34a, 0x390, 0x393, 0x39a, 0x3ac, 0x651, 0x68d, 0x6fc. **3 TX:** 0x6B1, 0x6BA, 0x6BB (`registerInitialData`, ≈ceros).
- **Drivers:** `devc-uartmid` (multiplexor UART), `devc-serpci` (serie PCI), `devc-metermid`/`devc-i2cmid` (early). *Nota: estos `devc-*` no son ELF legibles por objdump (formato QNX driver) — [GAP] RE pendiente.*

## 4. Framework de contenedor de servicios (`sc::`) [V]

Toda la funcionalidad de negocio se empaqueta como **servicios** sobre un framework propio (`sc` = service container), en `libservice_container.so` (early, 1.826 exports): `sc::ServiceFacade`, `sc::SCManager`, `sc::BaseService`, `sc::BaseOperation`, `sc::_UserEventType`.

**Patrón por dominio** (cada `lib<Dominio>svcontainer.so`):
- `<Dominio>ServiceService` (lado servidor) + `<Dominio>ServiceUser` (lado cliente): mismas operaciones (`Initialize`/`Finalize` + ops del dominio).
- Cada operación es además una **`Property`** (`<dominio>_s.<Prop>` / `<dominio>_u.<Prop>`, ~8–15 funciones cada una: Get/Set/On/Notify…).
- Vocabulario de métodos: `Notify*` (eventos), `*_Notification`/`*_Query`/`*_Instruct`/`*_Set`/`*_Default`/`*_Report`/`*_InProgress`/`*_Cancel`/`*_SubmitOrder` (RPC), `Get*`/`Set*` (estado), `Push*`/`Play*` (acciones), `Request_*` (peticiones).

**Bus:** `service_bus` (broker QNX, 82 KB; imports `name_open`, `dispatch_create`, `iofunc_attr_init_sized` — message passing QNX) + `bus_proxy` (1,9 MB, boost::asio/poll) + `service_manager` (237 KB). En Linux, `service_bus.ko` reproduce el bus del lado guest.

## 5. Datos del vehículo [V]

**`libVehicleInformationServicesvcontainer.so`** (553 KB, 1.137 exports) — el punto de distribución CAN→servicios. Componentes (cada uno con property `Acc`…`VehicleSpeed`):
`Acc, Adim, BrakeHold, Bright, DrivingRegulation, DrivingStatus, ForcedDayMode, GsHvInfomation, HandlePosition, Ig, IgCan, Ill, LowFuelWarning, NightMode, Odometer, Pkb, `**`Rev`**`, ShiftPos, SteeringAngle, Test2Terminal, TestTerminal, VehicleSpeed`.

> **Hallazgo (corrige matices del veredicto de factibilidad):** el servicio expone un componente **`Rev`** (revoluciones) con API completa (`vehicleinformationservice_s.Rev` 10 fn / `_u.Rev` 9 fn). Que esté **alimentado desde CAN es [GAP]**: no hay DBC ni captura en vivo que lo confirme. Candidate natural: **0x138** (señal de 16 bits en bytes 2–3, `0xffff0000`, el ID más re-registrado por apps 0/2). La marcha (`ShiftPos`) sí está confirmada como alimentada (la consumen androidauto/carplay). Ver `2026-12-16-vehicle-data-app-feasibility.md`.

**`libVehicleParametersvcontainer.so`** (450 KB): `Param_Can`, `Param_Indata`, `Param_Meter`, `Param_Current_*`, `Stc_State`, `Data_CPRMKey`, `SetLineParam`, `SetMetAddParam`, `StartParamInit`, `GetParamCurrentIndata`. Parámetros de vehículo por dominio (CAN / in-data / meter).

**`libVehicleCustomizationsvcontainer.so`** (4,2 MB, 9.071 exports): `VehicleCustomizationService` — toda la family **`DspInfo_*`** (configuración de visualización/vehículo: AlertVol, AlkLdw, AmbientLighting, AutoBrk, AutoDoorLock/Unlock, AutoLightSensitivity, AutoLockTime, Avh, CruiseControl*, CruiseLv, CurveDecel, DiagCanSupport, DirectionIndicatorOneTouch, Dms*, ELK, Eam_*, EmergencyFlashLamp, Fcti, FcwCstm, FrontCatch, FrontRun*, Goodbye, GreenLight, Isa_offset, Iss, Keyless*, LanePos, LdwMethod, MedMirAutoFold, …) + `DmsInfo_*`. Es la contraparte de `DspInfo_RevRpm` (configuración, no medición — ver factibilidad §4).

**Soporte:** `stc` (182 KB, + `libstc_if.so`), `vsi` (99 KB, + `libvsi.so`), `libdispcan.so`, `libdispmet.so`, `libdispdiagcan.so`, `libsids_if.so`, `libdscm.so`. `system_setting` (2,2 MB) = servicio CUS (customización), imports `SIDS_ReqModeIndividual`, `pdm_read`, `nativesc::vehicle_customization::Vehicle*`.

**Flujo de datos del vehículo:** CAN (21 IDs) → `CANMID_UART` daemon → bus de servicios → `VehicleInformation`/`VehicleParameters` → (hydra/SDIO) → Linux (`androidauto_ps`/`carplay_ps` leen `SENSOR_GEAR`, `i4gear`, `SENSOR_SPEED`, `SENSOR_PARKING_BRAKE`).

## 6. Meter / clúster [V]

`MeterCore` (early, 189 KB), `MIDDraw` (early, 48 MB — el renderer del clúster), `MeterService` (basefs, 5,5 MB, 443 exports), `libMeterAppSvcsvcontainer.so` (`metersvc::MeterAppSvc`: `ECOgaugeAreaDisplayInformation`, `DispMetLayoutState`, `DispMetMapDispState`, `MeterEcuVersion`, `SetCstmUnitInfo`, `SetIssSWInfo`, `SetVdcSWInfo`, `SetXModeSWInfo`, `StatusAreaDisplayInformation`, `TBTInterruptDisplayChangeInformation`, …), `devc-metermid` (driver), `libdispcan`/`libdispmet`/`libdispdiagcan`. Clúster CAN: 0x321/0x323/0x3ac (apps 11, 15–17).

## 7. Display / HMI [V]

`AnimationManager` (+ `libAnimationManagersvcontainer`: `CreateAnimationWindow`, `PlayAnimation`, `StopAnimation`), `windowrouter` (1,8 MB, 226 exports), `WindowProxy`, `ViewManager` (Linux), `LayerManagerControl` (Linux), `libLayoutControlServicesvcontainer` (`LayerConfiguration`, `SwitchLayer`), `libPopupServicesvcontainer` (`Add`, `Remove`, `PopupEventStatus`, `ButtonEventStatus`), `libDirectorServicesvcontainer` (`ActiveContentsList`, `FocusedMode`, `RequestMode`), `libModeMediatorServicesvcontainer` (`ConfirmMode`, `NotifyMode`, `ActiveModesList`, `ServiceStatus`), `libRouterControllerServicesvcontainer`/`libRouterApplicationServicesvcontainer` (`RequestMode`, `AppStatus`, `NotifyReady`), `libSVGVideo.so` (ventanas de vídeo `_VBlind_*`, `_VWBuilder_*`, `_svg*`), `mdp` (+`libmdp_emmc`), `ButtonDispatcher`/`ButtonPublisherForFHI`, `mTouchScreenEventInject`, `graphic-lockup-monitor`, `graphics-stress`, `gpuhighpri5`, `OpeningAnimation_CID`/`_Meter`.

## 8. Audio [V]

`SubAudioManager` (394 KB), `AudioManager` (Linux), `libAudioManagerRouting.so.1`/`libAudioManagerUtilities.so.1`, `audioapp_ps`, `a2dpplayer_ps`, `btaudio_ps` (+`libBTAudioSvcsvcontainer`: Play/Pause/TrackUp/Down/Notify*), `carpampl_ps`, `externalinaudio_ps`, `soundsetting_ps`, `beep` (+`libBeepSvcsvcontainer`: `Play`, `SetVolume`, `GetOnOff`, …), `libVolumeManagementsvcontainer` (arbitraje de volúmenes: base/call/tel/DAB/CarPlay/RDS/voice/mute/`LimitMaxElectricCurrent`), `libVolumeDispsvcontainer` (popup de volumen, `NotifyVolumePopup_meter`), `RoutingAdapterAMP` (+`libRoutingAdapterAmpsvcontainer`: `DspVersionReq`, `ExternalAmpVersionReq`, `SpeakerCheckReq`), `DcmMuteService` (Linux) + `libdcmmute.so.1`, `mix_ctl`, `wave`/`waverec`.

## 9. Fuentes de radio / medios [V]

`libUsRadioSvcsvcontainer.so` (2,9 MB — AM/FM/HD-RDS: `AMFrequency`, `FMGenreFrequencyList`, `ChangeFrequencyHD`, `RDSMessage`, `Band`, `AutoStore`, …), `libDabSvcsvcontainer.so` (DAB: `DABFrequency`, `EnsembleList`, `DynamicLabel`, `DiagQoSInfo`, …), `libSdarsSvcsvcontainer.so` (4 MB — SiriusXM: `ChannelList`, `AlertList`, `ConstructSXMListDB`, …), `libDeckSvcsvcontainer.so` (CD/DVD: `CDDA_*`, `CDROM_*`, `DVDVideo_*`, `DVDVR_*`), `libSolidMVSvcsvcontainer.so` (medios USB: `AudioPlay`, `NotifyMediaFilesExistsInfo`, `SetGracenotePriority`, …), `libIpodSvcsvcontainer.so` (iPod/iAP2: `GetCoverArt`, `NotifyDeviceConnectInfo`, …), Linux: `radio_ps`, `radiopreset_ps`, `gracenote_ps`, `ipod_ps`, `sdars_ps`, `solidmv_ps`.

## 10. Conectividad / smartphone [V]

`libCarPlayServicesvcontainer.so` (proyección CarPlay: `CarPlayScreenStatus`, `NotifyAudioFileInfo`, `RequestMediaPlayOperation`, `KeyInput`, …), `libAndroidAutoServicesvcontainer.so` (Android Auto: `AndroidAutoScreenStatus`, `MediaPlaybackMetadata`, `NavigationStatus`, `EnableAOAP`, …), `libCarLifeApisvcontainer.so`, `libWeLinkApisvcontainer.so`, `libStarlinksvcontainer.so` (SDL/Starlink: `StartSdlApp`, `NotifySdlVrCommandFile`, `InitBrowser`, …), `libConnectionServicesvcontainer.so` (4 MB — BT/WiFi: `ConnectBtDevice_*`, `ConnectWiFiAPByWPS*`, `AppleDeviceConnect_Notification`, …), `libBluetoothAudioDeviceServicesvcontainer.so`, `libWifiHotspotServicesvcontainer.so`, `nfctouch`, `libSmartphoneServicesvcontainer.so`, `libTelephoneServicesvcontainer.so` (4,7 MB — telefonía: `CallStatus_Notification`, `AnswerIncomingCall_Instruct`, `AutomaticPhonebookTransfer_*`, …), `libTelApplicationLauncherServicesvcontainer.so`, `libMessageServicesvcontainer.so` (mensajes/email). Linux: `connectmanager_ps`.

## 11. Cámara / vídeo [V]

`cam` (693 KB), `libCameraServicesvcontainer.so` (`GuidelinePosSet_Req`, `SetCamCstmRab`, `RCamDelayCtrl_Status`, …), `libCapturingServicesvcontainer.so` (`ImageQualityState`, `RequestScreenOff`), `libadv7280m-capture-decoder.so.1` (decoder ADV7280M), `libcapture-videosource-GmslDeserializer.so.1`, `libcapture-board-apollo-lake-fhi.so.1`, `libcam_if.so`, `DeviceService` (+`libDeviceService.so`), `i2c-6` (ipu4).

## 12. Diagnóstico / DRUF (monitor conductor) [V]

`diag_service` (1,1 MB), `DiagRecorder`/`drl` (+`DiagRecorder_sshauto.sh`), `libDiagCoreServicesvcontainer.so` (`DU_*`: `DU_ActiveSPCheck_Req`, `DU_ClearSpecDevHistoryInfoReq`, `DU_MemoryClearNti`, `DU_VehicleParamInfoReq`, `Param_Can`/`Param_Indata`/`Param_Meter`, `Stc_State`, …), DRUF = *Driver Reminder/Warning*: `druf` (+`libdruf_common`/`libdruf_mdest`), `libDrufDrowsSvcsvcontainer` (somnolencia: `GetDrowsAlarmState`, `NotifyDoze`), `libDrufLASvcsvcontainer` (lane departure: `NotifyLACnt`, `NotifyLAWarn`), `libDrufRefreSvcsvcontainer` (rest/refresh: `NotifyRefre`, `NotifyRest`), `cidlog` (+`libcidlog.so`).

## 13. Navegación / localización [V]

`libNaviServicesvcontainer.so` (5,2 MB, 9.980 exports — el dominio más grande: `EnterDestination`, `RouteGuidanceInformation`, `CurrentVehiclePosition`, `DrawScreenBase`, `ConfigureEcoMileage`, `SpeedLimit`, …), `LocSNS` (139 KB), `RoutingAdapterAMP`, Linux `IVSRoutingAdapter`.

## 14. Telemática [V]

Linux: `MySubaruService` (+`.service`), `TravelLinkService` (+`.service`), `NodeStateManager`, `ShortcutService`, `libTelematicsUtilitysvcontainer.so` (`DCMDataToQNX`), módulo `cdc_dcm.ko`.

## 15. Voz [V]

`libVoiceRecognitionsvcontainer.so` (`Request_StartVoiceRecog`, `Notify_VoiceRecogResult`, `Request_TTS_Play`, `Notify_MicInputLevel`, …), `libVoiceRecognitionHmisvcontainer.so` (HMI de VR: `Notify_VRPrompts`, `Request_CenterVR`, …), `sinf` (+`libsinf.so`, `SINF_LOG`).

## 16. Reloj / tiempo [V]

`libClockSettingsvcontainer.so` (`SetLocalTime`, `SetTimezoneID`, `GpsTimeAvailable`, `SystemTime`, `SummerTimeFunction`, …), `tmm` (+`libtmm.so`: `CLK_StartedServiceHandler`), `kns_rtc`.

## 17. Gestión de energía / power [V]

`PRCM` (+`libprcm.so`, `libprcm_cpp.so`, `libPRCMConfig.so`: `PRCM_Conf_actionBoot`/`actionShutdown`/`actionReqHardRest`…, `libPRCMRecovery.so`), `psm` (+`libpsm.so`, `libPSM_Manifest.so`), `exfm` (+`libexfmlib.so`), `PDMD` (+`libPDMDBackup.so`, `libPDMDConfig.so`: `PDMD_Conf_actionResponsePdmInitialize`…), `PFS`, `hvShutdown`, `WDP` (watchdog), `libpps_object.so` (616 exports — objetos PPS), `libpdm.so` (`loadPDMDataStore`), `libexfmlib`.

## 18. Personalización / actualización [V]

`libPersonalizeServicesvcontainer.so` (perfiles: `CurrentProfile`, `DriverProfileInfo`, `ModifyProfile`, `BirthdayInfo`, …), `libPersonalizeQNXsvcontainer.so` (`CurrentProfileNumber`), `libFactoryDataResetsvcontainer.so` (reset de fábrica: `StartInitialize`, `PiiStatus`, `NotifyInitStatusPii2Met`), `libQMVUPServicesvcontainer.so` (update QNX: `Qmvup_start_update`, `Qmvup_nti_softupd`, …), `libMirrorServicesvcontainer.so` (espejo QNX: `Qmvup_update_mirror`, `Qmvup_nti_mirupdate`), `qnx_soft_vup`, Linux `SoftVup.service`.

## 19. Logging DLT [V]

`dlt-daemon`, `dlt_rmt_server`, `dlt-receive`/`dlt-convert`/`dlt-control`/`dlt-logstorage-ctrl`/`dlt-get-hplog`/`dlt-adaptor-stdin`, `libdlt.so.2.16.0` (279 exports), `slog2_dlt-adaptor-stdin`. Formato de record Denso (header fijo 43 B, segundos u32 LE @+4 — reloj HU poco fiable entre boots): detallado en `tools/dlt/` y en la skill `gr86-radio-firmware`. Contextos `DN_<dominio>.<n>.dlt` (CANMID_AP, CANMID_LIB, DISP, MET_APP, CPAA, IPOD, TEL, …).

## 20. Hardware / utilidades [V]

`kns_ad`, `kns_fan`, `kns_gpsant`, `kns_rtc`, `kns_softver`, `kns_subport`, `kns_mcmport`, `kns_qnxinport` (utilidades hardware KNS), `i2cget`/`i2csend`/`i2csendrecv`/`i2cset`/`i2csetspeed`, `gpioUtil`/`gpioDefaultSettingUtility`, `uartRead`/`uartSend`, `xm_uartbridge`, `LPDM`, `PBM`, `showmem`, `freqinfo`, `ham`/`hamctrl`/`libham.so.2`, `tmd`/`libtmd.so`, `gviftxInit`/`libgvifTxLib.so.1`, `libreceiver.so`, `libwaltham.so.0`, `libev.so`, `libpiiclient.so`, `libhdcplib.so.1`, `libabsLayer.so.1`, `expr`/`sed`/`printf` (busybox-like), `cpuUsageChk`, `emmcErase`, `blackapp`, `libboost_system.so`.

## 21. Lado Linux (guest) [V]

**Servicios `_ps`** (platform services): `androidauto_ps`, `carplay_ps`, `radio_ps`, `radiopreset_ps`, `a2dpplayer_ps`, `audioapp_ps`, `btaudio_ps`, `carpampl_ps`, `connectmanager_ps`, `externalinaudio_ps`, `gracenote_ps`, `ipod_ps`, `sdars_ps`, `solidmv_ps`, `soundsetting_ps`.
**Demonios/servicios:** `AudioManager`, `DcmMuteService`, `DiagRecorder`, `IVSRoutingAdapter`, `LayerManagerControl`, `MySubaruService`, `NodeStateManager`, `ShortcutService`, `TravelLinkService`, `ViewManager`.
**Módulos kernel `denso`:** `hydra_core`, `hydra_proxy`, `hydra_sdio`, `service_bus`, `heartbeat`, `uart`, `cdc_dcm`, `sdio`, `sdio_uif`, `oska`, `net_adp`, `slot_shc`, `slot_ushc`, `thfsplus`, `tntfs`, `unifi_sdio`.
**systemd:** 179 unidades; `opt/platform` = smoketests; `opt/ias/bin/tpm-tools`.

## 22. Catálogo de funciones (companion) [V]

`docs/mapa-funciones-hu-gr86.json`: para cada uno de los 200 binarios/libs (198 ELF), `{path, fs, size, n_exports, n_imports, n_boilerplate, n_funcionales, componentes{dominio::clase: [miembros]}, propiedades{dom_lado.Prop: n}, funciones_planas[], otros[], imports_notables[], imports_cpp[]}`. Los 134.020 exports incluyen boilerplate C++ (std/boost/typeinfo/vtable) separado de las funciones funcionales.
**Regenerar:** `tools/firmware/symextract.py` (talla + `objdump -T` + `c++filt` → `symbols_map.json`) y `tools/firmware/catgen.py` (curado → JSON del repo). Requieren el firmware montado (no versionado).

## 23. Huecos y siguientes pasos [GAP]

1. **Alimentación de `Rev` (RPM):** ¿qué CAN-ID alimenta `VehicleInformation::Rev`? Candidate 0x138 (16-bit). Requiere DBC o captura en vivo. *(corrige el matiz "RPM no hay fuente" de factibilidad: la API existe; el feed, por confirmar).*
2. **Mapeo AppID→nombre de servicio:** el broker `service_bus` asigna el AppID por orden de conexión; cerrar con captura en vivo de actividad controlada o RE del broker (ver factibilidad §10.4).
3. **Semántica de máscara a nivel de señal:** el dispatch de frames del daemon (`RCV_FRAME` 9 B) decidiría bits↔señal; requiere captura en vivo con nivel de log adecuado.
4. **Drivers `devc-*`** (uartmid, metermid, i2cmid, serpci): formato QNX driver no ELF-standard; RE específico pendiente.
5. **`MIDDraw` (48 MB):** renderer del clúster, sin RE de interior todavía.
