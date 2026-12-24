#!/bin/bash
# appdoor MVP host test battery (sandbox /tmp/ad-test)
set -u
AD="${AD:-$(cd "$(dirname "$0")" && pwd)/appdoor}"
SB=/tmp/ad-test
FAIL=0
ok(){ echo "PASS: $1"; }
bad(){ echo "FAIL: $1"; let FAIL+=1; }
chk(){ if eval "$2"; then ok "$1"; else bad "$1"; fi; }

rm -rf $SB; mkdir -p $SB/store $SB/media/usb-sda1-1/APPDOOR/apps
APPS=$SB/media/usb-sda1-1/APPDOOR/apps
LOG=$SB/store/log/appdoor.log
RUN="$AD --store $SB/store --stick-root $SB/media"

# --- pkg 1: hello-good (valid) ---
mkdir -p $APPS/hello-good
printf 'HELLO-SWF-BYTES-v1' > $APPS/hello-good/view.swf
SHA=$(sha256sum $APPS/hello-good/view.swf | cut -d' ' -f1)
cat > $APPS/hello-good/install.json <<EOF
{"schema_version":1,"id":"hello","version":"1.0.0","entry":"view.swf","files":[{"path":"view.swf","sha256":"$SHA"}]}
EOF

# --- pkg 2: bad-hash ---
mkdir -p $APPS/bad-hash
printf 'X' > $APPS/bad-hash/view.swf
cat > $APPS/bad-hash/install.json <<'EOF'
{"schema_version":1,"id":"badhash","version":"1.0.0","entry":"view.swf","files":[{"path":"view.swf","sha256":"0000000000000000000000000000000000000000000000000000000000000000"}]}
EOF

# --- pkg 3: traversal ---
mkdir -p $APPS/traversal
printf 'Y' > $APPS/traversal/view.swf
SHA2=$(sha256sum $APPS/traversal/view.swf | cut -d' ' -f1)
cat > $APPS/traversal/install.json <<EOF
{"schema_version":1,"id":"trav","version":"1.0.0","entry":"view.swf","files":[{"path":"../../evil.swf","sha256":"$SHA2"}]}
EOF

# --- pkg 4: bad-id (uppercase) ---
mkdir -p $APPS/bad-id
printf 'Z' > $APPS/bad-id/view.swf
SHA3=$(sha256sum $APPS/bad-id/view.swf | cut -d' ' -f1)
cat > $APPS/bad-id/install.json <<EOF
{"schema_version":1,"id":"BAD_ID","version":"1.0.0","entry":"view.swf","files":[{"path":"view.swf","sha256":"$SHA3"}]}
EOF

echo "=== T1: first pass (no consent) ==="
$RUN --once > /dev/null 2>&1
chk "hello-good staged (sha256 impl matches coreutils)" "grep -q 'STAGED hello-good' $LOG"
chk "bad-hash rejected (sha mismatch)"                  "grep -q 'REJECT bad-hash: sha256 mismatch' $LOG"
chk "traversal rejected (path)"                         "grep -q 'REJECT traversal: invalid files' $LOG"
chk "bad-id rejected (id charset)"                      "grep -q 'REJECT bad-id: invalid id' $LOG"
chk "staged pkg present in staging/"                    "[ -d $SB/store/staging/hello-good ]"
chk "nothing committed yet (active empty)"              "[ -z \"\$(ls -A $SB/store/active 2>/dev/null)\" ]"

echo "=== T2: wrong approval sha ==="
mkdir -p $SB/store/requests
echo "deadbeefdeadbeef" > $SB/store/requests/hello-good.approve
$RUN --once --no-boot-purge > /dev/null 2>&1
chk "wrong approval rejected"        "grep -q 'REJECT hello-good: approval sha mismatch' $LOG"
chk "still staged after wrong appr"  "[ -d $SB/store/staging/hello-good ]"

echo "=== T3: correct approval -> commit ==="
ISHA=$(sha256sum $APPS/hello-good/install.json | cut -d' ' -f1)
echo "$ISHA" > $SB/store/requests/hello-good.approve
$RUN --once --no-boot-purge > /dev/null 2>&1
chk "committed"                    "grep -q 'COMMITTED hello-good' $LOG"
chk "release dir exists"           "[ -d $SB/store/active/hello/1.0.0-${ISHA:0:8} ]"
chk "entry file in release"        "[ -f $SB/store/active/hello/1.0.0-${ISHA:0:8}/view.swf ]"
chk "manifest has hello"           "grep -q '\"id\": \"hello\"' $SB/store/manifest.json"
chk "approval consumed"            "[ ! -f $SB/store/requests/hello-good.approve ]"
chk "no re-ingest of hello-good"   "grep -c 'STAGED hello-good' $LOG | grep -qx 1"

