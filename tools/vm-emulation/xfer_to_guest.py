#!/usr/bin/env python3
"""Ronda 3i: send a host file to the guest via serial console as base64 chunks."""
import socket, sys, time, base64, hashlib, os

HOST, PORT = "127.0.0.1", 4444
CHUNK = 1400

def drain(s, t=0.4):
    s.settimeout(t)
    out = b""
    try:
        while True:
            d = s.recv(65536)
            if not d: break
            out += d
    except socket.timeout:
        pass
    return out

def send_cmd(s, cmd, wait=0.5):
    s.sendall(cmd.encode() + b"\n")
    time.sleep(wait)
    return drain(s)

def main():
    src = sys.argv[1]; dst = sys.argv[2]
    data = open(src, "rb").read()
    b64 = base64.b64encode(data).decode()
    md5 = hashlib.md5(data).hexdigest()
    print(f"src={src} {len(data)} bytes b64={len(b64)} md5={md5}")
    s = socket.create_connection((HOST, PORT), timeout=10)
    drain(s, 0.6)
    send_cmd(s, f"rm -f {dst}.b64 {dst}; echo XFER_START", 0.4)
    n = 0
    lines = [b64[i:i+CHUNK] for i in range(0, len(b64), CHUNK)]
    for i, ln in enumerate(lines):
        r = send_cmd(s, f"echo {ln} >> {dst}.b64", 0.35)
        n += 1
        if i % 8 == 0:
            print(f"chunk {i+1}/{len(lines)}", flush=True)
    print(f"sent {n} chunks; decoding")
    send_cmd(s, f"base64 -d {dst}.b64 > {dst} 2>/dev/null || python3 -c \"import base64;open('{dst}','wb').write(base64.b64decode(open('{dst}.b64').read()))\"", 1.0)
    r = send_cmd(s, f"md5sum {dst}; wc -c {dst}", 1.0)
    print(r.decode(errors="replace"))
    s.close()

if __name__ == "__main__":
    main()
