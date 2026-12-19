#!/bin/sh
# ============================================================================
# safeguards_test.sh -- offline fixtures proving the rejection paths of
# hmvup_v8.sh (issue #44). Runs on a plain Linux host, no root, no QNX:
#
#   - a sandbox substitutes /dev with file-backed "devices" (dd reads them
#     for real) and stubs the QNX-flavoured commands: mount keeps state and
#     bind-points mount directories to fixture content dirs via symlinks
#     (device hd1 -> content.hd1 = update medium, hd2 -> content.hd2 = dump
#     destination); waitfor is a no-op; fdisk prints a canned table.
#   - a copy of hmvup_v8.sh is rewritten with the sandbox /dev path and run
#     in several scenarios; each case asserts one documented rejection.
#
# Cases:
#   t1 full dump            -> COPY_OK=1, RESULT.txt verified, medium untouched
#   t2 backup target absent -> no DUMP_TARGET.txt on any volume: no dump,
#                              medium untouched
#   t3 unknown variant      -> no usable candidate devices: clean no-op
#   t4 corrupt input        -> eMMC truncated (< 1 MiB): parttable BAD,
#                              DUMP_OK=0, never armed
#   t5 safe cancellation    -> destination sentinel lost mid-dump: DEST_LOST,
#                              no RESULT/log written to the destination
#   t6 armed but no updater -> FLASH_ARMED + COPY_OK=1 but updater missing:
#                              no flash, no one-shot marker
#   t7 one-shot marker      -> pre-existing ARMED_USED.TXT on destination:
#                              session does not arm
#   t8 exact EOF at the cap  -> a full final chunk is accepted
#   t9 existing directory    -> the earlier session stays intact
#   t10 failed inventory     -> COPY_OK=0 despite readable partition nodes
#
# Usage: sh safeguards_test.sh [path-to-hmvup_v8.sh]
# ============================================================================
set -u

HERE=$(cd "$(dirname "$0")" && pwd)
SRC=${1:-$HERE/hmvup_v8.sh}
PASS=0
FAIL=0
CASE=""
SBX=""

pass() { printf '[PASS] %s\n' "$CASE"; PASS=$(( PASS + 1 )); }
fail() { printf '[FAIL] %s: %s\n' "$CASE" "$*"; FAIL=$(( FAIL + 1 )); }

# ---- sandbox builders ------------------------------------------------------

new_sandbox() {
    SBX=$(mktemp -d "${TMPDIR:-/tmp}/hmvup_sbx.XXXXXX") || return 1
    DEV=$SBX/dev; BIN=$SBX/bin; MNT=$SBX/mnt
    mkdir -p "$DEV" "$BIN" "$SBX/content.hd1" "$SBX/content.hd2"
    dd if=/dev/zero of="$DEV/hda"  bs=1024 count=4096 2>/dev/null   # 4 MiB eMMC
    dd if=/dev/zero of="$DEV/hda1" bs=1024 count=3584 2>/dev/null   # 3.5 MiB part
    : > "$DEV/hd1"; : > "$DEV/hd2"                                  # hd1 medium, hd2 dest
    printf 'ASSY\n468700490*,TG7CMM,NA,NA,02,NA,NA,NA,NA,NA\n' > "$SBX/content.hd1/REPRO_MNG.csv"
    printf 'dump target volume\n' > "$SBX/content.hd2/DUMP_TARGET.txt"

    REAL_DD=$(command -v dd)

    # ---- command stubs -----------------------------------------------------
    cat > "$BIN/waitfor" <<'EOF'
#!/bin/sh
exit 0
EOF
    cat > "$BIN/fdisk" <<'EOF'
#!/bin/sh
echo "fdisk: fixture partition table for $*"
exit 0
EOF
    cat > "$BIN/mount" <<EOF
#!/bin/sh
STATE=$SBX/mount.state
CONTENT_BASE=$SBX
if [ \$# -eq 0 ]; then
    cat "\$STATE" 2>/dev/null
    exit 0
fi
if [ "\$1" = "-u" ]; then exit 0; fi          # remount rw: fixture dirs are rw
dev=""; dir=""
while [ \$# -gt 0 ]; do
    case "\$1" in
        -tdos) shift ;;
        -r)    shift ;;
        *)     dev="\$1"; dir="\$2"; break ;;
    esac
