# Personalización de la HU GR86 — AA inalámbrico, pintado en clúster y fondos de pantalla

**Fecha:** 2026-12-16 · **Unidad:** GR86 2023, HU Denso CP1, `TG7CMM130-680`, EU.
**Fuentes:** QNX v11 (`basefs`+`early.ifs`, tallados) + rootfs Linux **v14** (`gr86/v14_Linux_rfs.img`, montado en `/mnt/g86v14`). *Caveat:* el catálogo de servicios QNX es v11 y el lado Linux es v14; la arquitectura (AA=USB, clúster=MIDDraw, HMI=vistas .swf) es consistente entre versiones. Sin flashear nada; todo offline.
**Convención:** **[V]** verificado en símbolos/strings/RE · **[I]** inferencia · **[GAP]** sin evidencia.
**Companion:** `docs/2026-12-16-mapa-arquitectura-hu-gr86.md` + `docs/mapa-funciones-hu-gr86.json` (catálogo completo de funciones).

Objetivo del análisis: poder **personalizar la radio** — (1) Android Auto inalámbrico, (2) pintar en la pantalla del dashboard/clúster, (3) cambiar los fondos de pantalla.

---

## 1. Android Auto inalámbrico — la GR86 no lo trae, **pero el paquete Subaru CP1.5 sí** [V]

> **Actualización 2026-12-16:** investigación a posteriori — el stack de AA inalámbrico **existe en el paquete Subaru CP1.5 (FM1W)** (`libaauto-tcp-transport.so`, `libTelWifiServicesvcontainer.so`, `WifiReconnectingStatus`). Detalle completo y vía de habilitación en **`docs/2026-12-16-aa-inalambrico-cp15-subaru.md`**. El resumen de esta sección describe solo la GR86.

El stack de Android Auto de esta HU (GR86) es **únicamente por cable (USB)**, vía **AOAP/AOA** (Android Open Accessory Protocol). No existe transporte inalámbrico **en el firmware de la GR86**.

**Stack AA (lado Linux, `/usr/lib64/`):**
- **`libaoap.so`** — protocolo AOAP/AOA sobre **libusb**: `Claiming USB interface failed`, `No USB endpoints found`, `AOAP protocol version is: %d.%d`, `device does not support AOAP`, `supports AOA Protocol version %d.%d`, `USB device has no serial`.
- **`libaoap-usb-discoverer.so`** — `SPI USB Discoverer`, `Found a USB Hub (DevClass=%d...)`, `checkAoapSupport()` (detección de versión AOA del dispositivo).
- **`libaauto-aoap-transport.so`** (y **`libbdcl-aoap-transport.so`** = Baidu CarLife) — `Switch to accessory mode`, `Create libaoap accessory session`, `Device with serial=%s switched to accessory mode =%d`.
- **`aoap-device-detection`** / **`aoap_test`** — `device attached. Consider to allow AOAP support check`, `device is black listed. Deny AOAP support check`, `switched to accessory mode`.
- Resto del stack AA: `libaauto-common.so` (`AAUTO transport`), `libaauto-receiver.so`, `libaauto-gstreamer.so`, `libaauto-alsa.so`, `libaauto-sdc.so`, `libaauto-fs-auth.so`, `libaauto-developers-auth.so`, `libaauto-wl-touch.so` (**Wayland** touch, `wl_display_connect` — *no* wireless), `libaauto-usb-keyboard.so`, `libaauto-uspi-touch.so`, `libaauto-v-sensor.so`, `libaauto-ail.so`, `libaauto-logging.so`.

**Lado QNX:** `libAndroidAutoServicesvcontainer.so` — capa de permisos/emparejamiento del accesorio USB: **`EnableAOAP`**, **`DisableAOAP`**, **`PermittedAOAPDevice`**, `decode_AoapPermitParam_t`, `decode_DeviceId_t`.

