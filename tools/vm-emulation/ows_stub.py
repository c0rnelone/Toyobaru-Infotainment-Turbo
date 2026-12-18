# OWS stub (p1c): push a callChangeComponentState*Property (OverWriteStatus) message
# to a bus endpoint, mimicking prcm's phase-assignment push, but with effective=true.
# No ptrace, no memory writes: pure /dev/service_bus ioctl protocol (REG/SEND/RECV/UNREG).
# Guest python3 is 3.5 (no json module): payload is a literal string on purpose.
#
# Usage: python3 ows_stub.py [target] [api_name] [effective] [extra_param_json] [valid]
#   target   default SoftVup@PRCMService
#   api      default callChangeComponentStateStartup3rdProperty
#   eff      default true
#   param    default '{"effective":<eff>}'  (override e.g. '{"compNo":0,"state":2}')
#   valid    default true (prcm's real pushes carried valid:false — try both)
import ctypes as C, os, struct, time, sys

L = C.CDLL('libc.so.6', use_errno=True); L.ioctl.restype = C.c_long
fd = os.open('/dev/service_bus', os.O_RDWR)

target = sys.argv[1] if len(sys.argv) > 1 else 'SoftVup@PRCMService'
api = sys.argv[2] if len(sys.argv) > 2 else 'callChangeComponentStateStartup3rdProperty'
eff = sys.argv[3] if len(sys.argv) > 3 else 'true'
param = sys.argv[4] if len(sys.argv) > 4 else '{"effective":%s}' % eff
valid = sys.argv[5] if len(sys.argv) > 5 else 'true'

name = C.create_string_buffer(('STUB%d@Probe' % os.getpid()).encode()); sid = C.c_int(-1)

def io(n, data):
    b = C.create_string_buffer(data); C.set_errno(0)
    r = L.ioctl(fd, C.c_ulong(n), b); return r, C.get_errno()

try:
    print('REG', name.value, io(0xc0186201, struct.pack('<Qi4xQ', C.addressof(name), 0, C.addressof(sid))), flush=True)
    payload = ('{"msg":{"route":{"type":"OverWriteStatus","from":"%s","to":"%s","id":"0"},'
               '"api":{"name":"%s","type":"Property","ver":1,"minor_ver":0,"valid":%s,"param":%s}}}'
               % (name.value.decode(), target, api, valid, param)).encode()
    dst = C.create_string_buffer(target.encode()); b = C.create_string_buffer(payload)
    print('TX len=%d bytes=%r' % (len(payload), payload), flush=True)
    print('SEND', io(0xc0186203, struct.pack('<QQi4x', C.addressof(dst), C.addressof(b), len(payload))), flush=True)
    deadline = time.time() + 4
    while time.time() < deadline:
        buf = C.create_string_buffer(8192); n = C.c_int(-99)
        r, e = io(0xc0206206, struct.pack('<QQi4xQ', C.addressof(name), C.addressof(buf), 8192, C.addressof(n)))
        if n.value > 0:
            print('RX rc=%d errno=%d outlen=%d bytes=%r' % (r, e, n.value, buf.raw[:n.value]), flush=True)
            break
        time.sleep(0.05)
    print('STUB_DONE', flush=True)
finally:
    print('UNREG', io(0xc0086202, struct.pack('<Q', C.addressof(name))), flush=True); os.close(fd)