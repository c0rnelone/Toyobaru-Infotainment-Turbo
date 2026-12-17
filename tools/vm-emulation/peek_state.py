import struct, sys
pid=int(sys.argv[1]) if len(sys.argv)>1 else 0  # soft_vup pid
f=open("/proc/%d/mem"%pid,"rb",0)
def rd(a,n): f.seek(a); return f.read(n)
print("slot_array@8d47c0:", rd(0x8d47c0,160).hex())
print("gState:", struct.unpack("<i",rd(0xb7b528,4))[0])
print("active_wait_flag:", rd(0xaeace9,1).hex())
print("initNum:", rd(0xaea37e,1).hex())
print("svc_start_nti_flag:", rd(0xaeaceb,1).hex(), "ready:", rd(0xaeacea,1).hex())
print("aeacec(+1):", rd(0xaeacec,1).hex(), "aeacf0(+5):", rd(0xaeacf0,1).hex())
