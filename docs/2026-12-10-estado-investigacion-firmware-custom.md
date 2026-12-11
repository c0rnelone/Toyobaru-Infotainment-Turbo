# Estado de la investigación: firmware custom para la radio del GR86

10 de diciembre de 2026

Síntesis del estado actual del proyecto y hoja de ruta por fases. Complementa a
`2026-12-10-investigacion-plataforma-denso-gr86-brz.md` (plataforma software y versiones),
que sigue siendo la referencia de componentes.

Objetivo: firmware custom para la head unit del GR86 (2ª generación). Valoración del equipo:
factible, pero es un proyecto de semanas, no de una tarde.

## Roadmap y backlog al 11 de diciembre

El equipo dispone del [Outback CP1 V13 extraído y documentado](2026-12-11-firmware-cp1-outback.md). La obtención de una muestra CP1 general está resuelta. Para GR86/BRZ falta el paquete CP1 Lite específico. El diagnóstico de la unidad estudiada identifica Apollo Lake y un host QNX con Linux invitado. La pila gráfica del Outback incluye AIR y Qt; queda abierta la distribución de funciones en el GR86.

| Orden | Objetivo pendiente | Resultado que permitirá cerrarlo |
|---:|---|---|
| 1 | Analizar el arranque de AIR y los gráficos originales | Secuencia documentada desde systemd hasta AIRPlayer, la primera vista y su superficie en Weston. |
| 2 | Comprender las interfaces entre aplicaciones y servicios | Trazado de una vista hasta su servicio, con entradas, salidas y evidencias por capa. |
| 3 | Preparar un entorno virtual aislado y reproducible | Receta versionada de un entorno de PC con dependencias identificadas y prueba repetible desde cero. |
| 4 | Ejecutar una primera aplicación gráfica propia | Una ventana de prueba muestra un valor simulado con unidades en el entorno aislado. |
| 5 | Investigar las interfaces de telemetría | Catálogo de señales con fuente, unidad, validez y disponibilidad; contraste del proveedor simulado con una fuente real autorizada de solo lectura. |
| 6 | Obtener y comparar CP1 Lite de GR86 y BRZ | Procedencia, modelo, referencia, mercado, versión y hash de cada paquete; comparación de inventarios con CP1. La búsqueda puede avanzar en paralelo. |
| 7 | Investigar instalación autorizada y reversible | Procedimiento respaldado por documentación del fabricante con alcance, permisos y recuperación identificados, antes de plantear pruebas físicas. |

Las notas siguientes conservan la valoración del 10 de diciembre. Las atribuciones sobre el mecanismo de RankTec, la disponibilidad de funciones inalámbricas y el acceso al firmware eran hipótesis o referencias de terceros. Para el estado vigente, usar el roadmap y las evidencias del 11 de diciembre.

## Valoración inicial del 10 de diciembre

Verificado el 10 de diciembre de 2026 por el equipo.

- **Unidad Denso con Linux**, HMI basado en Qt: el paquete de software libre (OSS) que publica
  Denso muestra Qt modificado por Fujitsu.
- **Identificación de la unidad**: parte Toyota `86140-18xxx`, versiones de firmware tipo
  `T41CMM101-880`. Actualizaciones oficiales hasta la **v14** (TSB de 2025), instalables por
  OTA (Wi-Fi) o USB.
- **Paquete oficial de actualización**: `rb_update_2025_GR86_HU_A_14.zip`, con 3 archivos.
  Se pone en un USB formateado en NTFS y se flashea desde el menú de actualización de la
  unidad. Solo descargable del **portal T3 de Toyota** (requiere acceso de dealer; desde
  servidor da timeout). No se ha encontrado mirror público en foros.
- **Denso solo publica componentes OSS** (~500 MB: Qt, OpenSSL, códecs, libs de Linux), nunca
  el código de las aplicaciones de la unidad. Su servidor bloquea descargas automatizadas
  (403 de Akamai); funciona desde navegador normal.
- **El hardware ya trae CarPlay y Android Auto inalámbrico**. Las unidades chinas equivalentes
  lo traen activo (con CarLife); Toyota/Subaru simplemente no lo habilitó por software.
- **Cable dedicado HU↔cuadro de instrumentos** para los textos de navegación y de canciones.
  RankTec lo hackeó para modificar el cluster.
- **1ª generación (Touch & Go, QNX)**: un miembro de GT86Club creó un flasher custom por USB
  y descubrió que Toyota solo firmaba la primera parte del ISO, no el contenido. Sus notas
  estaban en un wiki de Oulu que ya no existe.

## Herramientas montadas (11-dic-2026)

- **Sonda iAP2 en la Pi 4 (`ota-pi`)**: servicio `iap-sniff` activo y habilitado — gadget
  FunctionFS 0x05AC:0x12A8 (interfaz 0xFF/0xFE/0x02, bulk 0x01OUT/0x81IN) listo para
  enchufarse al puerto de datos de la HU y registrar todo lo que envíe. Gadget MSC de
  enumeración (SanDisk 0781:5567) disponible como alternativa (`msc-gadget.service`,
  deshabilitado para dejar libre el UDC).
- **FunctionFS en RPiOS 6.18 funciona** — el fallo fue de uso, no de kernel: crear
  `functions/ffs.<n>` antes de montar (el fs se registra perezosamente), blob de
  descriptores sin descriptor de config, endpoints como `ep1`/`ep2`..., y cuidado con
  dwc2 que tras muchos bind/unbind necesita reboot.

## Lo que NO está confirmado

- **No hay ingeniería inversa pública de la 2ª generación**. RankTec es el único que la ha
  modificado (meses de trabajo, producto comercial cerrado) y aún no hay reviews que lo
  verifiquen por gente externa.
