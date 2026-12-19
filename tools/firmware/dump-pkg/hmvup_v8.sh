#!/bin/sh
# QNX partition-copy hook. Offline recovery verification is required.
EMMC=/dev/hda                     # asumido; confirmar con el inventario de la 1a sesion
EMMC_MAXPART=31
DD_BS=1048576                     # 1 MiB en BYTES (QNX dd no entiende 'M')
CAP_BLOCKS=3900                   # trozo por dd: 3900 MiB
CAP_STR="4089446400"              # 3900*1048576, calculado a mano (NO en shell, desborda 32 bits)
PARTTABLE_STR="1048576"           # tamano exacto esperado de hda_parttable.img
MAX_CHUNKS=64                     # tope de trozos por particion (64*3900 MiB = 243.75 GiB)
PROBE_WAIT=1
DUMP_BUDGET_SECONDS=36000
BUDGET_MARGIN_SECONDS=2400        # no empezar un dd si quedan < 2400 s (troce max ~2045 s a 2 MB/s)
SENTINEL_MEDIA=REPRO_MNG.csv      # marca del MEDIO de update (nunca destino)
SENTINEL_DEST=DUMP_TARGET.txt     # marca del DESTINO de volcado
MNTBASE=/tmp/hmvup_mnt_$$

# ---- Utilidades (defensivas) ----------------------------------------------
now() {
    _t="$(date +%s 2>/dev/null)"
    case "$_t" in
        ''|*[!0-9]*) echo 0 ;; *) echo "$_t" ;;
    esac
}

# Tamano en bytes de un fichero (ls -l campo 5), copiando $1 (v7). Sin
# fallback wc (leeria GiB enteros por USB ~32 min). Falla cerrado: "" .
fsize() {
    _f="$1"
    _s=""
    set -- $(ls -l "$_f" 2>/dev/null) || true
    case "$5" in
        ''|*[!0-9]*) echo "" ;;
        *)            echo "$5" ;;
    esac
}

existing_mount() {
    _d="$1"
    mount 2>/dev/null | while IFS= read -r _l; do
        set -- $_l
        if [ "$1" = "$_d" ] && [ "$2" = "on" ]; then
            echo "$3"
            break
        fi
    done
}

dir_writable() {
    _t="$1/.hmvup_wtest_$$"
    mkdir "$_t" 2>/dev/null && rmdir "$_t" 2>/dev/null
}

# ---- Log en memoria + contadores -------------------------------------------
LOGBUF=""
logln() { LOGBUF="$LOGBUF$1
"; }
RESULT=""
resln() { RESULT="$RESULT$1
"; }
OK_COUNT=0
ERR_COUNT=0
SKIPTIME_COUNT=0
DEST_LOST=0

logln "hmvup_v8 start $(now)"
DEST_EXISTING=0
DEST_DEV=""

# ============================================================================
# FASE 1: PROBE (solo lectura)
# ============================================================================
for d in /dev/hd1 /dev/hd2 /dev/sd1 /dev/sd2 /dev/umass0 /dev/umass1; do
    waitfor "$d" "$PROBE_WAIT" >/dev/null 2>&1 || true
done

CAND=""
for n in $(ls /dev 2>/dev/null); do
    case "$n" in
        hda*|hd0*|sd0*|emmc*|mmc*|fd0*|fd1*)  continue ;;
        hd[1-9]*)  CAND="$CAND /dev/$n" ;;
        sd[1-9]*)  CAND="$CAND /dev/$n" ;;
        umass[0-9]*) CAND="$CAND /dev/$n" ;;
    esac
done
logln "probe candidates:$CAND"