done
[ -n "\$dev" ] && [ -n "\$dir" ] || exit 1
[ -e "\$dev" ] || exit 1
grep -q "^\$dev on \$dir\$" "\$STATE" 2>/dev/null && exit 0
base=\$(basename "\$dev")
[ -d "\$CONTENT_BASE/content.\$base" ] || exit 1
rm -rf "\$dir" 2>/dev/null                 # real dir cannot be replaced by ln -sfn
ln -sfn "\$CONTENT_BASE/content.\$base" "\$dir" || exit 1
echo "\$dev on \$dir" >> "\$STATE"
exit 0
EOF
    cat > "$BIN/umount" <<EOF
#!/bin/sh
STATE=$SBX/mount.state
for target in "\$@"; do
    if [ -L "\$target" ]; then rm -f "\$target"; fi
    if [ -f "\$STATE" ]; then
        grep -v " on \$target\$" "\$STATE" > "\$STATE.tmp" 2>/dev/null && mv "\$STATE.tmp" "\$STATE"
    fi
done
exit 0
EOF
    cat > "$BIN/dd" <<EOF
#!/bin/sh
"$REAL_DD" "\$@"
rc=\$?
if [ -n "\${DD_TRIP:-}" ] && [ \$rc -eq 0 ]; then
    case "\$*" in
        *.c0.img*) rm -f "\$DD_TRIP" 2>/dev/null ;;   # trip after the first chunk
    esac
