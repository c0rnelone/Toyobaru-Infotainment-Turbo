import struct, sys
pid=int(sys.argv[1]) if len(sys.argv)>1 else 0  # soft_vup pid
f=open("/proc/%d/mem"%pid,"rb",0)
def rd(a,n): f.seek(a); return f.read(n)
base=struct.unpack("<Q",rd(0x8d47c0,8))[0]
print("slots_base:",hex(base))
d=rd(base,160)
names={0:"control",1:"start",2:"verchk",3:"remote_chk",4:"media",5:"install",6:"pii",7:"excl",8:"download",9:"?"}
for i in range(10):
    e=d[i*16:(i+1)*16]
    mid,st=struct.unpack("<HH",e[0:4])
    tbl=struct.unpack("<Q",e[8:16])[0]
    print("slot%d id=%d state=%d table=%s"%(i,mid,st,hex(tbl)))
