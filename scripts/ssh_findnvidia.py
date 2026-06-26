#!/usr/bin/env python3
# Search jump host + reachable hosts for NVIDIA GPU (P2200?).
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/findnvidia_dump.txt', 'w', encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()
cmd = ('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null '
       '-o ConnectTimeout=15 ***REDACTED***@***REDACTED***')
c = pexpect.spawn(cmd, timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
log('[local] on jump host\n')

inner = r'''
set +e
echo "===== JUMP hostname ====="
hostname; uname -a
echo "===== JUMP nvidia-smi ====="
which nvidia-smi 2>&1; nvidia-smi -L 2>&1 | head
echo "===== JUMP lspci VGA/3D ====="
lspci 2>/dev/null | grep -iE 'vga|3d|nvidia' 
echo "===== JUMP nvcc ====="
which nvcc 2>&1
echo "===== known hosts / ssh config (other machines?) ====="
cat ~/.ssh/known_hosts 2>/dev/null | awk '{print $1}' | head -20
cat ~/.ssh/config 2>/dev/null | head -30
echo "===== connect_***REDACTED***.sh content (what other hosts it knows) ====="
cat ~/connect_***REDACTED***.sh 2>/dev/null || find / -name "connect_***REDACTED***.sh" 2>/dev/null | head
echo "===== ls home for scripts hinting at other machines ====="
ls -la ~/ 2>/dev/null | head -30
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZN_EXIT=$?")
c.expect(re.escape('ZN_EXIT=') + r'(\d+)', timeout=120)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] done\n')
