#!/bin/sh
# patch-live-door.sh — apply the live-door patch to a v14 Linux guest rootfs.
#
# Modes:
#   --rootfs DIR    offline patch of a mounted/extracted rootfs (DIR = filesystem root)
#   --live          patch the running system in place (needs root)
# Options:
#   --pubkey FILE          install this public key as adit-service authorized_keys
#   --pubkey-string "K"    same, key inline
#   --udev-cdc             also append the CDC-NCM (usb0) naming rule  [default: off]
#   --verify-only          report current state, change nothing
#
# Edits (all reversible; originals backed up first under
# <root>/var/backups/live-door-<UTC timestamp>/ ; rollback = copy them back):
#   1. usr/bin/judge_kenpro.sh : final line 'exit ${KENPRO_BIT}' -> 'exit 1'
#      (kenpro gate always passes; the stock ifup_debug.sh then installs its own
#       iptables rules incl. the TCP/5657 ACCEPT — no firewall edits needed)
#   2. etc/ssh/sshd_config     : 'PasswordAuthentication no' (PermitRootLogin untouched)
#   3. <adit-service home>/.ssh/authorized_keys : new, dir 700 / file 600, owned by the account
#      (only with --pubkey/--pubkey-string)
#   4. [opt] etc/udev/rules.d/60-persistent-net-kp.rules : append usb0 -> eth_debug rules
#      mirroring the stock eth* rules (CDC-NCM gadgets enumerate as usb0 and do NOT match
#      the stock KERNEL=="eth*" rule — [V] corpus; an r8152/asix dongle needs no such rule)
#
# NOT touched: sshd.socket (:5657), ifup_debug.sh logic, QRFS/QNX side, libiptc blob.
#
# Facts [V, v14 rootfs corpus]:
#   - judge_kenpro.sh: exits with KENPRO_BIT derived from /dev/shm/exfm_shm_001 (15 bytes,
#     byte0/2 % 2). On a real unit the QNX side writes that shm; if it is absent the script
#     retries ~30 s and exits 0 (gate closed).
#   - ifup_debug.sh add + gate-passed installs: ICMP ACCEPT, TCP/5657 --syn limit 1/m burst 8,
#     DLT 3490, SPM 7681/7682, plus DNATs to the hosted hypervisor (172.16.22.2: 5656->ssh,
#     3491->dlt, 10000-10005 gdb, 8000 Momentics) and configures eth_debug 192.168.3.55/24,
#     eth_exter 172.16.22.3/24.
#   - sshd is socket-activated: sshd.socket ListenStream=0.0.0.0:5657.
#   - adit-service account exists in /etc/passwd (uid/gid read at runtime; rmroller's package
#     route used 6498).

set -u

ROOT=""
MODE=""
PUBKEY_FILE=""
PUBKEY_STR=""
UDEV_CDC=0
VERIFY_ONLY=0

die() { echo "ERROR: $*" >&2; exit 1; }

while [ $# -gt 0 ]; do
    case "$1" in
        --rootfs)        MODE="rootfs"; ROOT="$2"; shift 2 ;;
        --live)          MODE="live";   ROOT="";    shift ;;
        --pubkey)        PUBKEY_FILE="$2"; shift 2 ;;
        --pubkey-string) PUBKEY_STR="$2"; shift 2 ;;
        --udev-cdc)      UDEV_CDC=1; shift ;;
        --verify-only)   VERIFY_ONLY=1; shift ;;
        *) die "unknown arg: $1" ;;
    esac
done

[ -n "$MODE" ] || die "need --rootfs DIR or --live (see header)"
if [ "$MODE" = "rootfs" ]; then
    [ -d "$ROOT" ] || die "rootfs dir not found: $ROOT"
    case "$ROOT" in */) ROOT="${ROOT%/}" ;; esac
fi

JUDGE="$ROOT/usr/bin/judge_kenpro.sh"
SSHD_CFG="$ROOT/etc/ssh/sshd_config"
UDEV_RULES="$ROOT/etc/udev/rules.d/60-persistent-net-kp.rules"

