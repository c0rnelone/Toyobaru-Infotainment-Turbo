# Investigación de la plataforma Denso del Toyota GR86 y Subaru BRZ

10 de diciembre de 2026

Investigación colaborativa sobre la unidad multimedia original del Toyota GR86 y el Subaru BRZ de segunda generación. El primer objetivo es ejecutar una aplicación de prueba en un PC con datos simulados.

## Estado de la investigación

Actualización del 11 de diciembre: ya está inventariada una [muestra extraída del Outback CP1](2026-12-11-firmware-cp1-outback.md), y los registros del GR86 identifican Apollo Lake. Los apartados siguientes recogen el análisis previo de fuentes OSS; la comparación con una imagen específica CP1 Lite sigue pendiente.

Esta síntesis recoge el análisis del chat «Investigar radio GR86». Las versiones corresponden a materiales publicados por Denso según ese análisis. Falta contrastarlas con el firmware de una unidad identificada por referencia OEM, versión y mercado. El equipo aún no dispone de una imagen reproducible del sistema.

## Publicaciones de 2022 y 2023

El análisis contó 186 nombres de archivo distintos por año, con 179 comunes (96,2 % de cada inventario). La comparación se hizo por nombre. Queda pendiente comparar el contenido por hash.

## Plataforma y servicios

| Componente | Versión o tecnología |
|--------|--------|
| Arquitectura | x86-64 |
| Plataforma de compilación | corei7_64 |
| Sistema de construcción | BitBake / OpenEmbedded |
| Plataforma multimedia | ADIT / GENIVI |
| Kernel Linux referenciado | 4.9.52 |
| Biblioteca C | glibc 2.24 |
| Gestor de servicios | systemd 230 |
| CommonAPI C++ | 3.1.10.1 |
| CommonAPI D-Bus | 3.1.10.4 |
| SOME/IP | vsomeip 2.7.0 |
| GStreamer | 1.10.2 |
| PulseAudio | 9.0 |
| Bluetooth | BlueZ 5.41 |
| Gestor de red | ConnMan 1.33 |
| BusyBox | 1.24.1 |
| Contenedores | LXC 2.0.6 |
| Gestor de paquetes | OPKG 0.3.3 |
| Node Startup Controller | 1.0.2 |
| Node State Manager | 2.0.0 |
| Node Health Monitor | 1.3.5 |

La etiqueta de compilación corei7_64 identifica un destino x86-64. El modelo físico de CPU está pendiente de identificación. El Makefile de linux.tar.bz2 sitúa el kernel publicado en 4.9.52. En arch/x86/configs/ se localizaron configuraciones apl_x86_64_abl_defconfig, qnx.config y pcsim_x86_64_defconfig. Esta última es una pista para construir un entorno de PC. Los materiales también referencian QNX 7.0.0. La distribución de funciones entre Linux y QNX en cada variante sigue abierta.

## Pantalla y aplicaciones

| Componente | Versión |
|--------|--------|
| Wayland | 1.13 |
| Weston | 2.0 |
| Wayland IVI Extension | 2.0 |
| Mesa / Wayland EGL | 13.0.6 |
| GStreamer Wayland Sink | 1.10.2 |
| Controlador gráfico Intel i915 | Código disponible |
| Intel IPU4 | Código disponible |

El archivo fj_opensource.20180712.tgz contiene directorios Qt5.3.2/ e inspirium-browser/. El análisis identificó Qt Declarative, Quick Controls, Multimedia, WebKit y WebSockets. QML es un candidato para el prototipo. Para saber si ese prototipo sería compatible con la radio hay que identificar las bibliotecas presentes en su sistema de archivos.

## Inventario de fuentes analizadas

| Archivo | Descubrimiento |
|--------|--------|
| AudioManager.zip | Código de gestión y enrutamiento del audio GENIVI |
| AudioManagerPlugins.zip | Interfaces CommonAPI y definiciones FIDL |
| dlt-daemon.zip | Sistema de diagnóstico y registro de eventos AUTOSAR |
| libusbg0.tar.gz | Biblioteca para gestionar dispositivos USB Gadget |
| netdevmanager.tar.gz | Código de gestión de interfaces de red, desarrollado para Denso |
| adit-udev-adaptions.tar.gz | Configuración de dispositivos, pantalla táctil y framebuffer |
| persistence-common-object.tar.gz | Gestión de bases de datos y almacenamiento persistente |

## Firmwares Subaru de referencia

El chat «Investigar radio GR86» identificó estas unidades como candidatas para comparar sus paquetes oficiales con los del GR86. La prioridad en un taller europeo es el BRZ y, como alternativa, el Outback 2021–2022. Aunque el Outback lleve otra pantalla, su paquete permite investigar qué formatos y componentes comparte la familia Denso. La compatibilidad de instalación en el GR86 sigue sin establecerse.

| Modelo y año modelo | Mercado | Familia propuesta | Boletín citado en el chat para consultar en taller |
|---|---|---|---|
| BRZ 2022–2024 | Europa | CP1 Lite, referencia más cercana al GR86 | SB24-087 |
| Outback 2021–2022 | Europa | CP1 | SB23-094 |
| WRX 2022–2023 | EE. UU. | CP1 | 15-301-22R |
| Outback y Legacy 2020–2022 | EE. UU. | CP1 | 15-261-20R |

Como comparación secundaria, el chat señala unidades CP1.5 del Outback 2023–2025, Crosstrek 2024–2026 y Forester 2025–2026. Conviene confirmar el mercado y la referencia de la radio al localizar cada paquete.

Ya hay un precedente concreto: el equipo examinó archivos del paquete v12 de un Outback de sexta generación. Si se consigue otro firmware, interesa comparar el inventario de archivos y los identificadores de módulos con esa muestra y con un paquete original del GR86 cuando esté disponible. Para que la comparación sea reproducible, anotar modelo, año, mercado, referencia de la radio, nombre y versión del paquete, procedencia y SHA-256. [Hallazgos con el paquete del Outback](2026-12-11-instalador-usb-hu-hallazgos.md)

## Próximos pasos

1. Identificar año, mercado, referencia OEM y versión de software de la unidad objetivo. Mantener registros separados para GR86 y BRZ y para Europa y Norteamérica.
2. Consultar con Subaru por el paquete original de actualización y su documentación. Las referencias del chat son el boletín Subaru 15-297-22R (Subarunet) y el Toyota T-SB-0110-24 Rev1 (Toyota TIS). Comprobar la aplicabilidad de cada boletín a la unidad concreta. Registrar nombre, procedencia y SHA-256 de los archivos obtenidos.
3. Preparar en Linux x86-64 una pantalla QML con telemetría simulada. Documentar las versiones necesarias para compilarla y ejecutarla en Weston. Queda por identificar qué señales recibe la unidad de serie y a través de qué interfaces.
4. Contrastar el prototipo con las bibliotecas, servicios de arranque, configuración del compositor e interfaces de la variante objetivo cuando se disponga de su firmware.
