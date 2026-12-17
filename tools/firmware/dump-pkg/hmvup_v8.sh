#!/bin/sh
# ============================================================================
# hmvup_v8.sh -- reemplazo de hmvup.sh (34 B) en el grupo NAVIHVOS del pkg.
#
# Entorno: shell QNX (pdksh POSIX). Version que cierra la RONDA 3 de
# auditoria externa (17-dic-2026, "fabula" de banco) sobre v7:
#
#  (V8-1) PARTICIONES GRANDES: en vez de SKIPearlas (v7 -> DUMP_OK=0
#         estructural en un eMMC de decenas de GB), se vuelcan POR TROZOS
#         de CAP_BLOCKS MiB (dd skip=/count=, ficheros hdaN.cK.img).
#         El bucle de trozos termina al leer un trozo parcial (>0 y < tope)
#         o vacio tras al menos un trozo completo. SKIPBIG desaparece.
#  (V8-2) DIRECTORIO POR SESION: OUT=HMVUP_DUMP/run_<pid>; NUNCA se borra
#         una sesion previa -> la sesion de flash no destruye el backup
#         verificado fuera del banco (v7 lo pisaba).
#  (V8-3) FLASH: exige ARMED re-verificado al final del dump + DUMP_OK=1
#         de ESTA sesion + marcador ARMED_USED.TXT ausente en la raiz del
#         destino (one-shot por volumen: se escribe al armar la sesion).
#         Ademas se comprueba que $UPDATER exista y sea ejecutable.
#  (V8-4) RESULT.txt consistente: si el umount propio del destino falla
#         (cache sucia), se anexa CORRECCION al RESULT en disco ademas de
#         DUMP_OK=0 en memoria (v7 dejaba el disco diciendo DUMP_OK=1).
#  (V8-5) Cabecera de log correcta (v7 decia v6).
#
# Hereda de v6/v7 (rondas 1-2): backup-only por defecto, DUMP_OK endurecido
# (parttable verificado + contadores + cero skips + DEST_LOST), centinelas
# reverificados tras cada montaje/remontaje y antes de cada dd, RESULT
# rc-critico (tmp no vacio + sync + mv verificados), fsize sin fallback wc,
# tope por igualdad de cadena (sin aritmetica > 2^31), sin awk/sed, umount
# propio comprobado, decision de fase 3 registrada antes del desmontaje.
# Invariantes: nunca escribir en el medio de actualizacion; el eMMC solo se
# LEE; sin dump valido + ARMED no se lanza nada.
# ============================================================================

# ---- Parametros ajustables -------------------------------------------------
UPDATER=/usr/bin/hv_soft_vup
EMMC=/dev/hda                     # asumido; confirmar con el inventario de la 1a sesion
EMMC_MAXPART=31
DD_BS=1048576                     # 1 MiB en BYTES (QNX dd no entiende 'M')
CAP_BLOCKS=3900                   # trozo por dd: 3900 MiB
CAP_STR="4089446400"              # 3900*1048576, calculado a mano (NO en shell, desborda 32 bits)
PARTTABLE_STR="1048576"           # tamano exacto esperado de hda_parttable.img
MAX_CHUNKS=64                     # tope de trozos por particion (64*3900 MiB = 243.75 GiB)
PROBE_WAIT=1
DUMP_BUDGET_SECONDS=14400
BUDGET_MARGIN_SECONDS=2400        # no empezar un dd si quedan < 2400 s (troce max ~2045 s a 2 MB/s)
SENTINEL_MEDIA=REPRO_MNG.csv      # marca del MEDIO de update (nunca destino)
SENTINEL_DEST=DUMP_TARGET.txt     # marca del DESTINO de volcado
SENTINEL_ARMED=FLASH_ARMED        # marca OPCIONAL en el medio: autoriza flashear
ARMED_USED=ARMED_USED.TXT         # marcador one-shot en la raiz del DESTINO (8.3)
MNTBASE=/tmp/hmvup_mnt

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
        0)            echo "" ;;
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
    _t="$1/.hmvup_wtest"
    if ( : > "$_t" ) 2>/dev/null; then
        rm -f "$_t" 2>/dev/null
        return 0
    fi
    return 1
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