**Por qué no es inalámbrico [V]:** búsqueda de `wireless`/`wifi`/`wfd`/`miracast`/`p2p`/`direct` en **todo** el stack AA = **0 hits**. Los aparentas `5G`/`tcp`/`socket` son artefactos (prefijos de longitud en nombres manglados tipo `_ZN25Gal...`, y red genérica de boost::asio). La HU **sí tiene WiFi** (`libwpa_client.so`, `libWifiHotspotServicesvcontainer.so`, `libConnectionServicesvcontainer.so`) pero **no está cableado a Android Auto**.

**Qué haría falta para AA inalámbrico:** un transporte WiFi (teléfono↔HU asociándose por WiFi) + el protocolo de AA inalámbrico. **Ya no hay que desarrollarlos desde cero:** el paquete Subaru CP1.5 los trae (`libaauto-tcp-transport.so` + `libTelWifiServicesvcontainer.so` + `WifiReconnectingStatus`). La vía realista es **portar esos componentes** a la GR86 (misma familia hardware ADIT/CP1) — ver `docs/2026-12-16-aa-inalambrico-cp15-subaru.md`.

**Lo que sí existe (AA por cable):** conectar el teléfono por USB → el teléfono pasa a *accessory mode* → sesión AOAP → `androidauto_ps` renderiza. Funciones de servicio (`AndroidAutoService`, lado QNX y usuario Linux): `AaScreenModeOn/Off`, `State`, `DispStatus`, `AndroidAutoScreenStatus`, `MediaPlaybackMetadata/Status`, `NavigationStatus`, `NavigationNextTurnInformation`, `DistanceToGuidancePoint`, `GetNextGuidanceInfo`, `KeyInput`, `InvokeApplication`, `RequestCallDispOperation`, `RequestMediaDispOperation`, `RequestMediaPlayOperation`, `NotifyAndroidAutoDeviceConnection`, `NotifyDeviceSettingInfo`, `SetDeviceSetting`, `CancelDeviceSetting`, `DeleteDeviceSetting`, `SplitScreenOperationStatus`, `VRStatus`, `EnableAOAP`/`DisableAOAP`/`PermittedAOAPDevice` (emparejamiento).

---

## 2. Pintar en la pantalla del dashboard (clúster) — renderer fijo, sin API de "dibuja esto" [V]

El clúster (pantalla de instrumentos tras el volante) lo dibuja **`MIDDraw`** con **OpenGL ES**, alimentado por datos — **no hay una API de servicio "pinta esta imagen aquí"**.

**Renderer:** **`MIDDraw`** (early.ifs, **48 MB**) = el dibujante del clúster:
- **GLES:** `libGLESv2.so.1`, `eglGetDisplay`, `glDrawArrays`, `glDrawElements`, `glTexImage2D`, `glCompressedTexImage2D`, `glAttachShader`, `glGetUniformLocation`; módulo screen de QNX (`screen_get_display_property_iv`).
- **Dibuja (iconos/gauges):** `volume_icon`, `temp_icon`, `speed_limit_icon`, `speed_limit`, `eco_gauge_area`, `eyesight_draw01..12`, `dms_user_icon`, `eye_alk_icon`, `rab_wrn_icon_fix`, `vr_change_icon`, `telcallerdisplay`, `si_icon_state`, `navi_direction_icon`, `navi_road_shield_icon`, `navi_guide_icon`.
- **Navegación AA/CarPlay en el clúster:** `aa_navi_guide_next_turn_info_icon_flag`, `cp_navi_guide_next_turn_info_icon_flag`, `navi_imagepath`.
- **Fuentes:** `C:/wtle/fontdata/`.

