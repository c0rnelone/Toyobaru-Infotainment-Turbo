# Fase 0: checklist de dealer mode y captura OTA

10 de diciembre de 2026

Guía operativa para la Fase 0 (cero riesgo) de `2026-12-10-estado-investigacion-firmware-custom.md`.
Nada de esto escribe en la unidad: solo observar.

## A. Captura OTA (objetivo: host de actualización y, si hay suerte, el zip)

### Materiales

- PC con Linux y salida a Internet por cable.
- Adaptador WiFi USB con modo AP (hostapd, controlador nl80211; p. ej. RTL8812AU o ath9k, ~20 €).
- Nada en el coche: el coche solo tiene que estar en rango de la señal.

### Expectativa realista (importante)

La HU no admite instalar una CA propia, así que **no se puede descifrar su TLS** con
mitmproxy. El valor de esta captura es:

1. **Búsquedas DNS** de la HU (van en claro): revelan los nombres de host que consulta.
2. **SNI** de cada ClientHello TLS (también en claro): host exacto de cada conexión.
3. Con el host, **intentar reproducir las URLs desde el PC** con `curl`: si el servidor no
   autentica (habitual en CDNs de actualizaciones), el paquete cae sin más.

### Pasos

```bash
cd tools/ota-capture
sudo ./setup-ap.sh wlan1 none            # AP "toyota-ota" AISLADO (recomendado primero: sin salida a Internet, la HU no puede descargar nada)
sudo ./setup-ap.sh wlan1 enp3s0          # alternativa: AP con Internet (necesario solo para capturar la descarga real en la sacrificial)
sudo ./capture.sh wlan1                   # tcpdump a .pcap con marca de tiempo
# En la HU: Ajustes > Wi-Fi > conectar "toyota-ota" > menú de software > buscar actualización
./analyze.sh capturas/XXXX.pcap           # hosts DNS + SNI
```

En modo aislado (`none`) toda DNS responde a nuestra IP: además de los nombres, el pcap
revela el **puerto** que usa el cliente de update y si la HU rechaza nuestro certificado
auto-firmado (nos dice si valida CA de sistema o hace pinning). El modo con Internet solo
debe usarse cuando queramos deliberadamente la descarga, idealmente con la sacrificial.

Si el firmware de la HU ya es el último, hará el check pero no descargará: verás solo las
consultas (aun así revelan el host). La descarga real se dispara con una unidad sacrificial
con firmware antiguo.

### Qué registrar después

- Host(s) y rutas visto(s), con marca de tiempo y versión de firmware de la HU.
- Resultado de los `curl` de reproducción (código HTTP, tamaño, SHA-256 de lo que baje).
- Nota en `docs/` con el resultado (no subir el pcap ni el zip a git: CONTRIBUTING §3).

## B. Mapeo del dealer mode

Entrada conocida: `TUNE` 6 veces + presionar ambos lados de `SEEK` a la vez.

1. Entrar con el coche parado. Anotar **pantallas, nombres de menú y valores** (fotos).
2. **Vehicle Signal**: recorrer todas las señales visibles con el motor a régimen de
   ralentí; anotar cuáles cambian en vivo.
3. **Diagnostics Recorder**: ver cómo se exportan los logs (¿a USB?), qué contienen,
   cuánto retienen. **Revisar antes de compartir ningún log: puede llevar VIN/series.**
4. Probar si hay más menús ocultos con otras combinaciones (volúmenes, HOME…). Cambiar
   cosas del modo dealer sin apuntar el valor anterior NO: documentar antes de tocar.

## C. OBD (preparación, para cuando toque)

- Interfaz OBD pasiva primero (OBDLink LX / Vgate + app) para confirmar lectura de live
  data antes de plantearte TechStream ni escrituras de configuración.
- Regla: cualquier escritura requiere tener documentado el valor original.

## Riesgos

Ninguno de los pasos A–C escribe en la HU. Aun así: batería del coche para la sesión del
dealer mode (radio encendida 20+ min) — con cargador conectado si la sesión se alarga.
