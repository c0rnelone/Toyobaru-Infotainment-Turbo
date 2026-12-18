#!/usr/bin/env python3
"""Parameter sweep helper for RPC field discovery (funckind/mediakind/slot_num variants).
Set VMBUS_DIR env to the directory with the ws artifacts/scripts it shells out to."""
import os
import json, subprocess, sys, time, re

VMBUS = os.environ.get("VMBUS_DIR", ".")

def ws_send(payload, wait=6):
    p = f"{VMBUS}/ronda3b_ws_tmp.jsonl"
    open(p, "w").write(payload + "\nsleep 4\n")
    r = subprocess.run(["python3", f"{VMBUS}/ronda3_ws_client.py", "--port", "17681",
                        "--script", p, "--wait", str(wait)],
                       capture_output=True, text=True, timeout=wait + 20, cwd=VMBUS)
    return r.stdout

def vm(cmds, wait=2, mtimeout=60):
    args = ["python3", f"{VMBUS}/ronda3_vmconsole.py", "--out", f"{VMBUS}/ronda3b_sweep_vm.txt",
            "--wait", str(wait), "--marker-timeout", str(mtimeout)] + cmds
    r = subprocess.run(args, capture_output=True, text=True, timeout=mtimeout*len(cmds) + 40, cwd=VMBUS)
    return r.stdout

def marker():
    return vm(["export PATH=/sbin:/usr/sbin:/bin:/usr/bin LD_LIBRARY_PATH=/usr/lib64; wc -l < /tmp/sv_strace3.log"], mtimeout=30)

def check(before):
    out = vm([f"export PATH=/sbin:/usr/sbin:/bin:/usr/bin LD_LIBRARY_PATH=/usr/lib64; tail -n +{before} /tmp/sv_strace3.log | grep -a 'ioctl(8, _IOC(_IOC_READ|_IOC_WRITE, 0x62, 0x0[36b]\\|Error\\|reply\\|REPRO\\|openat\\|REPRO_MNG' | grep -av '0x62, 0x05' | cut -c1-260 | head -25; "
              "dmesg | grep -a 'Retur' | tail -1 | cut -c1-420"])
    return out

def envelope(fk, mk, sl, with_media=True, with_minor=True):
    media = f'"media":{{"mediakind":{mk},"slot_num":{sl}}},' if with_media else ''
    minor = '"minor_ver":1,' if with_minor else ''
    param = '{"req_chk":{"funckind":%d,%s}}' % (fk, media.rstrip(','))
    return ('SendMessage:ive:{"msg":{"route":{"type":"Request","from":"RPVCUP@QMVUPService",'
            '"to":"MVUPService@MVUPService","id":"302"},"api":{"name":"Mvup_req_soft_ver_chkOps",'
            '"type":"Call","ver":1,%s"param":%s}}}' % (minor, param))

variants = [
    ("fk3_mk1_sl1",       envelope(3,1,1)),
    ("fk1_mk2_sl1",       envelope(1,2,1)),
    ("fk1_mk1_sl0",       envelope(1,1,0)),
    ("fk3_mk2_sl1",       envelope(3,2,1)),
    ("fk1_nomedia",       envelope(1,0,0,with_media=False)),
    ("fk3_nomedia",       envelope(3,0,0,with_media=False)),
    ("fk1_mk1_sl1_nomin", envelope(1,1,1,with_minor=False)),
]

results = {}
for name, payload in variants:
    b = marker().strip().splitlines()[-1]
    try:
        b = int(re.search(r"(\d+)", b).group(1))
    except Exception:
        print(f"[{name}] bad marker: {b!r}", flush=True); continue
    ws_send(payload, wait=8)
    time.sleep(3)
    out = check(b)
    results[name] = out
    print(f"\n##### {name} (from line {b}) #####\n{out}", flush=True)

json.dump(results, open(f"{VMBUS}/ronda3b_sweep_results.json", "w"), indent=1)
print("SWEEP DONE", flush=True)