**Camino de datos al clúster:**
- **`libdispmet.so`** — `DISPLIB_Met_Init/Send/End`, `Displib_met_getMeterMidFd`, `Displib_met_setMeterMidFd`, `displib_met_notify_recv_data`, `displib_met_receive_thread`, `C_ConvertRcvIdBytePos`/`C_ConvertSndIdBytePos` → escribe al display del meter vía `devc-metermid`.
- **`libdispcan.so`** — `DISPLIB_Can_Init/Send/Fin`, `Dispcanlib_canStart/canSend/canRecvThread`, `DISPLIB_Can_SetIgStatus`, `DISPLIB_Can_AddFailCheck` (CAN→display).
- **`libdispdiagcan.so`** — CAN de diagnóstico (`DISPLIB_DiagCan_Read/Write`, `G_UART_RECIEVE_THREAD`, callbacks).
- **`libMeterAppSvcsvcontainer.so`** (`metersvc`) — control de layout/gauges del clúster: `SetECOgaugeAreaDisplayInformation`, `ECOgaugeAreaDisplayInformation`, `SetMetLayoutState`, `DispMetLayoutState`, `DispMetLayoutChangeFunctionPresent/Validity`, `StatusAreaDisplayInformation`, `StatusAreaDisplayChangeFunctionPresent`, `SetBoostPeakResetInformation`, `DispMetBoostPeakResetFunctionPresent`, `SetTBTInterruptDisplayChangeInformation` (turn-by-turn), `TBTInterruptDisplayChangeFunctionPresent`, `SetCstmUnitInfo`, `SetIssSWInfo`, `SetVdcSWInfo`, `SetXModeSWInfo`, `DispMetMapDispState`/`DispMetMapFpsState` (mapa en clúster), `MeterEcuVersion`.
- Binarios: `MeterCore` (early), `MeterService` (basefs, 5,5 MB), `devc-metermid` (driver, early).

**Factibilidad [I]:** el clúster es un **renderer fijo con un set definido de iconos/gauges/layouts**. No hay función de servicio para dibujar contenido arbitrario. Para meter contenido propio en el clúster:
- **(a) Vía limpia (datos existentes):** alimentar los gauges/iconos/layout que ya existen vía `MeterAppSvc` + `libdispmet`/`libdispcan` (p. ej. cambiar estados de icono, layout, ECO gauge, unidades). Es lo que hace la HU normalmente.
- **(b) Vía mod:** parchear los recursos/código de `MIDDraw` (iconos, fuentes, texturas GLES) — modificación de firmware, sin API.
- No existe la opción "dibuja esta imagen/bitmap libre en el clúster" como servicio.

**Profundización (qué se controla exactamente) [V]:**
- **`MIDDraw` es un renderer GLES autocontenido:** no encontré rutas de recursos de imagen externas (`.png`/`.bmp`/directorios de iconos) — los iconos/gauges (`volume_icon`, `eco_gauge_area`, `eyesight_draw*`, `speed_limit_icon`…) son **gráficos incorporados en el binario** (identificadores de rutinas de dibujo GLES + texturas). Sus "rutas" son solo IPC/sincronización: `/dev/MeterCom` (camino de datos al meter), `/dev/shmem/platform/firstMeterDrawing`, `/dev/shmem/platform/meterready`, `/semMeterDraw`. → Cambiar los gráficos del clúster = **parchear MIDDraw** (difícil), no sustituir ficheros de recurso.
- **Superficie de control = estructuras de display de `MeterAppSvc`:** `ECO_GAUGE_AREA_DISP_INFO` (+`_FUNC`), `CSTM_UNIT` (unidades), `MET_BOOST_DISP_STATE_INFO`, `ISS_OFF_SW`, `SetMetLayoutState`/`DispMetLayoutState` (layout), `StatusAreaDisplayInformation`, `SetTBTInterruptDisplayChangeInformation` (turn-by-turn), `DispMetMapDispState`/`MapFpsState` (mapa), `SetVdcSWInfo`/`SetXModeSWInfo`/`SetIssSWInfo` (switches), `MeterEcuVersion`. Se envían vía `libdispmet` (`DISPLIB_Met_Send`) / `libdispcan` → `/dev/MeterCom` / `devc-metermid`.
- **Conclusión:** para "pintar" en el clúster lo realista es **alimentar estas estructuras** (estados de icono, gauges, layout, unidades, TBT) — es lo que hace la HU. Contenido gráfico propio = mod de MIDDraw.

