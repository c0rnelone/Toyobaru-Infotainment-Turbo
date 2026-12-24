#!/usr/bin/env bash
# Build of the VIEW_MODE_APPDOOR installer view (app door).
# Mirrors apps/engine-data-visualizer/build.sh but WITHOUT the ServiceContainer ANE (the
# installer does not touch the vehicle bus; it talks to the appdoor daemon). Only the
# Director framework is needed.
#
# Required environment (CONTRIBUTING §5: no local paths hardcoded — tools take paths as arguments):
#   AMXMLC          path to the amxmlc binary (AIR SDK 32 compiler)
#   FRAMEWORK_SWC   path to director_fw.swc — the Director framework (Feathers/Starling/
#                   robotlegs/BaseScreen/BaseApplication) extracted with FFDec
#
# Usage:
#   AMXMLC=... FRAMEWORK_SWC=... ./build.sh
set -euo pipefail
cd "$(dirname "$0")"

: "${AMXMLC:?ERROR: set AMXMLC=/path/to/amxmlc (AIR SDK 32 compiler)}"
: "${FRAMEWORK_SWC:?ERROR: set FRAMEWORK_SWC=/path/to/director_fw.swc (FFDec -swf2swc from Director20FHI.swf)}"

if [ ! -x "$AMXMLC" ]; then echo "ERROR: AMXMLC not executable: $AMXMLC" >&2; exit 1; fi
if [ ! -f "$FRAMEWORK_SWC" ]; then echo "ERROR: FRAMEWORK_SWC not found: $FRAMEWORK_SWC" >&2; exit 1; fi
echo "amxmlc:     $AMXMLC"
echo "framework:  $FRAMEWORK_SWC"

# NOTE: external-library-path MUST use +=: without it, amxmlc overrides the air-config.xml
# default (airglobal.swc moves from external to library-path) and the 266 flash.*/avmplus
# classes get EMBEDDED in the swf -> class identity collision with the Director runtime
# (silent no-render + deferred exit 101). Verified 2026-12-22 with ffdec -export script
# on the old swf.
# compress=false -> FWS output (rules out the ZWS variable while debugging; the HU has both
# FWS and ZWS factory views, but FWS loads without LZMA decompression).
# keep-as3-metadata: robotlegs injects via [Inject]; without this flag the metadata is stripped
# (TypeError #1009 in startLauncher). The factory Director keeps Inject/PostConstruct/PreDestroy.
"$AMXMLC" \
  -swf-version=21 \
  -source-path src \
  -compiler.external-library-path+="$FRAMEWORK_SWC" \
  -compiler.compress=false \
  -compiler.keep-as3-metadata+=Inject,PostConstruct,PreDestroy \
  -debug=false \
  -output VIEW_MODE_APPDOOR.swf \
  src/VIEW_MODE_APPDOOR.as

echo "OK -> VIEW_MODE_APPDOOR.swf"