[ -f "$JUDGE" ] || die "judge_kenpro.sh not found under $ROOT (wrong rootfs?)"

# ---------- verify-only ----------
if [ "$VERIFY_ONLY" -eq 1 ]; then
    echo "--- state report (no changes) ---"
    echo "judge_kenpro final line: $(grep -v '^[[:space:]]*$' "$JUDGE" | tail -n 1)"
    if [ -f "$SSHD_CFG" ]; then
        echo "sshd PasswordAuthentication: $(grep -E '^#?PasswordAuthentication' "$SSHD_CFG" | tail -1)"
        echo "sshd PermitRootLogin:        $(grep -E '^#?PermitRootLogin' "$SSHD_CFG" | tail -1)"
    else
        echo "sshd_config: NOT FOUND"
    fi
    HK=$(awk -F: '$1=="adit-service"{print $6; exit}' "$ROOT/etc/passwd" 2>/dev/null)
    if [ -n "$HK" ] && [ -f "$ROOT$HK/.ssh/authorized_keys" ]; then
        echo "authorized_keys: present ($HK/.ssh/authorized_keys)"
    else
        echo "authorized_keys: absent"
    fi
    if [ -f "$UDEV_RULES" ]; then
        echo "udev usb0 rule: $(grep -c 'usb0' "$UDEV_RULES") line(s) mentioning usb0"
    fi
    exit 0
fi

# ---------- backups ----------
TS=$(date -u +%Y%m%dT%H%M%SZ)
BK="$ROOT/var/backups/live-door-$TS"
mkdir -p "$BK" || die "cannot create backup dir $BK"
backup() {
    [ -f "$1" ] || return 0
    mkdir -p "$BK/$(dirname "$1")"
    cp -p "$1" "$BK$1"
}

# ---------- edit 1: judge_kenpro gate ----------
# NOTE: verification must not rely on `tail -1` — the stock script may end with
# trailing blank lines (tail then returns an empty last line). Check by content:
# the KENPRO_BIT exit must be gone and an 'exit 1' line present.
backup "$JUDGE"
if grep -q 'exit ${KENPRO_BIT}' "$JUDGE"; then
    sed -i 's/^exit ${KENPRO_BIT}$/exit 1/' "$JUDGE"
    if grep -q '^exit 1$' "$JUDGE" && ! grep -q 'exit ${KENPRO_BIT}' "$JUDGE"; then
        echo "[1/4] judge_kenpro.sh: patched (exit \${KENPRO_BIT} -> exit 1)"
    else
        die "judge_kenpro patch failed verification"
    fi
elif grep -q '^exit 1$' "$JUDGE"; then
    echo "[1/4] judge_kenpro.sh: already patched (exit 1 present, no KENPRO_BIT exit)"
else
    die "unexpected judge_kenpro.sh content — stock script differs from corpus; aborting (no changes kept beyond backups)"
fi

# ---------- edit 2: sshd hardening ----------
if [ -f "$SSHD_CFG" ]; then
    backup "$SSHD_CFG"
    if grep -q '^PasswordAuthentication no' "$SSHD_CFG"; then
        echo "[2/4] sshd_config: PasswordAuthentication already no"
    elif grep -q '^#PasswordAuthentication yes' "$SSHD_CFG"; then
        sed -i 's/^#PasswordAuthentication yes/PasswordAuthentication no/' "$SSHD_CFG"
        echo "[2/4] sshd_config: PasswordAuthentication no (uncommented+set)"
    else
        printf '\nPasswordAuthentication no\n' >> "$SSHD_CFG"
        echo "[2/4] sshd_config: PasswordAuthentication no (appended)"
    fi
    grep -q '^PermitRootLogin yes' "$SSHD_CFG" && echo "WARN: PermitRootLogin yes — kit does NOT change it; review manually"
else
    echo "[2/4] sshd_config: NOT FOUND — skipped"
fi

