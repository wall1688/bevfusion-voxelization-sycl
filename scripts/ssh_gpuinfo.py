#!/usr/bin/env python3
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/gpuinfo_dump.txt', 'w', encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()
cmd = ('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null '
       '-o ConnectTimeout=15 ***REDACTED***@***REDACTED***')
c = pexpect.spawn(cmd, timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('./connect_***REDACTED***.sh')
c.expect(['***REDACTED***', pexpect.TIMEOUT], timeout=60)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
c.sendline('echo INTEL_READY'); c.expect('INTEL_READY', timeout=20)
log('[local] on intel host\n')

inner = r'''
set +e
echo "===== lspci GPU/VGA ====="
lspci 2>/dev/null | grep -iE 'vga|3d|display|nvidia|amd' 
echo "===== nvidia-smi ====="
which nvidia-smi 2>&1; nvidia-smi -L 2>&1 | head
echo "===== nvcc ====="
which nvcc 2>&1; nvcc --version 2>&1 | tail -2
echo "===== sycl-ls (all) ====="
source /home/***REDACTED***/intel/oneapi/setvars.sh >/dev/null 2>&1
sycl-ls 2>&1 | head -20
echo "===== lspci full GPU lines ====="
lspci -nn 2>/dev/null | grep -iE 'vga|3d|display' 
echo "===== clinfo devices ====="
which clinfo 2>&1; clinfo -l 2>&1 | head -20
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZG_EXIT=$?")
c.expect(re.escape('ZG_EXIT=') + r'(\d+)', timeout=120)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] done\n')