mkdir -p "$MNTBASE" 2>/dev/null || true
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
ARMED=0
if [ -n "$MEDIA_MNT" ] && [ -f "$MEDIA_MNT/$SENTINEL_ARMED" ]; then
    ARMED=1
fi
logln "probe done media='$MEDIA_MNT' dest='$DEST_MNT' armed=$ARMED"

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
            logln "dump mode = FULL (system dest writable)"
        elif mount -u -o rw "$DEST_MNT" >/dev/null 2>&1 && { [ -f "$DEST_MNT/$SENTINEL_DEST" ] && [ ! -f "$DEST_MNT/$SENTINEL_MEDIA" ]; } && dir_writable "$DEST_MNT"; then
            WRITE_DIR="$DEST_MNT"; BIGDUMP=1
            logln "dump mode = FULL (system dest remounted rw)"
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
                    logln "dump mode = FULL (own dest remounted rw)"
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

DUMP_OK=0
PARTTABLE_OK=0
OUT=""
if [ -n "$WRITE_DIR" ]; then
    # V8-2: directorio por sesion; nunca se toca una sesion previa
    OUT="$WRITE_DIR/HMVUP_DUMP/run_$$"
    if ! mkdir -p "$OUT" 2>/dev/null; then
        logln "ABORT: no puedo crear $OUT (mkdir fallo); sin volcado"
        WRITE_DIR=""; BIGDUMP=0
    fi