fi
exit \$rc
EOF
    chmod +x "$BIN"/*

    # ---- sandbox copy of the script: /dev -> sandbox /dev (keep /dev/null) --
    sed "s|^MNTBASE=.*|MNTBASE=$MNT|; s|/dev/null|__HMVUP_DEVNULL__|g; s|/dev|$DEV|g; s|__HMVUP_DEVNULL__|/dev/null|g" \
        "$SRC" > "$SBX/hmvup_sbx.sh" || return 1
    return 0
}

run_script() { PATH="$BIN:$PATH" sh ${RUN_DEBUG:+-x} "$SBX/hmvup_sbx.sh" >"$SBX/stdout.txt" 2>&1; }

media_md5() { md5sum "$SBX/content.hd1/REPRO_MNG.csv" | cut -d' ' -f1; }

# ---- cases -----------------------------------------------------------------

t1_full_dump() {
    CASE="t1 full dump -> COPY_OK=1"
    new_sandbox || { fail "sandbox build"; return; }
    MD5_0=$(media_md5)
    run_script || { fail "script rc!=0"; cat "$SBX/stdout.txt"; return; }
    RUN=$(find "$SBX/content.hd2/HMVUP_DUMP" -maxdepth 1 -name 'run_*' 2>/dev/null | head -1)
    [ -n "$RUN" ]                          || { fail "no run dir"; cat "$SBX/stdout.txt"; return; }
    grep -q '^COPY_OK=1' "$RUN/RESULT.txt" 2>/dev/null \
                                           || { fail "RESULT: $(tail -1 "$RUN/RESULT.txt" 2>/dev/null)"; return; }
    grep -q '^parttable OK' "$RUN/RESULT.txt" 2>/dev/null || { fail "parttable not OK"; return; }
    [ -f "$RUN/hda1.c0.img" ]              || { fail "no chunk image"; return; }
    [ "$(media_md5)" = "$MD5_0" ]          || { fail "update medium modified"; return; }
    [ ! -e "$SBX/content.hd2/ARMED_USED.TXT" ] || { fail "unexpected one-shot marker"; return; }
    cmp "$DEV/hda1" "$RUN/hda1.c0.img" || { fail "partition copy differs"; return; }
    grep -q "^DUMP_OK=0 recovery=unverified" "$RUN/RESULT.txt" || { fail "unexpected recovery claim"; return; }
    pass
}

t2_no_backup_target() {
    CASE="t2 backup target absent -> no dump, medium untouched"
    new_sandbox || { fail "sandbox build"; return; }
    MD5_0=$(media_md5)
    rm -f "$SBX/content.hd2/DUMP_TARGET.txt"
    run_script
    [ ! -e "$SBX/content.hd2/HMVUP_DUMP" ] || { fail "dump created without target sentinel"; return; }
    [ "$(media_md5)" = "$MD5_0" ]          || { fail "update medium modified"; return; }
    pass
}

t3_unknown_variant() {
    CASE="t3 unknown variant (no candidate devices) -> clean no-op"
    new_sandbox || { fail "sandbox build"; return; }
    MD5_0=$(media_md5)
    rm -f "$DEV/hd1" "$DEV/hd2"            # only excluded names remain
    run_script
    [ ! -e "$SBX/content.hd2/HMVUP_DUMP" ] || { fail "unexpected dump"; return; }
    [ "$(media_md5)" = "$MD5_0" ]          || { fail "update medium modified"; return; }
    pass
}

t4_corrupt_parttable() {
    CASE="t4 corrupt input (truncated eMMC) -> parttable BAD, DUMP_OK=0, not armed"
    new_sandbox || { fail "sandbox build"; return; }
    dd if=/dev/zero of="$DEV/hda" bs=1024 count=1 2>/dev/null   # truncate to 1 KiB
    run_script || { fail "script rc!=0"; return; }
    RUN=$(find "$SBX/content.hd2/HMVUP_DUMP" -maxdepth 1 -name 'run_*' 2>/dev/null | head -1)
    [ -n "$RUN" ]                          || { fail "no run dir"; return; }
    grep -q '^COPY_OK=0' "$RUN/RESULT.txt" || { fail "partial copy marked successful"; return; }
    grep -q '^DUMP_OK=0' "$RUN/RESULT.txt" 2>/dev/null || { fail "expected DUMP_OK=0"; return; }
    grep -q '^parttable BAD' "$RUN/RESULT.txt" 2>/dev/null || { fail "parttable verdict missing"; return; }
    grep -q 'armed=0' "$RUN/RESULT.txt" 2>/dev/null || { fail "must not arm on a failed dump"; return; }
    pass
}

t5_sentinel_lost() {
    CASE="t5 safe cancellation (dest sentinel lost mid-dump) -> DEST_LOST, no RESULT"
    new_sandbox || { fail "sandbox build"; return; }
    DD_TRIP="$MNT/m1"; export DD_TRIP   # MNTBASE is fixed inside hmvup_v8.sh
    run_script; rc=$?; unset DD_TRIP
    [ "$rc" -eq 0 ]                        || { fail "script rc=$rc"; return; }
    RUN=$(find "$SBX/content.hd2/HMVUP_DUMP" -maxdepth 1 -name 'run_*' 2>/dev/null | head -1)
    [ -n "$RUN" ]                          || { fail "no run dir"; return; }
    [ ! -e "$RUN/RESULT.txt" ]             || { fail "RESULT must not be written after DEST_LOST"; return; }
    [ ! -e "$RUN/hmvup.log" ]              || { fail "log must not be written after DEST_LOST"; return; }
    pass
}

t6_armed_no_updater() {
    CASE="t6 FLASH_ARMED + COPY_OK=1 but updater absent -> no flash, no marker"
    new_sandbox || { fail "sandbox build"; return; }
    MD5_0=$(media_md5)
    : > "$SBX/content.hd1/FLASH_ARMED"
    run_script || { fail "script rc!=0"; return; }
    RUN=$(find "$SBX/content.hd2/HMVUP_DUMP" -maxdepth 1 -name 'run_*' 2>/dev/null | head -1)
    grep -q '^COPY_OK=1' "$RUN/RESULT.txt" 2>/dev/null || { fail "expected COPY_OK=1"; return; }
    grep -q 'armed=0' "$RUN/RESULT.txt" 2>/dev/null    || { fail "unexpected armed state"; return; }
    [ ! -e "$SBX/content.hd2/ARMED_USED.TXT" ] || { fail "one-shot marker written without updater"; return; }
    [ "$(media_md5)" = "$MD5_0" ]          || { fail "update medium modified"; return; }
    pass
}

t7_one_shot_marker() {
    CASE="t7 pre-existing ARMED_USED.TXT -> session does not arm"
    new_sandbox || { fail "sandbox build"; return; }
    : > "$SBX/content.hd1/FLASH_ARMED"
    printf 'armed session run_999' > "$SBX/content.hd2/ARMED_USED.TXT"
    run_script || { fail "script rc!=0"; return; }
    RUN=$(find "$SBX/content.hd2/HMVUP_DUMP" -maxdepth 1 -name 'run_*' 2>/dev/null | head -1)
    grep -q 'armed=0' "$RUN/RESULT.txt" 2>/dev/null || { fail "expected armed=0 (one-shot consumed)"; return; }
    pass
}

t8_exact_chunk() {
    CASE="t8 exact chunk multiple"
    new_sandbox || { fail "sandbox build"; return; }
    sed 's/^CAP_BLOCKS=.*/CAP_BLOCKS=1/; s/^CAP_STR=.*/CAP_STR=1048576/; s/^MAX_CHUNKS=.*/MAX_CHUNKS=2/' "$SBX/hmvup_sbx.sh" > "$SBX/scaled.sh"
    mv "$SBX/scaled.sh" "$SBX/hmvup_sbx.sh"
    dd if=/dev/zero of="$DEV/hda1" bs=1024 count=2048 2>/dev/null
    run_script || { fail "copy failed"; return; }
    grep -q '^hda1 OK (chunks=2)' "$SBX"/content.hd2/HMVUP_DUMP/run_*/RESULT.txt || { fail "exact boundary miscounted"; return; }
    pass
}