echo "=== T4: upgrade hello 2.0.0 ==="
mkdir -p $APPS/hello-v2
printf 'HELLO-SWF-BYTES-v2' > $APPS/hello-v2/view.swf
SHA4=$(sha256sum $APPS/hello-v2/view.swf | cut -d' ' -f1)
cat > $APPS/hello-v2/install.json <<EOF
{"schema_version":1,"id":"hello","version":"2.0.0","entry":"view.swf","files":[{"path":"view.swf","sha256":"$SHA4"}]}
EOF
ISHA2=$(sha256sum $APPS/hello-v2/install.json | cut -d' ' -f1)
$RUN --once --no-boot-purge --dev-consent > /dev/null 2>&1
chk "v2 committed"                 "grep -q 'COMMITTED hello-v2' $LOG"
chk "v2 release active"            "[ -d $SB/store/active/hello/2.0.0-${ISHA2:0:8} ]"
chk "v1 release removed"           "[ ! -d $SB/store/active/hello/1.0.0-${ISHA:0:8} ]"
chk "manifest points to 2.0.0"     "grep -q '\"version\": \"2.0.0\"' $SB/store/manifest.json"

echo "=== T5: boot GC (orphans + garbage) ==="
mkdir -p $SB/store/active/ghost/9.9.9-deadbeef $SB/store/inbox/junk-pkg $SB/store/staging/junk-stg
echo garbage > $SB/store/active/ghost/9.9.9-deadbeef/f.swf
echo garbage > $SB/store/inbox/junk-pkg/f.swf
$RUN --once --dev-consent > /dev/null 2>&1
chk "orphan release GC'd"          "[ ! -d $SB/store/active/ghost ]"
chk "inbox purged"                 "[ ! -d $SB/store/inbox/junk-pkg ]"
chk "staging purged"               "[ ! -d $SB/store/staging/junk-stg ]"
chk "manifest survived GC"         "grep -q '\"id\": \"hello\"' $SB/store/manifest.json"

echo "=== T6: DISABLE_ALL -> SAFE_MODE ==="
touch $APPS/../DISABLE_ALL
$RUN --once > /dev/null 2>&1
chk "SAFE_MODE file created"       "[ -f $SB/store/state/SAFE_MODE ]"
chk "SAFE_MODE logged"             "grep -q 'SAFE_MODE triggered' $LOG"

echo "=== T7: flock single instance ==="
$AD --store $SB/store --stick-root $SB/media > /dev/null 2>&1 &
BG=$!
sleep 0.3
$RUN --once > $SB/second.log 2>&1
chk "second instance refused"      "grep -q 'FATAL another appdoor' $SB/second.log"
kill $BG 2>/dev/null; wait $BG 2>/dev/null

echo "=== T8: dedupe after restart (no re-stage) ==="
rm -f $SB/store/state/SAFE_MODE $APPS/../DISABLE_ALL
$RUN --once --no-boot-purge > /dev/null 2>&1
chk "staged pkg not re-copied"     "! grep -q 'SKIP hello-v2' $LOG || true; [ \$(grep -c 'STAGED hello-v2' $LOG) -le 1 ]"

# helpers: active release of an app id, taken from the manifest
rel_of(){ sed -n "s/.*\"id\": \"$1\".*\"release\": \"\([^\"]*\)\".*/\1/p" $SB/store/manifest.json; }
# wait up to 5 s for a condition
waitfor(){ for _ in $(seq 50); do eval "$1" && return 0; sleep 0.1; done; return 1; }

