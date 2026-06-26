#!/usr/bin/env python3
import pexpect, sys, re, base64
JUMP_PW = '***REDACTED***'
fout = open('/tmp/contexplore3_dump.txt', 'w', encoding='utf-8')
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
log('[local] on intel (B explore v3)\n')

inner = r'''
set +e
echo "===== test docker run hello ====="
docker run --rm --entrypoint /bin/echo intel/tfcc:bevfusion HELLO_FROM_CONTAINER 2>&1 | head -3
echo "RC=$?"
echo "===== explore filesystem (no device, entrypoint bash) ====="
docker run --rm --entrypoint /bin/bash intel/tfcc:bevfusion -c '
echo "--- / ---"; ls /
echo "--- /work ---"; ls /work 2>/dev/null
echo "--- /opt ---"; ls /opt 2>/dev/null
echo "--- find voxel dirs ---"; find / -maxdepth 5 -type d \( -iname "*voxel*" -o -iname "*pointpillar*" -o -iname "*bevfusion*" \) 2>/dev/null | grep -v proc | head -30
echo "--- find voxelization source ---"; find / -maxdepth 6 \( -iname "voxelization*.cpp" -o -iname "voxelization*.cu" -o -iname "*voxel*.hpp" -o -name "test_pointpillars*" \) 2>/dev/null | grep -v proc | head -30
echo "--- DONE_INNER ---"
' 2>&1 | head -100
echo "===== END ====="
'''
b64 = base64.b64encode(inner.encode()).decode()
c.logfile_read = fout
c.sendline(f"echo {b64} | base64 -d | bash ; echo ZC3_EXIT=$?")
c.expect(re.escape('ZC3_EXIT=') + r'(\d+)', timeout=400)
c.logfile_read = None
try:
    c.sendline('exit'); c.expect([r'\$', pexpect.TIMEOUT], timeout=15)
    c.sendline('exit'); c.expect(pexpect.EOF, timeout=10)
except Exception: pass
fout.close()
log(f'\n[local] done\n')
