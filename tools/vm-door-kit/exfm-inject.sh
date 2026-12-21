#!/bin/sh
# exfm-inject.sh — write the exfm boot factor for kenpro-gate testing (VM/testing only).
#
# Usage: exfm-inject.sh on|off|status
#
# Facts [V, v14 rootfs corpus]:
#   judge_kenpro.sh reads /dev/shm/exfm_shm_001 and requires EXACTLY 15 bytes
#   (otherwise it retries ~300 x 0.1 s and exits 0).
#   It derives: IVE_NOTIFY_INFO = `od -t u1 FILE | cut -c 8-11`  (byte 0 as decimal,
#   the od field is right-aligned in 3 chars), KENPRO_BYTE_VALUE = INFO/2,
#   KENPRO_BIT = KENPRO_BYTE_VALUE % 2, and exits with KENPRO_BIT.
#   => byte0 in {2,3,6,7,10,11,...} gives BIT=1 (gate passes); {0,1,4,5,...} gives BIT=0.
#
# On a real unit this shm segment is written by the QNX side — do NOT rely on injection
# there; use patch-live-door.sh instead. Injection is for VM gate-logic testing.

SHM=/dev/shm/exfm_shm_001
MODE="$1"

if [ -z "$MODE" ]; then
    echo "usage: $0 on|off|status" >&2
    exit 2
fi

case "$MODE" in
    on)
        # byte0 = 2 (0x02) -> BIT=1 ; then 14 zero bytes = 15 total.
        printf '\002' > "$SHM" && head -c 14 /dev/zero >> "$SHM"
        ;;
    off)
        head -c 15 /dev/zero > "$SHM"
        ;;
    status)
        ;;
    *)
        echo "usage: $0 on|off|status" >&2
        exit 2
        ;;
esac

# --- verification: replicate the stock judge pipeline ---
if [ ! -e "$SHM" ]; then
    echo "(no $SHM present — judge_kenpro.sh would retry ~30 s then exit 0)"
    exit 0
fi

SZ=$(wc -c < "$SHM" | tr -d ' ')
INFO=$(od -t u1 "$SHM" | cut -c 8-11)
VAL=$(( ${INFO:-0} / 2 ))
BIT=$(( VAL % 2 ))

echo "shm=$SHM size=$SZ IVE_NOTIFY_INFO='$INFO' KENPRO_BYTE_VALUE=$VAL KENPRO_BIT=$BIT"
if [ "$SZ" -ne 15 ]; then
    echo "WARN: size != 15 — judge_kenpro.sh will reject it (retry loop ~30 s, exit 0)"
fi

if [ -x /usr/bin/judge_kenpro.sh ]; then
    /usr/bin/judge_kenpro.sh >/dev/null 2>&1
    RC=$?
    echo "stock judge_kenpro.sh exit=$RC (expected after inject: on -> 1, off -> 0)"
else
    echo "(judge_kenpro.sh not found at /usr/bin — running outside the HU guest?)"
fi

exit 0