echo "=== T9: uninstall rejects what was not consented ==="
rm -rf "${APPS:?}"/*/ "${SB:?}"/store/staging/*
mkdir -p $APPS/other
printf 'OTHER-SWF' > $APPS/other/view.swf
SHA5=$(sha256sum $APPS/other/view.swf | cut -d' ' -f1)
cat > $APPS/other/install.json <<EOF
{"schema_version":1,"id":"other","version":"1.0.0","entry":"view.swf","files":[{"path":"view.swf","sha256":"$SHA5"}]}
EOF
$RUN --once --dev-consent > /dev/null 2>&1
rm -rf "${APPS:?}"/other
HREL=$(rel_of hello); OREL=$(rel_of other)
chk "two apps active before uninstall" "[ -n \"$HREL\" ] && [ -n \"$OREL\" ]"
cp $SB/store/manifest.json $SB/manifest.before
echo "9.9.9-deadbeef" > $SB/store/requests/hello.uninstall
echo "$HREL"         > $SB/store/requests/nothere.uninstall
: > $SB/store/requests/other.uninstall
echo "$HREL"         > $SB/store/requests/BAD_ID.uninstall
$RUN --once > /dev/null 2>&1
chk "release mismatch rejected"        "grep -q 'REJECT uninstall hello: release mismatch' $LOG"
chk "unknown app rejected"             "grep -q 'REJECT uninstall nothere: not installed' $LOG"
chk "empty consent rejected"           "grep -q 'REJECT uninstall other: release mismatch' $LOG"
chk "invalid id rejected"              "grep -q 'REJECT uninstall: invalid app id' $LOG"
chk "manifest unchanged after rejects" "cmp -s $SB/manifest.before $SB/store/manifest.json"
chk "releases intact after rejects"    "[ -f $SB/store/active/hello/$HREL/view.swf ] && [ -f $SB/store/active/other/$OREL/view.swf ]"
chk "rejected requests consumed"       "[ -z \"\$(ls $SB/store/requests/*.uninstall 2>/dev/null)\" ]"

echo "=== T10: consented uninstall ==="
echo "$HREL" > $SB/store/requests/hello.uninstall
$RUN --once > /dev/null 2>&1
chk "uninstalled logged"               "grep -q 'UNINSTALLED hello release=$HREL' $LOG"
chk "app dir removed"                  "[ ! -e $SB/store/active/hello ]"
chk "manifest entry removed"           "! grep -q '\"id\": \"hello\"' $SB/store/manifest.json"
chk "other app untouched"              "[ \"\$(rel_of other)\" = '$OREL' ] && [ -f $SB/store/active/other/$OREL/view.swf ]"
chk "manifest is valid JSON"           "python3 -I -c 'import json,sys; json.load(open(sys.argv[1]))' $SB/store/manifest.json"
chk "uninstall request consumed"       "[ ! -f $SB/store/requests/hello.uninstall ]"
echo "$OREL" > $SB/store/requests/other.uninstall
$RUN --once > /dev/null 2>&1
chk "last app: manifest empty, valid"  "python3 -I -c 'import json,sys; assert json.load(open(sys.argv[1]))[\"apps\"]==[]' $SB/store/manifest.json"

echo "=== T11: running daemon: uninstall -> offered again, not reinstalled ==="
mkdir -p $APPS/again
printf 'AGAIN-SWF' > $APPS/again/view.swf
SHA6=$(sha256sum $APPS/again/view.swf | cut -d' ' -f1)
cat > $APPS/again/install.json <<EOF
{"schema_version":1,"id":"again","version":"1.0.0","entry":"view.swf","files":[{"path":"view.swf","sha256":"$SHA6"}]}
EOF
ISHA6=$(sha256sum $APPS/again/install.json | cut -d' ' -f1)
$RUN --interval-min-ms 100 --interval-max-ms 100 > /dev/null 2>&1 &
BG=$!
waitfor "[ -d $SB/store/staging/again ]"
echo "$ISHA6" > $SB/store/requests/again.approve
waitfor "[ -n \"\$(rel_of again)\" ]"
rel_of again > $SB/store/requests/again.uninstall
waitfor "[ -d $SB/store/staging/again ]"
chk "re-offered as staged"             "[ -d $SB/store/staging/again ] && [ \$(grep -c 'STAGED again' $LOG) -eq 2 ]"
sleep 0.5
chk "not reinstalled without consent"  "[ -z \"\$(rel_of again)\" ] && [ ! -e $SB/store/active/again ]"
kill $BG 2>/dev/null; wait $BG 2>/dev/null

echo "=== T12: resources snapshot ==="
RES=$SB/store/state/resources.json
rm -f "${RES:?}"
$RUN --once > /dev/null 2>&1
chk "snapshot written"                 "[ -f $RES ] && [ ! -e $RES.tmp ]"
chk "snapshot values sane"             "python3 -I -c 'import json,sys
r=json.load(open(sys.argv[1]))
assert r[\"mem_total_kb\"]>0 and 0<=r[\"mem_available_kb\"]<=r[\"mem_total_kb\"]
assert 0<=r[\"cpu_pct\"]<=100 and r[\"ts\"]>0
assert r[\"disk_total_kb\"]>0 and 0<=r[\"disk_free_kb\"]<=r[\"disk_total_kb\"]
assert 0<=r[\"disk_used_kb\"]<=r[\"disk_total_kb\"]' $RES"

echo
echo "RESULT: fail=$FAIL"
[ $FAIL -eq 0 ]