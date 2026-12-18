import struct
pid=int(__import__('sys').argv[1])
f=open('/proc/%d/mem'%pid,'rb',0)
def rd(a,n): f.seek(a); return f.read(n)
print('gState:', struct.unpack('<i', rd(0xb7b528,4))[0])
print('active_wait_flag:', rd(0xaeace9,1).hex())
print('bitmask aeacf6:', rd(0xaeacf6,4).hex())
print('initNum:', rd(0xaea37e,1).hex())
print('svc_start_nti_flag:', rd(0xaeaceb,1).hex())
base=struct.unpack('<Q', rd(0x8d47c0,8))[0]
d=rd(base,160)
for i in range(10):
    e=d[i*16:(i+1)*16]
    mid,st=struct.unpack('<HH', e[0:4])
    print('slot%d id=%d state=%d'%(i,mid,st))
