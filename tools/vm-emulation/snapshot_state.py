# Read-only final integrity and operation-tree snapshot for this clean process.
import os,sys,struct
p=int(sys.argv[1]); service=int(sys.argv[2],16)
f=open('/proc/%d/mem'%p,'rb',0)
def rd(a,n): f.seek(a);return f.read(n)
def q(a):return struct.unpack('<Q',rd(a,8))[0]
checks={
 '/usr/lib64/libservice_container.so':(0x3000400000,[0x30004162a0,0x3000415eb0,0x300041b37d,0x300041bf3a,0x300041d080]),
 '/usr/lib64/libMVUPServicesvcontainer.so':(0x3017a00000,[0x3017b12d80,0x3017b229e0]),
 '/usr/bin/soft_vup':(0x400000,[0x5a0d90,0x522d80,0x4a2592,0x5a0dff,0x512100,0x4c4f50])}
for path,(base,addrs) in checks.items():
 disk=open(path,'rb')
 for a in addrs:
  disk.seek(a-base); expected=disk.read(8); actual=rd(a,8)
  print('TEXT',hex(a),actual.hex(),'MATCH',actual==expected)
  assert actual==expected
seen=set(); nodes=[]
def walk(n):
 if not n or n in seen:return
 seen.add(n);walk(q(n+16));key=rd(q(n+32),q(n+40));op=q(n+64);nodes.append((key,op));walk(q(n+24))
walk(q(service+32))
for key,op in nodes:print('OP',repr(key),hex(op))
print('OP_COUNT',len(nodes))
for key,op in nodes:
 if key==b'Mvup_req_soft_ver_chkOps':print('REQ_LISTENER_HEADER',hex(q(op+48)),'RAW',rd(q(op+48),24).hex())
print('gState',rd(0xb7b528,4).hex(),'active_wait',rd(0xaeace9,1).hex(),'initNum',rd(0xaea37e,1).hex())