- El SoC de la 2ª gen **apunta a x86-64 Intel Apollo Lake**, no ARM: el paquete OSS de Denso
  (ver `docs/2026-12-10-investigacion-plataforma-denso-gr86-brz.md`) compila con etiqueta
  `corei7_64`, defconfig `apl_x86_64_abl_defconfig` y drivers i915/IPU4. La sospecha inicial
  de Renesas R-Car queda descartada salvo prueba en contrario; el modelo exacto se
  confirmará abriendo una unidad (Fase 3). **Implicación gorda: un volcado analizable en un
  PC x86 y quizá entorno de pruebas emulado.**
- El formato, firma y cifrado de los 3 archivos del paquete oficial no se han analizado:
  falta el zip (bloqueo actual del proyecto).

## Fases (riesgo creciente)

### Fase 0 — Cero riesgo: modos de servicio y sniffing

- Mapear el **dealer mode** (`TUNE` pulsado 6 veces + ambos lados de `SEEK` a la vez):
  incluye **Vehicle Signal** (datos CAN en vivo) y **Diagnostics Recorder** (logs).
- Con OBD (OBDLink LX / Vgate) + TechStream se puede leer live data e incluso escribir
  configuraciones; el módulo OBD de RankTec demuestra que es posible.
- **Sniffing de la OTA**: conectar la HU a un hotspot propio con proxy (mitmproxy) para ver
  endpoints, certificados y certificate pinning del servidor de actualizaciones. Si no hay
  pinning (o se esquiva), la propia descarga nos captura el paquete de actualización:
  sería la Fase 1 sin necesitar acceso al portal T3. La HU lo pide sola cuando detecta
  update nuevo; los endpoints de los boletines T-SB/15-297-22R llevan la versión en la URL,
  así que quizá se puedan reproducir a mano.

### Fase 1 — Piedra Rosetta: el paquete oficial

Conseguir el zip oficial (portal T3 vía dealer o foros tipo ft86club) y analizarlo:
formato de los 3 archivos, firma, cifrado y magic del filesystem (binwalk). Los diffs entre
versiones sucesivas revelan qué cambia y qué se puede tocar.

### Fase 2 — Vector USB (mayor valor)

La HU tiene un daemon de instalación que lee el USB (así funcionan las actualizaciones
oficiales). Si el manifiesto o la firma resultan débiles (como en la 1ª gen, donde solo se
firmaba la cabecera del ISO), se pueden construir paquetes propios. Probablemente es el
método que usó RankTec.

### Fase 3 — Hardware con unidad sacrificial

Comprar una unidad usada (~100–300 €). Abrirla e identificar SoC (¿qué modelo exacto de
Apollo Lake?), eMMC,
pads UART (TTL 3,3 V → ¿consola del bootloader — en x86 será UEFI/EDK2, no U-Boot?) y JTAG. Volcado de eMMC → Ghidra / binwalk.

Rutas de volcado (de menos a más invasivas), todas sin verificar en esta unidad:

1. **Consola del firmware/serial**: si los pads UART dan consola en el bootloader (shell
   UEFI), volcado por red o serie. El volcado completo por UART es lento (horas por
   partición grande).
2. **Download mode del SoC**: en x86 no hay ROM-loader por USB como en R-Car; la vía x86
   es consola serial/EDK2 shell, o directamente leer la eMMC/SPI con programador. Los pines
   de boot mode y bloqueos (Intel BootGuard/AFS) se evaluarán al abrir la unidad.
3. **Chip-off de la eMMC**: desoldar el chip BGA153 y leerla con programador (RT809H,
   EasyJTAG + adaptador eMMC). El volcado más completo, pero arriesga la placa y exige
   reballing para devolverla a servicio.

Inconvenientes posibles: RPMB bloqueado o cifrado de las particiones (dm-crypt/TEE).
Precedente tranquilizador: la 1ª gen solo firmaba la cabecera del ISO, lo que sugiere que
Toyota/Denso no usan cifrado agresivo — pero es inferencia, no está comprobado en la 2ª gen.

### Fase 4 — Cluster

Pinzar el cable HU↔cluster y snifear su protocolo. Así modificaron layouts y boot animations.

### Fase 5 — Wireless CarPlay / Android Auto

Con el firmware extraído, buscar la flag que desactiva CarPlay/AA inalámbrico y probar a
activarla vía dealer mode o TechStream.

## Riesgos

- **Garantía**: Toyota puede rechazar reclamaciones relacionadas con la HU.
- **Brick**: los flashes duran ~2 h y son sensibles a la alimentación. Usar cargador, nunca
  la batería sola.
- **Seguro**: posible problema en un siniestro vinculado al vehículo modificado.
- Regla del equipo: no tocar la unidad del diario hasta tener la sacrificial, y cumplir
  CONTRIBUTING.md §5 (volcado completo del original antes de flashear nada).

## Unidades conocidas

| Unidad | Región | Versión de software HU | Cómo se leyó | Fecha |
|--------|--------|------------------------|--------------|-------|
| GR86 (diario de Ian) | Europa | `TG7CMM130-680` | Menú «Información del sistema» de la HU | 10-dic-2026 |

Pendiente de confirmar: si `TG7CMM130-680` es la versión base a la que apunta el update
oficial `..._HU_A_14` (es decir, si esta unidad tiene la v14 pendiente o ya la tiene).

## Próximos pasos propuestos

1. Preparar el checklist de dealer mode + sniffing OTA (Fase 0, cero riesgo, se puede hacer
   ya en el coche).
2. Seguir buscando el zip oficial o un mirror (Fase 1 es el cuello de botella).
3. Vigilar las reviews públicas de RankTec como validación externa del vector USB.
