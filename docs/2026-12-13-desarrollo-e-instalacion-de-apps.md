# Desarrollo e instalación de apps en la HU Denso CP1 (GR86) — estado del arte

**13-dic-2026.** Unidad: Denso CP1, GR86 2023, firmware `TG7CMM130-680`. Ground truth de anatomía:
rootfs CP1.5 Subaru montado `ro` (misma familia; el GR86 concreto sigue sin paquete base). Fuentes:
investigación de la mañana (update granular), informe del mecanismo iAP2 (Opus) y toolchain AIR.

Convención: **[V]** verificado hoy (rootfs/DLT/herramienta propia) · **[I]** inferido · **[GAP]** sin datos.

---

## 1. Qué es una «app» en esta HU (VERIFICADO — el hallazgo estructural)

No hay registro declarativo de apps. La arquitectura es:

- **Un único proceso AIR** (`AIRPlayer 3.8.0.1520`, x86-64, build bespoke 2021) lanza
  `Director20FHI-app.xml` como usuario `ivilinux` bajo Weston.
- **Director** (SWF v21 de ~155 MB, robotlegs + Feathers + Starling) carga en su mismo proceso las
  **56 vistas `VIEW_MODE_*.swf`** (v21/v17, FWS/ZWS) vía Loader/ApplicationDomain.
- El **menú de apps** es AS3 compilado con botones Feathers hardcoded (CarPlay/AndroidAuto activos;
  Starlink/TravelLink deshabilitados; **MySubaru oculto**), con textos XLIFF e iconos ATF cargados en
  runtime.
- **9 ANE sin firmar** dan acceso nativo (uno con `CommandExecution → system()`).
- Capas aparte: servicios Linux del guest, vcontainer services en QNX (~516 ficheros extraídos de
  `basefs.ifs`/`early.ifs`), y particiones de datos con estado propio.

**Implicación**: añadir una app de HMI = meter un SWF/XML nuevo en la imagen **LRFS** y (opcionalmente)
retocar el menú compilado. No existe un canal «instala este swf suelto».

## 2. Qué se puede flashear granularmente hoy (VERIFICADO, DLT de la unidad real)

`Mvup_regist_verup_tsk` registra **13 verup_kinds** (1,2,3,4,5,7,8,11,16,17,19,20,21). Los 9 con
report de versión en el export del 13-dic:

| kind | soft_name | pack | ver_before | interpretación |
|---|---|---|---|---|
| 1 | NAVIHVOS | NAVI | TG7CMM130-680 | SO host QNX + hipervisor + boot chain |
| 2 | NAVILRFS | NAVI | TG7CMM130-680 | rootfs Linux guest (`/dev/vda` o `/dev/vdb`) |
| 3 | NAVIQRFS | NAVI | TG7CMM130-680 | rootfs QNX (`/dev/vdk`; slots A/B) |
| 4 | (vacíos) | — | F41CHV081-280 | **núcleo VCPU** (ECU del vehículo; `LOADING_VCP.KWI`) |
| 8 | CLARION | CLARION | 100023 | **ampli/procesador de audio** (dominio AUDIO → `LOADING_ADP.KWI`) |
| 11 | NAVIGNSS | NAVI | TG7CMM130-680 | software GNSS |
| 16/17/21 | NAVI*LDIFF | NAVI | TG7CMM130-680 | componentes DELTA (RedBend, vía OTA) |

El manifiesto `REPRO_MNG.csv` (assy `468700490*`, wildcard verificado en hardware) define **9 dominios**
(CSV → fichero → subcarpeta + `HASHLIST.DAT`), **sin short-circuit entre dominios** (VERIFICADO en
vivo: MSOC fallaba y AUDIO se procesó igual). Destacados: MSOC (`ALLUPD-NAVI.pkg`, el update completo,
riesgo ALTO), VCPU (`LOADING_VCP.KWI`, ECU, medio-alto), AUDIO (`LOADING_ADP.KWI`, medio), GRC
(Gracenote, **única vía que escribe en partición rw sin tocar rootfs**, riesgo BAJO).

**Veredicto**: el updater es inherentemente granular **por dominio** (KWI/GRC/MAP por separado, y
grupos independientes dentro del pkg). Pero **para añadir una app de HMI no hay granularidad oficial**:
vive en LRFS y la unidad mínima de escritura real es la imagen LRFS entera (reconstruida). Es
exactamente el hueco que RankTec vende rellenar.

