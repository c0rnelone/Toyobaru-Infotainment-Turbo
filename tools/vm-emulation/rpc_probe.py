# r3g: generic request/reply probe, any op JSON; no ptrace, no state writes.
import ctypes as C,os,struct,time,sys
L=C.CDLL('libc.so.6',use_errno=True);L.ioctl.restype=C.c_long
fd=os.open('/dev/service_bus',os.O_RDWR)
name=C.create_string_buffer(('R3F%d@Probe'%os.getpid()).encode()); sid=C.c_int(-1)
def io(n,data):
 b=C.create_string_buffer(data); C.set_errno(0)
 r=L.ioctl(fd,C.c_ulong(n),b);return r,C.get_errno()
try:
 print('REG',name.value,io(0xc0186201,struct.pack('<Qi4xQ',C.addressof(name),0,C.addressof(sid))),flush=True)
 payload=open(sys.argv[1],'rb').read()
 payload=payload.replace(b'RPVCUP@QMVUPService',name.value)
 dst=C.create_string_buffer(b'MVUPService@MVUPService'); b=C.create_string_buffer(payload)
 print('TX len=%d bytes=%r'%(len(payload),payload),flush=True)
 print('SEND',io(0xc0186203,struct.pack('<QQi4x',C.addressof(dst),C.addressof(b),len(payload))),flush=True)
 deadline=time.time()+6; received=False
 while time.time()<deadline:
  buf=C.create_string_buffer(8192); n=C.c_int(-99)
  r,e=io(0xc0206206,struct.pack('<QQi4xQ',C.addressof(name),C.addressof(buf),8192,C.addressof(n)))
  if n.value>0:
   data=buf.raw[:n.value];print('RX rc=%d errno=%d outlen=%d bytes=%r'%(r,e,n.value,data),flush=True);received=True;break
  time.sleep(.05)
 print('REPLY_RECEIVED',received,flush=True)
finally:
 print('UNREG',io(0xc0086202,struct.pack('<Q',C.addressof(name))),flush=True);os.close(fd)