**Flujo de datos concreto (RE libdispmet + MIDDraw) [V]:**
- **`DISPLIB_Met_Send(id, puntero_datos, cnt, hitCount)`** (libdispmet, 0x17e0): valida parámetros (`Parameter error! id/snd_num/pointer/hitCount`), monta un struct grande en pila y escribe en el **fd "MeterMiddle"** con reintentos (`MeterMiddle send success/failure! ret/cnt`, `send retry out! cnt/ret_code`). El fd se fija con **`Displib_met_setMeterMidFd`** / se lee con `Displib_met_getMeterMidFd`; hay hilo de recv (`displib_met_recv`, `displib_met_notify_recv_data`, `rcvSettingInfo.pRecv_data`).
- **Device = `/dev/MeterCom`** (driver `devc-metermid`, early.ifs). MIDDraw lo abre con `middle_open` (`middle_open success. fd=%d try_count=%d`, `@middle_open re-open!`).
- **MIDDraw** dibuja en pantalla vía **`/dev/screen/0/blt-%d`** (screen blit de QNX) + sincroniza con `/dev/shmem/platform/{firstMeterDrawing,meterready,screen_initialized}`. Los **iconos/gauges son texturas referenciadas por número** con una API RM: `RMreference_get_texture_by_number(texid)`, `RMtexture_get_bitmap(texid)` (GLES: `glGenTextures`/`glBindTexture`/`glTexImage2D`/`glCompressedTexImage2D`). Hay **`navi_imagepath`** (ruta de imágenes de navegación) y `image/gif0!0`. `pps %s open ok fd=%d` (objetos PPS).
- **Implicación:** el clúster es **data-driven** — mandas `(id, datos)` a `/dev/MeterCom` y MIDDraw renderiza con sus texturas numeradas (RM). No hay "vuelca este bitmap"; para contenido propio habría que (a) usar los `id`/estructuras existentes, o (b) mod de las texturas RM de MIDDraw (¿banco de recursos en fichero o incorporado? — **GAP**: RE de la API RM `RMreference_get_texture_by_number` para saber si las texturas son parcheables).

---

## 3. Fondos de pantalla de la radio — vistas HMI (.swf/.xml) + AnimationManager; sin API de "pon fondo X" [V]

El fondo/pantallas de la radio son las **vistas del HMI** (ficheros `.swf` + `.xml`), renderizadas por el sistema de ventanas (QNX `screen` + EGL/GLES + búferes ION, vía `AnimationManager`/`windowrouter`/`ViewManager`). **No hay una función de servicio "cambia el fondo de pantalla a la imagen X".**

**Sistema de dibujo/ventanas:**
- **`AnimationManager`** (QNX) = sistema de ventanas/animaciones del HMI: módulo **screen** de QNX (`screen_create_window`, `screen_create_context`, `screen_set_window_property_*`, `screen_join_window_group`, `screen_share_window_buffers`, `screen_flush_context`) + **EGL/GLES** (`eglCreateWindowSurface`, `eglDestroySurface`, `glDrawElements`, `glCompressedTexImage2D`, `glViewport`) + **búferes de imagen ION** (`ionImage` — asignador de memoria contigua de QNX). Operaciones de servicio: `_CreateAnimationWindow_Reply`, `_PlayAnimation_Reply`, `_StopAnimation_Reply`. Dibuja imágenes de fondo: `fail draw background image. skip draw background... imgindex==skipindex`.
- Library de servicio: `libAnimationManagersvcontainer.so` (`CreateAnimationWindow`, `PlayAnimation`, `StopAnimation`, con `EnumAnimationType`, `windowgroup`).
- Routing/ventanas: `windowrouter` (QNX, 1,8 MB), `ViewManager`/`LayerManagerControl` (Linux), `libLayoutControlServicesvcontainer.so` (`SwitchLayer`, `LayerConfiguration`, `_LayerInformation`, `_SurfaceInformation`), `libPopupServicesvcontainer.so`, `libSVGVideo.so` (ventanas de vídeo `_VBlind_*`, `_VWBuilder_*`).

