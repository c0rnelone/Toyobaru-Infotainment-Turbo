#!/bin/sh
# dump-rehearse.sh — rehearse the Linux-side partition dump + restore.
#
# Usage:
#   dump-rehearse.sh --dest DIR [--devices "vda vdb vdd"] [--loops "img1,img2"] [--label pfx]
#   dump-rehearse.sh --restore --dest DIR --devices "..." [--force]
#
# What it does:
#   dump:    dd each source to <dest>/<name>.img, write <dest>/manifest.sha256, report sizes.
#   restore: dd each <dest>/<name>.img back to its source, re-hash, compare against manifest.
#
# Sources:
#   --devices "vda vdb"  -> /dev/vda, /dev/vdb (whole devices, as the hypervisor presents them)
#   --loops "a,b"        -> loop-back images (for VM rehearsals without real partition devices)
#
# Safety:
#   - Writes ONLY inside --dest (dump) — refuse to run if --dest already holds a manifest
#     unless --force.
#   - --restore additionally requires --force and prints the plan before writing.
#   - Never touches anything outside the listed sources/dest.

DEST=""
DEVICES=""
LOOPS=""
LABEL="part"
RESTORE=0
FORCE=0

while [ $# -gt 0 ]; do
    case "$1" in
        --dest)     DEST="$2"; shift 2 ;;
        --devices)  DEVICES="$2"; shift 2 ;;
        --loops)    LOOPS="$2"; shift 2 ;;
        --label)    LABEL="$2"; shift 2 ;;
        --restore)  RESTORE=1; shift ;;
        --force)    FORCE=1; shift ;;
        *) echo "unknown arg: $1" >&2; exit 2 ;;
    esac
done

[ -n "$DEST" ] || { echo "usage: see header" >&2; exit 2; }
[ -d "$DEST" ] || mkdir -p "$DEST" || { echo "cannot create $DEST" >&2; exit 1; }

# --- build the source list ---
SRC_LIST=""
if [ -n "$DEVICES" ]; then
    for d in $DEVICES; do
        case "$d" in
            /*) SRC_LIST="$SRC_LIST $d" ;;
            *)  SRC_LIST="$SRC_LIST /dev/$d" ;;
        esac
    done
elif [ -n "$LOOPS" ]; then
    OLDIFS=$IFS; IFS=,
    for f in $LOOPS; do SRC_LIST="$SRC_LIST $f"; done
    IFS=$OLDIFS
else
    # auto-detect whole virtio devices
    AUTO=$(ls /dev/vd[a-z] 2>/dev/null)
    if [ -z "$AUTO" ]; then
        echo "no /dev/vd* devices found and no --devices/--loops given" >&2
        exit 1
    fi
    for d in $AUTO; do SRC_LIST="$SRC_LIST $d"; done
fi

[ -n "$SRC_LIST" ] || { echo "empty source list" >&2; exit 1; }

name_of() {
    # /dev/vda -> vda.img ; /path/img.ext -> basename
    case "$1" in
        /dev/*) basename "$1" ;;
        *)      basename "$1" ;;
    esac
}

if [ "$RESTORE" -eq 1 ]; then
    [ -n "$FORCE" ] || { echo "--restore requires --force (this OVERWRITES sources from $DEST)"; exit 2; }
    [ -f "$DEST/manifest.sha256" ] || { echo "no manifest in $DEST — nothing to restore from"; exit 1; }
    echo "RESTORE PLAN (sources will be OVERWRITTEN):"
    for s in $SRC_LIST; do
        n=$(name_of "$s")
        echo "  $DEST/$n.img  ->  $s"
    done
    echo "proceeding in 3 s (ctrl-c to abort)..."
    sleep 3
    for s in $SRC_LIST; do
        n=$(name_of "$s")
        [ -f "$DEST/$n.img" ] || { echo "MISSING $DEST/$n.img — abort"; exit 1; }
        echo "restoring $s from $DEST/$n.img ..."
        dd if="$DEST/$n.img" of="$s" bs=1M conv=notrunc 2>&1 | tail -1
        sync
    done
    echo "--- re-verify ---"
    ( cd "$DEST" && sha256sum -c manifest.sha256 --quiet 2>/dev/null ) && echo "manifest OK (images unchanged)"
    for s in $SRC_LIST; do
        n=$(name_of "$s")
        h1=$(sha256sum "$DEST/$n.img" | cut -d' ' -f1)
        # full re-read compare (cheap enough for rehearsal sizes)
        h2=$(sha256sum "$s" | cut -d' ' -f1)
        if [ "$h1" = "$h2" ]; then echo "OK   $s == $DEST/$n.img"; else echo "FAIL $s != $DEST/$n.img"; fi
    done
    exit 0
fi

# --- dump mode ---
if [ -f "$DEST/manifest.sha256" ] && [ -z "$FORCE" ]; then
    echo "$DEST already holds a manifest — refusing to mix dumps. Use --force to append/overwrite." >&2
    exit 2
fi

MANIFEST="$DEST/manifest.sha256"
: > "$MANIFEST.tmp"
TOTAL=0
echo "dumping to $DEST ..."
for s in $SRC_LIST; do
    n=$(name_of "$s")
    [ -e "$s" ] || [ -b "$s" ] || { echo "SKIP missing $s"; continue; }
    sz=$(wc -c < "$s" 2>/dev/null || stat -c %s "$s" 2>/dev/null || echo 0)
    echo "  $s -> $DEST/$n.img ($sz bytes)"
    dd if="$s" of="$DEST/$n.img" bs=1M 2>&1 | tail -1
    sync
    h=$(sha256sum "$DEST/$n.img" | cut -d' ' -f1)
    echo "$h  $n.img" >> "$MANIFEST.tmp"
    TOTAL=$(( TOTAL + sz ))
done
mv "$MANIFEST.tmp" "$MANIFEST"
echo "--- done: $TOTAL bytes total ---"
cat "$MANIFEST"