mkdir "$MNTBASE" 2>/dev/null || exit 1
MEDIA_MNT=""
DEST_MNT=""
MOUNTED=""
i=0
for dev in $CAND; do
    _ex="$(existing_mount "$dev")"
    if [ -n "$_ex" ]; then
        logln "already mounted by system: $dev -> $_ex"
        if [ -z "$MEDIA_MNT" ] && [ -f "$_ex/$SENTINEL_MEDIA" ]; then
            MEDIA_MNT="$_ex"
            logln "media(update) = $dev (existing $_ex)"
        elif [ -z "$DEST_MNT" ] && [ ! -f "$_ex/$SENTINEL_MEDIA" ] && [ -f "$_ex/$SENTINEL_DEST" ]; then
            DEST_MNT="$_ex"; DEST_EXISTING=1; DEST_DEV="$dev"
            logln "dest(dump) = $dev (existing $_ex)"
        fi
        continue
    fi
    mp="$MNTBASE/m$i"
    i=$(( i + 1 ))
    mkdir -p "$mp" 2>/dev/null || continue
    if mount -tdos -r "$dev" "$mp" >/dev/null 2>&1; then
        MOUNTED="$MOUNTED $mp"
        logln "mounted-ro $dev -> $mp"
        if [ -z "$MEDIA_MNT" ] && [ -f "$mp/$SENTINEL_MEDIA" ]; then
            MEDIA_MNT="$mp"
            logln "media(update) = $dev ($mp)"
        elif [ -z "$DEST_MNT" ] && [ ! -f "$mp/$SENTINEL_MEDIA" ] && [ -f "$mp/$SENTINEL_DEST" ]; then
            DEST_MNT="$mp"; DEST_EXISTING=0; DEST_DEV="$dev"
            logln "dest(dump) = $dev ($mp)"
        fi
    else
        rmdir "$mp" 2>/dev/null || true
    fi
done

if [ -n "$DEST_MNT" ] && [ "$DEST_MNT" = "$MEDIA_MNT" ]; then
    DEST_MNT=""; DEST_EXISTING=0
    logln "dest == media: dest descartado"
fi
logln "probe done media='$MEDIA_MNT' dest='$DEST_MNT'"

# ============================================================================
# FASE 2: DUMP (destino RW; nunca el medio; centinelas vivos; por trozos)
# ============================================================================
WRITE_DIR=""
BIGDUMP=0
if [ -n "$DEST_MNT" ]; then
    if [ "$DEST_EXISTING" = "1" ]; then
        if ! { [ -f "$DEST_MNT/$SENTINEL_DEST" ] && [ ! -f "$DEST_MNT/$SENTINEL_MEDIA" ]; }; then
            logln "ABORT: centinelas invalidos en destino del sistema"
            DEST_MNT=""
        elif dir_writable "$DEST_MNT"; then
            WRITE_DIR="$DEST_MNT"; BIGDUMP=1
            logln "dump mode = partition copy (system dest writable)"
        elif mount -u -o rw "$DEST_MNT" >/dev/null 2>&1 && { [ -f "$DEST_MNT/$SENTINEL_DEST" ] && [ ! -f "$DEST_MNT/$SENTINEL_MEDIA" ]; } && dir_writable "$DEST_MNT"; then
            WRITE_DIR="$DEST_MNT"; BIGDUMP=1
            logln "dump mode = partition copy (system dest remounted rw)"
        else
            logln "dump mode = NONE (system dest not writable)"
        fi
    else
        if umount "$DEST_MNT" >/dev/null 2>&1; then
            _new=""
            for _m in $MOUNTED; do
                [ "$_m" = "$DEST_MNT" ] || _new="$_new $_m"
            done
            MOUNTED="$_new"
            if mount -tdos "$DEST_DEV" "$DEST_MNT" >/dev/null 2>&1 && { [ -f "$DEST_MNT/$SENTINEL_DEST" ] && [ ! -f "$DEST_MNT/$SENTINEL_MEDIA" ]; }; then
                MOUNTED="$MOUNTED $DEST_MNT"
                if dir_writable "$DEST_MNT"; then
                    WRITE_DIR="$DEST_MNT"; BIGDUMP=1
                    logln "dump mode = partition copy (own dest remounted rw)"
                else
                    logln "dump mode = NONE (own dest not writable)"
                fi
            else
                logln "dump mode = NONE (remount of own dest failed)"
            fi
        else
            logln "dump mode = NONE (umount of own ro dest failed)"
        fi
    fi
fi