**Dónde vive el contenido de las pantallas:**
- **Vistas HMI:** `usr/etc/hmi_contents/VIEW_MODE_*.swf` + `VIEW_MODE_*-app.xml`. **Confirmado [V]:** el `-app.xml` es un **descriptor Adobe AIR** (`xmlns="http://ns.adobe.com/air/application/3.8"`, `<id>VIEW.MODE.APPS</id>`). Los `.swf` son **Flash SWF sin comprimir** (cabecera `FWS`+versión 21+longitud) cuyo contenido es **metadata XMP `asc:compiler` (ActionScript Compiler 2.0.0 build 353981) + bytecode ActionScript** (strings de clases/métodos). **Stack HMI [V]: Adobe AIR 3.8 + Feathers (UI, `feathers.themes.BasicTheme`, `feathers.controls.Button`) + Robotlegs/bender (MVC, `robotlegs.bender.framework.api`, mediatorMap).** El componente `adobeair` arranca en la HU. → Los `.swf` son la **lógica** de cada vista; component `adobeair` + `air_hibernation.dat.lz4`.
- **Assets de diseño/fondo [V]:** `usr/etc/hmi_contents/resource/design/VIEW_MODE_*/` contiene **atlas TexturePacker**: `Design_*.xml` (`<TextureAtlas imagePath="*.png">` + `<SubTexture name= x= y= width= height=>`, cabecera "Created with TexturePacker codeandweb.com") + **ficheros `.atf`** binarios (cabecera `ATF\0`+versión; 134 en total; variantes "Gradation_Rightwhite/Downwhite" = fondos degradados). Los `.png` referenciados **no están sueltos** (solo 2 PNG en todo el árbol) → los píxeles del atlas van en el `.atf` o embebidos en el `.swf`. Los fondos se referencian como assets: `appsMenu001_t1BackGround_img` (component `GeneralImage`), clases `*Assets` en `resource.design.VIEW_MODE_*` (`AppsAssets`, `AndroidAutoAssets`), tema `BasicTheme`/`defaultTheme`. Otros recursos: `resource/dayNightMode/` (tema día/noche), `resource/allWords/` (textos multilingüe jp-ja/jp-en/us-fr/us-en/us-es), `resource/TextFormat/`.
- **Cómo cambiar fondos [I]:** sustituir los assets de diseño (`resource/design/VIEW_MODE_*/` `.atf`/`.xml`, atlas TexturePacker — requiere decodificador/editor de `.atf`) o editar el `.swf` (tooling Flash/AIR). El tema día/noche (`dayNightMode/`, Feathers `BasicTheme`) es la palanca de apariencia más accesible; la UI HTML de MySubaru/SmartAccess (`localhtml` + js/css/images) es la superficie más abierta (pero es una app concreta, no el HMI general).
- **Fondo de pantalla localizado exactamente [V]:** `resource/design/home/Design_Home.atf` (**4 MB**) + `Design_Home.xml` — el atlas declara `imagePath="Design_Home.png"` con SubTextures: **`Home_Background_Top` (800×480)**, **`Home_Background_Bottom` (800×480)** (= resolución de pantalla), `Home_Background_Caution_Base` (400×240), `Home_St33_TYT_Background_*`, e iconos `Home_SwIcon_AM/Android/Apps/AUX/AVH/BSD_RCTA/Add…` con estados `_nml/_dis/_exe/_dec` (normal/deshabilitado/pulsado). También `Design_Home_1.atf` (4 MB) y `Design_Home_2.atf` (1 MB). **En total 132 atlas `Design_*.xml`** repartidos por `resource/design/`, **con variantes por grade del vehículo** (`High/`, `Mid/`, `High_plus/`, `HIGH_MID_GRADE/` — p. ej. `VIEW_MODE_ANDROIDAUTO/HIGH_MID_GRADE/`). `.atf` = **Adobe Texture Format** (firma `ATF\0`; payload con bloques comprimidos, repetitivos en zonas planas = fondos degradados) — formato de texturas de AIR/Stage3D/Starling, consistente con el stack Feathers.
- **Ruta de sustitución concreta [I]:** decodificar el `.atf` (Adobe AIR SDK: `png2atf`/`atfencode` son los codificadores oficiales; el formato está documentado en el ecosistema Starling) → PNG → editar el SubTexture `Home_Background_Top/Bottom` → re-empaquetar el atlas con TexturePacker → **re-codificar a `.atf`** y sustituir el fichero (manteniendo el `.xml` de atlas coherente). Firmware mod: sustituir `Design_Home*.atf` en la partición correspondiente.
- **Recursos de fondo concretos:** `usr/etc/smartaccess/sdl/hmi/img/SDL_BG.png` (fondo de Starlink/SDL), `usr/etc/mysubaru/localhtml/Test_Server_localhtml/LocalContents/images/localbg.png` + `js/`/`css/` (la UI de **MySubaru/SmartAccess es HTML/JS/CSS/PNG** — más accesible, pero es la app MySubaru, no el HMI principal).

