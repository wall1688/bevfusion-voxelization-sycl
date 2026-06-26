#!/usr/bin/env python3
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/jumpquick_dump.txt', 'w', encoding='utf-8')
def log(s):
    fout.write(s); fout.flush(); sys.stdout.write(s); sys.stdout.flush()
cmd = ('ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null '
       '-o ConnectTimeout=15 ***REDACTED***@***REDACTED***')
c = pexpect.spawn(cmd, timeout=90, encoding='utf-8')
i = c.expect(['password:', 'yes/no', pexpect.EOF, pexpect.TIMEOUT])
if i == 1: c.sendline('yes'); c.expect('password:')
c.sendline(JUMP_PW)
c.expect([r'\$', r'#', pexpect.TIMEOUT], timeout=30)
log('[local] on jump\n')

inner = r'''
set +e
echo "===== sudo? ====="
sudo -n true 2>&1 && echo "SUDO_OK" || echo "NO_SUDO"
echo "===== docker? ====="
which docker 2>&1; docker ps 2>&1 | head -3
echo "===== nvidia-docker? ====="
which nvidia-container-runtime 2>&1; dpkg -l 2>/dev/null | grep -i nvidia-container | head
echo "===== /usr/local/cuda* ====="
ls -d /usr/local/cuda* 2>&1
echo "===== gcc ====="
which gcc g++ 2>&1; gcc --version 2>&1 | head -1
echo "===== BEVFusion repos on jump (targeted) ====="
ls -d ~/CUDA-BEVFusion 2>/dev/null; ls -d ~/bevfusion 2>/dev/null
find ~ -maxdepth 3 -type d -iname "*bevfusion*" 2>/dev/null | head
find ~ -maxdepth 3 -type d -iname "*centerpoint*" 2>/dev/null | head
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZQ_EXIT=$?")
c.expect(re.escape('ZQ_EXIT=') + r'(\d+)', timeout=120)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] done\n')
