#!/usr/bin/env python3
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/jumpcuda_dump.txt', 'w', encoding='utf-8')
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
echo "===== nvidia-smi full ====="
nvidia-smi 2>&1 | head -20
echo "===== find nvcc anywhere ====="
find / -name nvcc -type f 2>/dev/null | head
ls /usr/local/ 2>/dev/null | grep -i cuda
echo "===== CUDA libs ====="
find / -name "libcudart.so*" 2>/dev/null | head
echo "===== gcc/g++ ====="
which gcc g++ 2>&1; gcc --version 2>&1 | head -1
echo "===== existing BEVFusion/voxelization repos on jump ====="
find ~ /work /opt /home -maxdepth 4 -type d \( -iname "*bevfusion*" -o -iname "*centerpoint*" -o -iname "*lidar*ai*" \) 2>/dev/null | head -20
echo "===== home BEVFusion-ish files ====="
ls -d ~/CUDA* ~/*BEVFusion* ~/*bevfusion* 2>/dev/null
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZJ_EXIT=$?")
c.expect(re.escape('ZJ_EXIT=') + r'(\d+)', timeout=180)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] done\n')
