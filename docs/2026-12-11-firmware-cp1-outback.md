# Firmware Denso CP1 del Outback y alcance para GR86 / BRZ

**Corte del 11 de diciembre de 2026.** Ya existe una muestra CP1 Mid extraída para estudiar el sistema fuera del coche. Sigue pendiente obtener un paquete CP1 Lite identificado por modelo, año, mercado, referencia del receptor y versión. Este informe reúne el chat «Investigar radio GR86», la muestra local y las aportaciones de las ramas de investigación.

## Qué unidad respalda cada afirmación

| Evidencia | Resultado | Alcance |
|---|---|---|
| Archivos locales | Outback V13 RC2304 Mid, versión interna `FB1SMM151-380` en cuatro grupos | El chat asocia esta distribución al Outback norteamericano. El índice por sí solo no identifica el mercado. |
| Diagnóstico del GR86 por otro colaborador | IDs PCI de Intel Apollo Lake, host QNX/QVM, Linux invitado y almacenamiento gestionado por QNX | Evidencia independiente de la arquitectura en la unidad ensayada. [Registro técnico](https://github.com/c0rnelone/Toyobaru-Infotainment-Turbo/blob/add0de0/docs/2026-12-11-instalador-usb-hu-hallazgos.md) |
| Identificación de usuarios | GR86 estadounidense `T41CMM121-870`, europeo `TG7CMM130-680`, tercera lectura `TG7CMM140-780` de mercado pendiente | Son versiones instaladas. Hace falta la tabla de aplicación del fabricante para asociar un paquete. |
| Boletines y anuncios recogidos en el chat | CP1 Lite en BRZ/GR86 de segunda generación, CP1 en Outback/Legacy 2020–22 y WRX 2022–23 de EE. UU., CP1.5 en variantes posteriores de Outback, Crosstrek y Forester | Familias candidatas a comparación. Para el taller europeo destacan el BRZ 2022–24 (SB24-087) y el Outback 2021–22 (SB23-094). [Inventario de referencias del taller](https://github.com/c0rnelone/Toyobaru-Infotainment-Turbo/pull/8) |

Las referencias de terceros distinguen el receptor DNNS112 (`86201CC460`) del DNNS114 (`86201CC660`), la pantalla (`86213CC200` o `86213CC201`) y el módulo auxiliar (`86222CC040`). El chat cita `SU003-09641` para un receptor Toyota US. Falta cotejar etiquetas y catálogo por mercado antes de afirmar equivalencias. [Ejemplo de receptor DNNS114](https://octopus-center.com/subaru/23156-subaru-brz-toyota-gr86-navigation-radio-receiver-module-unit-2022-2023-86201cc660-dnns114-86201-cc660)

**Información comercial.** RankTec anuncia aplicaciones, indicadores y personalización visual en la pantalla original mediante su App Installer Key, y un módulo OBD para telemetría adicional. Quedan sin verificar por el equipo el mecanismo interno, las señales accesibles sin accesorios y el alcance por mercado. [RankTec](https://www.ranktec.net/)

**Fuentes públicas.** Denso distribuye código OSS y licencias CCU de 2022 y 2023. El inventario previo identifica Linux 4.9.52, glibc 2.24, systemd 230, Qt 5.3.2, CommonAPI, D-Bus, vsomeip, GStreamer y la pila Wayland/Weston. Son versiones de las fuentes publicadas; la comparación con binarios debe hacerse por componente. [Denso Subaru](https://www.denso.com/global/en/opensource/ivi/subaru/) · [Denso Toyota](https://www.denso.com/global/en/opensource/ivi/toyota/navi_2022model/) · [Inventario de dependencias](2026-12-10-investigacion-plataforma-denso-gr86-brz.md)

## Muestra, extracción e integridad

**Verificado en disco.** La carpeta de la distribución es `Version13(RC2304)_FB1SMM151-380(Mid)`. Se conserva su contenido y la extracción. El historial comunitario identifica las distribuciones CP1; se desconoce el hash del ZIP de transporte. La identidad reproducible aquí es la del PKG. [Historial de firmware Outback](https://www.subaruoutback.org/threads/2020-2022-model-year-gen-4-denso-cp1-infotainment-firmware-history-reference.537998/)

`ALLUPD-NAVI.pkg` ocupa 5 628 078 235 bytes. El índice describe una cabecera de 5 276 bytes, plataforma NAVI y etiqueta TIFF. Por entrada registra grupo, versión, nombre, tipo, desplazamiento y tamaño. Las 32 entradas existen en la extracción y sus tamaños coinciden con el índice.

| Grupo | Entradas | Contenido identificable |
|---|---:|---|
| NAVIQRFS | 2 | Raíz QNX (`QNX_rfs.img`, 629 145 600 bytes) y manifiesto |
| NAVILRFS | 2 | Raíz Linux (`Linux_rfs.img`, 3 670 016 000 bytes) y manifiesto |
| NAVIHVOS | 20 | Kernel compilado `bzImage`, imagen del hipervisor `hvImage_abl_emmc.img`, configuraciones QVM, archivos .sign, scripts y manifiesto |
| NAVIGRC | 8 | Bases .gdb, historial, versión y manifiesto |

Fuera del PKG aparecen tres KWI y `HASHLIST.DAT` (64 bytes). El listado contiene registros para VCP, ADP y TUN; cada grupo interno tiene su propio `HASHLISTEX.DAT`. La herramienta de terceros compara CRC-32. La presencia de CRC y archivos .sign son observaciones distintas; no se ha validado la autenticidad con claves del fabricante.

### Huellas SHA-256 calculadas sobre la copia local

| Archivo | SHA-256 |
|---|---|
| ALLUPD-NAVI.pkg | `4ec5e27e32c590ff493631a3d34517c8ba03644a78ec1f2c963395da4a15cd8c` |
| Linux_rfs.img | `ec57a8749d73b80be198b184af809e3106e75fca98ae995be5cf2da10e9897aa` |
| QNX_rfs.img | `2911e9fa7c4bfeb5306341a6a82faa4793f87c2145e6ff0f78114648ff87fbac` |
| bzImage | `24464c35facb39e48d43dd4e0f0174f1cae9569eca397c7ecc0bdab66492e952` |
| hvImage_abl_emmc.img | `6225ea46f8579fdd9e085d0de86fa0762d669b0c386593b9d24af057408b9c6a` |
| HASHLIST.DAT | `6bc2652bcc56fe9b13f9ef22b88e980f7a523b153429e87e2644ae6aa82292f9` |
| LOADING_ADP.KWI | `78da1ec09f8234d6ade2f45f8247e34affb043fa62eb07146d6fd321287c64e1` |
| LOADING_TUN.KWI | `6c885404cac505d8aff87b08f42ab0dc3ab301b93bb395c537edb2f472a32d62` |
| LOADING_VCP.KWI | `2a849a75ec427ca2142c0abfdf7515c0aa5a60fdd7dcbb5a5e58853e132eda1e` |

### Reproducir la inspección estática

El chat documenta la extracción con [sparkcyf/subaru-denso-tools](https://github.com/sparkcyf/subaru-denso-tools/tree/2858f414c7bfc5c299b3d2b27d887baaa5e9ed8f). La copia local apunta a ese commit; SHA-256 de `scripts/unpack_pkg.py`: `6052e4fef014bedb08a2a956a8bab43d09acc1ce2a6342ba95a9e54948c5faab`. El listado Linux conservado identifica 7-Zip 26.06 x64. Desde la carpeta privada del paquete, estos comandos permiten comparar la muestra, generar un índice y listar la raíz sin arrancar el software:

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath ALLUPD-NAVI.pkg
python subaru-denso-tools/scripts/unpack_pkg.py ALLUPD-NAVI.pkg > indice-comparacion.json
7z l extracted/NAVILRFS/Linux_rfs.img
```

Para repetir la extracción en un directorio nuevo se añade `--extract <directorio-nuevo>` al comando de Python. La revisión de consolidación leyó el índice y los resultados existentes; no requirió repetir la extracción.

## Virtualización y almacenamiento

**Verificado en las configuraciones del Outback.** Las seis cargan el mismo `bzImage`, declaran tres CPU virtuales con afinidad 2,3 y raíz Linux ext4 sobre virtio. El invitado usa gráficos i915 y parámetros de pantalla y EDID. La tabla distingue el disco raíz visto por Linux del dispositivo QNX expuesto adicionalmente por el host.

| linux.config_ | Raíz del invitado | Partición adicional hda6/7 expuesta |
|---:|---|---|
| 1 | /dev/vda | /dev/hda7 |
| 2 | /dev/vdb | /dev/hda6 |
| 3 | /dev/vda | /dev/hda6 |
| 4 | /dev/vdb | /dev/hda7 |
| 5 | /dev/vda | Ninguna de las dos |
| 6 | /dev/vdb | Ninguna de las dos |

Los scripts `mount_qnxrootfs_1.sh` y `_2.sh` especifican montaje QNX6 de solo lectura para hda6 y hda7. Los perfiles identifican dos raíces Linux en hda11 y hda12. Esto respalda un diseño con raíces redundantes. La selección efectiva de perfil, el cambio de ranura y la recuperación tras fallo siguen pendientes de validar.

## Aplicaciones y datos del vehículo

**Verificado en el listado Linux.** 7-Zip contabiliza 16 356 archivos y 1 395 carpetas. El árbol de módulos contiene `4.9.52-i915-gvt_qnx-g1a7e35a` y módulos x86-64. Para retomar el trabajo, estos son los puntos de entrada:

| Área | Evidencia y pregunta abierta |
|---|---|
| Adobe AIR / SWF | `lib/systemd/system/adobeair.service`, enlace en startup.target.wants, `usr/bin/adobeair.sh`, AIRPlayer y 98 entradas .swf en el listado. Incluyen `VIEW_MODE_VEHICLE_INFO.swf`. AIR/SWF apunta a ActionScript; falta identificar qué bytecode ejecuta cada vista y en qué orden arranca. |
| Qt y WebKit | `usr/etc/browsercommon/qt/lib` contiene Qt5Core y Qt5WebKit 5.3.2. Coexisten con AIR. Falta delimitar qué superficies dibuja cada proceso. |
| Wayland y Weston | El inventario incluye `etc/xdg/weston/weston.ini`. Contrastar el compositor y las salidas configuradas con los parámetros i915 del invitado. |
| Información del vehículo | `usr/lib64` contiene `libVehicleParametersvcontainer.so`, `libVehicleInformationServicesvcontainer.so` y `libVehicleCustomizationsvcontainer.so`. La extensión AIR ServiceContainer.ane contiene `libHMIsvcontainer.so`. Los nombres orientan la búsqueda; quedan por identificar contratos, unidades, frecuencia y permisos. |

**Hipótesis de trabajo.** Una aplicación propia podría consumir la misma interfaz de telemetría con dos proveedores: uno simulado (valores, unidades y estados de dato ausente documentados) y otro real de solo lectura cuando se confirme la fuente. Primero se validaría la presentación en PC. La disponibilidad de cada señal, incluida la presión de aceite, debe demostrarse para el vehículo concreto.