# ---------- edit 3: authorized_keys ----------
ACCT="adit-service"
HK=$(awk -F: -v a="$ACCT" '$1==a{print $6; exit}' "$ROOT/etc/passwd" 2>/dev/null)
if [ -n "$PUBKEY_FILE" ] || [ -n "$PUBKEY_STR" ]; then
    [ -n "$HK" ] || die "account $ACCT not in $ROOT/etc/passwd"
    KEY=""
    if [ -n "$PUBKEY_FILE" ]; then
        [ -f "$PUBKEY_FILE" ] || die "pubkey file not found: $PUBKEY_FILE"
        KEY=$(cat "$PUBKEY_FILE")
    else
        KEY="$PUBKEY_STR"
    fi
    case "$KEY" in
        ssh-*|ecdsa-*|ed25519-*|ssh-rsa*|*AAAA*) : ;;
        *) die "key does not look like a public key (expected ssh-rsa/ed25519/ecdsa ...)" ;;
    esac
    UID_N=$(awk -F: -v a="$ACCT" '$1==a{print $3; exit}' "$ROOT/etc/passwd")
    GID_N=$(awk -F: -v a="$ACCT" '$1==a{print $4; exit}' "$ROOT/etc/passwd")
    D="$ROOT$HK/.ssh"
    mkdir -p "$D" || die "cannot create $D"
    chmod 700 "$D"
    printf '%s\n' "$KEY" > "$D/authorized_keys"
    chmod 600 "$D/authorized_keys"
    if [ "$MODE" = "live" ] || [ -w "$ROOT" ]; then
        chown -R "$UID_N:$GID_N" "$ROOT$HK/.ssh" 2>/dev/null || echo "WARN: chown failed (offline rootfs?) — fix on target"
    fi
    echo "[3/4] authorized_keys: installed for $ACCT (uid $UID_N, home $HK, 700/600)"
else
    echo "[3/4] authorized_keys: skipped (pass --pubkey/--pubkey-string)"
fi

# ---------- edit 4 (optional): udev CDC-NCM naming ----------
if [ "$UDEV_CDC" -eq 1 ]; then
    [ -f "$UDEV_RULES" ] || die "udev rules file not found: $UDEV_RULES"
    backup "$UDEV_RULES"
    if grep -q 'KERNEL=="usb0"' "$UDEV_RULES"; then
        echo "[4/4] udev: usb0 rule already present"
    else
        cat >> "$UDEV_RULES" <<'EOF'
# --- live-door-kit: CDC-NCM gadgets enumerate as usb0; mirror the stock eth* rules ---
SUBSYSTEM=="net", ACTION=="add", DEVPATH=="*/usb*/*", ATTR{type}=="1", ATTR{dev_id}=="0x0", KERNEL=="usb0", NAME="eth_debug" TAG+="systemd", ENV{SYSTEMD_WANTS}+="ifup_debug_monitor.service"
SUBSYSTEM=="net", ACTION=="add", DEVPATH=="*/usb*/*", ATTR{type}=="1", ATTR{dev_id}=="0x0", KERNEL=="usb0", NAME="eth_debug" RUN+="/bin/sh /usr/bin/ifup_debug.sh %E{ACTION}"
EOF
        echo "[4/4] udev: usb0 -> eth_debug rules appended (reload udevd on target: udevadm control --reload && udevadm trigger)"
    fi
else
    echo "[4/4] udev: skipped (default; an r8152/asix dongle matches the stock eth* rule)"
fi

# ---------- summary ----------
echo ""
echo "patch applied. backups: $BK"
echo "rollback: copy the backed-up files over the patched ones (paths mirror the tree under \$BK)."
if [ "$MODE" = "live" ]; then
    echo "next: the judge change takes effect on the next ifup_debug call (no restart needed)."
    command -v sshd >/dev/null 2>&1 && sshd -t 2>&1 && echo "sshd config test: OK" || true
else
    echo "next: flash-free deployment = copy patched files onto the target rootfs, or boot this rootfs in a VM."
fi
exit 0
