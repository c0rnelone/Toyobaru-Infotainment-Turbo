# Toyobaru Infotainment Turbo

Proyecto colaborativo para estudiar y modificar el firmware de la radio (head unit) del Toyota GR86 / Subaru BRZ.

> ⚠️ Trabajo experimental. Modificar el firmware puede dejar la radio inservible. Hazlo bajo tu responsabilidad y guarda siempre un volcado del original.

## Estructura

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