COPY_OK=0
PARTTABLE_OK=0
OUT=""
if [ -n "$WRITE_DIR" ]; then
    # V8-2: directorio por sesion; nunca se toca una sesion previa
    OUT="$WRITE_DIR/HMVUP_DUMP/run_$$"
    if ! mkdir -p "$WRITE_DIR/HMVUP_DUMP" || ! mkdir "$OUT" 2>/dev/null; then
        logln "ABORT: no puedo crear $OUT (mkdir fallo); sin volcado"
        WRITE_DIR=""; OUT=""; BIGDUMP=0
    fi
fi
if [ -n "$WRITE_DIR" ]; then
    # inventario de la sesion (nombres reales del objetivo)
    ls /dev > "$OUT/dev_list.txt" 2>/dev/null || true
    ls -l /dev/hd* /dev/sd* /dev/umass* > "$OUT/dev_nodes.txt" 2>/dev/null || true
    mount > "$OUT/mount.txt" 2>/dev/null || true
    df > "$OUT/df.txt" 2>/dev/null || true
    if ! fdisk "$EMMC" show > "$OUT/fdisk.txt" 2>/dev/null || [ ! -s "$OUT/fdisk.txt" ]; then
        ERR_COUNT=$(( ERR_COUNT + 1 ))
        resln "inventory ERROR"
    fi

    START=$(now)
    if [ "$START" = "0" ]; then
        resln "TIME=UNKNOWN (date +%s no soportado: no copy)"
        logln "now() roto: copy unavailable"
    fi

    if [ "$BIGDUMP" -eq 1 ]; then
        # ---- tabla de particiones: primer 1 MiB, tamano verificado ----
        if dd if="$EMMC" of="$OUT/hda_parttable.img" bs="$DD_BS" count=1 >"$OUT/dd_parttable.log" 2>&1; then
            _sz="$(fsize "$OUT/hda_parttable.img")"
            if [ "$_sz" = "$PARTTABLE_STR" ]; then
                PARTTABLE_OK=1
                resln "parttable OK ($_sz B)"
            else
                resln "parttable BAD (size=${_sz:-none})"
            fi
        else
            resln "parttable ERROR (dd rc!=0)"
        fi

        # ---- particiones hda1..hdaN, por trozos (V8-1) ----
        p=1
        while [ "$p" -le "$EMMC_MAXPART" ]; do
            dev="$EMMC$p"
            if [ -e "$dev" ]; then
                c=0
                pstate=""
                while [ "$c" -le "$MAX_CHUNKS" ]; do
                    nowt=$(now)
                    if [ "$START" = "0" ] || [ "$nowt" -lt "$START" ] || [ $(( nowt - START )) -ge $(( DUMP_BUDGET_SECONDS - BUDGET_MARGIN_SECONDS )) ]; then
                        pstate="SKIP(time budget low)"
                        SKIPTIME_COUNT=$(( SKIPTIME_COUNT + 1 ))
                        break
                    fi
                    if ! { [ -d "$DEST_MNT" ] && [ -f "$DEST_MNT/$SENTINEL_DEST" ] && [ ! -f "$DEST_MNT/$SENTINEL_MEDIA" ]; }; then
                        pstate="ABORT(dest sentinel lost mid-dump)"
                        DEST_LOST=1
                        ERR_COUNT=$(( ERR_COUNT + 1 ))
                        break
                    fi
                    img="$OUT/hda$p.c$c.img"
                    skip=$(( c * CAP_BLOCKS ))
                    count=$CAP_BLOCKS
                    if [ "$c" -eq "$MAX_CHUNKS" ]; then count=1; fi  # probe EOF at the cap
                    if dd if="$dev" of="$img" bs="$DD_BS" skip="$skip" count="$count" >"$OUT/dd_hda${p}_c${c}.log" 2>&1; then
                        sz="$(fsize "$img")"
                        if [ -z "$sz" ] || [ "$sz" = "0" ]; then
                            rm -f "$img" 2>/dev/null || true
                            if [ "$sz" = "0" ] && [ "$c" -gt 0 ]; then
                                pstate="OK (chunks=$c)"
                                OK_COUNT=$(( OK_COUNT + 1 ))
                            else
                                pstate="ERROR (empty partition or unreadable size)"
                                ERR_COUNT=$(( ERR_COUNT + 1 ))
                            fi
                            break
                        fi
                        if [ "$c" -eq "$MAX_CHUNKS" ]; then
                            rm -f "$img" 2>/dev/null || true
                            pstate="ERROR (MAX_CHUNKS alcanzado)"
                            ERR_COUNT=$(( ERR_COUNT + 1 ))
                            break
                        fi
                        if [ "$sz" = "$CAP_STR" ]; then
                            c=$(( c + 1 ))
                            continue
                        fi
                        # trozo parcial >0 = final de la particion
                        pstate="OK (chunks=$(( c + 1 )) last_size=$sz)"
                        OK_COUNT=$(( OK_COUNT + 1 ))
                        break
                    else
                        rm -f "$img" 2>/dev/null || true
                        pstate="ERROR (dd rc!=0, chunk $c)"
                        ERR_COUNT=$(( ERR_COUNT + 1 ))
                        break
                    fi
                done
                resln "hda$p $pstate"
            fi
            p=$(( p + 1 ))
        done
    fi

    # ---- decision COPY_OK antes de desmontar ----
    if [ "$PARTTABLE_OK" = "1" ] && [ "$OK_COUNT" -gt 0 ] && [ "$ERR_COUNT" -eq 0 ] && [ "$SKIPTIME_COUNT" -eq 0 ] && [ "$DEST_LOST" = "0" ]; then
        COPY_OK=1
    fi

    resln "COPY_OK=$COPY_OK parttable_ok=$PARTTABLE_OK ok=$OK_COUNT err=$ERR_COUNT skiptime=$SKIPTIME_COUNT destlost=$DEST_LOST"
    resln "DUMP_OK=0 recovery=unverified armed=0"
    # ---- RESULT rc-critico ----
    if [ "$DEST_LOST" = "1" ]; then
        COPY_OK=0
        logln "DEST_LOST: no se escribe RESULT/hmvup.log en destino"
    else
        rm -f "$OUT/RESULT.tmp" 2>/dev/null || true
        if echo "$RESULT" > "$OUT/RESULT.tmp" 2>/dev/null && [ -s "$OUT/RESULT.tmp" ] && sync 2>/dev/null && mv "$OUT/RESULT.tmp" "$OUT/RESULT.txt" 2>/dev/null && [ -f "$OUT/RESULT.txt" ]; then
            logln "RESULT.txt escrito y verificado (COPY_OK=$COPY_OK)"
        else
            rm -f "$OUT/RESULT.tmp" 2>/dev/null || true
            COPY_OK=0
            logln "FALLO escribiendo RESULT: COPY_OK forzado a 0"
        fi
    fi

    if [ "$DEST_LOST" != "1" ]; then
        echo "$LOGBUF" > "$OUT/hmvup.log" 2>/dev/null || true
        sync 2>/dev/null || true
    fi
fi

# ---- desmontar lo nuestro, rc comprobado; fallo del destino => no flash ----
for mp in $MOUNTED; do
    if ! umount "$mp" >/dev/null 2>&1; then
        logln "AVISO: umount $mp fallo (cache sucia)"
        if [ "$mp" = "$DEST_MNT" ]; then
            COPY_OK=0
            logln "umount del destino fallo -> COPY_OK=0, no flash"
            if [ -n "$OUT" ] && [ "$DEST_LOST" = "0" ] && [ -f "$DEST_MNT/$SENTINEL_DEST" ]; then
                if [ -f "$OUT/RESULT.txt" ]; then
                    sed 's/^COPY_OK=.*/COPY_OK=0 reason=destination_unmount_failed/' "$OUT/RESULT.txt" > "$OUT/RESULT.tmp" &&
                        mv "$OUT/RESULT.tmp" "$OUT/RESULT.txt"
                fi
                echo "$LOGBUF" > "$OUT/hmvup.log" 2>/dev/null || true
                sync 2>/dev/null || true
            fi
        fi
    fi
    rmdir "$mp" 2>/dev/null || true
done
rmdir "$MNTBASE" >/dev/null 2>&1 || true
exit 0
