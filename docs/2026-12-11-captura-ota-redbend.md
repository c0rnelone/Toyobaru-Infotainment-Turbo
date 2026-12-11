# Captura OTA en vivo: la radio habla con RedBend

11 de diciembre de 2026

Primera captura OTA real desde nuestra radio (ver registro de versiones en
`2026-12-10-estado-investigacion-firmware-custom.md`). Montaje: Pi 4 como AP aislado
con sumidero DNS (`tools/ota-capture`, servicio `ota-ap`), radio conectada a él.
Fotos y pcap NO se suben a git (llevan MAC e identificadores de la unidad).

## Verificado con la captura

- **Backend OTA**: `prod2nd2018.m45asterope.redbend.com`. El dominio sigue existiendo:
  sirve tras Cloudflare (172.64.145.194 / 104.18.42.62) con certificado válido
  `CN=*.m45asterope.redbend.com` (Starfield). La raíz responde **404**.
- **La radio resuelve el nombre y va directa al 443** (4 reintentos TCP si no hay
  respuesta). En DHCP se identifica con hostname `TOYOTA`; su MAC es del rango
  `00:C0:59` (OUI **DENSO**, otra confirmación del fabricante).
- **Pila TLS antigua** (coherente con 2018): máximo TLS 1.2 (sin 1.3), suites estilo
  OpenSSL 1.0.x con SCSV de fallback, envía **SNI en claro**.
- **Valida el certificado del servidor**: acepta nuestro handshake completo con un
  auto-firmado hasta Finished, y aborta justo después con un alert cifrado
  (comprobación a nivel de aplicación). No es un cliente que trague cualquier certificado.
- **La radio alcanza el backend real desde Europa y el canje completo funciona**: con el
  AP en modo Internet (IP europea), handshake TLS con el certificado real OK y un
  intercambio de ~10 kB enviados (probable manifiesto de dispositivo) y ~3,2 kB
  recibidos. La pantalla mostro entonces «No hay ninguna actualizacion de software nueva
  disponible». CORRECCION importante: el mensaje previo «error en la descarga» era el
  fallo generico de red/TLS contra nuestro sumidero, NO evidencia de update pendiente.
  El canal OTA esta vivo a nivel de protocolo en UE; el backend responde «nada para ti».
- Contexto de foros (gr-zoo, sin verificar por nosotros): usuarios **UE/UK reciben
  "no update available"** — el backend de RedBend responde 404 a sus comprobaciones,
  mientras que en USA las unidades sí recibían los OTA. El servicio podría estar
  muerto o solo activo para Norteamérica.

## Paquetes oficiales (Fase 1)

- Boletín T-SB-0110-24 Rev1 (NHTSA MC-11012728 / MC-11028710) documenta la cadena
  v11→v14 y los archivos: `rb_update_2022_GR86_HU_A_11.zip` … `rb_update_2025_GR86_HU_A_14.zip`
  (zip con 3 archivos; USB NTFS → menú de update).
- El enlace del boletín apunta al portal de concesionario:
  `https://t3.tms.toyota.com/t3Portal/calibration/rb_update_2025_GR86_HU_A_14` —
  requiere login T3 (USA) y **no es alcanzable desde IP europea** (timeout desde
  residencial y desde datacenter; no probado desde IP estadounidense).
- La web pública `toyota.com/firmware-updates/download` (plataforma SDP de
  telematicsct.com) tampoco responde desde Europa — y parece cubrir las unidades
  T-MAX, no la Denso del GR86.

## Pendientes de probar (siguiente sesión de captura)

0. **Sin certificado de cliente**: probado con servidor `-Verify 2` — la radio responde
   «peer did not return a certificate» en los 4 intentos. No hay autenticación TLS mutua:
   cualquier autenticación del API RedBend (si existe) va a nivel de aplicación.
1. ~~Certificado de cliente~~ ✅ hecho (ver punto 0).
2. **Comprobación de hostname**: con una cadena válida (LE) pero CN de otro dominio,
   distinguir si valida solo cadena o también hostname.
3. **Sumidero OFF + Internet real** desde la AP: ver qué responde de verdad el backend
   de RedBend a la radio de un usuario europeo ("no update available" vs descarga).
4. Conseguir el zip vía T3 con acceso de concesionario en USA (o mirror de foros) —
   sigue siendo el cuello de botella para la Fase 1.