## 3. Ranking de vías para añadir/modificar UNA app sin update completo

| # | Vía | Riesgo | Esfuerzo | Estado |
|---|---|---|---|---|
| 1 | Dominio AUDIO: KWI único (kind 8) | BAJO-MEDIO | Bajo — formato mapeado, gate 3 superado en esta HU | Solo detección probada; exige KWI GR86 real |
| 2 | Dominio GRC: Gracenote DB | BAJO (data partition) | Bajo-medio — falta el nombre exacto en GR86 | Sin probar (oráculo barato) |
| 3 | **RankTec Key + captura USB/WiFi** | bajo (producto comercial) | Bajo (compra + sniffer) | Atajo empírico DEFINITIVO |
| 4 | MSOC monogrupo NAVILRFS (rebuild de la imagen Linux, resto byte-idéntico) | ALTO (sin zip oficial no hay vuelta atrás; A/B solo en QRFS) | Medio — pipeline offline VERIFICADO | Falta pkg base GR86 |
| 5 | iAP2 responder → EAP/FileTransfer + fuzz | Medio | Alto (semanas) | Responder construido; sink de código no existe |
| 6 | KEY_REVOKE/hashlist para ficheros sueltos LRFS | — | — | **DESCARTADO** (no hay target de fichero suelto) |

## 4. Por qué iAP2 no instala (resumen — detalle en el doc de la sesión #7)

Triple convergencia verificada: **broker sin escritura** (FileTransfer solo transfiere blobs tipados,
la Media Library persiste DB pero no instala) + **updater sin enganche iAP2** (contradicho con fuerza)
+ **whitelist estricta de protocolos EAP** (test 0x7F: `Invalid iAP2ExternalAccesoryProtocolIdentifier`).
Las apps EAP (NaviCon/Aha) son pasivas. La hipótesis mejor apoyada del mecanismo RankTec es **(f):
composite** (iPod para activación + MSC que el updater detecta), confirmado en la sesión #7.

## 5. Toolchain para fabricar apps AIR (VERIFICADO — hola mundo compilado y ejecutado en la VM)

- **Estado del arte 2026**: AIR pasó de Adobe → Harman (2019) → **Wipro** (SDK comercial con fee). La
  vía **gratuita, oficial y verificada** es el **archive de Adobe AIR 32** (`airdownload.adobe.com`
  aún lo sirve): `AIRSDK_Compiler.zip` (mxmlc/amxmlc/compc + XSD, scripts Unix) + JDK ≥11.
- **Objetivo de compilación exacto**: AIR 3.8 ↔ Flash Player 11.8 ↔ **SWF v21** →
  `amxmlc -swf-version=21` produce SWF v21 idéntico en formato a los de la HU en <1 s. El namespace
  del app.xml se queda en 3.8. **No hacen falta certificados** (este runtime acepta ANE/SWF sin firmar).
- **Editar el menú**: **FFDec 26.6.0** decompila los SWF reales y exporta proyecto VS Code
  recompilable; la vía segura es patch quirúrgico de scripts (`-importScript`) reutilizando los botones
  ya compilados (MySubaru oculto, iconos CarLife/WeLink/RoadAstc ya en los atlases).
- **Alternativas libres** (Apache Flex 4.16.1, Royale, Haxe/OpenFL) existen y compilan SWF v21, pero
  cambian de stack; no son necesarias.
- **Test fiel sin HU**: `/dev/kvm` existe en la VM → lab QEMU-KVM con el guest Linux CP1.5 real
  (conf del repo sparkcyf/subaru-denso-tools + bzImage recuperable del pkg de ensayo) corriendo el
  AIRPlayer 3.8 auténtico.
- **Dónde encaja**: el toolchain resuelve la mitad «fábrica»; la mitad «instalación» sigue siendo el
  rebuild de LRFS por el updater (pipeline operativo offline; cuello = paquete base GR86, vía de
  extracción definida en el doc de la sesión #7: Plan A llave / Plan B UART).

## 6. Corrección de datos previa

El informe anterior decía «112 apps VIEW_MODE_*.swf». **Conteo real [V]**: `/usr/etc/hmi_contents/`
tiene 117 entradas = 56 SWF + 56 XML + Director20FHI + 3 dirs (resource/, design/, extdir/). Las
«112 apps» eran 56 SWF + 56 XML contados como entradas.