fi
if [ -n "$WRITE_DIR" ]; then
    # inventario de la sesion (nombres reales del objetivo)
    ls /dev > "$OUT/dev_list.txt" 2>/dev/null || true
    ls -l /dev/hd* /dev/sd* /dev/umass* > "$OUT/dev_nodes.txt" 2>/dev/null || true
    mount > "$OUT/mount.txt" 2>/dev/null || true
    df > "$OUT/df.txt" 2>/dev/null || true
    fdisk "$EMMC" show > "$OUT/fdisk.txt" 2>/dev/null || true

    START=$(now)
    if [ "$START" = "0" ]; then
        resln "TIME=UNKNOWN (date +%s no soportado: presupuesto desactivado, registrado)"
        logln "now() roto: presupuesto temporal NO activo"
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
                while [ "$c" -lt "$MAX_CHUNKS" ]; do
                    nowt=$(now)
                    if [ "$START" != "0" ] && [ "$nowt" != "0" ] && [ $(( nowt - START )) -ge $(( DUMP_BUDGET_SECONDS - BUDGET_MARGIN_SECONDS )) ]; then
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
                    if dd if="$dev" of="$img" bs="$DD_BS" skip="$skip" count="$CAP_BLOCKS" >"$OUT/dd_hda${p}_c${c}.log" 2>&1; then
                        sz="$(fsize "$img")"
                        if [ -z "$sz" ]; then
                            rm -f "$img" 2>/dev/null || true
                            if [ "$c" -eq 0 ]; then
                                pstate="ERROR (chunk 0 vacio o ilegible)"
                                ERR_COUNT=$(( ERR_COUNT + 1 ))
                            fi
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
                if [ -z "$pstate" ]; then
                    pstate="ERROR (MAX_CHUNKS alcanzado)"
                    ERR_COUNT=$(( ERR_COUNT + 1 ))
                fi
                resln "hda$p $pstate"
            fi
            p=$(( p + 1 ))
        done
    fi

    # ---- decision DUMP_OK antes de desmontar ----
    if [ "$PARTTABLE_OK" = "1" ] && [ "$OK_COUNT" -gt 0 ] && [ "$ERR_COUNT" -eq 0 ] && [ "$SKIPTIME_COUNT" -eq 0 ] && [ "$DEST_LOST" = "0" ]; then
        DUMP_OK=1
    fi

    # ---- V8-3: armado: re-verificar AHORA (tras el dump) + one-shot ----
    ARMED_NOW=0
    if [ -n "$MEDIA_MNT" ] && [ -f "$MEDIA_MNT/$SENTINEL_ARMED" ]; then
        ARMED_NOW=1
    else
        ARMED=0
    fi
    if [ "$ARMED_NOW" = "1" ] && [ -f "$WRITE_DIR/$ARMED_USED" ]; then
        ARMED_NOW=0
        logln "one-shot: $ARMED_USED ya existe en el destino -> NO se arma"
    fi

    resln "DUMP_OK=$DUMP_OK parttable_ok=$PARTTABLE_OK ok=$OK_COUNT err=$ERR_COUNT skiptime=$SKIPTIME_COUNT destlost=$DEST_LOST armed=$ARMED_NOW"

    # ---- RESULT rc-critico ----
    if [ "$DEST_LOST" = "1" ]; then
        DUMP_OK=0
        logln "DEST_LOST: no se escribe RESULT/hmvup.log en destino"
    else
        rm -f "$OUT/RESULT.tmp" 2>/dev/null || true
        if echo "$RESULT" > "$OUT/RESULT.tmp" 2>/dev/null && [ -s "$OUT/RESULT.tmp" ] && sync 2>/dev/null && mv "$OUT/RESULT.tmp" "$OUT/RESULT.txt" 2>/dev/null && [ -f "$OUT/RESULT.txt" ]; then
            logln "RESULT.txt escrito y verificado (DUMP_OK=$DUMP_OK)"
        else
            rm -f "$OUT/RESULT.tmp" 2>/dev/null || true
            DUMP_OK=0
            logln "FALLO escribiendo RESULT: DUMP_OK forzado a 0"
        fi
    fi

    # ---- decision de fase 3, registrada ANTES de escribir log y desmontar ----
    WILL_FLASH=0
    if [ "$ARMED_NOW" = "1" ] && [ "$DUMP_OK" = "1" ] && [ -x "$UPDATER" ]; then
        WILL_FLASH=1
        # one-shot: marcar AHORA en la raiz del destino (antes de desmontar)
        if echo "armed session run_$$ $(now)" > "$WRITE_DIR/$ARMED_USED" 2>/dev/null && [ -f "$WRITE_DIR/$ARMED_USED" ]; then
            logln "fase3: ARMED+DUMP_OK -> se lanzara $UPDATER tras desmontaje (marcado one-shot)"
        else
            WILL_FLASH=0
            logln "fase3: no puedo marcar $ARMED_USED -> NO se lanza $UPDATER"
        fi
    elif [ "$ARMED_NOW" = "1" ]; then
        logln "fase3: ARMED pero DUMP_OK=0 (o updater ausente) -> NO se lanza $UPDATER (abort)"
    else
        logln "fase3: BACKUP-ONLY -> NO se lanza $UPDATER (abort limpio)"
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
            DUMP_OK=0
            WILL_FLASH=0
            logln "umount del destino fallo -> DUMP_OK=0, no flash"
            # V8-4: dejar constancia en disco (el montaje sigue vivo)
            echo "CORRECTION: umount fallo -> DUMP_OK=0 (no flash)" >> "$OUT/RESULT.txt" 2>/dev/null || true
            echo "$LOGBUF" > "$OUT/hmvup.log" 2>/dev/null || true
            sync 2>/dev/null || true
        fi
    fi
    rmdir "$mp" 2>/dev/null || true
done
rmdir "$MNTBASE" >/dev/null 2>&1 || true

# ============================================================================
# FASE 3: solo ARMED re-verificado + DUMP_OK + one-shot.
# ============================================================================
if [ "$WILL_FLASH" = "1" ]; then
    "$UPDATER" &
fi

exit 0