**Ajustes de apariencia que SÍ existen (no son fondos):** `SystemSetting`: `LineColor`, `IconLanguage`, `SenceLevel`, `SetKeyLayout`, `SetKeepScreen`. `VehicleCustomization`: `DspInfo_AmbientLighting`, `DspInfo_AutoLightSensitivity`, `DspInfo_GreenLight` (iluminación/color). `Personalize`: perfiles de conductor (`CurrentProfile`, `DriverProfileInfo`) — no fondos.

**Factibilidad [I]:** "cambiar los fondos de pantalla de la radio" = **reemplazar/parchear los recursos de las vistas HMI** (`.swf`/`.xml` en `hmi_contents`) o los PNG de fondo (SDL/MySubaru). El HMI lo dibujan `windowrouter`/`ViewManager` (Linux) + `AnimationManager`/sistema de ventanas (QNX). No hay función "set wallpaper"; los fondos están **incrustados en los recursos de vista**. Personalizar = mod de recursos (sustituir `.swf`/`.xml`/`.png`), que es modificación de firmware, no una llamada a API. La superficie **más accesible** es la UI HTML de MySubaru/SmartAccess (`localhtml` + js/css/images), pero es una app concreta, no el HMI general.

---

## Resumen para personalizar la radio

| Objetivo | ¿Se puede? | Por qué / cómo |
|---|---|---|
| **AA inalámbrico** | **La GR86 no; el Subaru CP1.5 sí** → portar [V] | La GR86 solo hace AA por USB (AOAP/AOA), sin transporte WiFi/TCP. Pero el paquete Subaru **CP1.5 (FM1W)** trae el stack inalámbrico (`libaauto-tcp-transport.so` + `libTelWifiServicesvcontainer.so` + `WifiReconnectingStatus`). Misma familia hardware (ADIT/CP1) → portar es la vía. Ver `2026-12-16-aa-inalambrico-cp15-subaru.md`. |
| **Pintar en el clúster** | **Solo vía datos existentes o mod** [I] | `MIDDraw` (GLES) es un renderer fijo de iconos/gauges/layouts. Sin API de "dibuja esto". Vía limpia = alimentar `MeterAppSvc`/`libdispmet`; vía mod = parchear `MIDDraw`. |
| **Fondos de pantalla** | **Solo mod de recursos** [I] | Los fondos son las vistas HMI (`.swf`/`.xml` en `hmi_contents`) + PNG de fondo (SDL/MySubaru). Sin API "set wallpaper". Personalizar = sustituir recursos. La UI HTML MySubaru/SmartAccess es la superficie más accesible. |

**Conclusión honesta:** las tres ideas de personalización chocan con el diseño cerrado de la HU: el AA es solo por cable, el clúster es un renderer fijo sin API de dibujo libre, y los fondos están incrustados en recursos de vista sin API de cambio. Lo que **sí** hay es: (a) el stack AA por cable completo (funciones listadas), (b) los caminos de datos del clúster (iconos/gauges/layout vía `MeterAppSvc`/`libdispmet`), y (c) los recursos de vista/fondo identificables (`.swf`/`.xml`/`.png`) para un mod. Cualquier personalización profunda requiere **modificar el firmware** (recursos o código), no invocar funciones de servicio — y conlleva riesgo (la HU puede no arrancar; keep un dump original, cf. CONTRIBUTING §5).
