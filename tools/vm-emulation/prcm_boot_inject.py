#!/usr/bin/env python3
"""PRCM boot injection for the emulated VM (runs INSIDE the guest).

Triggers the real PRCM power-state machine so components (including
soft_vup / MVUPService) get dispatched to Active:

  1. Write the EXFM shared-memory segment with bootFactor=0x20, WUR=2,
     powerState=1 (verified combination: WUR=2 + power=1 => real startup;
     WUR=0/1 => shutdown path).
  2. Send a status byte pair [0x0b, 0x00] on the /prcm_mq_cl_power POSIX
     mqueue (created by the /usr/bin/prcm daemon; wait ~2 min after daemon
     start before the queues appear).

Prereqs inside the guest:
  - /usr/bin/exfm and /usr/bin/prcm already running (stock binaries)
  - /usr/bin/prcm started AFTER /tmp/prcm was removed, so its constructor
    regenerates /tmp/prcm/componentPhaseInfo (it aborts if the dir already
    exists: mkdir EEXIST -> "MAKE PATH False").
  - soft_vup registered: PRCMServiceUser::Initialize must succeed, which
    requires /tmp/prcm/componentPhaseInfo to exist BEFORE soft_vup starts
    (prcmServiceGetMyComponentInex opens it; ENOENT => silent abort).

Usage:  python3 prcm_boot_inject.py
Then watch the phase machine: find /tmp/prcm/current_phase -type f
and check soft_vup memory (peek_slots.py): control state should move
1 -> 2 and start state 6 -> 8 once the activation fan-in completes.
"""
import ctypes as C

SHM = "/dev/shm/exfm_shm_001"
MQ = b"/prcm_mq_cl_power"

def main():
    # 1. EXFM shm: [8]=bootFactor, [10]=WUR, [11]=powerState
    d = bytearray(15)
    d[8] = 0x20   # bootFactor
    d[10] = 2     # WUR (2 = real startup)
    d[11] = 1     # powerState
    with open(SHM, "wb") as f:
        f.write(bytes(d))
    print("shm written:", bytes(d).hex())

    # 2. power-state status event on the daemon queue
    L = C.CDLL("librt.so.1", use_errno=True)
    L.mq_open.restype = C.c_int
    L.mq_send.restype = C.c_int
    fd = L.mq_open(MQ, 2)  # O_RDWR
    if fd < 0:
        print("mq_open failed errno", C.get_errno(),
              "(daemon queues appear ~2 min after /usr/bin/prcm start)")
        return
    r = L.mq_send(fd, bytes([0x0B, 0x00]), 2)
    print("mq_send ->", r, "errno", C.get_errno())

if __name__ == "__main__":
    main()
