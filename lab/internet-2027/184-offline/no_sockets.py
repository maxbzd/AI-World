#!/usr/bin/env python3
"""Linux acceptance-only egress guard. No ptrace, privileges or production dependency.
Run the rules player under a filter inherited by the unmodified native engine.
"""
import ctypes
import ctypes.util
import os
import sys


def main():
    if not sys.platform.startswith("linux") or not sys.argv[1:]:
        return 2
    libc=ctypes.CDLL(None,use_errno=True)
    path=ctypes.util.find_library("seccomp")
    if not path:
        raise SystemExit("libseccomp absent: network proof NOT run")
    sc=ctypes.CDLL(path,use_errno=True)
    sc.seccomp_init.argtypes=[ctypes.c_uint32]; sc.seccomp_init.restype=ctypes.c_void_p
    sc.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint]
    sc.seccomp_load.argtypes=[ctypes.c_void_p]; sc.seccomp_release.argtypes=[ctypes.c_void_p]
    sc.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p]
    if libc.prctl(38,1,0,0,0)!=0: raise SystemExit("no_new_privs unavailable")
    ctx=sc.seccomp_init(0x7fff0000) # SCMP_ACT_ALLOW; deny even creation in this profile.
    if not ctx: raise SystemExit("seccomp_init failed")
    for name in ("socket","socketpair","connect","sendto","sendmsg","sendmmsg","io_uring_setup","socketcall"):
        n=sc.seccomp_syscall_resolve_name(name.encode())
        if n>=0 and sc.seccomp_rule_add(ctx,0x80000000,n,0)!=0:
            raise SystemExit("cannot install socket guard")
    if sc.seccomp_load(ctx)!=0: raise SystemExit("seccomp_load failed")
    sc.seccomp_release(ctx)
    os.execvp(sys.argv[1],sys.argv[1:])


if __name__=="__main__":
    sys.exit(main())
