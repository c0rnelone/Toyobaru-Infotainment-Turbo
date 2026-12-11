# Toyobaru Infotainment Turbo

Proyecto colaborativo para estudiar y modificar el firmware de la radio (head unit) del Toyota GR86 / Subaru BRZ.

> ⚠️ Trabajo experimental. Modificar el firmware puede dejar la radio inservible. Hazlo bajo tu responsabilidad y guarda siempre un volcado del original.

## Estructura

Para retomar la investigación, empieza por la [muestra Outback CP1 y sus evidencias](docs/2026-12-11-firmware-cp1-outback.md), el [RE del updater y oracle DLT del GR86](docs/2026-12-11-re-firmware-cp15-gen6-y-oracle-gr86.md), los [hallazgos del instalador USB](docs/2026-12-11-instalador-usb-hu-hallazgos.md) y el [roadmap y backlog](docs/2026-12-10-estado-investigacion-firmware-custom.md#roadmap-y-backlog-al-11-de-diciembre). El firmware específico CP1 Lite de GR86/BRZ sigue pendiente.

| Carpeta    | Contenido |
|------------|-----------|
| `docs/`    | Notas: hardware, particiones, accesos (UART, USB, JTAG), hallazgos |
| `tools/`   | Scripts para extraer, desempaquetar y reempaquetar el firmware |
| `patches/` | Modificaciones sobre el firmware original |
| `dumps/`   | Volcados del firmware. **No se suben a git** (pesan mucho y tienen copyright); se comparten aparte |

## Cómo colaborar

Lee [CONTRIBUTING.md](CONTRIBUTING.md). Resumen:

1. Crea una rama: `git switch -c tu-nombre/tema`.
2. Sube tus cambios y abre un Pull Request.
3. Apunta en `docs/` el modelo, la versión del firmware y la región de tu radio.