t9_preserve_prior_session() {
    CASE="t9 existing run directory stays intact"
    new_sandbox || { fail "sandbox build"; return; }
    prior="$SBX/content.hd2/HMVUP_DUMP/run_prior"
    mkdir -p "$prior"
    printf 'previous result\n' > "$prior/RESULT.txt"
    sed 's|/run_\$\$"|/run_prior"|' "$SBX/hmvup_sbx.sh" > "$SBX/fixed-name.sh"
    mv "$SBX/fixed-name.sh" "$SBX/hmvup_sbx.sh"
    run_script || { fail "hook rc!=0"; return; }
    [ "$(cat "$prior/RESULT.txt")" = "previous result" ] || { fail "previous result replaced"; return; }
    [ "$(ls -A "$SBX/content.hd2/HMVUP_DUMP")" = "run_prior" ] || { fail "collision fixture used a new name"; return; }
    [ "$(ls -A "$prior")" = "RESULT.txt" ] || { fail "files added to prior run"; return; }
    pass
}

t10_inventory_failure() {
    CASE="t10 failed partition inventory"
    new_sandbox || { fail "sandbox build"; return; }
    printf '#!/bin/sh\nexit 1\n' > "$BIN/fdisk"
    run_script || { fail "hook rc!=0"; return; }
    grep -q '^inventory ERROR' "$SBX"/content.hd2/HMVUP_DUMP/run_*/RESULT.txt || { fail "missing inventory error"; return; }
    grep -q '^COPY_OK=0 ' "$SBX"/content.hd2/HMVUP_DUMP/run_*/RESULT.txt || { fail "inventory failure marked successful"; return; }
    pass
}

# ---- main ------------------------------------------------------------------

if [ ! -f "$SRC" ]; then
    echo "hmvup_v8.sh not found at: $SRC" >&2
    exit 2
fi

DEFAULT_CASES="t1_full_dump t2_no_backup_target t3_unknown_variant t4_corrupt_parttable t5_sentinel_lost t6_armed_no_updater t7_one_shot_marker t8_exact_chunk t9_preserve_prior_session t10_inventory_failure"
for c in ${CASES:-$DEFAULT_CASES}; do "$c"; done

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
